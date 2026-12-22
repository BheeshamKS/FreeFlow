"""
FreeFlow Upload Preparation and Chunking for the Groq Backend
Keeps uploads under Groq's documented direct-upload limit (25 MB on the free
tier; 100 MB on the Dev tier via URL). Encodes WAV to FLAC when ffmpeg is
available (falls back to WAV), splits at silences with a small overlap when
still too large, transcribes each chunk in order through a Transcriber, and
joins the text. Raises TranscriptionError(kind="too_large") only when no
chunking is possible.

Groq docs (checked 2026-12-21): https://console.groq.com/docs/speech-to-text
  - Max File Size: 25 MB (free tier), 100 MB (dev tier)
  - Supported types include flac and wav; FLAC recommended for smaller size
"""

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np
from scipy.io import wavfile

from core.platform import find_ffmpeg

logger = logging.getLogger("FreeFlow.Chunker")

# Groq direct-upload limit for the free tier (verified in Groq docs, 25 MB).
GROQ_MAX_UPLOAD_BYTES = 25_000_000

DEFAULT_OVERLAP_SECONDS = 0.5
MIN_CHUNK_SECONDS = 0.5
SILENCE_WINDOW_SECONDS = 0.02
MIN_SILENCE_SECONDS = 0.25
SILENCE_THRESHOLD_RATIO = 0.02


def ffmpeg_available() -> bool:
    """Return True when ffmpeg is available on this platform."""
    return find_ffmpeg() is not None


def _make_transcription_error(kind: str, message: str):
    """Build a TranscriptionError from core.transcriber (imported lazily)."""
    from core.transcriber import TranscriptionError

    try:
        return TranscriptionError(message, kind=kind)
    except TypeError:
        try:
            return TranscriptionError(kind=kind, message=message)
        except TypeError:
            return TranscriptionError(message)


def too_large_error(max_bytes: int = GROQ_MAX_UPLOAD_BYTES):
    """Return a TranscriptionError with kind='too_large' and a clear message."""
    limit_mb = max_bytes / 1_000_000
    return _make_transcription_error(
        "too_large",
        f"Recording is too large to upload to Groq ({limit_mb:.0f} MB limit) and could not be split. "
        "Try a shorter recording or use a local model.",
    )


def encode_to_flac(wav_path: str, output_path: Optional[str] = None, timeout: float = 120.0) -> Optional[str]:
    """Encode a WAV file to FLAC with ffmpeg. Returns the FLAC path or None."""
    ffmpeg = find_ffmpeg()
    if not os.path.isfile(wav_path) or ffmpeg is None:
        return None
    out = output_path or (os.path.splitext(wav_path)[0] + ".flac")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", wav_path, "-c:a", "flac", out]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=timeout)
    except Exception as e:
        logger.debug(f"FLAC encoding failed, falling back to WAV: {e}")
        try:
            if os.path.isfile(out):
                os.remove(out)
        except OSError:
            pass
        return None
    return out if os.path.isfile(out) else None


# ---------------------------------------------------------------------------
# Pure buffer functions (testable on a synthetic array)
# ---------------------------------------------------------------------------

def _mono_amplitude(samples: np.ndarray) -> np.ndarray:
    """Return a 1-D float amplitude view of mono or multi-channel audio."""
    arr = np.asarray(samples)
    if arr.ndim > 1:
        arr = np.abs(arr.astype(np.float32)).mean(axis=1)
    return arr.astype(np.float32)


def find_silences(
    samples: np.ndarray,
    sample_rate: int,
    window_seconds: float = SILENCE_WINDOW_SECONDS,
    min_silence_seconds: float = MIN_SILENCE_SECONDS,
    threshold_ratio: float = SILENCE_THRESHOLD_RATIO,
) -> List[int]:
    """Return sample indices at the center of each silent region, in order."""
    amp = _mono_amplitude(samples)
    total = len(amp)
    frame_len = max(1, int(sample_rate * window_seconds))
    n_frames = total // frame_len
    if n_frames <= 0:
        return []

    frames = amp[: n_frames * frame_len].reshape(n_frames, frame_len)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    peak = float(rms.max()) if len(rms) else 0.0
    if peak <= 0.0:
        return []
    threshold = max(peak * threshold_ratio, 1.0)
    silent = rms < threshold
    min_run = max(1, int(np.ceil(min_silence_seconds / window_seconds)))

    points: List[int] = []
    run_start = None
    for i, is_silent in enumerate(silent):
        if is_silent and run_start is None:
            run_start = i
        elif not is_silent and run_start is not None:
            if (i - run_start) >= min_run:
                center = (run_start + i) // 2
                points.append(center * frame_len)
            run_start = None
    if run_start is not None and (n_frames - run_start) >= min_run:
        center = (run_start + n_frames) // 2
        points.append(min(total, center * frame_len))
    return points


