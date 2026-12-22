"""
FreeFlow Local Transcriber (faster-whisper backend).

faster-whisper is imported lazily, so the app starts and works with Groq when
it is not installed. When it is missing, or the selected model is not
downloaded, a TranscriptionError with kind="model_missing" is raised.
"""

from __future__ import annotations

import json
import logging
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional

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


def _use_maxwell_gpu(device: Optional[str] = None) -> bool:
    """True when this machine needs the Maxwell GPU runtime and it is ready."""
    if device is not None and str(device).strip().lower() != "cuda":
        return False
    try:
        from core import cuda_support
        gpu = cuda_support.query_nvidia_gpu()
        if gpu is None or not cuda_support.needs_maxwell_runtime(gpu):
            return False
        if not cuda_support.maxwell_runtime_supported_platform():
            return False
        return cuda_support.maxwell_runtime_installed()
    except Exception:
        return False


class _MaxwellWorkerClient:
    """Keep one warm GPU worker process and talk to it with JSON lines."""

    def __init__(self, data_dir: Optional[Path] = None):
        self._data_dir = data_dir
        self._lock = threading.RLock()
        self._proc: Optional[subprocess.Popen] = None
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self._stderr: Deque[str] = deque(maxlen=30)
        self._reader: Optional[threading.Thread] = None
        self._err_reader: Optional[threading.Thread] = None

    def _python(self) -> str:
        from core import cuda_support
        return str(cuda_support.maxwell_venv_python(self._data_dir))

    def _script(self) -> str:
        from core import cuda_support
        return str(cuda_support.maxwell_worker_script())

    def _env(self) -> Dict[str, str]:
        from core import cuda_support
        return cuda_support.maxwell_worker_env(self._data_dir)

    def _start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._kill()
        self._lines = queue.Queue()
        self._stderr.clear()
        self._proc = subprocess.Popen(
            [self._python(), self._script(), "--serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=self._env(),
        )
        proc = self._proc
        lines = self._lines

        def read_stdout():
            try:
                for line in proc.stdout:  # type: ignore[union-attr]
                    lines.put(line)
            except Exception:
                pass
            finally:
                lines.put(None)

        def read_stderr():
            try:
                for line in proc.stderr:  # type: ignore[union-attr]
                    text = line.strip()
                    if text:
                        self._stderr.append(text)
            except Exception:
                pass

        self._reader = threading.Thread(target=read_stdout, daemon=True, name="ff-maxwell-out")
        self._err_reader = threading.Thread(target=read_stderr, daemon=True, name="ff-maxwell-err")
        self._reader.start()
        self._err_reader.start()

    def _last_error(self) -> str:
        if self._stderr:
            return self._stderr[-1]
        return ""

    def _kill(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
        except Exception:
            pass

    def request(self, payload: Dict[str, Any], timeout: float = 300.0) -> Dict[str, Any]:
        with self._lock:
            self._start()
            assert self._proc is not None and self._proc.stdin is not None
            try:
                self._proc.stdin.write(json.dumps(payload) + "\n")
                self._proc.stdin.flush()
            except Exception as exc:
                detail = self._last_error() or str(exc)
                self._kill()
                raise RuntimeError(f"GPU speech engine is not running: {detail}")
            deadline = time.monotonic() + float(timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._kill()
                    raise RuntimeError("GPU speech engine timed out")
                try:
                    line = self._lines.get(timeout=remaining)
                except queue.Empty:
                    self._kill()
                    raise RuntimeError("GPU speech engine timed out")
                if line is None:
                    detail = self._last_error()
                    self._kill()
                    raise RuntimeError(f"GPU speech engine stopped: {detail}")
                text = line.strip()
                if not text.startswith("{"):
                    # Ignore library log lines that land on stdout.
                    continue
                try:
                    data = json.loads(text)
                except Exception:
                    continue
                if isinstance(data, dict):
                    return data

    def close(self) -> None:
        with self._lock:
            self._kill()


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
        self._worker: Optional[_MaxwellWorkerClient] = None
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
            base = self._root if self._root is not None else models_dir()
            if not is_model_downloaded(self.model_name, base):
                raise transcription_error(
                    "model_missing",
                    f"Model '{self.model_name}' is not downloaded. Download it in Settings.",
                )

            # Maxwell GPUs use the private Python 3.12 GPU worker instead of
            # the stock CTranslate2 build in the app environment.
            if _use_maxwell_gpu(self._device):
                if self._worker is None:
                    self._worker = _MaxwellWorkerClient()
                path = self._model_path()
                try:
                    reply = self._worker.request({"cmd": "load", "model": str(path)}, timeout=240.0)
                except Exception as exc:
                    self._worker.close()
                    self._worker = None
                    raise transcription_error(
                        "local_error",
                        f"Could not load model '{self.model_name}' on the GPU: {exc}",
                    ) from exc
                if not reply.get("ok"):
                    self._worker.close()
                    self._worker = None
                    raise transcription_error(
                        "local_error",
                        f"Could not load model '{self.model_name}' on the GPU: {reply.get('error', '')}",
                    )
                self._model = self._worker
                logger.info(
                    "Loaded local model '%s' on cuda (%s, Maxwell GPU worker).",
                    self.model_name,
                    reply.get("compute_type", "float32"),
                )
                return self._model

            try:
                from core.engine_installer import configure_sys_path as _configure_engine_path
                _configure_engine_path()
            except Exception:
                pass
            try:
                from core import cuda_support
                cuda_support.configure_cuda_libraries()
            except Exception:
                pass
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                raise transcription_error(
                    "model_missing",
                    "faster-whisper is not installed. Install the offline engine to use local models.",
                ) from exc

            device = self._device
            compute_type = self._compute_type
            if device is None:
                try:
                    hw = detect_hardware_cached()
                    cuda_ok = bool(hw.cuda_available)
                except Exception:
                    cuda_ok = False
                device = "cuda" if cuda_ok else "cpu"
                if compute_type is None:
                    if cuda_ok:
                        try:
                            from core import cuda_support
                            compute_type = cuda_support.preferred_cuda_compute_type() or "float16"
                        except Exception:
                            compute_type = "float16"
                    else:
                        compute_type = "int8"
            elif compute_type is None:
                if device == "cuda":
                    try:
                        from core import cuda_support
                        compute_type = cuda_support.preferred_cuda_compute_type() or "float16"
                    except Exception:
                        compute_type = "float16"
                else:
                    compute_type = "int8"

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
            if self._worker is None and _use_maxwell_gpu(self._device):
                self.load()
            if self._worker is not None:
                base = self._root if self._root is not None else models_dir()
                if not is_model_downloaded(self.model_name, base):
                    raise transcription_error(
                        "model_missing",
                        f"Model '{self.model_name}' is not downloaded. Download it in Settings.",
                    )
                payload: Dict[str, Any] = {
                    "cmd": "transcribe",
                    "audio": str(audio_path),
                    "model": str(self._model_path()),
                    "vad_filter": bool(opts.get("vad_filter", self.vad_filter)),
                }
                initial_prompt = opts.get("initial_prompt", self.custom_vocabulary)
                if initial_prompt:
                    payload["initial_prompt"] = initial_prompt
                if language:
                    payload["language"] = language
                if "beam_size" in opts and opts["beam_size"] is not None:
                    payload["beam_size"] = opts["beam_size"]
                try:
                    reply = self._worker.request(payload, timeout=300.0)
                except Exception as exc:
                    raise transcription_error(
                        "local_error",
                        f"Local transcription failed: {exc}",
                    ) from exc
                if not reply.get("ok"):
                    raise transcription_error(
                        "local_error",
                        f"Local transcription failed: {reply.get('error', '')}",
                    )
                logger.info(
                    "Transcribed on cuda (%s): %.2fs",
                    reply.get("compute_type", ""),
                    float(reply.get("elapsed", 0.0) or 0.0),
                )
                return str(reply.get("text", "") or "").strip()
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
            if self._worker is not None:
                try:
                    self._worker.close()
                except Exception:
                    pass
                self._worker = None
            self._model = None
