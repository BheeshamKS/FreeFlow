"""
FreeFlow Offline Speech Engine Installer.

Installs the optional faster-whisper package without user commands and without
sudo. The install is always started by an explicit action (choosing the Offline
engine or downloading a model) and runs from a worker thread.

Install strategies, in order:
    1. The app's own Python environment (``<python> -m pip install``).
    2. A user folder (``~/.local/share/freeflow/engine_packages``) via pip
       ``--target`` when the app environment is not writable or pip is missing.
    3. A private virtual environment under the same user data folder.

Paths installed by strategy 2 or 3 are recorded and added to ``sys.path`` so
faster-whisper can be imported right away without a restart.

Groq-only installs are not touched: nothing is installed until the user picks
the Offline engine or starts a model download.
"""

from __future__ import annotations

import importlib
import importlib.util
import io
import json
import logging
import os
import platform as _platform
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from core import cuda_support
from core.platform import get_data_dir, is_linux as is_linux_platform, is_macos, is_windows

logger = logging.getLogger("FreeFlow.EngineInstaller")

PACKAGE_NAME = "faster-whisper"
INSTALL_MODULE = "faster_whisper"
# PyAV 19 removed the metadata_errors argument that faster-whisper 1.2.x uses.
INSTALL_SPECS = [PACKAGE_NAME, "av<19"]

STATE_NOT_INSTALLED = "not_installed"
STATE_INSTALLING = "installing"
STATE_INSTALLED = "installed"
STATE_ERROR = "error"

ENGINE_DIR_NAME = "engine_packages"
ENGINE_VENV_NAME = "engine_venv"
PATHS_FILE_NAME = "engine_paths.json"
INSTALL_TIMEOUT_S = 600

# Maxwell (compute capability 5.0 / 5.2) GPU speech engine. The private
# Python 3.12 environment gets faster-whisper, NVIDIA CUDA libraries and the
# CTranslate2 4.8.0 build with Maxwell sm_50 kernels. Its bundled OpenBLAS
# does not load on newer glibc, so a known-good OpenBLAS with cblas_sgemm is
# placed next to it.
MAXWELL_PYTHON_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
    "cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
)
MAXWELL_CT2_WHEEL_URL = (
    "https://github.com/thc1006/ct2-maxwell-final/releases/download/v0.1.0/"
    "ctranslate2-4.8.0-cp312-cp312-manylinux_2_39_x86_64.whl"
)
MAXWELL_BLAS_URL = (
    "https://conda.anaconda.org/conda-forge/linux-64/"
    "libopenblas-0.3.34-pthreads_hf13c14d_2.conda"
)
MAXWELL_GFORTRAN_URL = (
    "https://conda.anaconda.org/conda-forge/linux-64/"
    "libgfortran5-16.2.0-h6b99dfc_9.conda"
)
MAXWELL_OPENBLAS_SONAME = "libopenblasp-r0-bfc7492a.3.26.so"
MAXWELL_PIP_SPECS = [
    "faster-whisper==1.2.1",
    "av<19",
    "nvidia-cublas-cu12",
    "nvidia-cudnn-cu12<9.11",
    "nvidia-cuda-nvrtc-cu12",
]
MAXWELL_TIMEOUT_S = 900

# Standalone Python 3.12 runtime for platforms whose app environment cannot run
# pip (frozen Windows/macOS builds and the Windows CUDA engine).
RUNTIME_PYTHON_RELEASE = "20261215"
RUNTIME_PYTHON_VERSION = "3.12.16"
RUNTIME_PYTHON_URLS = {
    ("linux", "x86_64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
    ),
    ("linux", "arm64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-aarch64-unknown-linux-gnu-install_only_stripped.tar.gz"
    ),
    ("windows", "x86_64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
    ),
    ("windows", "arm64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-aarch64-pc-windows-msvc-install_only_stripped.tar.gz"
    ),
    ("macos", "x86_64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-x86_64-apple-darwin-install_only_stripped.tar.gz"
    ),
    ("macos", "arm64"): (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
    ),
}


