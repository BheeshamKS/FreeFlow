"""
FreeFlow CUDA GPU detection and library loading helpers.

This module keeps all NVIDIA/CUDA specifics in one place so hardware detection,
the automatic installer and the local transcriber agree on the same state.

It checks:
- nvidia-smi for the real GPU name, VRAM, driver and compute capability.
- nvidia-* pip wheel folders for cuBLAS/cuDNN shared libraries and loads them
  into the current process before ctranslate2 is imported.
- the CTranslate2 wheel itself for the compiled CUDA architectures (cubins),
  because stock wheels since CUDA 12 do not include Maxwell (5.0/5.2) kernels.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import logging
import os
import platform as _platform
import stat
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger("FreeFlow.CudaSupport")

# Maxwell (compute capability 5.0 / 5.2) needs the community CTranslate2
# build with sm_50 kernels. It is packaged for Linux x86_64 Python 3.12 with
# glibc 2.39 or newer.
MAXWELL_CT2_VERSION = "4.8.0"
MAXWELL_MAX_COMPUTE_CAP = 52
MAXWELL_MIN_GLIBC = (2, 39)
MAXWELL_RUNTIME_DIR_NAME = "runtime"
MAXWELL_PYTHON_DIR_NAME = "python312"
MAXWELL_VENV_DIR_NAME = "maxwell_venv"
MAXWELL_MARKER_FILE_NAME = "maxwell_runtime.json"

GPU_LIBRARY_SPECS_LINUX = [
    "nvidia-cublas-cu12",
    "nvidia-cudnn-cu12",
    "nvidia-cuda-nvrtc-cu12",
]

_PRELOADED: Set[str] = set()
_DLL_DIR_HANDLES: List[object] = []
_CONFIGURED_SIGNATURE: Optional[Tuple[str, ...]] = None


@dataclass
class NvidiaGpu:
    """One NVIDIA GPU reported by nvidia-smi."""
    name: str
    total_vram_mb: int = 0
    free_vram_mb: int = 0
    driver_version: str = ""
    compute_capability: str = ""

    @property
    def total_vram_gb(self) -> float:
        return round(self.total_vram_mb / 1024.0, 1) if self.total_vram_mb > 0 else 0.0

    @property
    def free_vram_gb(self) -> float:
        return round(self.free_vram_mb / 1024.0, 1) if self.free_vram_mb > 0 else 0.0

    @property
    def compute_capability_int(self) -> Optional[int]:
        cap = str(self.compute_capability or "").strip()
        if not cap:
            return None
        parts = cap.replace(",", ".").split(".")
        try:
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            return major * 10 + minor
        except (ValueError, IndexError):
            return None


def _default_gpu_run(args: Sequence[str], timeout: int = 3) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode, out
    except FileNotFoundError:
        return 127, "nvidia-smi not found"
    except subprocess.TimeoutExpired:
        return 124, "nvidia-smi timed out"
    except Exception as exc:
        return 1, str(exc)


def _parse_float(text: str, default: float = 0.0) -> float:
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return default


def _parse_nvidia_smi_line(line: str, has_compute_cap: bool) -> Optional[NvidiaGpu]:
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 4 or not parts[0]:
        return None
    name = parts[0]
    total_mb = int(round(_parse_float(parts[1], 0.0)))
    free_mb = int(round(_parse_float(parts[2], 0.0)))
    driver = parts[3]
    cap = parts[4] if has_compute_cap and len(parts) > 4 else ""
    if total_mb <= 0 and not name:
        return None
    return NvidiaGpu(
        name=name,
        total_vram_mb=max(0, total_mb),
        free_vram_mb=max(0, free_mb),
        driver_version=driver,
        compute_capability=cap,
    )


def query_nvidia_gpu(run: Optional[Callable[..., Tuple[int, str]]] = None) -> Optional[NvidiaGpu]:
    """Return the first NVIDIA GPU from nvidia-smi, or None when absent."""
    runner = run or _default_gpu_run
    queries = [
        "name,memory.total,memory.free,driver_version,compute_cap",
        "name,memory.total,memory.free,driver_version",
    ]
    for query in queries:
        rc, out = runner(
            ["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"],
            3,
        )
        if rc != 0 or not out:
            continue
        has_cap = "compute_cap" in query
        for line in out.strip().splitlines():
            gpu = _parse_nvidia_smi_line(line, has_cap)
            if gpu is not None:
                return gpu
    return None


def _parse_compute_cap(value: object) -> Optional[int]:
    text = str(value or "").strip().replace(",", ".")
    if not text:
        return None
    parts = text.split(".")
    try:
        major = int(parts[0])
        minor = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return None
    cap = major * 10 + minor
    return cap if cap > 0 else None


def needs_maxwell_runtime(gpu: object) -> bool:
    """True for a Maxwell NVIDIA GPU (compute capability 5.0, 5.1 or 5.2)."""
    if gpu is None:
        return False
    cap_raw = getattr(gpu, "compute_capability", None)
    if cap_raw is None:
        cap_raw = getattr(gpu, "compute_capability_int", None)
    if isinstance(cap_raw, int):
        cap = cap_raw if cap_raw > 0 else None
    else:
        cap = _parse_compute_cap(cap_raw)
    if cap is None:
        return False
    return 50 <= cap <= MAXWELL_MAX_COMPUTE_CAP


def _glibc_version() -> Optional[Tuple[int, int]]:
    try:
        _lib, version = _platform.libc_ver()
        parts = str(version or "").split(".")
        return int(parts[0]), int(parts[1] or 0)
    except Exception:
        return None


def maxwell_runtime_supported_platform() -> bool:
    """True when the Maxwell GPU engine package exists for this platform."""
    if not sys.platform.startswith("linux"):
        return False
    if _platform.machine().lower() not in ("x86_64", "amd64"):
        return False
    glibc = _glibc_version()
    if glibc is None:
        return False
    return glibc >= MAXWELL_MIN_GLIBC


def freeflow_data_dir(data_dir: Optional[Path] = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    from core.platform import get_data_dir
    return get_data_dir()


def maxwell_runtime_dir(data_dir: Optional[Path] = None) -> Path:
    return freeflow_data_dir(data_dir) / MAXWELL_RUNTIME_DIR_NAME


def maxwell_python_dir(data_dir: Optional[Path] = None) -> Path:
    return maxwell_runtime_dir(data_dir) / MAXWELL_PYTHON_DIR_NAME


def maxwell_python(data_dir: Optional[Path] = None) -> Path:
    if sys.platform.startswith("win"):
        return maxwell_python_dir(data_dir) / "python.exe"
    return maxwell_python_dir(data_dir) / "bin" / "python3.12"


def maxwell_venv_dir(data_dir: Optional[Path] = None) -> Path:
    return freeflow_data_dir(data_dir) / MAXWELL_VENV_DIR_NAME


def maxwell_venv_python(data_dir: Optional[Path] = None) -> Path:
    if sys.platform.startswith("win"):
        return maxwell_venv_dir(data_dir) / "Scripts" / "python.exe"
    return maxwell_venv_dir(data_dir) / "bin" / "python3"


def maxwell_site_packages(venv_dir: Optional[Path] = None) -> Optional[Path]:
    root = Path(venv_dir) if venv_dir is not None else maxwell_venv_dir()
    for pattern in ("lib/python3.12/site-packages", "lib/python*/site-packages", "lib64/python*/site-packages", "Lib/site-packages"):
        for path in sorted(root.glob(pattern)):
            if path.is_dir():
                return path
    return None


def maxwell_marker_file(data_dir: Optional[Path] = None) -> Path:
    return freeflow_data_dir(data_dir) / MAXWELL_MARKER_FILE_NAME


def maxwell_runtime_installed(data_dir: Optional[Path] = None) -> bool:
    """True when the private Maxwell GPU environment was installed and checked."""
    try:
        if not maxwell_marker_file(data_dir).is_file():
            return False
        if not maxwell_venv_python(data_dir).is_file():
            return False
        site = maxwell_site_packages(maxwell_venv_dir(data_dir))
        if site is None:
            return False
        return (site / "ctranslate2").is_dir() and (site / "faster_whisper").is_dir()
    except Exception:
        return False


def write_maxwell_marker(data_dir: Optional[Path], info: Dict[str, Any]) -> None:
    path = maxwell_marker_file(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(info, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        logger.warning("Could not write Maxwell runtime marker: %s", exc)


def maxwell_worker_script() -> Path:
    return Path(__file__).resolve().with_name("maxwell_worker.py")


def maxwell_worker_env(data_dir: Optional[Path] = None) -> Dict[str, str]:
    """Environment for the Maxwell worker with this venv's CUDA libraries."""
    env = dict(os.environ)
    site = maxwell_site_packages(maxwell_venv_dir(data_dir))
    dirs: List[str] = []
    if site is not None:
        nvidia = site / "nvidia"
        if nvidia.is_dir():
            try:
                for sub in sorted(nvidia.iterdir()):
                    if sub.is_dir() and (sub / "lib").is_dir():
                        dirs.append(str(sub / "lib"))
            except Exception:
                pass
        ct2_libs = site / "ctranslate2.libs"
        if ct2_libs.is_dir():
            dirs.append(str(ct2_libs))
    if dirs:
        if sys.platform.startswith("win"):
            parts = [p for p in env.get("PATH", "").split(os.pathsep) if p and p not in dirs]
            env["PATH"] = os.pathsep.join(dirs + parts)
        else:
            parts = [p for p in env.get("LD_LIBRARY_PATH", "").split(":") if p and p not in dirs]
            env["LD_LIBRARY_PATH"] = ":".join(dirs + parts)
    return env


