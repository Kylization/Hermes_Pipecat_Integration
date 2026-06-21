"""HermesLLMService — routes Pipecat LLM requests to Hermes Agent's API server.

Hermes exposes an OpenAI-compatible /v1/chat/completions endpoint on port 8642.
By pointing Pipecat's LLM service at this endpoint, Hermes handles reasoning,
tool calling, memory retrieval, and session continuity.
"""

from typing import Optional

from pipecat.services.openai.llm import OpenAILLMService


class HermesLLMService(OpenAILLMService):
    """OpenAILLMService subclass that talks to Hermes Agent's API server."""

    def __init__(
        self,
        *,
        api_key: str = "hermes-voice-agent",
        base_url: str = "http://127.0.0.1:8642/v1",
        model: str | None = None,
        session_id: str | None = None,
        **kwargs,
    ):
        self._hermes_session_id = session_id or ""
        if self._hermes_session_id:
            default_headers = kwargs.pop("default_headers", {}) or {}
            default_headers["X-Hermes-Session-Id"] = self._hermes_session_id
            kwargs["default_headers"] = default_headers

        super().__init__(
            api_key=api_key,
            base_url=base_url,
            model=model or "hermes-agent",
            **kwargs,
        )

    @property
    def session_id(self) -> str:
        return self._hermes_session_id

    def set_session_id(self, session_id: str) -> None:
        self._hermes_session_id = session_id