def runtime_platform_key() -> Tuple[str, str]:
    """Return (os_key, arch_key) for the standalone Python runtime URL table."""
    if is_windows():
        os_key = "windows"
    elif is_macos():
        os_key = "macos"
    else:
        os_key = "linux"
    machine = (_platform.machine() or "").lower()
    if machine in ("arm64", "aarch64"):
        arch_key = "arm64"
    else:
        arch_key = "x86_64"
    return os_key, arch_key


def runtime_python_url() -> Optional[str]:
    """Return the standalone Python 3.12 URL for this OS and architecture."""
    return RUNTIME_PYTHON_URLS.get(runtime_platform_key())


def runtime_python_path(data_dir: Optional[Path] = None) -> Path:
    """Path to the extracted standalone Python interpreter."""
    base = (Path(data_dir) if data_dir is not None else app_data_dir()) / cuda_support.MAXWELL_RUNTIME_DIR_NAME / "python312"
    if is_windows():
        return base / "python.exe"
    return base / "bin" / "python3.12"

PIP_BASE_ARGS = [
    "--disable-pip-version-check",
    "--no-input",
    "--retries", "1",
    "--timeout", "20",
]

_NETWORK_HINTS = (
    "name or service", "temporary failure", "no matching distribution",
    "could not find a version", "connection", "network", "timed out",
    "timeout", "unreachable", "proxy", "ssl", "newconnectionerror",
    "failed to establish", "getaddrinfo", "nodename nor servname", "offline",
    "max retries exceeded", "read timed out",
)
_PERMISSION_HINTS = (
    "permission denied", "read-only", "not writable", "access is denied",
    "errno 13", "could not install packages due to an oserror",
    "no module named pip",
)


@dataclass
class InstallResult:
    """Result of one install attempt."""
    ok: bool
    state: str
    message: str
    location: str = ""
    strategy: str = ""
    needs_restart: bool = False
    error: str = ""


def app_data_dir() -> Path:
    """Return the per-user FreeFlow data folder for this platform."""
    return get_data_dir()


def fallback_packages_dir(data_dir: Optional[Path] = None) -> Path:
    base = Path(data_dir) if data_dir is not None else app_data_dir()
    return base / ENGINE_DIR_NAME


def private_venv_dir(data_dir: Optional[Path] = None) -> Path:
    base = Path(data_dir) if data_dir is not None else app_data_dir()
    return base / ENGINE_VENV_NAME


def _paths_file(data_dir: Optional[Path] = None) -> Path:
    base = Path(data_dir) if data_dir is not None else app_data_dir()
    return base / PATHS_FILE_NAME


def _read_recorded_paths(data_dir: Optional[Path] = None) -> List[str]:
    path = _paths_file(data_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if isinstance(item, str) and item.strip()]


