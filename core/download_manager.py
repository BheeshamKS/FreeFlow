"""
FreeFlow Local Model Download Manager.

Downloads only start from an explicit user action (start_download). Nothing
is downloaded at import time or on first launch.

State per model:
    not_downloaded -> downloading -> ready
                            |-> error
                            |-> cancelled
    ready -> delete -> not_downloaded

The downloader is injectable for tests:
    downloader(info, target_dir, progress_cb, cancel_event)
It must write the model files (including model.bin) into target_dir.
"""

from __future__ import annotations

import logging
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

from core.models import (
    CATALOG,
    DOWNLOAD_SIZE_MARGIN,
    MIN_FREE_DISK_MB,
    ModelInfo,
    get_model,
    is_model_downloaded,
    model_dir,
    models_dir,
    MODEL_ORDER,
)

logger = logging.getLogger("FreeFlow.Downloads")

STATE_NOT_DOWNLOADED = "not_downloaded"
STATE_DOWNLOADING = "downloading"
STATE_READY = "ready"
STATE_ERROR = "error"
STATE_CANCELLED = "cancelled"


@dataclass
class ModelState:
    """Current state of one model download."""
    name: str
    state: str = STATE_NOT_DOWNLOADED
    progress: float = 0.0      # 0..100
    error: str = ""
    error_kind: str = ""       # network, disk_full, cancelled, unknown


class DownloadError(Exception):
    """Error raised by a downloader with a machine readable kind."""
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


def classify_download_error(exc: BaseException) -> str:
    """Map an exception to disk_full, network, cancelled or unknown."""
    if isinstance(exc, DownloadError) and exc.kind:
        return exc.kind
    text = str(exc).lower()
    if "enospc" in text or "no space" in text or "disk full" in text or "disk quota" in text:
        return "disk_full"
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return "network"
    if any(hint in text for hint in (
        "network", "connection", "connect", "timeout", "timed out",
        "name or service", "temporary failure", "unreachable", "offline",
        "dns", "httpx", "requests", "proxy",
    )):
        return "network"
    return "unknown"


def default_downloader(
    info: ModelInfo,
    target_dir: str,
    progress_cb: Callable[[float], None],
    cancel_event: threading.Event,
) -> None:
    """
    Download a model from Hugging Face into target_dir with progress polling.
    Imports huggingface_hub lazily so Groq-only installs keep working.
    """
    try:
        from core.engine_installer import configure_sys_path as _configure_engine_path
        _configure_engine_path()
    except Exception:
        pass
    try:
        from huggingface_hub import snapshot_download
    except Exception as exc:
        raise DownloadError(
            "unknown",
            "huggingface_hub is not installed. Install faster-whisper to use offline models.",
        ) from exc

    expected_bytes = max(info.approx_size_mb * 1024 * 1024, 1)
    done = threading.Event()

    def monitor():
        while not done.wait(0.2):
            if cancel_event.is_set():
                return
            try:
                size = sum(
                    f.stat().st_size
                    for f in Path(target_dir).rglob("*")
                    if f.is_file()
                )
            except OSError:
                continue
            progress_cb(min(99.0, max(1.0, 100.0 * size / expected_bytes)))

    monitor_thread = threading.Thread(target=monitor, daemon=True, name="ff-dl-progress")
    monitor_thread.start()
    try:
        snapshot_download(repo_id=info.hf_repo, local_dir=str(target_dir))
    except Exception as exc:
        if cancel_event.is_set():
            raise DownloadError("cancelled", "Download cancelled.") from exc
        kind = classify_download_error(exc)
        if kind == "disk_full":
            raise DownloadError(
                "disk_full",
                f"Not enough disk space to download {info.name}.",
            ) from exc
        raise DownloadError(
            "network",
            f"Could not download {info.name}. Check your internet connection and try again.",
        ) from exc
    finally:
        done.set()
        monitor_thread.join(timeout=1.0)
    if cancel_event.is_set():
        raise DownloadError("cancelled", "Download cancelled.")
    progress_cb(100.0)


