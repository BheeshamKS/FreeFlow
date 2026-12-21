"""
FreeFlow Retranscribe Helper
Re-runs the saved last recording through the current engine (from
`core.transcriber.create_transcriber`) and returns the text. Used by the
Alt+Shift+R retranscribe hotkey in app.py.
"""

import logging
from typing import Optional

try:
    from PyQt6.QtCore import QThread, pyqtSignal
except ImportError:
    class QThread:
        pass
    def pyqtSignal(*args):
        return None

from core.chunker import transcribe_audio
from core.groq_client import GroqService

logger = logging.getLogger("FreeFlow.Retranscribe")


def current_engine(config) -> str:
    """Return the configured engine name ('groq' default)."""
    return str(getattr(config, "engine", "groq") or "groq").strip().lower()


def transcribe_saved_recording(audio_path: str, config, transcriber=None) -> str:
    """Transcribe a saved recording through the current engine.

    Uses create_transcriber(config) unless a transcriber is injected, routes
    the Groq engine through chunking, and applies optional text formatting.
    Never logs audio content.
    """
    use_chunks = current_engine(config) == "groq"
    if transcriber is None:
        from core.transcriber import create_transcriber
        transcriber = create_transcriber(config)

    options = {}
    model = getattr(config, "transcription_model", None)
    if model:
        options["model"] = model
    prompt = getattr(config, "custom_vocabulary", "") or ""
    if prompt:
        options["prompt"] = prompt

    try:
        from core.convert import transcription_language
        language = transcription_language(getattr(config, "output_style", None))
    except Exception:
        language = None

    text = transcribe_audio(
        audio_path,
        transcriber,
        language=language,
        options=options or None,
        use_chunks=use_chunks,
    )

    if getattr(config, "format_text", False) and text.strip() and getattr(config, "groq_api_key", ""):
        try:
            service = GroqService(config.groq_api_key)
            text = service.format_text(
                text,
                model=getattr(config, "format_model", "openai/gpt-oss-20b"),
                system_prompt=getattr(config, "system_prompt", None),
            )
        except Exception as e:
            logger.warning(f"Formatting failed during retranscribe ({e}). Using raw transcription.")
    return text


class RetranscribeWorker(QThread):
    """Background worker that retranscribes a saved audio file."""

    completed = pyqtSignal(str) if QThread is not None else None
    error = pyqtSignal(str) if QThread is not None else None

    def __init__(self, config, audio_path: str, transcriber=None):
        super().__init__()
        self.config = config
        self.audio_path = audio_path
        self._transcriber = transcriber

    def run(self):
        try:
            text = transcribe_saved_recording(self.audio_path, self.config, self._transcriber)
            if self.completed:
                self.completed.emit(text)
        except Exception as e:
            logger.error(f"Retranscribe failed: {e}")
            if self.error:
                self.error.emit(str(e))
