"""Xiaomi Mimo Speech-to-Text (STT) service for Pipecat.

Uses the Xiaomi Mimo ASR API via /v1/chat/completions with the
mimo-v2.5-asr model. Audio is sent as a base64 data URL in WAV format.
"""

import base64
from collections.abc import AsyncGenerator

import httpx
from loguru import logger
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    TranscriptionFrame,
)
from pipecat.services.settings import STTSettings
from pipecat.services.stt_service import SegmentedSTTService


class XiaomiMimoSTTSettings(STTSettings):
    """Settings for Xiaomi Mimo STT — language set via constructor, not settings."""
    pass


class XiaomiMimoSTTService(SegmentedSTTService):
    """Speech-to-text using Xiaomi Mimo ASR API.

    Extends SegmentedSTTService which handles VAD-based audio segmentation.
    When the user stops speaking, the accumulated audio is sent to the
    Xiaomi Mimo API for transcription.

    Example::

        stt = XiaomiMimoSTTService(
            api_key="sk-xxx",
            model="mimo-v2.5-asr",
        )
    """

    Settings = XiaomiMimoSTTSettings
    _settings: Settings

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.xiaomimimo.com/v1",
        model: str = "mimo-v2.5-asr",
        language: str | None = None,
        sample_rate: int = 16000,
        **kwargs,
    ):
        """Initialize the Xiaomi Mimo STT service.

        Args:
            api_key: Xiaomi Mimo API key (sk-...).
            base_url: Base URL for the Xiaomi Mimo API.
            model: ASR model name. Default: mimo-v2.5-asr.
            language: Optional language hint (e.g. "zh", "en").
            sample_rate: Audio sample rate in Hz. Default: 16000.
        """
        # Initialize settings with None for unsupported fields
        settings = kwargs.pop("settings", None)
        if settings is None:
            settings = self.Settings(model=None, language=None)
        super().__init__(sample_rate=sample_rate, settings=settings, **kwargs)
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._language = language
        self._client: httpx.AsyncClient | None = None

    async def start(self, frame):
        """Create HTTP client session."""
        await super().start(frame)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))

    async def stop(self, frame):
        """Clean up HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
        await super().stop(frame)

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        """Transcribe a complete speech segment.

        Called by SegmentedSTTService after VAD detects end of speech.
        The audio is a complete WAV file in bytes.

        Args:
            audio: WAV audio data as bytes.

        Yields:
            TranscriptionFrame with the recognized text, or ErrorFrame on failure.
        """
        if not self._client:
            logger.error("XiaomiMimoSTT: client not initialized")
            yield ErrorFrame("STT client not initialized")
            return

        # Encode audio as data URL
        data_url = f"data:audio/wav;base64,{base64.b64encode(audio).decode()}"

        request_body = {
            "model": self._model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_audio",
                            "input_audio": {
                                "data": data_url,
                                "format": "wav",
                            },
                        }
                    ],
                }
            ],
        }

        if self._language:
            request_body["messages"][0]["content"].insert(
                0,
                {
                    "type": "text",
                    "text": f"Please transcribe this audio in {self._language}.",
                },
            )

        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=request_body,
            )

            if response.status_code == 200:
                data = response.json()
                content = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                )
                if content:
                    logger.debug(f"XiaomiMimoSTT transcription: {content!r}")
                    yield TranscriptionFrame(
                        text=content.strip(),
                        user_id="",
                        timestamp="",
                        language=self._language,
                    )
                else:
                    logger.warning("XiaomiMimoSTT: empty transcription response")
            else:
                error_msg = f"XiaomiMimoSTT: HTTP {response.status_code}: {response.text[:300]}"
                logger.error(error_msg)
                yield ErrorFrame(error_msg)

        except httpx.TimeoutException:
            logger.error("XiaomiMimoSTT: request timed out")
            yield ErrorFrame("STT request timed out")
        except Exception as e:
            logger.error(f"XiaomiMimoSTT: unexpected error: {e}")
            yield ErrorFrame(f"STT error: {e}")
