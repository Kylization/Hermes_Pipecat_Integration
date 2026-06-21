# Voice Assistant: Pipecat + Hermes Agent Integration

A real-time voice agent that combines **[Pipecat](https://pipecat.ai)** (voice pipeline)
with **[Hermes Agent](https://hermes-agent.nousresearch.com)** (self-improving AI by Nous Research).

🎙️ **Talk to Hermes with your voice** — Hermes's memory, skills, and personality
come through in every conversation.

## Architecture

```
Your Voice → Playground UI → SmallWebRTC → Xiaomi ASR → Hermes LLM → Xiaomi TTS → Playground → You
  (browser)                                               │
                                                 Hermes API Server
                                                 (localhost:8642)
                                                          │
                                          ┌───────────────┼───────────────┐
                                          │               │               │
                                     SOUL.md        MEMORY.md       Skills DB
                                    (persona)       (context)      (capabilities)
```

- **Pipecat** handles real-time voice I/O (STT, TTS, transport)
- **Hermes Agent** handles reasoning, memory, skills, and personality
- **Xiaomi Mimo ASR/TTS** handles cloud speech recognition and playback audio

## Quick Start

### Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) package manager
- [Hermes Agent](https://hermes-agent.nousresearch.com) installed and configured

### 1. Configure Hermes API Server

Add to `~/.hermes/.env`:

```bash
API_SERVER_ENABLED=true
API_SERVER_PORT=8642
API_SERVER_HOST=127.0.0.1
API_SERVER_KEY=your-secret-key
```

### 2. Start Hermes API Server

```bash
hermes gateway
```

This starts Hermes's OpenAI-compatible API on `localhost:8642`.

### 3. Set Up the Voice Agent

```bash
cd server
cp .env.example .env
uv sync
```

### 4. Run

```bash
uv run bot.py
```

### 5. Connect

Open **Pipecat Playground** in your browser (URL shown in terminal output).
Grant microphone permission and start talking to Hermes.

## Configuration

See `.env.example` for all options. Key settings:

| Variable | Default | Description |
|----------|---------|-------------|
| `HERMES_API_KEY` | (set) | Must match `API_SERVER_KEY` in Hermes config |
| `HERMES_SESSION_ID` | (auto) | Persistent session ID for conversation continuity |
| `HERMES_INJECT_SOUL` | true | Inject SOUL.md personality |
| `HERMES_INJECT_MEMORY` | true | Inject MEMORY.md/USER.md context |
| `XIAOMI_API_KEY` | (set) | Xiaomi Mimo API key for ASR/TTS |
| `XIAOMI_TTS_VOICE` | mimo_default | Xiaomi TTS voice to use |
| `VOICE_CONTROL_ENABLED` | true | Enable the local wake/cron control API |
| `VOICE_CONTROL_PORT` | 8765 | Local control API port |
| `VOICE_CONTROL_TOKEN` | (empty) | Optional bearer token for control API calls |
| `GREET_ON_CLIENT_READY` | false | Greet immediately when a client connects |

## Production Triggers

The bot starts a localhost control API for wake-word detectors and cron jobs.
Keep a Playground/WebRTC client connected so microphone and speaker permissions
are already active.

Wake word detector:

```bash
curl -X POST http://127.0.0.1:8765/wake \
  -H "Content-Type: application/json" \
  -d '{"prompt":"The user said Hermes. Ask how you can help."}'
```

Cron job with pre-generated text:

```bash
curl -X POST http://127.0.0.1:8765/announce \
  -H "Content-Type: application/json" \
  -d '{"text":"Good morning. Your first meeting is at 9:30."}'
```

Cron job that asks Hermes to generate the spoken content:

```bash
curl -X POST http://127.0.0.1:8765/announce \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Give me my morning briefing with calendar, weather, and priorities."}'
```

If `VOICE_CONTROL_TOKEN` is set, include:

```bash
-H "Authorization: Bearer $VOICE_CONTROL_TOKEN"
```

## How It Works

1. **You speak** → audio captured by Pipecat Playground in your browser
2. **Xiaomi Mimo ASR** transcribes your speech to text
3. **HermesLLMService** sends the text to Hermes's API server
4. **Hermes** processes it with full context (SOUL.md, memory, skills, tools)
5. **Xiaomi Mimo TTS** converts Hermes's response to speech
6. **You hear** Hermes's voice response

Session continuity is maintained via `X-Hermes-Session-Id` — Hermes remembers
the conversation across voice turns, just like in text chat.

## Project Structure

```
voice_assistant/
├── server/
│   ├── bot.py              # Main pipeline assembly
│   ├── config.py           # Configuration dataclass
│   ├── hermes_llm.py       # HermesLLMService (OpenAI-compatible subclass)
│   ├── hermes_context.py   # System prompt builder (SOUL.md, memory, skills)
│   ├── xiaomi_stt.py       # Xiaomi Mimo ASR service
│   ├── xiaomi_tts.py       # Xiaomi Mimo TTS service
│   ├── pyproject.toml      # Python dependencies
│   ├── .env.example        # Environment template
│   └── .env                # Your configuration (git-ignored)
├── .gitignore
└── README.md
```
