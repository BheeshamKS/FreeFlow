"""
FreeFlow Local Transcriber (faster-whisper backend).

faster-whisper is imported lazily, so the app starts and works with Groq when
it is not installed. When it is missing, or the selected model is not
downloaded, a TranscriptionError with kind="model_missing" is raised.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from core.models import (
    detect_hardware_cached,
    get_model,
    is_model_downloaded,
    models_dir,
)

logger = logging.getLogger("FreeFlow.LocalTranscriber")


class _FallbackTranscriptionError(Exception):
    """Used only when core.transcriber (worker t01) is not present."""
    def __init__(self, message: str = "", kind: str = "unknown"):
        super().__init__(message)
        self.kind = kind
        self.message = message


def transcription_error(kind: str, message: str) -> Exception:
    """
    Build a TranscriptionError from core.transcriber when available.
    Falls back to a compatible local class on branches without core.transcriber.
    """
    try:
        from core.transcriber import TranscriptionError as _TE
    except Exception:
        _TE = _FallbackTranscriptionError
    err = None
    for args, kwargs in (
        ((message,), {"kind": kind}),
        ((), {"kind": kind, "message": message}),
        ((message,), {}),
    ):
        try:
            err = _TE(*args, **kwargs)
            break
        except TypeError:
            continue
    if err is None:
        err = _FallbackTranscriptionError(message, kind)
    if getattr(err, "kind", None) is None:
        try:
            err.kind = kind
        except Exception:
            pass
    if getattr(err, "message", None) is None:
        try:
            err.message = message
        except Exception:
            pass
    return err


class LocalTranscriber:
    """
    Offline Whisper transcriber. Loads the model once and keeps it warm.
    One recording at a time is serialized with a lock.
    """

    def __init__(
        self,
        model_name: str,
        vad_filter: bool = True,
        custom_vocabulary: str = "",
        models_dir: Optional[Path] = None,
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
    ):
        self.model_name = model_name
        self.vad_filter = bool(vad_filter)
        self.custom_vocabulary = custom_vocabulary or ""
        self._root = Path(models_dir) if models_dir is not None else None
        self._device = device
        self._compute_type = compute_type
        self._model = None
        self._lock = threading.RLock()

    def _model_path(self) -> Path:
        get_model(self.model_name)  # KeyError for unknown names
        base = self._root if self._root is not None else models_dir()
        return base / self.model_name

    def load(self):
        """Load and return the warm model. Raises TranscriptionError on failure."""
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                get_model(self.model_name)
            except KeyError as exc:
                raise transcription_error(
                    "model_missing",
                    f"Unknown local model '{self.model_name}'.",
                ) from exc
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                raise transcription_error(
                    "model_missing",
                    "faster-whisper is not installed. Install the offline engine to use local models.",
                ) from exc

            base = self._root if self._root is not None else models_dir()
            if not is_model_downloaded(self.model_name, base):
                raise transcription_error(
                    "model_missing",
                    f"Model '{self.model_name}' is not downloaded. Download it in Settings.",
                )

            device = self._device
            compute_type = self._compute_type
            if device is None:
                try:
                    hw = detect_hardware_cached()
                    cuda_ok = bool(hw.cuda_available)
                except Exception:
                    cuda_ok = False
                device = "cuda" if cuda_ok else "cpu"
                compute_type = compute_type or ("float16" if cuda_ok else "int8")
            elif compute_type is None:
                compute_type = "float16" if device == "cuda" else "int8"

            path = self._model_path()
            try:
                self._model = WhisperModel(
                    str(path),
                    device=device,
                    compute_type=compute_type,
                )
            except Exception as exc:
                raise transcription_error(
                    "model_missing",
                    f"Could not load model '{self.model_name}': {exc}",
                ) from exc
            logger.info("Loaded local model '%s' on %s (%s).", self.model_name, device, compute_type)
            return self._model

    def transcribe(
        self,
        audio_path: Any,
        language: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Transcribe an audio file and return plain text."""
        opts = options or {}
        with self._lock:
            model = self.load()
            vad_filter = opts.get("vad_filter", self.vad_filter)
            initial_prompt = opts.get("initial_prompt", self.custom_vocabulary)
            kwargs: Dict[str, Any] = {"vad_filter": bool(vad_filter)}
            if initial_prompt:
                kwargs["initial_prompt"] = initial_prompt
            if language:
                kwargs["language"] = language
            if "beam_size" in opts and opts["beam_size"] is not None:
                kwargs["beam_size"] = opts["beam_size"]
            try:
                result = model.transcribe(str(audio_path), **kwargs)
                segments = result[0] if isinstance(result, tuple) else result
                parts = []
                for seg in segments:
                    text = getattr(seg, "text", "") or ""
                    text = text.strip()
                    if text:
                        parts.append(text)
            except Exception as exc:
                raise transcription_error(
                    "local_error",
                    f"Local transcription failed: {exc}",
                ) from exc
            return " ".join(parts).strip()

    def close(self) -> None:
        """Release the loaded model."""
        with self._lock:
            self._model = None
