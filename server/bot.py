"""voice_assistant — Hermes-powered Pipecat voice agent.

Cascade pipeline: Xiaomi Mimo ASR → Hermes LLM → Xiaomi Mimo TTS

Hermes Agent provides reasoning, memory, and personality via its
OpenAI-compatible API server (localhost:8642). Pipecat handles the
real-time voice I/O with Xiaomi Mimo cloud ASR/TTS.

Run with::

    uv run bot.py
"""

import asyncio
import os
from collections.abc import Awaitable, Callable

from aiohttp import web
from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments, SmallWebRTCRunnerArguments
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.workers.runner import WorkerRunner

from config import VoiceAgentConfig
from hermes_context import build_hermes_system_prompt
from hermes_llm import HermesLLMService
from xiaomi_stt import XiaomiMimoSTTService
from xiaomi_tts import XiaomiMimoTTSService

load_dotenv(override=True)


async def _read_json(request: web.Request) -> dict:
    if not request.can_read_body:
        return {}
    try:
        data = await request.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _control_authorized(request: web.Request, token: str) -> bool:
    if not token:
        return True
    return request.headers.get("Authorization") == f"Bearer {token}"


def _as_bool(value, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in {"1", "true", "yes", "on"}
    return bool(value)


async def _start_control_api(
    *,
    config: VoiceAgentConfig,
    start_voice_turn: Callable[[str], Awaitable[None]],
    speak_text: Callable[[str, bool], Awaitable[None]],
) -> web.AppRunner | None:
    if not config.control_api_enabled:
        logger.info("Voice control API disabled")
        return None

    routes = web.RouteTableDef()

    def require_auth(request: web.Request) -> web.Response | None:
        if _control_authorized(request, config.control_api_token):
            return None
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

    @routes.get("/health")
    async def health(request: web.Request):
        response = require_auth(request)
        if response is not None:
            return response
        return web.json_response({"ok": True, "session_id": config.session_id})

    @routes.post("/wake")
    async def wake(request: web.Request):
        response = require_auth(request)
        if response is not None:
            return response
        data = await _read_json(request)
        prompt = data.get("prompt") or (
            "The user said the wake word. Greet them briefly and ask how you can help. "
            "Keep it natural for a voice conversation."
        )
        await start_voice_turn(str(prompt))
        return web.json_response({"ok": True, "mode": "wake"})

    @routes.post("/announce")
    async def announce(request: web.Request):
        response = require_auth(request)
        if response is not None:
            return response
        data = await _read_json(request)
        text = str(data.get("text") or "").strip()
        prompt = str(data.get("prompt") or "").strip()

        if text:
            await speak_text(text, _as_bool(data.get("append_to_context"), True))
            return web.json_response({"ok": True, "mode": "speak"})
        if prompt:
            await start_voice_turn(
                "A scheduled job triggered this voice session. Generate and read the "
                "requested content aloud. After speaking, stay ready for the user's "
                f"voice input or interruption.\n\nScheduled request:\n{prompt}"
            )
            return web.json_response({"ok": True, "mode": "generate"})

        return web.json_response(
            {"ok": False, "error": "provide either 'text' or 'prompt'"},
            status=400,
        )

    app = web.Application()
    app.add_routes(routes)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, config.control_api_host, config.control_api_port)
    await site.start()
    logger.info(
        "Voice control API listening on "
        f"http://{config.control_api_host}:{config.control_api_port}"
    )
    return runner


async def run_bot(transport: BaseTransport, config: VoiceAgentConfig):
    """Assemble and run the Hermes-powered voice pipeline."""
    logger.info("Building Hermes system prompt...")

    # --- Build the Hermes system prompt ---
    system_prompt = build_hermes_system_prompt(
        inject_soul=config.inject_soul_md,
        inject_memory=config.inject_memory,
        inject_skills=config.inject_skills,
        extra=config.hermes_system_prompt_extra,
    )
    logger.info(
        f"Hermes system prompt: {len(system_prompt)} chars | "
        f"soul={config.inject_soul_md} memory={config.inject_memory} "
        f"skills={config.inject_skills}"
    )

    # --- Speech-to-Text (Xiaomi Mimo ASR) ---
    stt = XiaomiMimoSTTService(
        api_key=config.xiaomi_api_key,
        base_url=config.xiaomi_base_url,
        model=config.xiaomi_asr_model,
        language=config.xiaomi_asr_language,
    )

    # --- Text-to-Speech (Xiaomi Mimo TTS) ---
    tts = XiaomiMimoTTSService(
        api_key=config.xiaomi_api_key,
        base_url=config.xiaomi_base_url,
        model=config.xiaomi_tts_model,
        voice=config.xiaomi_tts_voice,
        audio_format="wav",
    )

    # --- Hermes LLM (the brain) ---
    llm = HermesLLMService(
        api_key=config.hermes_api_key,
        base_url=config.hermes_base_url,
        session_id=config.session_id,
        settings=HermesLLMService.Settings(
            system_instruction=system_prompt,
            temperature=os.getenv("LLM_TEMPERATURE", "0.7"),
            max_completion_tokens=os.getenv("LLM_MAX_TOKENS", "1024"),
        ),
    )
    logger.info(f"Hermes LLM connected to {config.hermes_base_url}")
    logger.info(f"Hermes session ID: {config.session_id}")

    # --- Context aggregators ---
    context = LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
        ),
    )

    # --- Pipeline ---
    pipeline = Pipeline(
        [
            transport.input(),        # Audio from microphone
            stt,                       # Speech → Text (Whisper)
            user_aggregator,           # Build user message context
            llm,                       # Hermes: reasoning + tools
            tts,                       # Text → Speech (Kokoro)
            transport.output(),        # Audio to speaker
            assistant_aggregator,      # Record assistant responses
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            enable_metrics=config.enable_metrics,
            enable_usage_metrics=config.enable_metrics,
        ),
        observers=[],
    )

    turn_lock = asyncio.Lock()

    async def start_voice_turn(prompt: str):
        async with turn_lock:
            context.add_message({"role": "developer", "content": prompt})
            await worker.queue_frames([LLMRunFrame()])

    async def speak_text(text: str, append_to_context: bool = True):
        await worker.queue_frames(
            [TTSSpeakFrame(text=text, append_to_context=append_to_context)]
        )

    # --- Event handlers ---
    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        logger.info("RTVI client ready")
        if config.greet_on_client_ready:
            await start_voice_turn(
                "The user has just connected. Greet them briefly and introduce yourself "
                "as Hermes. Keep it to one or two sentences for a voice conversation."
            )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info(f"Client connected: {client}")

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Client disconnected: {client}")
        await worker.cancel()

    # --- Run ---
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    control_runner = await _start_control_api(
        config=config,
        start_voice_turn=start_voice_turn,
        speak_text=speak_text,
    )
    logger.info("Voice agent running — open Pipecat Playground to connect")
    try:
        await runner.run()
    finally:
        if control_runner:
            await control_runner.cleanup()


async def bot(runner_args: RunnerArguments):
    """Main bot entry point — discovered by the Pipecat runner."""

    config = VoiceAgentConfig()
    transport = None

    match runner_args:
        case SmallWebRTCRunnerArguments():
            webrtc_connection: SmallWebRTCConnection = runner_args.webrtc_connection
            transport = SmallWebRTCTransport(
                webrtc_connection=webrtc_connection,
                params=TransportParams(
                    audio_in_enabled=True,
                    audio_out_enabled=True,
                ),
            )
        case _:
            logger.error(f"Unsupported runner arguments: {type(runner_args)}")
            return

    await run_bot(transport, config)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
