"""
FreeFlow Audio Recorder
Streams 16-bit PCM WAV audio from the microphone directly to disk
(`~/.cache/freeflow/last_recording.wav`) while recording, so a crash keeps
everything recorded so far. Supports sounddevice/PortAudio primary engine with
automatic native Linux fallback using parecord (PulseAudio/PipeWire), arecord
(ALSA), or ffmpeg. Calculates real-time audio volume levels for HUD feedback.
"""

import logging
import os
import shutil
import signal
import struct
import subprocess
import time
from typing import List, Optional

import numpy as np

from core.platform import find_ffmpeg, is_linux, is_macos, is_windows
from core.recording_store import DIR_MODE, FILE_MODE, last_recording_path

# Safely attempt sounddevice import (may fail with OSError if PortAudio is not installed)
try:
    import sounddevice as sd
except (ImportError, OSError) as e:
    sd = None

try:
    from PyQt6.QtCore import QObject, pyqtSignal
except ImportError:
    class QObject:
        pass
    def pyqtSignal(*args):
        return None

logger = logging.getLogger("FreeFlow.Recorder")


def _ensure_parent_dir(path: str) -> None:
    """Create the parent folder of a recording file with 0700 permissions."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True, mode=DIR_MODE)
        try:
            os.chmod(parent, DIR_MODE)
        except OSError:
            pass


class StreamingWavWriter:
    """Write a 16-bit PCM WAV file incrementally.

    The RIFF/data header sizes are updated after every write, so the file is
    always a valid WAV file and holds every recorded frame if the app crashes.
    The file is created with 0600 permissions.
    """

    HEADER_SIZE = 44

    def __init__(self, path: str, sample_rate: int = 16000, channels: int = 1):
        self.path = str(path)
        self.sample_rate = int(sample_rate)
        self.channels = int(channels)
        self._data_bytes = 0
        self._file = None

        _ensure_parent_dir(self.path)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
        self._file = os.fdopen(fd, "wb")
        try:
            os.chmod(self.path, FILE_MODE)
        except OSError:
            pass
        self._write_header()

    @property
    def data_bytes(self) -> int:
        return self._data_bytes

    @property
    def duration_seconds(self) -> float:
        bytes_per_second = max(1, self.sample_rate * self.channels * 2)
        return self._data_bytes / float(bytes_per_second)

    def _write_header(self) -> None:
        if self._file is None:
            return
        byte_rate = self.sample_rate * self.channels * 2
        block_align = self.channels * 2
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF",
            36 + self._data_bytes,
            b"WAVE",
            b"fmt ",
            16,
            1,
            self.channels,
            self.sample_rate,
            byte_rate,
            block_align,
            16,
            b"data",
            self._data_bytes,
        )
        self._file.seek(0)
        self._file.write(header)
        self._file.seek(0, os.SEEK_END)
        self._file.flush()

    def write_int16(self, data: bytes) -> None:
        """Append raw int16 little-endian PCM bytes and refresh the WAV header."""
        if self._file is None or not data:
            return
        self._file.seek(0, os.SEEK_END)
        self._file.write(data)
        self._data_bytes += len(data)
        self._write_header()

    def close(self) -> None:
        """Finalize header and close the file."""
        if self._file is None:
            return
        try:
            self._write_header()
            try:
                os.fsync(self._file.fileno())
            except OSError:
                pass
        finally:
            self._file.close()
            self._file = None


def list_input_devices() -> List[dict]:
    """
    Query available audio input devices (microphones) via sounddevice.
    Returns list of device dictionaries with 'id', 'name', 'channels', and 'default'.
    """
    devices = []
    if sd is None:
        return devices

    try:
        dev_list = sd.query_devices()
        default_in = None
        try:
            default_in = sd.default.device[0]
        except Exception:
            pass

        for idx, dev in enumerate(dev_list):
            max_in = dev.get("max_input_channels", 0)
            if max_in > 0:
                name = dev.get("name", f"Microphone {idx}").strip()
                is_def = (idx == default_in)
                devices.append({
                    "id": idx,
                    "name": name,
                    "channels": max_in,
                    "hostapi": dev.get("hostapi", 0),
                    "default": is_def
                })
    except Exception as e:
        logger.warning(f"Failed to query audio input devices: {e}")

    return devices


def resolve_device_index(device_val) -> Optional[int]:
    """
    Safely resolve a device name string or index to a valid sounddevice input index.
    Returns None if default or device not found.
    """
    if sd is None or device_val is None:
        return None
    val_str = str(device_val).strip()
    if not val_str or val_str.lower() in ("default", "none"):
        return None

    try:
        # Check if integer index
        idx = int(val_str)
        dev = sd.query_devices(idx)
        if dev and dev.get("max_input_channels", 0) > 0:
            return idx
    except Exception:
        pass

    # Search by exact name
    try:
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                if dev.get("name", "").strip() == val_str:
                    return idx
        # Fallback to substring matching
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                if val_str.lower() in dev.get("name", "").strip().lower():
                    return idx
    except Exception as e:
        logger.debug(f"Device resolution lookup error: {e}")

    return None


class AudioRecorder(QObject):
    """
    Microphone recorder with dual engine support:
    - Primary: sounddevice (streams frames to a WAV file on disk while recording)
    - Fallback: native Linux parecord / arecord / ffmpeg (zero external native dependencies)
    """

    # PyQt signals for UI feedback
    recording_started = pyqtSignal() if QObject is not None else None
    recording_stopped = pyqtSignal(str) if QObject is not None else None
    audio_level = pyqtSignal(float) if QObject is not None else None  # Normalized RMS level (0.0 to 1.0)
    error_occurred = pyqtSignal(str) if QObject is not None else None

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        device: Optional[str] = None,
        output_path: Optional[str] = None,
    ):
        super().__init__()
        self.sample_rate = sample_rate
        self.channels = channels
        self.device = device
        self._output_path = output_path

        self._stream = None
        self._writer: Optional[StreamingWavWriter] = None
        self._is_recording = False
        self._start_time = 0.0
        self._target_path: Optional[str] = None

        # Subprocess fallback handle (for native recording tools)
        self._subproc: Optional[subprocess.Popen] = None
        self._subproc_wav_path: Optional[str] = None

        # Log backend status
        if sd is not None:
            logger.info("Audio engine: sounddevice (PortAudio) initialized.")
        else:
            logger.warning("PortAudio not found. Falling back to native system recording tools.")

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def _resolve_target_path(self) -> str:
        """Return the WAV path where audio is streamed (saved last_recording.wav by default)."""
        return self._output_path or str(last_recording_path())

    def _open_writer(self, path: str) -> StreamingWavWriter:
        """Open a streaming WAV writer for the target path."""
        return StreamingWavWriter(path, self.sample_rate, self.channels)

    def set_device(self, device: Optional[str]):
        """Update active input microphone device."""
        self.device = device
        resolved = resolve_device_index(device)
        logger.info(f"AudioRecorder device set to: '{device}' (resolved index: {resolved})")

    def start(self) -> bool:
        """Start recording from default or selected audio input device."""
        if self._is_recording:
            logger.warning("Recorder already running.")
            return True

        self._start_time = time.time()
        self._target_path = self._resolve_target_path()

        # Engine 1: sounddevice (if PortAudio is installed)
        if sd is not None:
            writer = None
            try:
                writer = self._open_writer(self._target_path)
                target_dev = resolve_device_index(self.device)
                stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="float32",
                    device=target_dev,
                    callback=self._audio_callback
                )
                self._stream = stream
                stream.start()
                self._writer = writer
                self._is_recording = True
                dev_name = self.device or "system default"
                logger.info(f"sounddevice recording started on '{dev_name}' (rate={self.sample_rate}Hz, channels={self.channels})")

                if self.recording_started:
                    self.recording_started.emit()
                return True
            except Exception as e:
                logger.warning(f"sounddevice start failed ({e}). Switching to native fallback engine...")
                if self._stream is not None:
                    try:
                        self._stream.close()
                    except Exception:
                        pass
                    self._stream = None
                if writer is not None:
                    try:
                        writer.close()
                    except Exception:
                        pass
                self._writer = None

        # Engine 2: Native Linux Subprocess Fallback (parecord, arecord, ffmpeg)
        return self._start_native_fallback()

    def _start_native_fallback(self) -> bool:
        """Start audio recording via system tools (parecord, arecord, ffmpeg)."""
        cmd = None
        engine_name = "unknown"
        self._subproc_wav_path = self._target_path or self._resolve_target_path()
        _ensure_parent_dir(self._subproc_wav_path)

        ffmpeg = find_ffmpeg()

        if is_windows():
            if ffmpeg:
                device = os.environ.get("FFMPEG_AUDIO_DEV") or "audio=default"
                cmd = [
                    ffmpeg,
                    "-y",
                    "-f", "dshow",
                    "-i", device,
                    "-ar", str(self.sample_rate),
                    "-ac", str(self.channels),
                    self._subproc_wav_path
                ]
                engine_name = "ffmpeg (DirectShow)"
        elif is_macos():
            if ffmpeg:
                device = os.environ.get("FFMPEG_AUDIO_DEV") or ":default"
                cmd = [
                    ffmpeg,
                    "-y",
                    "-f", "avfoundation",
                    "-i", device,
                    "-ar", str(self.sample_rate),
                    "-ac", str(self.channels),
                    self._subproc_wav_path
                ]
                engine_name = "ffmpeg (AVFoundation)"
        else:
            # Linux / Unix fallback chain
            if shutil.which("parecord"):
                # PulseAudio / PipeWire native recorder
                cmd = [
                    "parecord",
                    f"--rate={self.sample_rate}",
                    f"--channels={self.channels}",
                    "--file-format=wav",
                    self._subproc_wav_path
                ]
                engine_name = "parecord (PulseAudio/PipeWire)"
            elif shutil.which("arecord"):
                # ALSA native recorder
                cmd = [
                    "arecord",
                    "-q",
                    "-f", "S16_LE",
                    "-r", str(self.sample_rate),
                    "-c", str(self.channels),
                    "-t", "wav",
                    self._subproc_wav_path
                ]
                engine_name = "arecord (ALSA)"
            elif ffmpeg:
                # FFmpeg pulse capture
                cmd = [
                    ffmpeg,
                    "-y",
                    "-f", "pulse",
                    "-i", "default",
                    "-ar", str(self.sample_rate),
                    "-ac", str(self.channels),
                    self._subproc_wav_path
                ]
                engine_name = "ffmpeg (pulse)"

        if not cmd:
            if is_windows():
                err = (
                    "No audio recording backend found. Windows needs PortAudio (sounddevice) or ffmpeg. "
                    "Reinstall FreeFlow or allow microphone access in Settings > Privacy > Microphone."
                )
            elif is_macos():
                err = (
                    "No audio recording backend found. Allow microphone access in System Settings > "
                    "Privacy & Security > Microphone, then restart FreeFlow."
                )
            else:
                err = (
                    "No audio recording tool found. Please install libportaudio2:\n"
                    "  sudo apt install -y libportaudio2 portaudio19-dev"
                )
            logger.error(err)
            if self.error_occurred:
                self.error_occurred.emit(err)
            return False

        try:
            # Remove previous file if exists
            if os.path.exists(self._subproc_wav_path):
                os.remove(self._subproc_wav_path)

            popen_kwargs = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if is_windows():
                # Own process group so Ctrl+Break can stop ffmpeg cleanly.
                popen_kwargs["creationflags"] = (
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            self._subproc = subprocess.Popen(cmd, **popen_kwargs)
            self._is_recording = True
            logger.info(f"Native audio fallback recording started using {engine_name}.")

            if self.recording_started:
                self.recording_started.emit()

            # Emit dummy subtle audio level pulses for HUD animation
            if self.audio_level:
                self.audio_level.emit(0.3)

            return True
        except Exception as e:
            err_msg = f"Failed to start fallback recorder: {e}"
            logger.error(err_msg)
            if self.error_occurred:
                self.error_occurred.emit(err_msg)
            return False

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info, status):
        """Streaming callback executed in sounddevice audio thread.

        Writes int16 PCM frames straight to the WAV file on disk so the
        recording survives a crash or power loss.
        """
        if status:
            logger.debug(f"Audio stream status notice: {status}")

        if not self._is_recording:
            return

        if self._writer is not None and len(indata) > 0:
            try:
                pcm = (indata * 32767.0).clip(-32768, 32767).astype(np.int16)
                self._writer.write_int16(np.ascontiguousarray(pcm).tobytes())
            except Exception as e:
                logger.debug(f"Failed to stream audio frame to disk: {e}")

        # Calculate RMS amplitude for real-time visualizer
        if self.audio_level and len(indata) > 0:
            rms = float(np.sqrt(np.mean(indata ** 2)))
            level = min(1.0, max(0.0, rms * 4.0))
            try:
                self.audio_level.emit(level)
            except Exception:
                pass

    def _discard_target(self, path: Optional[str]) -> None:
        if not path:
            return
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass

    def stop(self) -> Optional[str]:
        """
        Stop recording and return WAV file path.
        """
        if not self._is_recording:
            logger.warning("Recorder is not active.")
            return None

        self._is_recording = False
        duration = time.time() - self._start_time

        # 1. Handle sounddevice stream if active
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.debug(f"Stream close notice: {e}")
            finally:
                self._stream = None

            writer = self._writer
            self._writer = None
            if writer is None:
                logger.warning("No audio frames recorded.")
                return None

            writer.close()
            wav_path = writer.path
            if writer.data_bytes == 0 or duration < 0.3:
                logger.info(f"Discarding recording: too short ({duration:.2f}s).")
                self._discard_target(wav_path)
                return None

            logger.info(f"Recorded {duration:.2f}s audio saved to {wav_path}")
            if self.recording_stopped:
                self.recording_stopped.emit(wav_path)
            return wav_path

        # 2. Handle native subprocess recorder if active
        if self._subproc:
            try:
                if is_windows():
                    # Ctrl+Break lets ffmpeg finalize the WAV header, then terminate.
                    try:
                        self._subproc.send_signal(signal.CTRL_BREAK_EVENT)
                    except Exception:
                        self._subproc.terminate()
                    try:
                        self._subproc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        self._subproc.terminate()
                        try:
                            self._subproc.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            self._subproc.kill()
                else:
                    # Send SIGINT to arecord/parecord/ffmpeg to finalize WAV headers
                    self._subproc.send_signal(signal.SIGINT)
                    try:
                        self._subproc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        self._subproc.kill()
            except Exception as e:
                logger.debug(f"Subprocess termination notice: {e}")
            finally:
                self._subproc = None

            if duration < 0.3:
                logger.info(f"Discarding recording: too short ({duration:.2f}s).")
                self._discard_target(self._subproc_wav_path)
                return None

            if self._subproc_wav_path and os.path.isfile(self._subproc_wav_path) and os.path.getsize(self._subproc_wav_path) > 100:
                try:
                    os.chmod(self._subproc_wav_path, FILE_MODE)
                except OSError:
                    pass
                logger.info(f"Fallback audio saved to {self._subproc_wav_path} ({duration:.2f}s)")
                if self.recording_stopped:
                    self.recording_stopped.emit(self._subproc_wav_path)
                return self._subproc_wav_path
            else:
                logger.warning("Fallback audio file was not written or is empty.")
                return None

        return None
