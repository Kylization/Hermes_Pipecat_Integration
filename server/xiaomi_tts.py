"""Xiaomi Mimo Text-to-Speech (TTS) service for Pipecat.

Speaks completed sentence chunks as they arrive from the LLM so playback starts
quickly, while delaying audio-context creation until Mimo returns audio.
"""

import base64
import io
import wave
from collections.abc import AsyncGenerator

import httpx
from loguru import logger
from pipecat.frames.frames import (
    AggregatedTextFrame,
    ErrorFrame,
    Frame,
    TTSAudioRawFrame,
    TTSStartedFrame,
)
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService


class XiaomiMimoTTSSettings(TTSSettings):
    pass


class XiaomiMimoTTSService(TTSService):
    """TTS using Xiaomi Mimo API with sentence-level playback latency."""

    Settings = XiaomiMimoTTSSettings
    _settings: Settings

    VOICES = [
        "mimo_default", "Mia", "Chloe", "Milo", "Dean",
        "冰糖", "茉莉", "苏打", "白桦",
    ]

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.xiaomimimo.com/v1",
        model: str = "mimo-v2.5-tts",
        voice: str = "mimo_default",
        audio_format: str = "wav",
        sample_rate: int = 24000,
        **kwargs,
    ):
        settings = kwargs.pop("settings", None)
        if settings is None:
            settings = self.Settings(model=None, voice=None, language=None)
        # Mimo is a single HTTP synthesis call. Opening the audio context before
        # the API returns lets Pipecat's idle timeout delete it before audio is
        # ready, so run_tts opens the context only when it has a frame to append.
        kwargs.setdefault("push_start_frame", False)
        super().__init__(sample_rate=sample_rate, settings=settings, **kwargs)
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._voice = voice
        self._audio_format = audio_format
        self._client: httpx.AsyncClient | None = None

    def can_generate_metadata(self) -> bool:
        return False

    async def start(self, frame):
        await super().start(frame)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))

    async def stop(self, frame):
        if self._client:
            await self._client.aclose()
            self._client = None
        await super().stop(frame)

    async def _push_tts_frames(self, frame: AggregatedTextFrame, *args, **kwargs):
        """Synthesize each completed sentence chunk as soon as it is available."""
        text = frame.text.strip()
        if not text:
            return
        logger.info(f"XiaomiMimoTTS: synthesizing chunk ({len(text)} chars)")
        await super()._push_tts_frames(frame, *args, **kwargs)

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        """Synthesize text to speech — yields TTSAudioRawFrame."""
        if not text.strip():
            return

        if not self._client:
            logger.error("XiaomiMimoTTS: client not initialized")
            yield ErrorFrame("TTS client not initialized")
            return

        logger.debug(f"XiaomiMimoTTS: API call ({len(text)} chars, voice={self._voice})")

        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self._model,
                    "messages": [{"role": "assistant", "content": text}],
                    "audio": {"voice": self._voice, "format": self._audio_format},
                },
            )

            if response.status_code != 200:
                await self._ensure_audio_context(context_id)
                yield ErrorFrame(f"HTTP {response.status_code}: {response.text[:200]}")
                return

            data = response.json()
            audio_info = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("audio", {})
            )
            audio_b64 = audio_info.get("data", "")
            if audio_b64:
                audio_bytes = base64.b64decode(audio_b64)
                frame = self._create_audio_frame(audio_bytes)
                logger.debug(
                    f"XiaomiMimoTTS: audio ready "
                    f"({len(audio_bytes)} bytes, ~{len(frame.audio) / self.sample_rate:.1f}s)"
                )
                await self._ensure_audio_context(context_id)
                yield frame
            else:
                logger.warning("XiaomiMimoTTS: no audio data in response")
                await self._ensure_audio_context(context_id)
                yield ErrorFrame("TTS response did not include audio data")

        except httpx.TimeoutException:
            logger.error("XiaomiMimoTTS: timeout")
            await self._ensure_audio_context(context_id)
            yield ErrorFrame("TTS timeout")
        except Exception as e:
            logger.error(f"XiaomiMimoTTS: {e}")
            await self._ensure_audio_context(context_id)
            yield ErrorFrame(f"TTS error: {e}")

    async def _ensure_audio_context(self, context_id: str):
        if not self.audio_context_available(context_id):
            await self.create_audio_context(context_id)
            await self.start_ttfb_metrics()
            await self.append_to_audio_context(
                context_id,
                TTSStartedFrame(context_id=context_id),
            )

    def _create_audio_frame(self, audio_bytes: bytes) -> TTSAudioRawFrame:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            wav_sample_rate = wf.getframerate()
            raw_pcm = wf.readframes(wf.getnframes())

        return TTSAudioRawFrame(
            audio=raw_pcm,
            sample_rate=wav_sample_rate,
            num_channels=1,
        )
