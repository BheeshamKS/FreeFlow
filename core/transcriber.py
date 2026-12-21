"""
FreeFlow Transcriber Interface
Defines the common transcriber API used by all speech-to-text backends
(Groq cloud, local faster-whisper), plus a typed error for failures.
"""

from __future__ import annotations

import abc
import os
from typing import Any, Dict, Optional

from core.groq_client import GroqService

#: Upload limit for Groq audio transcriptions (25 MB).
GROQ_MAX_FILE_BYTES = 25 * 1024 * 1024

#: Allowed values for TranscriptionError.kind.
ERROR_KINDS = ("network", "auth", "too_large", "model_missing", "unknown")


class TranscriptionError(Exception):
    """Typed transcription failure.

    Attributes:
        kind: One of ``network``, ``auth``, ``too_large``, ``model_missing``,
            ``unknown``.
        message: Human-readable error text.
    """

    def __init__(self, message: str, kind: str = "unknown"):
        if kind not in ERROR_KINDS:
            kind = "unknown"
        super().__init__(message)
        self.kind = kind
        self.message = message


class Transcriber(abc.ABC):
    """Abstract speech-to-text backend."""

    @abc.abstractmethod
    def transcribe(
        self,
        audio_path: str,
        language: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Transcribe ``audio_path`` and return the text."""
        raise NotImplementedError

    def close(self) -> None:
        """Release backend resources. Safe to call more than once."""
        return None


def classify_error(exc: BaseException) -> str:
    """Map an arbitrary exception to one of ``ERROR_KINDS``."""
    name = type(exc).__name__
    msg = str(exc).lower()
    status = getattr(exc, "status_code", None)

    if name in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth"
    if any(k in msg for k in (
        "invalid api key", "invalid_api_key", "unauthorized", "authentication",
        "401", "403", "permission denied",
    )):
        return "auth"

    if status == 413:
        return "too_large"
    if any(k in msg for k in (
        "too large", "request too large", "payload too large", "file size",
        "exceeds", "413",
    )):
        return "too_large"

    if status == 404 or name == "NotFoundError":
        return "model_missing"
    if any(k in msg for k in (
        "model_not_found", "model not found", "does not exist", "decommissioned",
    )):
        return "model_missing"

    if name in (
        "APIConnectionError", "APITimeoutError", "ConnectionError", "TimeoutError",
        "RateLimitError", "InternalServerError", "APIStatusError", "APIError",
    ):
        return "network"
    if status == 429 or (isinstance(status, int) and status >= 500):
        return "network"
    if any(k in msg for k in (
        "connection error", "connection refused", "connection reset",
        "timed out", "timeout", "network", "name resolution",
        "temporary failure in name resolution", "rate limit",
    )):
        return "network"

    return "unknown"


class GroqTranscriber(Transcriber):
    """Groq Whisper backend built on top of :class:`GroqService`."""

    def __init__(
        self,
        api_key: str,
        model: str = "whisper-large-v3",
        custom_vocabulary: str = "",
    ):
        self.api_key = (api_key or "").strip()
        self.model = model or "whisper-large-v3"
        self.custom_vocabulary = (custom_vocabulary or "").strip()
        self._service = GroqService(self.api_key)
        self._closed = False

    def transcribe(
        self,
        audio_path: str,
        language: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> str:
        options = options or {}
        if not self.api_key:
            raise TranscriptionError(
                "Groq API key is not configured. Please add your Groq API key in Preferences.",
                kind="auth",
            )
        if not os.path.isfile(audio_path):
            raise TranscriptionError(f"Audio file not found: {audio_path}", kind="unknown")

        file_size = os.path.getsize(audio_path)
        if file_size > GROQ_MAX_FILE_BYTES:
            raise TranscriptionError(
                f"Audio file is too large for Groq ({file_size} bytes; limit {GROQ_MAX_FILE_BYTES} bytes).",
                kind="too_large",
            )

        model = options.get("model") or self.model
        prompt = options.get("prompt", self.custom_vocabulary)

        try:
            return self._service.transcribe(
                audio_path,
                model=model,
                language=language,
                prompt=prompt or None,
            )
        except TranscriptionError:
            raise
        except Exception as exc:
            kind = classify_error(exc)
            message = str(exc) or type(exc).__name__
            raise TranscriptionError(message, kind=kind) from exc

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        client = getattr(self._service, "_client", None)
        if client is not None and hasattr(client, "close"):
            try:
                client.close()
            except Exception:
                pass
        self._service._client = None


def create_transcriber(config) -> Transcriber:
    """Build the transcriber selected by ``config.engine``.

    ``groq`` (and any unknown or missing value) returns :class:`GroqTranscriber`.
    ``local`` imports :class:`core.local_transcriber.LocalTranscriber` lazily and
    raises :class:`TranscriptionError` with ``kind="model_missing"`` when the
    optional offline engine or its model is not available.
    """
    engine = str(getattr(config, "engine", "") or "groq").strip().lower()

    if engine == "local":
        try:
            from core.local_transcriber import LocalTranscriber
        except ImportError as exc:
            raise TranscriptionError(
                "Offline engine is not installed. Install faster-whisper or switch to Groq.",
                kind="model_missing",
            ) from exc
        except Exception as exc:
            raise TranscriptionError(
                f"Offline engine failed to load: {exc}",
                kind="model_missing",
            ) from exc

        try:
            return LocalTranscriber(
                model_name=getattr(config, "local_model", ""),
                vad_filter=getattr(config, "vad_filter", True),
                custom_vocabulary=getattr(config, "custom_vocabulary", ""),
            )
        except TranscriptionError:
            raise
        except ImportError as exc:
            raise TranscriptionError(
                "Offline engine is not installed. Install faster-whisper or switch to Groq.",
                kind="model_missing",
            ) from exc
        except FileNotFoundError as exc:
            raise TranscriptionError(
                str(exc) or "No local model is downloaded. Download a model in Settings.",
                kind="model_missing",
            ) from exc
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            lowered = message.lower()
            if any(k in lowered for k in (
                "faster-whisper", "faster_whisper", "not installed", "no model",
                "model not", "download", "model files",
            )):
                kind = "model_missing"
            else:
                kind = "unknown"
            raise TranscriptionError(message, kind=kind) from exc

    return GroqTranscriber(
        api_key=getattr(config, "groq_api_key", ""),
        model=getattr(config, "transcription_model", "whisper-large-v3"),
        custom_vocabulary=getattr(config, "custom_vocabulary", ""),
    )