def parse_worker_output(text: str) -> Optional[Dict[str, Any]]:
    """Return the last JSON object line from worker output."""
    for line in reversed(str(text or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except Exception:
            continue
        if isinstance(data, dict):
            return data
    return None


def run_maxwell_worker_probe(
    data_dir: Optional[Path] = None,
    timeout: int = 60,
) -> Tuple[bool, Dict[str, Any]]:
    """Run the GPU worker probe and return (ok, probe data)."""
    python = maxwell_venv_python(data_dir)
    script = maxwell_worker_script()
    if not python.is_file() or not script.is_file():
        return False, {"ok": False, "error": "GPU speech environment is not installed"}
    try:
        proc = subprocess.run(
            [str(python), str(script), "--probe"],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env=maxwell_worker_env(data_dir),
        )
    except subprocess.TimeoutExpired:
        return False, {"ok": False, "error": "GPU check timed out"}
    except Exception as exc:
        return False, {"ok": False, "error": short_error(exc)}
    data = parse_worker_output((proc.stdout or "") + "\n" + (proc.stderr or ""))
    if proc.returncode == 0 and isinstance(data, dict) and data.get("ok"):
        return True, data
    if isinstance(data, dict):
        return False, data
    detail = ((proc.stdout or "") + " " + (proc.stderr or "")).strip()
    return False, {"ok": False, "error": short_error(detail or "GPU check failed")}


def gpu_library_specs(gpu: object = None) -> List[str]:
    """pip requirements needed for CUDA on this platform.

    Linux uses the NVIDIA pip wheels. Windows uses the same cuBLAS/cuDNN/nvrtc
    wheels with the stock CTranslate2 wheel. macOS has no CUDA, so the list is
    empty. Maxwell GPUs on Windows have no sm_50 CTranslate2 wheel, so they
    stay on CPU with a clear reason.
    """
    if sys.platform == "darwin":
        return []
    if gpu is not None and needs_maxwell_runtime(gpu) and not maxwell_runtime_supported_platform():
        return []
    if sys.platform.startswith("linux") or sys.platform.startswith("win"):
        return list(GPU_LIBRARY_SPECS_LINUX)
    return []


def platform_gpu_note(gpu: object = None) -> str:
    """Return a clear user-facing note about GPU support on this platform."""
    if sys.platform == "darwin":
        return "macOS has no NVIDIA CUDA support. The offline engine uses the CPU."
    if gpu is not None and needs_maxwell_runtime(gpu) and not maxwell_runtime_supported_platform():
        return (
            "This Maxwell NVIDIA GPU needs a special CTranslate2 build that only "
            "exists for Linux x86_64. The offline engine uses the CPU on this system."
        )
    return ""


def _lib_search_dir_names() -> Tuple[str, ...]:
    if sys.platform.startswith("win"):
        return ("lib", "bin")
    return ("lib",)


def discover_cuda_lib_dirs(extra_dirs: Optional[Iterable[str]] = None) -> List[str]:
    """Find nvidia/*/lib folders from installed nvidia pip wheels."""
    dirs: List[str] = []

    def add(path: Path):
        try:
            if path.is_dir():
                text = str(path)
                if text not in dirs:
                    dirs.append(text)
        except Exception:
            pass

    for item in extra_dirs or []:
        add(Path(item))

    roots: List[Path] = []
    for entry in list(sys.path)[:80]:
        if not entry:
            continue
        p = Path(entry)
        if p in roots:
            continue
        roots.append(p)
    for root in roots:
        nvidia_root = root / "nvidia"
        if not nvidia_root.is_dir():
            continue
        try:
            for sub in sorted(nvidia_root.iterdir()):
                if not sub.is_dir():
                    continue
                for name in _lib_search_dir_names():
                    add(sub / name)
        except Exception:
            continue
    return dirs


def _is_library_file(path: Path) -> bool:
    name = path.name.lower()
    if sys.platform.startswith("win"):
        return name.endswith(".dll")
    return ".so" in name


def list_cuda_library_files(dirs: Optional[Iterable[str]] = None) -> List[Path]:
    files: List[Path] = []
    seen: Set[str] = set()
    for folder in dirs if dirs is not None else discover_cuda_lib_dirs():
        try:
            for child in sorted(Path(folder).iterdir()):
                if not child.is_file():
                    continue
                low = child.name.lower()
                if not _is_library_file(child) or "cudnn" not in low and "cublas" not in low and "nvrtc" not in low:
                    continue
                key = str(child)
                if key not in seen:
                    seen.add(key)
                    files.append(child)
        except Exception:
            continue
    return files


def _preload_key(path: Path) -> Tuple[int, str]:
    name = path.name.lower()
    if "nvrtc" in name:
        return (1, name)
    if "cublas" in name and "lt" in name:
        return (2, name)
    if "cublas" in name:
        return (3, name)
    if "cudnn" in name and not name.startswith(("libcudnn.so", "cudnn64_")):
        return (4, name)
    if name.startswith(("libcudnn.so", "cudnn64_")):
        return (6, name)
    return (5, name)


def configure_cuda_libraries(
    extra_dirs: Optional[Iterable[str]] = None,
    preload: bool = True,
    force: bool = False,
) -> List[str]:
    """Add nvidia wheel lib folders to the library path and preload them.

    Linux: updates LD_LIBRARY_PATH and preloads with ctypes RTLD_GLOBAL so an
    already running process can use CUDA without a restart.
    Windows: adds DLL directories and updates PATH.
    macOS: no-op (no NVIDIA CUDA support).
    """
    global _CONFIGURED_SIGNATURE
    dirs = discover_cuda_lib_dirs(extra_dirs)
    if not dirs:
        return []
    if sys.platform == "darwin":
        return dirs

    signature = tuple(dirs)
    if sys.platform.startswith("linux"):
        current = os.environ.get("LD_LIBRARY_PATH", "")
        parts = [p for p in current.split(":") if p]
        new_parts = [d for d in dirs if d not in parts]
        if new_parts:
            os.environ["LD_LIBRARY_PATH"] = ":".join(new_parts + parts)
    elif sys.platform.startswith("win"):
        current = os.environ.get("PATH", "")
        parts = [p for p in current.split(os.pathsep) if p]
        new_parts = [d for d in dirs if d not in parts]
        if new_parts:
            os.environ["PATH"] = os.pathsep.join(new_parts + parts)
        add_dll_dir = getattr(os, "add_dll_directory", None)
        if callable(add_dll_dir):
            for d in dirs:
                try:
                    _DLL_DIR_HANDLES.append(add_dll_dir(d))
                except Exception:
                    pass

    if preload and (force or signature != _CONFIGURED_SIGNATURE):
        files = list_cuda_library_files(dirs)
        for path in sorted(files, key=_preload_key):
            key = str(path)
            if key in _PRELOADED:
                continue
            try:
                mode = getattr(ctypes, "RTLD_GLOBAL", 0)
                if sys.platform.startswith("win"):
                    ctypes.WinDLL(key) if hasattr(ctypes, "WinDLL") else ctypes.CDLL(key)
                else:
                    ctypes.CDLL(key, mode=mode)
                _PRELOADED.add(key)
            except Exception as exc:
                logger.debug("Could not preload %s: %s", path.name, exc)
        _CONFIGURED_SIGNATURE = signature
    return dirs


def _required_library_names() -> Tuple[str, ...]:
    if sys.platform.startswith("win"):
        return ("cublas64_12", "cudnn64_9")
    if sys.platform.startswith("linux"):
        return ("libcublas.so.12", "libcudnn.so.9")
    return ()


def cuda_libraries_ready() -> bool:
    """True when cuBLAS and cuDNN are present and loadable in this process."""
    required = _required_library_names()
    if not required:
        return True
    dirs = discover_cuda_lib_dirs()
    files = list_cuda_library_files(dirs)
    if not files:
        return False
    names = [f.name.lower() for f in files]
    for req in required:
        req_low = req.lower()
        if not any(name.startswith(req_low) for name in names):
            return False
    configure_cuda_libraries(preload=True)
    if sys.platform.startswith("linux"):
        for req_low in [r.lower() for r in required]:
            match = next((f for f in files if f.name.lower().startswith(req_low)), None)
            if match is None:
                return False
            try:
                ctypes.CDLL(str(match), mode=getattr(ctypes, "RTLD_GLOBAL", 0))
            except Exception as exc:
                logger.info("CUDA library %s did not load: %s", match.name, exc)
                return False
    return True


def short_error(exc: object, limit: int = 160) -> str:
    text = str(exc or "").strip().splitlines()[0] if str(exc or "").strip() else type(exc).__name__
    return text[:limit]


def ctranslate2_library_path() -> Optional[Path]:
    """Locate the installed libctranslate2 shared library."""
    try:
        spec = importlib.util.find_spec("ctranslate2")
    except Exception:
        spec = None
    if spec is None:
        return None
    candidates: List[Path] = []
    try:
        origin = Path(spec.origin).resolve()
        pkg_dir = origin.parent
        parent = pkg_dir.parent
        for base in (parent, pkg_dir):
            for pattern in (
                "ctranslate2.libs/libctranslate2-*.so*",
                "ctranslate2.libs/libctranslate2*.so*",
                "ctranslate2.libs/ctranslate2*.dll",
                "ctranslate2/libctranslate2*.so*",
            ):
                candidates.extend(sorted(base.glob(pattern)))
    except Exception:
        pass
    for path in candidates:
        if path.is_file():
            return path
    return None


def parse_ctranslate2_archs(library: Path) -> Tuple[Set[int], Set[int]]:
    """Return (cubin archs, ptx archs) as compute capability integers (e.g. 52)."""
    cubins: Set[int] = set()
    ptxs: Set[int] = set()
    try:
        data = Path(library).read_bytes()
    except Exception:
        return cubins, ptxs
    magic = b"\x50\xed\x55\xba"
    idx = data.find(magic)
    while idx != -1:
        try:
            hdr_size = struct.unpack_from("<H", data, idx + 6)[0]
            fat_size = struct.unpack_from("<Q", data, idx + 8)[0]
        except struct.error:
            break
        pos = idx + hdr_size
        end = min(len(data), idx + fat_size) if fat_size else len(data)
        while pos + 32 <= end:
            try:
                kind, _ever = struct.unpack_from("<HH", data, pos)
                if kind not in (1, 2):
                    break
                entry_hdr = struct.unpack_from("<I", data, pos + 4)[0]
                payload = struct.unpack_from("<Q", data, pos + 8)[0]
                arch = struct.unpack_from("<I", data, pos + 28)[0]
            except struct.error:
                break
            if kind == 1:
                ptxs.add(int(arch))
            else:
                cubins.add(int(arch))
            step = (entry_hdr + payload + 7) & ~7
            if step <= 0:
                break
            pos += step
        idx = data.find(magic, idx + 16)
    return cubins, ptxs


def ctranslate2_supported_archs(library: Optional[Path] = None) -> Tuple[Set[int], Set[int]]:
    path = library if library is not None else ctranslate2_library_path()
    if path is None:
        return set(), set()
    return parse_ctranslate2_archs(path)


def ctranslate2_supports_arch(compute_capability: object) -> Optional[bool]:
    """True/False when the installed CTranslate2 build can run on this arch.

    Returns None when the build cannot be inspected (unknown), so callers can
    fall back to a real runtime test.
    """
    cubins, ptxs = ctranslate2_supported_archs()
    if not cubins and not ptxs:
        return None
    try:
        cap_text = str(compute_capability or "").strip().replace(",", ".")
        parts = cap_text.split(".")
        major = int(parts[0])
        minor = int(parts[1]) if len(parts) > 1 else 0
        cap = major * 10 + minor
    except (ValueError, IndexError):
        return None
    if cap <= 0:
        return None
    if cap in cubins:
        return True
    # PTX for an equal or older architecture can be JIT-compiled upward.
    if any(0 < ptx <= cap for ptx in ptxs):
        return True
    return False


def ctranslate2_cuda_info() -> Tuple[bool, str, List[str]]:
    """Return (ok, status, supported compute types) for CTranslate2 CUDA."""
    try:
        import ctranslate2  # type: ignore
    except Exception:
        return False, "engine_not_installed", []
    try:
        count = int(ctranslate2.get_cuda_device_count())
    except Exception as exc:
        return False, f"driver_error:{short_error(exc)}", []
    if count <= 0:
        return False, "no_device", []
    try:
        types = sorted(str(t) for t in ctranslate2.get_supported_compute_types("cuda"))
    except Exception as exc:
        return False, f"compute_error:{short_error(exc)}", []
    if not types:
        return False, "no_compute_types", []
    return True, "ok", types


def preferred_cuda_compute_type() -> Optional[str]:
    ok, _status, types = ctranslate2_cuda_info()
    if not ok:
        return None
    for candidate in (
        "float16", "int8_float16", "bfloat16", "int8_bfloat16",
        "float32", "int8_float32",
    ):
        if candidate in types:
            return candidate
    return types[0] if types else None


def cuda_runtime_check() -> Tuple[bool, str]:
    """Real CTranslate2 CUDA load test: move a small tensor onto the GPU."""
    ok, status, _types = ctranslate2_cuda_info()
    if not ok:
        return False, status
    try:
        import numpy as np  # type: ignore
        import ctranslate2  # type: ignore
        view = ctranslate2.StorageView.from_array(np.ones((1, 1), dtype=np.float32))
        cuda_view = view.to_device(ctranslate2.Device.cuda)
        cuda_view.to_device(ctranslate2.Device.cpu)
        return True, "ok"
    except Exception as exc:
        return False, f"runtime_error:{short_error(exc)}"