def compute_chunk_slices(
    samples: np.ndarray,
    sample_rate: int,
    max_chunk_seconds: float,
    overlap_seconds: float = DEFAULT_OVERLAP_SECONDS,
    min_chunk_seconds: float = MIN_CHUNK_SECONDS,
    silence_points: Optional[Sequence[int]] = None,
) -> List[Tuple[int, int]]:
    """Split an audio buffer into ordered (start, end) sample slices.

    Cuts land on the latest silence before the size budget, or at the budget
    when there is no silence. Adjacent chunks overlap by about 2*overlap_seconds
    (one overlap on each side of the cut). The result is deterministic.
    """
    total = len(samples)
    if total <= 0:
        return []
    max_samples = max(1, int(max_chunk_seconds * sample_rate))
    overlap_samples = max(0, int(overlap_seconds * sample_rate))
    min_chunk_samples = max(1, int(min_chunk_seconds * sample_rate))
    if silence_points is None:
        silence_points = find_silences(samples, sample_rate)

    boundaries = [0]
    start = 0
    while total - start > max_samples:
        desired = start + max_samples
        min_cut = start + min_chunk_samples
        candidates = [p for p in silence_points if min_cut <= p <= desired]
        cut = candidates[-1] if candidates else desired
        if cut <= start:
            cut = desired
        boundaries.append(cut)
        start = cut
    boundaries.append(total)

    slices: List[Tuple[int, int]] = []
    last = len(boundaries) - 2
    for i in range(len(boundaries) - 1):
        s = boundaries[i] - (overlap_samples if i > 0 else 0)
        e = boundaries[i + 1] + (overlap_samples if i < last else 0)
        slices.append((max(0, s), min(total, e)))
    return slices


def split_audio_buffer(
    samples: np.ndarray,
    sample_rate: int,
    max_chunk_seconds: float,
    overlap_seconds: float = DEFAULT_OVERLAP_SECONDS,
    min_chunk_seconds: float = MIN_CHUNK_SECONDS,
) -> List[np.ndarray]:
    """Split an audio buffer into ordered chunk arrays with a small overlap."""
    slices = compute_chunk_slices(
        samples,
        sample_rate,
        max_chunk_seconds,
        overlap_seconds=overlap_seconds,
        min_chunk_seconds=min_chunk_seconds,
    )
    arr = np.asarray(samples)
    return [arr[s:e] for s, e in slices]


# ---------------------------------------------------------------------------
# File preparation for upload
# ---------------------------------------------------------------------------

def _bytes_per_second(data: np.ndarray, sample_rate: int) -> int:
    channels = data.shape[1] if data.ndim > 1 else 1
    return max(1, int(sample_rate * data.dtype.itemsize * channels))


def _encode_slice_files(
    data: np.ndarray,
    sample_rate: int,
    max_seconds: float,
    work_dir: str,
    max_bytes: int,
    use_flac: bool,
    start_index: int,
    depth: int = 0,
) -> Tuple[List[str], int]:
    """Write one slice as WAV (and FLAC when possible) and split further if needed."""
    slices = compute_chunk_slices(
        data,
        sample_rate,
        max_seconds,
        overlap_seconds=DEFAULT_OVERLAP_SECONDS if depth > 0 else DEFAULT_OVERLAP_SECONDS,
        min_chunk_seconds=MIN_CHUNK_SECONDS,
    )
    if not slices:
        raise too_large_error(max_bytes)

    files: List[str] = []
    index = start_index
    for s, e in slices:
        piece = data[s:e]
        wav_path = os.path.join(work_dir, f"chunk_{index:03d}.wav")
        wavfile.write(wav_path, sample_rate, piece)
        index += 1
        encoded = wav_path
        if use_flac:
            flac_path = encode_to_flac(wav_path, wav_path[:-4] + ".flac")
            if flac_path:
                encoded = flac_path
        if os.path.getsize(encoded) <= max_bytes:
            files.append(encoded)
            continue
        # Still too large: split this slice again with half the budget.
        duration = len(piece) / float(max(1, sample_rate))
        smaller = max_seconds / 2.0
        if depth >= 6 or duration <= MIN_CHUNK_SECONDS or smaller < MIN_CHUNK_SECONDS:
            raise too_large_error(max_bytes)
        sub_files, index = _encode_slice_files(
            piece, sample_rate, smaller, work_dir, max_bytes, use_flac, index, depth + 1
        )
        files.extend(sub_files)
    return files, index


