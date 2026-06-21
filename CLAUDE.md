# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a real-time voice agent that bridges **Pipecat** (voice pipeline framework) with **Hermes Agent** (Nous Research's AI agent). Pipecat handles WebRTC transport + audio I/O. Hermes handles reasoning, memory, skills, and personality via its OpenAI-compatible API server.

The voice pipeline is: `Microphone → Xiaomi ASR → Hermes LLM → Xiaomi TTS → Speaker`, with VAD-based speech segmentation and sentence-level TTS playback.

## Documentation References

### Pipecat (voice pipeline framework)
- **Docs home:** https://docs.pipecat.ai
- **API reference:** https://docs.pipecat.ai/api-reference/server/introduction
- **Getting started:** https://docs.pipecat.ai/getting-started/introduction
- **LLM inference guide:** https://docs.pipecat.ai/pipecat/learn/llm
- **Full docs index (llms.txt):** https://docs.pipecat.ai/llms.txt
- **GitHub:** https://github.com/pipecat-ai/pipecat
- **PyPI:** `pipecat-ai` (requires Python 3.10+)

Pipecat is an open-source Python framework for real-time voice/multimodal AI agents. Its core abstraction is a **Pipeline** of processors that pass typed **Frames** (audio, text, video, control) between them. It ships with 100+ service integrations (STT, LLM, TTS, transport). Key built-in services include `OpenAILLMService`, `DeepgramSTTService`, `CartesiaTTSService`, and `DailyTransport`. Pipecat also has a CLI wizard (`pipecat init`) for scaffolding new projects.

### Hermes Agent (the AI brain)
- **Docs home:** https://hermes-agent.nousresearch.com
- **API server config:** https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server
- **General configuration:** https://hermes-agent.nousresearch.com/docs/user-guide/configuration
- **Environment variables reference:** https://github.com/NousResearch/hermes-agent/blob/main/website/docs/reference/environment-variables.md
- **GitHub:** https://github.com/NousResearch/hermes-agent

Hermes Agent is an autonomous AI agent by Nous Research with persistent memory, 40+ built-in tools (terminal, file ops, web search, browser automation), cron scheduling, and messaging platform integrations. It exposes an **OpenAI-compatible API server** on port 8642. The API server is stateless by default (`/v1/chat/completions`), but also offers stateful sessions via `/v1/responses` and streaming run events via `/v1/runs/{id}/events` (SSE). Authentication is via `Authorization: Bearer <API_SERVER_KEY>`. CORS is disabled by default — only enable (`API_SERVER_CORS_ORIGINS`) if a browser needs direct access. The API server grants full access to Hermes's tools, so keep it secured.

### Key Hermes API endpoints
| Endpoint | Purpose |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible chat (used by this voice agent) |
| `POST /v1/responses` | Stateful responses API with server-side conversation state |
| `GET /v1/models` | List available models |
| `GET /v1/capabilities` | Machine-readable capabilities description |
| `GET /health` | Health check |
| `POST /v1/runs/{id}/stop` | Interrupt a running agent turn |

## Commands

```bash
# Install dependencies (run from server/)
cd server && uv sync

# Run the voice agent
uv run bot.py

# Lint
uv run ruff check .

# Type-check
uv run pyright

# Auto-fix lint issues
uv run ruff check --fix .
```

There are no automated tests for the voice agent itself. Test scripts are manual integration tests that require live API keys (see `server/test_*.py`). Hermes API connection can be verified with:

```bash
uv run python test_hermes_openai_client.py
```

## Architecture

### The two-process model

Hermes Agent runs as a **separate process** (`hermes gateway` on port 8642). This voice agent is a **client** to it — it doesn't embed Hermes. The protocol is OpenAI-compatible (`/v1/chat/completions`), which is why `HermesLLMService` extends `OpenAILLMService` with no protocol changes — it only adds the `X-Hermes-Session-Id` header.

### System prompt is assembled from Hermes's own files

`hermes_context.py` reads Hermes Agent's identity files from `~/.hermes/`:
- `SOUL.md` — persona definition (HTML comments stripped, uncommented text is the personality)
- `memories/USER.md` — user-specific facts
- `memories/MEMORY.md` — long-term memory
- `skills/*/SKILL.md` — active skill summaries (first 200 chars each)

Voice behavioral rules are **prepended** to whatever SOUL.md contains — this ensures markdown formatting bans take precedence over Hermes's personality.

### Two concurrent servers

`bot.py` runs two servers in the same process:

1. **Pipecat pipeline** (WebRTC) — the voice conversation loop
2. **Control API** (aiohttp on port 8765) — wake-word and cron triggers

The `/wake` endpoint injects a developer message into the LLM context then triggers `LLMRunFrame`. The `/announce` endpoint either speaks pre-generated text directly or asks Hermes to generate content. Both use an `asyncio.Lock` (`turn_lock`) to prevent overlapping voice turns.

### VAD flow (XiaomiMimoSTTService)

`SegmentedSTTService` (from Pipecat) uses `SileroVADAnalyzer` to detect when the user stops speaking. The accumulated audio segment (complete WAV bytes) is then sent to Xiaomi Mimo's `/v1/chat/completions` as a base64 data URL. Transcription happens once per utterance, not continuously.

### TTS flow (XiaomiMimoTTSService)

Pipecat's sentence aggregator splits LLM output into individual sentences as they arrive. `_push_tts_frames` fires per sentence chunk, so TTS synthesis begins while the LLM is still generating. `push_start_frame=False` is critical — opening the audio context before the API returns causes Pipecat's idle timeout to delete it before audio is ready.

### Session continuity

`X-Hermes-Session-Id` header persists Hermes conversation context across voice turns. The session ID comes from `HERMES_SESSION_ID` env var or is auto-generated. This is the only difference between `HermesLLMService` and a plain `OpenAILLMService` pointed at Hermes's URL.

## Key Pipecat Concepts

- **Pipeline** — ordered list of processors (input → STT → aggregator → LLM → TTS → output → aggregator)
- **Frames** — typed messages flowing through the pipeline (audio frames, text frames, control frames)
- **SegmentedSTTService** — base class that handles VAD + audio accumulation, calls `run_stt()` when speech segment ends
- **LLMContextAggregatorPair** — pair of aggregators: user side (before LLM, with VAD) and assistant side (after TTS)
- **TTSService.push_start_frame=False** — delays opening audio context until the first frame is ready, preventing idle timeout races
- **SmallWebRTCTransport** — browser-based transport using Pipecat Playground (no native app needed)