def _write_recorded_paths(paths: List[str], data_dir: Optional[Path] = None) -> None:
    path = _paths_file(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(paths, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        logger.warning("Could not save engine path file: %s", exc)


def configure_sys_path(data_dir: Optional[Path] = None) -> None:
    """Add any recorded fallback engine folders to sys.path (idempotent)."""
    candidates: List[str] = []
    for item in _read_recorded_paths(data_dir):
        if item not in candidates:
            candidates.append(item)
    fallback = fallback_packages_dir(data_dir)
    if fallback.is_dir() and str(fallback) not in candidates:
        candidates.append(str(fallback))
    venv_dir = private_venv_dir(data_dir)
    if venv_dir.is_dir():
        for pattern in ("lib/python*/site-packages", "lib64/python*/site-packages", "Lib/site-packages"):
            for site in sorted(venv_dir.glob(pattern)):
                if site.is_dir() and str(site) not in candidates:
                    candidates.append(str(site))
    for candidate in candidates:
        try:
            if not Path(candidate).is_dir():
                continue
        except Exception:
            continue
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    try:
        importlib.invalidate_caches()
    except Exception:
        pass


def _is_network_error(text: str) -> bool:
    low = str(text or "").lower()
    return any(hint in low for hint in _NETWORK_HINTS)


def _is_permission_error(text: str) -> bool:
    low = str(text or "").lower()
    return any(hint in low for hint in _PERMISSION_HINTS)


def _default_runner(args: List[str], timeout: int) -> Tuple[int, str]:
    """Run one command and return (returncode, combined output)."""
    try:
        proc = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode, output
    except subprocess.TimeoutExpired:
        return 124, f"Timed out after {int(timeout)} seconds."
    except FileNotFoundError as exc:
        return 127, str(exc)
    except Exception as exc:
        return 1, str(exc)


def _default_download(url: str, dest: Path, timeout: int = 120) -> None:
    """Download one file to dest (atomic replace), raising on failure."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "FreeFlow"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            with open(partial, "wb") as handle:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    handle.write(chunk)
        os.replace(partial, dest)
    except Exception:
        try:
            partial.unlink()
        except OSError:
            pass
        raise


def _extract_conda_archive(archive: Path, dest: Path) -> None:
    """Extract the pkg payload of a .conda archive (zip + zstd tar)."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    opener = None
    try:
        from compression import zstd as _zstd  # type: ignore
        opener = lambda data: _zstd.open(io.BytesIO(data), "rb")
    except Exception:
        try:
            import zstandard as _zstandard  # type: ignore
            opener = lambda data: _zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data))
        except Exception:
            opener = None
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if not (name.startswith("pkg-") and name.endswith(".tar.zst")):
                continue
            data = bundle.read(name)
            if opener is not None:
                stream = opener(data)
                with stream:
                    with tarfile.open(fileobj=stream, mode="r|") as tar:
                        tar.extractall(dest)
            else:
                proc = subprocess.run(
                    ["zstd", "-d", "-c"],
                    input=data,
                    capture_output=True,
                    timeout=120,
                )
                if proc.returncode != 0:
                    raise RuntimeError("Could not unpack the GPU math library (zstd missing).")
                with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
                    tar.extractall(dest)


def _runtime_compatible() -> bool:
    """Check that the installed faster-whisper and PyAV versions work together."""
    try:
        from importlib.metadata import version as _pkg_version
        av_major = int(_pkg_version("av").split(".")[0])
    except Exception:
        av_major = 0
    if av_major >= 19:
        try:
            import inspect
            audio_mod = importlib.import_module("faster_whisper.audio")
            if "metadata_errors" in inspect.getsource(audio_mod):
                return False
        except Exception:
            return False
    return True


def _default_probe() -> bool:
    """Import faster-whisper to confirm it is fully installed and usable."""
    configure_sys_path()
    try:
        if importlib.util.find_spec(INSTALL_MODULE) is None:
            return False
        importlib.import_module(INSTALL_MODULE)
        return _runtime_compatible()
    except Exception:
        return False