class DownloadManager:
    """
    Manages downloads, progress, cancellation and deletion for offline models.

    on_update(model_name, ModelState) is called on every state change. It may
    be called from a worker thread, so a Qt UI must forward it with a signal.
    """

    def __init__(
        self,
        root: Optional[Path] = None,
        downloader: Optional[Callable] = None,
        disk_fn: Optional[Callable] = None,
        on_update: Optional[Callable[[str, ModelState], None]] = None,
    ):
        self.root = Path(root) if root is not None else models_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self._downloader = downloader or default_downloader
        self._disk_fn = disk_fn or shutil.disk_usage
        self._on_update = on_update
        self._lock = threading.RLock()
        self._states: Dict[str, ModelState] = {}
        self._threads: Dict[str, threading.Thread] = {}
        self._cancel_events: Dict[str, threading.Event] = {}

        self.cleanup_interrupted()
        for name in MODEL_ORDER:
            ready = is_model_downloaded(name, self.root)
            self._states[name] = ModelState(
                name=name,
                state=STATE_READY if ready else STATE_NOT_DOWNLOADED,
                progress=100.0 if ready else 0.0,
            )

    # -- helpers ----------------------------------------------------------
    def _notify(self, name: str) -> None:
        if self._on_update is None:
            return
        try:
            self._on_update(name, self.get_state(name))
        except Exception as exc:
            logger.warning("Download state callback failed: %s", exc)

    def cleanup_interrupted(self) -> None:
        """Remove leftover .partial folders from an interrupted download."""
        try:
            for child in self.root.glob("*.partial"):
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    try:
                        child.unlink()
                    except OSError:
                        pass
        except Exception as exc:
            logger.warning("Could not clean partial downloads: %s", exc)

    # -- public API -------------------------------------------------------
    def get_state(self, name: str) -> ModelState:
        if name not in CATALOG:
            raise KeyError(name)
        with self._lock:
            st = self._states[name]
            return ModelState(
                name=st.name,
                state=st.state,
                progress=st.progress,
                error=st.error,
                error_kind=st.error_kind,
            )

    def all_states(self) -> Dict[str, ModelState]:
        return {name: self.get_state(name) for name in MODEL_ORDER}

    def is_ready(self, name: str) -> bool:
        if name not in CATALOG:
            return False
        with self._lock:
            return self._states[name].state == STATE_READY and is_model_downloaded(name, self.root)

    def start_download(self, name: str) -> bool:
        """Start an explicit download. Returns False if it cannot start."""
        info = get_model(name)  # raises KeyError for unknown models
        with self._lock:
            st = self._states[name]
            if st.state == STATE_DOWNLOADING:
                return False
            if st.state == STATE_READY and is_model_downloaded(name, self.root):
                return False

            # Disk space check before starting.
            try:
                self.root.mkdir(parents=True, exist_ok=True)
                usage = self._disk_fn(self.root)
                free_bytes = int(getattr(usage, "free", usage[2]))
            except Exception:
                free_bytes = None
            need_bytes = (
                info.approx_size_mb * 1024 * 1024 * DOWNLOAD_SIZE_MARGIN
                + MIN_FREE_DISK_MB * 1024 * 1024
            )
            if free_bytes is not None and free_bytes < need_bytes:
                needed_mb = need_bytes // (1024 * 1024)
                free_mb = free_bytes // (1024 * 1024)
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_ERROR,
                    progress=0.0,
                    error=f"Not enough disk space. Need about {needed_mb} MB, only {free_mb} MB free.",
                    error_kind="disk_full",
                )
                self._notify(name)
                return False

            partial = self.root / f"{name}.partial"
            if partial.exists():
                shutil.rmtree(partial, ignore_errors=True)
            cancel_event = threading.Event()
            self._cancel_events[name] = cancel_event
            self._states[name] = ModelState(name=name, state=STATE_DOWNLOADING, progress=0.0)
            self._notify(name)
            thread = threading.Thread(
                target=self._run_download,
                args=(info, partial, self.root / name, cancel_event),
                daemon=True,
                name=f"ff-download-{name}",
            )
            self._threads[name] = thread
            thread.start()
            return True

    def cancel(self, name: str) -> bool:
        if name not in CATALOG:
            raise KeyError(name)
        with self._lock:
            st = self._states[name]
            if st.state != STATE_DOWNLOADING:
                return False
            ev = self._cancel_events.get(name)
            if ev is not None:
                ev.set()
            self._states[name] = ModelState(
                name=name,
                state=STATE_CANCELLED,
                progress=st.progress,
                error="",
                error_kind="cancelled",
            )
            self._notify(name)
            return True

    def delete(self, name: str) -> bool:
        if name not in CATALOG:
            raise KeyError(name)
        with self._lock:
            st = self._states[name]
            if st.state == STATE_DOWNLOADING:
                return False
            target = model_dir(name, self.root)
            try:
                if target.exists():
                    shutil.rmtree(target)
            except Exception as exc:
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_ERROR,
                    progress=0.0,
                    error=f"Could not delete {name}: {exc}",
                    error_kind="unknown",
                )
                self._notify(name)
                return False
            partial = self.root / f"{name}.partial"
            if partial.exists():
                shutil.rmtree(partial, ignore_errors=True)
            self._states[name] = ModelState(name=name, state=STATE_NOT_DOWNLOADED, progress=0.0)
            self._notify(name)
            return True

    def wait(self, name: str, timeout: float = 10.0) -> ModelState:
        """Wait for a running download thread (mostly for tests)."""
        thread = self._threads.get(name)
        if thread is not None:
            thread.join(timeout)
        return self.get_state(name)

    # -- worker -----------------------------------------------------------
    def _set_progress(self, name: str, progress: float) -> None:
        with self._lock:
            st = self._states[name]
            if st.state != STATE_DOWNLOADING:
                return
            st.progress = max(0.0, min(100.0, float(progress)))
        self._notify(name)

    def _run_download(
        self,
        info: ModelInfo,
        partial: Path,
        target: Path,
        cancel_event: threading.Event,
    ) -> None:
        name = info.name
        partial.mkdir(parents=True, exist_ok=True)
        try:
            self._downloader(
                info,
                str(partial),
                lambda p: self._set_progress(name, p),
                cancel_event,
            )
        except Exception as exc:
            if cancel_event.is_set():
                self._finish_cancelled(name, partial)
                return
            kind = classify_download_error(exc)
            message = str(exc) or f"Download of {name} failed."
            if kind == "network" and "internet" not in message.lower() and "network" not in message.lower():
                message = f"Could not download {name}. Check your internet connection and try again."
            shutil.rmtree(partial, ignore_errors=True)
            with self._lock:
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_ERROR,
                    progress=0.0,
                    error=message,
                    error_kind=kind,
                )
            self._notify(name)
            return

        if cancel_event.is_set():
            self._finish_cancelled(name, partial)
            return

        if not (partial / "model.bin").is_file():
            shutil.rmtree(partial, ignore_errors=True)
            with self._lock:
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_ERROR,
                    progress=0.0,
                    error=f"Download of {name} did not complete. Try again.",
                    error_kind="unknown",
                )
            self._notify(name)
            return

        try:
            if target.exists():
                shutil.rmtree(target)
            partial.rename(target)
        except Exception as exc:
            shutil.rmtree(partial, ignore_errors=True)
            with self._lock:
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_ERROR,
                    progress=0.0,
                    error=f"Could not finish saving {name}: {exc}",
                    error_kind="unknown",
                )
            self._notify(name)
            return

        with self._lock:
            self._states[name] = ModelState(name=name, state=STATE_READY, progress=100.0)
        self._notify(name)

    def _finish_cancelled(self, name: str, partial: Path) -> None:
        shutil.rmtree(partial, ignore_errors=True)
        with self._lock:
            st = self._states[name]
            if st.state != STATE_CANCELLED:
                self._states[name] = ModelState(
                    name=name,
                    state=STATE_CANCELLED,
                    progress=st.progress,
                    error="",
                    error_kind="cancelled",
                )
        self._notify(name)