def prepare_upload_files(
    audio_path: str,
    max_bytes: int = GROQ_MAX_UPLOAD_BYTES,
) -> List[str]:
    """Return ordered upload files under max_bytes for the Groq backend.

    Encodes to FLAC when ffmpeg is available, otherwise falls back to WAV.
    Splits at silences with a small overlap when the file is still too large.
    Temporary files live in a `freeflow_upload_*` folder; call
    cleanup_upload_files() when done. Raises TranscriptionError(kind='too_large')
    only when no chunking is possible.
    """
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")
    if os.path.getsize(audio_path) < 100:
        raise ValueError("Recorded audio file is empty.")

    work_dir = tempfile.mkdtemp(prefix="freeflow_upload_")
    use_flac = ffmpeg_available()

    if use_flac:
        full_flac = encode_to_flac(audio_path, os.path.join(work_dir, "full.flac"))
        if full_flac and os.path.getsize(full_flac) <= max_bytes:
            return [full_flac]

    if os.path.getsize(audio_path) <= max_bytes:
        shutil.rmtree(work_dir, ignore_errors=True)
        return [audio_path]

    try:
        sample_rate, data = wavfile.read(audio_path)
        if data.ndim > 2:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise ValueError("Unsupported audio channel layout.")
        bytes_per_second = _bytes_per_second(data, sample_rate)
        # 10% headroom so encoded chunks stay below the hard upload limit.
        max_seconds = (max_bytes * 0.9) / float(bytes_per_second)
        if max_seconds < MIN_CHUNK_SECONDS:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise too_large_error(max_bytes)
        files, _ = _encode_slice_files(
            data, sample_rate, max_seconds, work_dir, max_bytes, use_flac, start_index=0
        )
        if not files:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise too_large_error(max_bytes)
        logger.info(f"Prepared {len(files)} upload chunk(s) for Groq (limit {max_bytes} bytes).")
        return files
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


def cleanup_upload_files(paths: Sequence[str], keep: Sequence[str] = ()) -> None:
    """Delete temporary upload files and their `freeflow_upload_*` folder."""
    keep_abs = {os.path.abspath(p) for p in keep}
    dirs = set()
    for p in paths:
        if not p:
            continue
        ap = os.path.abspath(p)
        if ap in keep_abs:
            continue
        parent = os.path.dirname(ap)
        if os.path.basename(parent).startswith("freeflow_upload_"):
            dirs.add(parent)
        try:
            if os.path.isfile(ap):
                os.remove(ap)
        except OSError:
            pass
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)


def call_transcriber(transcriber, audio_path: str, language=None, options=None) -> str:
    """Call `transcriber.transcribe(...)` across the Transcriber interface shapes."""
    try:
        result = transcriber.transcribe(audio_path, language, options)
    except TypeError:
        try:
            result = transcriber.transcribe(audio_path, language=language, options=options)
        except TypeError:
            result = transcriber.transcribe(audio_path)
    return (result or "").strip()


def join_chunk_texts(parts: Sequence[str]) -> str:
    """Join chunk transcriptions in order with single spaces."""
    return " ".join(p.strip() for p in parts if p and p.strip())


def transcribe_audio(
    audio_path: str,
    transcriber,
    language=None,
    options=None,
    use_chunks: bool = True,
    max_bytes: int = GROQ_MAX_UPLOAD_BYTES,
) -> str:
    """Transcribe an audio file through a Transcriber, chunking when needed.

    With use_chunks=True (Groq backend) the file is encoded and split under the
    upload limit, then each chunk is transcribed in order and joined.
    Temporary chunk files are deleted afterwards; the original file is kept.
    """
    if not use_chunks:
        return call_transcriber(transcriber, audio_path, language=language, options=options)

    prepared = prepare_upload_files(audio_path, max_bytes=max_bytes)
    try:
        parts: List[str] = []
        for chunk_path in prepared:
            parts.append(call_transcriber(transcriber, chunk_path, language=language, options=options))
        return join_chunk_texts(parts)
    finally:
        cleanup_upload_files(prepared, keep=[audio_path])