class EngineInstaller:
    """Install faster-whisper into the app environment or a user folder."""

    def __init__(
        self,
        python: Optional[str] = None,
        runner: Optional[Callable[[List[str], int], Tuple[int, str]]] = None,
        probe: Optional[Callable[[], bool]] = None,
        data_dir: Optional[Path] = None,
        current_env_writable: Optional[bool] = None,
        timeout: int = INSTALL_TIMEOUT_S,
        gpu_query: Optional[Callable[[], object]] = None,
        cuda_libs_ready: Optional[Callable[[], bool]] = None,
        configure_cuda: Optional[Callable[[], object]] = None,
        download: Optional[Callable[[str, Path], None]] = None,
    ):
        self.python = str(python or sys.executable or "python3")
        self._runner = runner or _default_runner
        self._probe = probe or _default_probe
        self.data_dir = Path(data_dir) if data_dir is not None else app_data_dir()
        self._writable = current_env_writable
        self.timeout = int(timeout)
        self._gpu_query = gpu_query or cuda_support.query_nvidia_gpu
        self._cuda_libs_ready = cuda_libs_ready or cuda_support.cuda_libraries_ready
        self._configure_cuda = configure_cuda or cuda_support.configure_cuda_libraries
        self._download = download or _default_download

    # -- detection --------------------------------------------------------
    def is_installed(self, deep: bool = False) -> bool:
        """Return True when faster-whisper can be used."""
        gpu = self._query_gpu()
        if (
            cuda_support.needs_maxwell_runtime(gpu)
            and cuda_support.maxwell_runtime_supported_platform()
        ):
            return cuda_support.maxwell_runtime_installed(self.data_dir)
        configure_sys_path(self.data_dir)
        if deep:
            try:
                return bool(self._probe())
            except Exception:
                return False
        try:
            return importlib.util.find_spec(INSTALL_MODULE) is not None
        except Exception:
            return False

    def _current_env_writable(self) -> bool:
        if self._writable is not None:
            return bool(self._writable)
        try:
            paths = sysconfig.get_paths()
            site = paths.get("purelib") or paths.get("platlib")
            if not site:
                return False
            return os.access(site, os.W_OK)
        except Exception:
            return False

    # -- helpers ----------------------------------------------------------
    def _run(self, args: List[str], timeout: Optional[int] = None) -> Tuple[int, str]:
        try:
            return self._runner(args, int(timeout or self.timeout))
        except Exception as exc:
            return 1, str(exc)

    def _record_path(self, path: str) -> None:
        paths = _read_recorded_paths(self.data_dir)
        if path not in paths:
            paths.append(path)
            _write_recorded_paths(paths, self.data_dir)
        configure_sys_path(self.data_dir)
        try:
            importlib.invalidate_caches()
        except Exception:
            pass

    @staticmethod
    def _venv_python(venv_dir: Path) -> Path:
        if os.name == "nt":
            return venv_dir / "Scripts" / "python.exe"
        return venv_dir / "bin" / "python3"

    @staticmethod
    def _venv_site_packages(venv_dir: Path) -> Optional[Path]:
        for pattern in ("lib/python*/site-packages", "lib64/python*/site-packages", "Lib/site-packages"):
            try:
                for site in sorted(venv_dir.glob(pattern)):
                    if site.is_dir():
                        return site
            except Exception:
                continue
        return None

    def _validate(self) -> bool:
        configure_sys_path(self.data_dir)
        try:
            importlib.invalidate_caches()
        except Exception:
            pass
        try:
            self._configure_cuda()
        except Exception:
            pass
        if self._gpu_present() and self._gpu_specs():
            try:
                if not bool(self._cuda_libs_ready()):
                    return False
            except Exception:
                return False
        try:
            return bool(self._probe())
        except Exception:
            return False

    def _query_gpu(self) -> object:
        try:
            return self._gpu_query()
        except Exception:
            return None

    def _gpu_present(self) -> bool:
        return self._query_gpu() is not None

    def _gpu_specs(self) -> List[str]:
        try:
            return list(cuda_support.gpu_library_specs(self._query_gpu()))
        except Exception:
            return []

    def _needs_gpu_libs(self) -> bool:
        if not self._gpu_present():
            return False
        specs = self._gpu_specs()
        if not specs:
            return False
        try:
            return not bool(self._cuda_libs_ready())
        except Exception:
            return True

    def _error(self, texts: List[str], needs_restart: bool = False) -> InstallResult:
        joined = "\n".join(str(t) for t in texts if t)
        if "could not load" in joined.lower():
            message = "Speech engine files are installed but could not load. Restart FreeFlow or try again."
            needs_restart = True
        elif _is_network_error(joined):
            message = "Could not install the speech engine. Check your internet connection and try again."
        else:
            message = "Could not install the speech engine. Try again."
        logger.warning("Speech engine install failed: %s", joined[-500:])
        return InstallResult(
            ok=False,
            state=STATE_ERROR,
            message=message,
            error=joined[-1000:],
            needs_restart=needs_restart,
        )

    # -- main entry -------------------------------------------------------
    def install(self, on_status: Optional[Callable[[str], None]] = None) -> InstallResult:
        """Install faster-whisper. Safe to call from a worker thread."""
        status = on_status or (lambda _msg: None)
        configure_sys_path(self.data_dir)

        gpu = self._query_gpu()
        if (
            cuda_support.needs_maxwell_runtime(gpu)
            and cuda_support.maxwell_runtime_supported_platform()
        ):
            if cuda_support.maxwell_runtime_installed(self.data_dir):
                status("GPU speech engine ready.")
                return InstallResult(
                    ok=True,
                    state=STATE_INSTALLED,
                    message="GPU speech engine ready.",
                    location=str(cuda_support.maxwell_venv_dir(self.data_dir)),
                    strategy="already",
                )
            return self._install_maxwell(status)

        already_installed = self.is_installed(deep=True)
        gpu_present = gpu is not None
        gpu_specs = self._gpu_specs() if gpu_present else []
        need_gpu_libs = bool(gpu_specs) and self._needs_gpu_libs()
        if already_installed and not need_gpu_libs:
            status("Speech engine ready.")
            return InstallResult(
                ok=True,
                state=STATE_INSTALLED,
                message="Speech engine ready.",
                strategy="already",
            )

        gpu_note = ""
        try:
            gpu_note = cuda_support.platform_gpu_note(gpu)
        except Exception:
            gpu_note = ""

        install_specs = list(INSTALL_SPECS) + list(gpu_specs)
        initial_status = "Installing GPU libraries..." if (already_installed and need_gpu_libs) else "Installing speech engine..."
        status(initial_status)
        errors: List[str] = []

        rc, out = self._run([self.python, "-m", "pip", "--version"], 30)
        pip_ok = rc == 0
        if not pip_ok:
            errors.append(out or "pip is not available in the app environment.")

        # Strategy 1: the app's own Python environment.
        if pip_ok and self._current_env_writable():
            status(initial_status)
            rc, out = self._run(
                [self.python, "-m", "pip", "install"] + PIP_BASE_ARGS + install_specs,
                self.timeout,
            )
            if rc == 0:
                if self._validate():
                    status("Speech engine ready.")
                    return InstallResult(
                        ok=True,
                        state=STATE_INSTALLED,
                        message="Speech engine ready.",
                        strategy="app_env",
                    )
                errors.append("Speech engine files were installed but could not load.")
            else:
                if _is_network_error(out) and not _is_permission_error(out):
                    return self._error([out])
                errors.append(out)

        # Strategy 2: pip --target into the user data folder.
        if pip_ok:
            target = fallback_packages_dir(self.data_dir)
            partial = self.data_dir / f".{ENGINE_DIR_NAME}.partial"
            try:
                if partial.exists():
                    shutil.rmtree(partial, ignore_errors=True)
                partial.parent.mkdir(parents=True, exist_ok=True)
                status("Installing speech engine into your user folder...")
                rc, out = self._run(
                    [self.python, "-m", "pip", "install"] + PIP_BASE_ARGS
                    + ["--target", str(partial)] + install_specs,
                    self.timeout,
                )
                if rc == 0 and partial.exists():
                    if target.exists():
                        shutil.rmtree(target, ignore_errors=True)
                    partial.rename(target)
                    self._record_path(str(target))
                    if self._validate():
                        status("Speech engine ready.")
                        return InstallResult(
                            ok=True,
                            state=STATE_INSTALLED,
                            message=f"Speech engine ready. Installed in your user folder: {target}",
                            location=str(target),
                            strategy="user_folder",
                        )
                    errors.append("Speech engine files were installed in your user folder but could not load.")
                else:
                    shutil.rmtree(partial, ignore_errors=True)
                    if rc != 0 and _is_network_error(out):
                        return self._error([out])
                    errors.append(out)
            except Exception as exc:
                shutil.rmtree(partial, ignore_errors=True)
                errors.append(str(exc))

        # Strategy 3: private virtual environment in the user data folder.
        # Frozen Windows/macOS builds cannot use sys.executable for pip, so use
        # the bundled standalone Python 3.12 runtime for them.
        venv_dir = private_venv_dir(self.data_dir)
        venv_python = self._venv_python(venv_dir)
        base_python = self.python
        try:
            if not venv_python.exists():
                status("Creating a private speech engine environment...")
                use_runtime = (not is_linux_platform()) and (not pip_ok or getattr(sys, "frozen", False))
                if use_runtime:
                    base_python = str(self._ensure_runtime_python(status))
                rc, out = self._run([str(base_python), "-m", "venv", str(venv_dir)], self.timeout)
                if rc != 0 and base_python != self.python and not is_linux_platform():
                    # pip was missing in the app environment; retry with the runtime.
                    base_python = str(self._ensure_runtime_python(status))
                    rc, out = self._run([str(base_python), "-m", "venv", str(venv_dir)], self.timeout)
                if rc != 0:
                    errors.append(out)
            if venv_python.exists():
                status("Installing speech engine...")
                rc, out = self._run(
                    [str(venv_python), "-m", "pip", "install"] + PIP_BASE_ARGS + install_specs,
                    self.timeout,
                )
                if rc == 0:
                    site = self._venv_site_packages(venv_dir)
                    if site is not None:
                        self._record_path(str(site))
                    if self._validate():
                        status("Speech engine ready.")
                        return InstallResult(
                            ok=True,
                            state=STATE_INSTALLED,
                            message=("Speech engine ready. Installed in a private environment."
                                     + (f" {gpu_note}" if gpu_note else "")),
                            location=str(site or venv_dir),
                            strategy="private_venv",
                        )
                    errors.append("Speech engine files were installed in a private environment but could not load.")
                else:
                    errors.append(out)
        except Exception as exc:
            errors.append(str(exc))

        return self._error(errors or ["Install failed."])

    def _ensure_runtime_python(self, status: Callable[[str], None]) -> Path:
        """Download and extract the standalone Python 3.12 runtime for this OS."""
        python = runtime_python_path(self.data_dir)
        if python.is_file():
            return python
        url = runtime_python_url()
        if not url:
            raise RuntimeError(
                f"No standalone Python runtime is available for {runtime_platform_key()[0]} {runtime_platform_key()[1]}."
            )
        os_key, arch_key = runtime_platform_key()
        python_dir = python.parent.parent / "python312" if not is_windows() else python.parent
        runtime_root = cuda_support.maxwell_runtime_dir(self.data_dir)
        downloads = runtime_root / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        archive = downloads / f"python312-{os_key}-{arch_key}.tar.gz"
        if not archive.is_file():
            status("Downloading Python 3.12 runtime...")
            self._download(url, archive)
        tmp = runtime_root / "python312.tmp"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            with tarfile.open(archive, "r:gz") as tar:
                try:
                    tar.extractall(tmp, filter="data")
                except TypeError:
                    tar.extractall(tmp)
            root = tmp / "python"
            src = root if (root / python.name).is_file() else tmp
            if not (src / python.name).is_file():
                raise RuntimeError("The Python 3.12 archive did not contain the interpreter.")
            if python_dir.exists():
                shutil.rmtree(python_dir, ignore_errors=True)
            python_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(python_dir))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            archive.unlink()
        except OSError:
            pass
        if not python.is_file():
            raise RuntimeError("The Python 3.12 runtime could not be extracted.")
        return python

    # -- Maxwell GPU engine ----------------------------------------------
    def _maxwell_error(self, texts: List[str]) -> InstallResult:
        joined = "\n".join(str(t) for t in texts if t)
        if _is_network_error(joined):
            message = "Could not install the GPU speech engine. Check your internet connection and try again."
        else:
            message = "Could not install the GPU speech engine. Try again."
        logger.warning("GPU speech engine install failed: %s", joined[-500:])
        return InstallResult(
            ok=False,
            state=STATE_ERROR,
            message=message,
            error=joined[-1000:],
        )

    def _ensure_maxwell_python(self, data_dir: Path, status: Callable[[str], None]) -> None:
        python = cuda_support.maxwell_python(data_dir)
        if python.is_file():
            return
        python_dir = cuda_support.maxwell_python_dir(data_dir)
        downloads = python_dir.parent / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        archive = downloads / "python312-linux-x86_64.tar.gz"
        if not archive.is_file():
            status("Downloading Python 3.12 runtime...")
            self._download(MAXWELL_PYTHON_URL, archive)
        tmp = python_dir.parent / "python312.tmp"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            with tarfile.open(archive, "r:gz") as tar:
                try:
                    tar.extractall(tmp, filter="data")
                except TypeError:
                    tar.extractall(tmp)
            root = tmp / "python"
            src = root if (root / "bin" / "python3.12").is_file() else tmp
            if not (src / "bin" / "python3.12").is_file():
                raise RuntimeError("The Python 3.12 archive did not contain python3.12.")
            if python_dir.exists():
                shutil.rmtree(python_dir, ignore_errors=True)
            python_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(python_dir))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            archive.unlink()
        except OSError:
            pass
        if not python.is_file():
            raise RuntimeError("The Python 3.12 runtime could not be extracted.")

    def _install_maxwell_blas(self, data_dir: Path, venv_dir: Path, status: Callable[[str], None]) -> None:
        site = cuda_support.maxwell_site_packages(venv_dir)
        if site is None or not (site / "ctranslate2.libs").is_dir():
            raise RuntimeError("CTranslate2 files are missing from the GPU environment.")
        downloads = cuda_support.maxwell_runtime_dir(data_dir) / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        blas = downloads / "libopenblas.conda"
        gfortran = downloads / "libgfortran5.conda"
        if not blas.is_file():
            status("Downloading GPU math library...")
            self._download(MAXWELL_BLAS_URL, blas)
        if not gfortran.is_file():
            self._download(MAXWELL_GFORTRAN_URL, gfortran)
        extract_dir = cuda_support.maxwell_runtime_dir(data_dir) / "blas_extract"
        if extract_dir.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
        try:
            _extract_conda_archive(blas, extract_dir)
            _extract_conda_archive(gfortran, extract_dir)
            lib_dir = extract_dir / "lib"
            openblas = next(iter(sorted(lib_dir.glob("libopenblasp-*.so"))), None)
            fortran = lib_dir / "libgfortran.so.5.0.0"
            if openblas is None or not fortran.is_file():
                raise RuntimeError("The GPU math library package was incomplete.")
            ct2_libs = site / "ctranslate2.libs"
            shutil.copy2(openblas, ct2_libs / MAXWELL_OPENBLAS_SONAME)
            shutil.copy2(fortran, ct2_libs / "libgfortran.so.5")
        finally:
            shutil.rmtree(extract_dir, ignore_errors=True)

    def _install_maxwell(self, status: Callable[[str], None]) -> InstallResult:
        data_dir = self.data_dir
        status("Installing GPU speech engine...")
        try:
            self._ensure_maxwell_python(data_dir, status)
        except Exception as exc:
            return self._maxwell_error([str(exc)])
        python = cuda_support.maxwell_python(data_dir)
        venv_dir = cuda_support.maxwell_venv_dir(data_dir)
        venv_python = cuda_support.maxwell_venv_python(data_dir)
        if not venv_python.is_file():
            status("Creating the GPU speech environment...")
            rc, out = self._run([str(python), "-m", "venv", str(venv_dir)], max(self.timeout, 300))
            if rc != 0 or not venv_python.is_file():
                return self._maxwell_error([out or "Could not create the GPU speech environment."])
        timeout = max(self.timeout, MAXWELL_TIMEOUT_S)
        status("Installing GPU speech engine packages...")
        rc, out = self._run(
            [str(venv_python), "-m", "pip", "install"] + PIP_BASE_ARGS + list(MAXWELL_PIP_SPECS),
            timeout,
        )
        if rc != 0:
            return self._maxwell_error([out])
        status("Installing Maxwell CUDA engine...")
        rc, out = self._run(
            [str(venv_python), "-m", "pip", "install"] + PIP_BASE_ARGS
            + ["--force-reinstall", "--no-deps", MAXWELL_CT2_WHEEL_URL],
            timeout,
        )
        if rc != 0:
            return self._maxwell_error([out])
        status("Installing GPU math library...")
        try:
            self._install_maxwell_blas(data_dir, venv_dir, status)
        except Exception as exc:
            return self._maxwell_error([str(exc)])
        status("Checking the GPU speech engine...")
        rc, out = self._run(
            [str(venv_python), str(cuda_support.maxwell_worker_script()), "--probe"],
            120,
        )
        probe = cuda_support.parse_worker_output(out)
        if rc != 0 or not isinstance(probe, dict) or not probe.get("ok"):
            detail = ""
            if isinstance(probe, dict):
                detail = str(probe.get("error") or "")
            return self._maxwell_error([detail or out or "GPU check failed."])
        cuda_support.write_maxwell_marker(
            data_dir,
            {
                "engine": "maxwell",
                "ctranslate2": str(probe.get("version") or ""),
                "compute_types": list(probe.get("compute_types") or []),
                "location": str(venv_dir),
            },
        )
        status("GPU speech engine ready.")
        return InstallResult(
            ok=True,
            state=STATE_INSTALLED,
            message="GPU speech engine ready.",
            location=str(venv_dir),
            strategy="maxwell_venv",
        )
