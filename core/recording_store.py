"""
FreeFlow Saved Recording Store
Manages the last recorded WAV file (`~/.cache/freeflow/last_recording.wav`):
permissions, existence checks and retention cleanup.

`core.recorder` streams each new recording to this single fixed file, so each
finished recording replaces the previous one. The file is kept after both
successful and failed dictation so the retranscribe hotkey can replay it at any
time. Only explicit cleanup, a new recording, or the retention limit removes it.
"""

import logging
import os
import time
import wave
from pathlib import Path
from typing import Optional, Set, Union

from core.platform import get_cache_dir

logger = logging.getLogger("FreeFlow.RecordingStore")

RECORDING_FILENAME = "last_recording.wav"
DEFAULT_RETENTION_HOURS = 24.0
FILE_MODE = 0o600
DIR_MODE = 0o700

SAVED_RETRY_MESSAGE = "Saved. Alt+Shift+R to retry"
NO_RECORDING_MESSAGE = "No saved recording"

# Paths whose transcription succeeded in this session but are not marked yet.
# cleanup_old() must never delete these.
_session_succeeded: Set[str] = set()


def cache_dir() -> Path:
    """Return the per-platform FreeFlow cache folder, created with 0700.

    Linux keeps ~/.cache/freeflow (or $XDG_CACHE_HOME/freeflow).
    Windows uses %LOCALAPPDATA%/FreeFlow/cache and macOS uses
    ~/Library/Caches/FreeFlow.
    """
    base = get_cache_dir()
    base.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    try:
        os.chmod(base, DIR_MODE)
    except OSError:
        pass
    return base


def last_recording_path() -> Path:
    """Return the path where the last recording is streamed to disk."""
    return cache_dir() / RECORDING_FILENAME


def _resolve_path(path: Optional[Union[str, Path]] = None) -> Path:
    return Path(path) if path is not None else last_recording_path()


def has_recording(path: Optional[Union[str, Path]] = None) -> bool:
    """Return True when a saved recording with audio data exists."""
    p = _resolve_path(path)
    try:
        return p.is_file() and p.stat().st_size > 44
    except OSError:
        return False


def set_file_permissions(path: Optional[Union[str, Path]] = None) -> None:
    """Force 0600 permissions on the saved recording file."""
    p = _resolve_path(path)
    try:
        os.chmod(p, FILE_MODE)
    except OSError:
        pass


def note_transcription_success(path: Optional[Union[str, Path]] = None) -> None:
    """Mark a path as successfully transcribed in this session.

    cleanup_old() will not delete it until mark_success() runs.
    """
    _session_succeeded.add(str(_resolve_path(path)))


def mark_success(path: Optional[Union[str, Path]] = None) -> bool:
    """Explicitly delete the saved recording (legacy helper, not used by the app).

    Dictation success no longer calls this, so the last recording stays on disk
    for Alt+Shift+R retries. Returns True when the file is gone.
    """
    p = _resolve_path(path)
    note_transcription_success(p)
    try:
        if p.is_file():
            p.unlink()
            logger.info("Deleted saved recording after successful transcription.")
    except OSError as e:
        logger.warning(f"Could not delete saved recording: {e}")
        return False
    finally:
        _session_succeeded.discard(str(p))
    return not p.exists()


def cleanup_old(
    retention_hours: float = DEFAULT_RETENTION_HOURS,
    now: Optional[float] = None,
    path: Optional[Union[str, Path]] = None,
) -> bool:
    """Delete the saved recording when it is older than the retention period.

    Never deletes a file whose transcription succeeded in this session before
    it is marked with mark_success().
    """
    p = _resolve_path(path)
    if not p.is_file():
        return False
    if str(p) in _session_succeeded:
        return False
    try:
        current = time.time() if now is None else float(now)
        age_hours = (current - p.stat().st_mtime) / 3600.0
    except OSError:
        return False
    if age_hours < float(retention_hours):
        return False
    try:
        p.unlink()
        logger.info(f"Deleted old saved recording (age {age_hours:.1f} h, retention {retention_hours} h).")
        return True
    except OSError as e:
        logger.warning(f"Could not delete old saved recording: {e}")
        return False


def recording_duration(path: Optional[Union[str, Path]] = None) -> float:
    """Return the duration in seconds of a saved WAV file (0.0 when unknown)."""
    p = _resolve_path(path)
    try:
        with wave.open(str(p), "rb") as wav:
            rate = wav.getframerate()
            return (wav.getnframes() / float(rate)) if rate else 0.0
    except Exception:
        return 0.0


def saved_retry_message(hotkey: Optional[str] = None) -> str:
    """HUD error text telling the user the recording was saved and how to retry.

    Pass a display hotkey such as 'Alt+Shift+R' when the hotkey is customized.
    """
    if hotkey:
        return f"Saved. {hotkey} to retry"
    return SAVED_RETRY_MESSAGE


def no_recording_message() -> str:
    """Short HUD message when the retranscribe hotkey has no saved recording."""
    return NO_RECORDING_MESSAGE


def reset_session_state() -> None:
    """Clear in-session success tracking (for tests)."""
    _session_succeeded.clear()
