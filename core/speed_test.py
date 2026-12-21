"""
FreeFlow local model speed test.

Times transcription of a generated 5-second clip on a given model.
It only reports the result and an optional warning. It never changes the
user's model selection.
"""

from __future__ import annotations

import math
import shutil
import struct
import tempfile
import time
import wave
from pathlib import Path
from typing import Optional, Tuple

from core.models import next_smaller_model

SPEED_TEST_SECONDS = 5.0
SPEED_TEST_SAMPLE_RATE = 16000


def generate_test_clip(
    path: Path,
    seconds: float = SPEED_TEST_SECONDS,
    sample_rate: int = SPEED_TEST_SAMPLE_RATE,
) -> str:
    """Generate a short synthetic 16 kHz mono WAV clip and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(seconds * sample_rate)
    frames = bytearray()
    for i in range(total_frames):
        t = i / sample_rate
        envelope = 0.5 * (1.0 - math.sin(2.0 * math.pi * 4.0 * t))
        value = (
            0.30 * math.sin(2.0 * math.pi * 180.0 * t)
            + 0.15 * math.sin(2.0 * math.pi * 360.0 * t + 0.5)
        ) * envelope
        value = max(-1.0, min(1.0, value))
        frames += struct.pack("<h", int(value * 32767))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(bytes(frames))
    return str(path)


def run_speed_test(
    model_name: str,
    transcriber=None,
    clip_seconds: float = SPEED_TEST_SECONDS,
    clip_path: Optional[str] = None,
) -> Tuple[Optional[float], Optional[str]]:
    """
    Time transcription of a short clip on one model.

    Returns (seconds_for_clip, warning). On failure returns (None, warning).
    If the clip takes longer than its own length, the warning suggests the
    next smaller model. The selection is never changed.
    """
    created_transcriber = False
    created_transcriber_obj = None
    tmpdir = None
    seconds = None
    try:
        if transcriber is None:
            from core.local_transcriber import LocalTranscriber
            transcriber = LocalTranscriber(model_name)
            created_transcriber = True
            created_transcriber_obj = transcriber
        if hasattr(transcriber, "load"):
            transcriber.load()
        if clip_path is None:
            tmpdir = tempfile.mkdtemp(prefix="ff-speedtest-")
            clip_path = generate_test_clip(Path(tmpdir) / "speed_test.wav", clip_seconds)
        start = time.perf_counter()
        transcriber.transcribe(clip_path, language="en", options={"vad_filter": True})
        seconds = time.perf_counter() - start
    except Exception as exc:
        return None, f"Speed test failed: {exc}"
    finally:
        if created_transcriber and created_transcriber_obj is not None:
            try:
                created_transcriber_obj.close()
            except Exception:
                pass
        if tmpdir is not None:
            shutil.rmtree(tmpdir, ignore_errors=True)

    warning = None
    if seconds is not None and seconds > clip_seconds:
        smaller = next_smaller_model(model_name)
        if smaller:
            warning = (
                f"{seconds:.1f} s for a {clip_seconds:g} s clip. "
                f"{model_name} is too slow on this machine. Try {smaller}."
            )
        else:
            warning = (
                f"{seconds:.1f} s for a {clip_seconds:g} s clip. "
                f"{model_name} is too slow on this machine."
            )
    return seconds, warning
