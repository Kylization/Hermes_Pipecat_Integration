"""Configuration for the Hermes + Pipecat voice agent.

All settings are read from environment variables with sensible defaults
for local development (no API keys needed for STT/TTS).
"""

import os
import uuid
from dataclasses import dataclass, field


def _default_session_id() -> str:
    """Generate a persistent session ID, or load from saved state."""
    return str(uuid.uuid4())


@dataclass
class VoiceAgentConfig:
    """Centralized configuration for the voice agent."""

    _generated_session_id: str = field(
        default_factory=_default_session_id,
        init=False,
        repr=False,
    )

    # --- Hermes API connection ---
    hermes_base_url: str = field(
        default_factory=lambda: os.getenv(
            "HERMES_API_URL", "http://127.0.0.1:8642/v1"
        )
    )
    hermes_api_key: str = field(
        default_factory=lambda: os.getenv("HERMES_API_KEY", "")
    )
    hermes_session_id: str = field(
        default_factory=lambda: os.getenv("HERMES_SESSION_ID", "")
    )

    # --- Hermes identity injection ---
    inject_soul_md: bool = field(
        default_factory=lambda: os.getenv("HERMES_INJECT_SOUL", "true").lower() == "true"
    )
    inject_memory: bool = field(
        default_factory=lambda: os.getenv("HERMES_INJECT_MEMORY", "true").lower() == "true"
    )
    inject_skills: bool = field(
        default_factory=lambda: os.getenv("HERMES_INJECT_SKILLS", "true").lower() == "true"
    )
    hermes_system_prompt_extra: str = field(
        default_factory=lambda: os.getenv("HERMES_SYSTEM_PROMPT_EXTRA", "")
    )

    # --- Xiaomi Mimo ASR/TTS ---
    xiaomi_api_key: str = field(
        default_factory=lambda: os.getenv("XIAOMI_API_KEY", "")
    )
    xiaomi_base_url: str = field(
        default_factory=lambda: os.getenv(
            "XIAOMI_BASE_URL", "https://api.xiaomimimo.com/v1"
        )
    )
    xiaomi_asr_model: str = field(
        default_factory=lambda: os.getenv("XIAOMI_ASR_MODEL", "mimo-v2.5-asr")
    )
    xiaomi_asr_language: str | None = field(
        default_factory=lambda: os.getenv("XIAOMI_ASR_LANGUAGE") or None
    )
    xiaomi_tts_model: str = field(
        default_factory=lambda: os.getenv("XIAOMI_TTS_MODEL", "mimo-v2.5-tts")
    )
    xiaomi_tts_voice: str = field(
        default_factory=lambda: os.getenv("XIAOMI_TTS_VOICE", "mimo_default")
    )

    # --- Pipeline settings ---
    enable_metrics: bool = field(
        default_factory=lambda: os.getenv("ENABLE_METRICS", "true").lower() == "true"
    )
    allow_interruptions: bool = field(
        default_factory=lambda: os.getenv("ALLOW_INTERRUPTIONS", "true").lower() == "true"
    )

    # --- Local control API for wake-word and scheduled triggers ---
    control_api_enabled: bool = field(
        default_factory=lambda: os.getenv("VOICE_CONTROL_ENABLED", "true").lower() == "true"
    )
    control_api_host: str = field(
        default_factory=lambda: os.getenv("VOICE_CONTROL_HOST", "127.0.0.1")
    )
    control_api_port: int = field(
        default_factory=lambda: int(os.getenv("VOICE_CONTROL_PORT", "8765"))
    )
    control_api_token: str = field(
        default_factory=lambda: os.getenv("VOICE_CONTROL_TOKEN", "")
    )
    greet_on_client_ready: bool = field(
        default_factory=lambda: os.getenv("GREET_ON_CLIENT_READY", "false").lower() == "true"
    )

    @property
    def session_id(self) -> str:
        """Get or generate a session ID."""
        if not self.hermes_session_id:
            return self._generated_session_id
        return self.hermes_session_id
