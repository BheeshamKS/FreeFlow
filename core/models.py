"""
FreeFlow Offline Model Catalog, Hardware Detection and Recommendation.

All tunable thresholds live in the constants block below so they are easy to
tune without touching the selection logic.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

from core import cuda_support
from core.platform import get_cache_dir, get_display_name as get_display_platform_name, is_linux, is_macos, is_windows


def is_linux_platform() -> bool:
    return is_linux()

logger = logging.getLogger("FreeFlow.Models")

# ---------------------------------------------------------------------------
# Tunable thresholds (single source of truth)
# ---------------------------------------------------------------------------
CPU_WEAK_MAX_CORES = 4          # fewer than 4 cores counts as a weak CPU
CPU_WEAK_MAX_RAM_GB = 8.0       # under 8 GB RAM counts as a weak machine
LOW_RAM_GB = 4.0                # under 4 GB RAM: base / tiny with a note
VERY_LOW_RAM_GB = 2.0           # under 2 GB RAM: tiny with a note
GPU_DEFAULT_MIN_VRAM_GB = 6.0   # NVIDIA with 6+ GB VRAM: large-v3-turbo
GPU_UPGRADE_MIN_VRAM_GB = 8.0   # NVIDIA with 8+ GB VRAM: large-v3 upgrade
CUDA_PROBE_TIMEOUT_S = 20.0     # max seconds for the CUDA load check
DOWNLOAD_SIZE_MARGIN = 1.25     # reserve 25% extra disk space per download
MIN_FREE_DISK_MB = 100          # always keep this much free disk space


# ---------------------------------------------------------------------------
# Model catalog
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ModelInfo:
    """Metadata for one offline Whisper model."""
    name: str
    tier: str
    hf_repo: str
    approx_size_mb: int
    hardware: str
    notes: str
    english_only: bool = False
    languages: str = "Multilingual"

    @property
    def size_label(self) -> str:
        """Short human readable size, e.g. '~250 MB' or '~1.5 GB'."""
        if self.approx_size_mb >= 1000:
            return f"~{self.approx_size_mb / 1000:.1f} GB"
        return f"~{self.approx_size_mb} MB"


CATALOG = {
    "tiny": ModelInfo(
        name="tiny",
        tier="Lite",
        hf_repo="Systran/faster-whisper-tiny",
        approx_size_mb=40,
        hardware="Any CPU, 4 GB RAM",
        notes="Quick test only, many errors",
        english_only=False,
    ),
    "tiny.en": ModelInfo(
        name="tiny.en",
        tier="Lite",
        hf_repo="Systran/faster-whisper-tiny.en",
        approx_size_mb=40,
        hardware="Any CPU, 4 GB RAM",
        notes="Quick test only, English only, many errors",
        english_only=True,
        languages="English",
    ),
    "base": ModelInfo(
        name="base",
        tier="Basic",
        hf_repo="Systran/faster-whisper-base",
        approx_size_mb=80,
        hardware="Dual-core, 4 GB RAM",
        notes="Minimum usable for English",
        english_only=False,
    ),
    "base.en": ModelInfo(
        name="base.en",
        tier="Basic",
        hf_repo="Systran/faster-whisper-base.en",
        approx_size_mb=80,
        hardware="Dual-core, 4 GB RAM",
        notes="Minimum usable for English, English only",
        english_only=True,
        languages="English",
    ),
    "small": ModelInfo(
        name="small",
        tier="Default (CPU)",
        hf_repo="Systran/faster-whisper-small",
        approx_size_mb=250,
        hardware="4+ cores, 8 GB RAM",
        notes="Best accuracy per CPU cost",
        english_only=False,
    ),
    "small.en": ModelInfo(
        name="small.en",
        tier="Default (CPU)",
        hf_repo="Systran/faster-whisper-small.en",
        approx_size_mb=250,
        hardware="4+ cores, 8 GB RAM",
        notes="Best accuracy per CPU cost, English only",
        english_only=True,
        languages="English",
    ),
    "medium": ModelInfo(
        name="medium",
        tier="Better",
        hf_repo="Systran/faster-whisper-medium",
        approx_size_mb=800,
        hardware="6+ cores, 16 GB RAM",
        notes="Slow on CPU; manual choice only",
        english_only=False,
    ),
    "large-v3-turbo": ModelInfo(
        name="large-v3-turbo",
        tier="Default (GPU)",
        hf_repo="deepdml/faster-whisper-large-v3-turbo-ct2",
        approx_size_mb=850,
        hardware="NVIDIA 6+ GB VRAM or strong CPU",
        notes="Near-large accuracy, much faster",
        english_only=False,
    ),
    "large-v3": ModelInfo(
        name="large-v3",
        tier="Max",
        hf_repo="Systran/faster-whisper-large-v3",
        approx_size_mb=1500,
        hardware="NVIDIA 8+ GB VRAM",
        notes="Only if turbo is not accurate enough",
        english_only=False,
    ),
    "distil-large-v3": ModelInfo(
        name="distil-large-v3",
        tier="English-only fast",
        hf_repo="Systran/faster-distil-whisper-large-v3",
        approx_size_mb=750,
        hardware="GPU or strong CPU",
        notes="English only",
        english_only=True,
        languages="English",
    ),
}

# Display / selection order (smallest to largest).
MODEL_ORDER = [
    "tiny", "tiny.en", "base", "base.en", "small", "small.en",
    "medium", "distil-large-v3", "large-v3-turbo", "large-v3",
]

# Ordered chains used to suggest the next smaller model.
_MULTILINGUAL_CHAIN = ["large-v3", "large-v3-turbo", "medium", "small", "base", "tiny"]
_ENGLISH_CHAIN = ["large-v3", "large-v3-turbo", "medium", "small.en", "base.en", "tiny.en"]


def get_model(model_name: str) -> ModelInfo:
    """Return catalog metadata for a model name. Raises KeyError if unknown."""
    return CATALOG[model_name]


def list_models():
    """Return catalog entries in display order."""
    return [CATALOG[name] for name in MODEL_ORDER]


# ---------------------------------------------------------------------------
# Model storage
# ---------------------------------------------------------------------------
def models_dir(create: bool = True) -> Path:
    """Folder where downloaded models live (per-platform cache folder).

    Linux: ~/.cache/freeflow/models (or $XDG_CACHE_HOME/freeflow/models).
    Windows: %LOCALAPPDATA%/FreeFlow/cache/models.
    macOS: ~/Library/Caches/FreeFlow/models.
    """
    path = get_cache_dir() / "models"
    if create:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except Exception:
            fallback = Path(tempfile.gettempdir()) / "freeflow_models"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    return path


def model_dir(model_name: str, root: Optional[Path] = None) -> Path:
    """Return the folder path for one model."""
    base = Path(root) if root is not None else models_dir()
    return base / model_name


def is_model_downloaded(model_name: str, root: Optional[Path] = None) -> bool:
    """True when the model folder has its model.bin file."""
    d = model_dir(model_name, root)
    return d.is_dir() and (d / "model.bin").is_file()


def next_smaller_model(model_name: str) -> Optional[str]:
    """Return the next smaller model name, or None if already the smallest."""
    if model_name == "distil-large-v3":
        return "small"
    chain = _ENGLISH_CHAIN if model_name.endswith(".en") else _MULTILINGUAL_CHAIN
    if model_name in chain:
        idx = chain.index(model_name)
        if idx + 1 < len(chain):
            return chain[idx + 1]
        return None
    if model_name in CATALOG:
        # Unknown order fallback: pick smallest catalog model with smaller size.
        current = CATALOG[model_name].approx_size_mb
        smaller = [m for m in list_models() if m.approx_size_mb < current]
        return smaller[-1].name if smaller else None
    return None


# ---------------------------------------------------------------------------
# Hardware detection
# ---------------------------------------------------------------------------
@dataclass
class HardwareInfo:
    """Detected hardware and the result of the CUDA load check."""
    cpu_cores: int
    total_ram_gb: float
    cuda_available: bool = False
    cuda_vram_gb: float = 0.0
    reason: str = ""
    gpu_name: str = ""
    gpu_present: bool = False
    cuda_free_vram_gb: float = 0.0
    cuda_compute_capability: str = ""
    cuda_compute_type: str = ""


# Short alias for callers.
Hardware = HardwareInfo

_HARDWARE_CACHE: Optional[HardwareInfo] = None
_HARDWARE_CACHE_LOCK = threading.Lock()

CPU_ONLY_REASON = "No working CUDA GPU found, using CPU"


def _total_ram_gb() -> float:
    """Total system RAM in GB (best effort, never raises)."""
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kb = float(line.split()[1])
                    return round(kb / (1024 * 1024), 1)
    except Exception:
        pass
    if is_windows():
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.ullTotalPhys / (1024 ** 3), 1)
        except Exception:
            pass
    if is_macos():
        try:
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=2,
            )
            if out.returncode == 0 and out.stdout.strip():
                return round(int(out.stdout.strip()) / (1024 ** 3), 1)
        except Exception:
            pass
    try:
        page = os.sysconf("SC_PAGE_SIZE")
        pages = os.sysconf("SC_PHYS_PAGES")
        return round(page * pages / (1024 ** 3), 1)
    except Exception:
        return 8.0


def _nvidia_vram_gb() -> float:
    """Query NVIDIA VRAM in GB via nvidia-smi. Returns 0.0 on any failure."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return 0.0
        values = []
        for line in out.stdout.strip().splitlines():
            try:
                values.append(float(line.strip()))
            except ValueError:
                continue
        return round(max(values) / 1024.0, 1) if values else 0.0
    except Exception:
        return 0.0


def _default_cuda_probe() -> Tuple[bool, str]:
    """
    Detect a usable CUDA GPU with nvidia-smi, the CTranslate2 build arch
    list and a real CTranslate2 CUDA load test. Report the real reason when
    CUDA cannot be used (missing libraries, unsupported Maxwell GPU, etc.).
    """
    if is_macos():
        return False, "macOS has no NVIDIA CUDA support, using CPU"

    gpu = cuda_support.query_nvidia_gpu()
    try:
        cuda_support.configure_cuda_libraries()
    except Exception:
        pass

    if gpu is None:
        return False, CPU_ONLY_REASON

    if cuda_support.needs_maxwell_runtime(gpu):
        cap = gpu.compute_capability or "5.2"
        if not cuda_support.maxwell_runtime_supported_platform():
            where = "Linux x86_64" if is_linux_platform() else get_display_platform_name()
            return False, (
                f"NVIDIA {gpu.name} has compute capability {cap} (Maxwell). "
                f"The Maxwell GPU speech engine is only available on Linux x86_64, not on {where}. Using CPU"
            )
        if not cuda_support.maxwell_runtime_installed():
            return False, (
                f"NVIDIA {gpu.name} has compute capability {cap} (Maxwell). "
                f"The GPU speech engine is not installed yet. Using CPU"
            )
        probe_ok, probe = cuda_support.run_maxwell_worker_probe()
        if not probe_ok or not probe.get("ok"):
            detail = str(probe.get("error") or "GPU check failed")
            return False, (
                f"NVIDIA {gpu.name} found, but the GPU speech engine check failed: {detail}. Using CPU"
            )
        return True, (
            f"Working CUDA GPU verified ({gpu.name}, {gpu.total_vram_gb:g} GB VRAM, Maxwell)"
        )

    ok, status, _types = cuda_support.ctranslate2_cuda_info()
    if not ok and status == "engine_not_installed":
        return False, (
            f"NVIDIA {gpu.name} found, but the offline speech engine is not installed yet. Using CPU"
        )

    arch_ok = cuda_support.ctranslate2_supports_arch(gpu.compute_capability)
    if arch_ok is False:
        cap = gpu.compute_capability or "unknown"
        return False, (
            f"NVIDIA {gpu.name} has compute capability {cap}, which this CTranslate2 build "
            f"does not support (it needs 5.3 or newer). Using CPU"
        )

    if not cuda_support.cuda_libraries_ready():
        return False, (
            f"NVIDIA {gpu.name} found, but CUDA libraries (cuBLAS and cuDNN) are missing. Using CPU"
        )

    if not ok:
        if status == "no_device":
            return False, f"NVIDIA {gpu.name} found, but the CUDA driver reported no usable device. Using CPU"
        if status.startswith("driver_error:"):
            detail = status.split(":", 1)[1]
            return False, f"NVIDIA {gpu.name} found, but the CUDA driver failed: {detail}. Using CPU"
        return False, f"NVIDIA {gpu.name} found, but CUDA could not be started ({status}). Using CPU"

    runtime_ok, runtime_status = cuda_support.cuda_runtime_check()
    if not runtime_ok:
        detail = runtime_status.split(":", 1)[-1]
        return False, f"NVIDIA {gpu.name} found, but the CUDA check failed: {detail}. Using CPU"

    return True, f"Working CUDA GPU verified ({gpu.name}, {gpu.total_vram_gb:g} GB VRAM)"


def _run_cuda_probe(probe: Callable[[], object], timeout_s: float) -> Tuple[bool, str]:
    """Run the CUDA probe in a worker thread with a timeout."""
    box = {}

    def work():
        try:
            box["result"] = probe()
        except Exception as exc:  # any failure means CPU only
            box["error"] = exc

    thread = threading.Thread(target=work, daemon=True, name="ff-cuda-check")
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        return False, "CUDA check timed out, using CPU"
    if "error" in box:
        logger.info("CUDA probe raised: %s", box["error"])
        return False, CPU_ONLY_REASON
    result = box.get("result")
    if isinstance(result, tuple) and len(result) >= 2:
        ok = bool(result[0])
        reason = str(result[1]) if result[1] else (
            "Working CUDA GPU verified" if ok else CPU_ONLY_REASON
        )
        return ok, reason
    ok = bool(result)
    return ok, ("Working CUDA GPU verified" if ok else CPU_ONLY_REASON)


def detect_hardware(
    cuda_probe: Optional[Callable[[], object]] = None,
    timeout_s: Optional[float] = None,
) -> HardwareInfo:
    """
    Detect CPU cores, total RAM and whether a working CUDA GPU exists.
    `cuda_probe` is injectable for tests; it returns a bool or (bool, reason).
    """
    cpu_cores = os.cpu_count() or 1
    total_ram = _total_ram_gb()
    timeout = CUDA_PROBE_TIMEOUT_S if timeout_s is None else float(timeout_s)
    try:
        gpu = cuda_support.query_nvidia_gpu()
    except Exception:
        gpu = None
    probe = cuda_probe or _default_cuda_probe
    try:
        cuda_ok, reason = _run_cuda_probe(probe, timeout)
    except Exception:
        cuda_ok, reason = False, CPU_ONLY_REASON
    reason = (reason or ("" if cuda_ok else CPU_ONLY_REASON)).strip().rstrip(".")
    gpu_name = gpu.name if gpu is not None else ""
    gpu_present = gpu is not None
    compute_cap = gpu.compute_capability if gpu is not None else ""
    if not cuda_ok:
        return HardwareInfo(
            cpu_cores=cpu_cores,
            total_ram_gb=total_ram,
            cuda_available=False,
            cuda_vram_gb=0.0,
            reason=reason or CPU_ONLY_REASON,
            gpu_name=gpu_name,
            gpu_present=gpu_present,
            cuda_free_vram_gb=0.0,
            cuda_compute_capability=compute_cap,
        )
    vram = gpu.total_vram_gb if gpu is not None and gpu.total_vram_gb > 0 else _nvidia_vram_gb()
    free_vram = gpu.free_vram_gb if gpu is not None else 0.0
    compute_type = ""
    if gpu is not None and cuda_support.needs_maxwell_runtime(gpu):
        compute_type = "float32"
    if not reason or reason == "Working CUDA GPU verified":
        reason = "Working CUDA GPU verified"
    if vram > 0 and "GB VRAM" not in reason:
        reason = f"{reason} ({vram:g} GB VRAM)"
    return HardwareInfo(
        cpu_cores=cpu_cores,
        total_ram_gb=total_ram,
        cuda_available=True,
        cuda_vram_gb=vram,
        reason=reason,
        gpu_name=gpu_name,
        gpu_present=gpu_present,
        cuda_free_vram_gb=free_vram,
        cuda_compute_capability=compute_cap,
        cuda_compute_type=compute_type,
    )


def detect_hardware_cached(force: bool = False) -> HardwareInfo:
    """Cached detect_hardware() so the CUDA probe runs once per process."""
    global _HARDWARE_CACHE
    with _HARDWARE_CACHE_LOCK:
        if _HARDWARE_CACHE is None or force:
            _HARDWARE_CACHE = detect_hardware()
        return _HARDWARE_CACHE


def reset_hardware_cache() -> None:
    """Clear the cached hardware detection result."""
    global _HARDWARE_CACHE
    with _HARDWARE_CACHE_LOCK:
        _HARDWARE_CACHE = None


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------
@dataclass
class Recommendation:
    """Recommended model with a short plain reason."""
    model_name: str
    reason: str
    upgrade: Optional[str] = None


def _is_english(language: Optional[str]) -> bool:
    lang = (language or "en").strip().lower().replace("_", "-")
    return lang in ("en", "english") or lang.startswith("en-")


def _is_native_style(output_style: Optional[str]) -> bool:
    style = (output_style or "native").strip().lower().replace("-", " ").replace("_", " ")
    return not ("roman" in style or "hinglish" in style)


def _variant(name: str, prefer_english: bool) -> str:
    if prefer_english and f"{name}.en" in CATALOG:
        return f"{name}.en"
    return name


def recommend_model(
    hardware: HardwareInfo,
    language: str = "en",
    output_style: str = "native",
) -> Recommendation:
    """
    Pick the default model from hardware and language. Medium is never
    auto-recommended. Language rules beat hardware rules.
    """
    cpu = max(1, int(hardware.cpu_cores or 1))
    ram = float(hardware.total_ram_gb or 0.0)
    vram = float(hardware.cuda_vram_gb or 0.0)
    free_vram = float(getattr(hardware, "cuda_free_vram_gb", 0.0) or 0.0)
    usable_vram = min(vram, free_vram) if vram > 0 and free_vram > 0 else vram
    gpu_ok = bool(hardware.cuda_available) and usable_vram >= GPU_DEFAULT_MIN_VRAM_GB
    hw_text = f"{cpu}-core CPU, {ram:g} GB RAM"
    english = _is_english(language) and _is_native_style(output_style)
    upgrade: Optional[str] = None
    reason = ""

    if gpu_ok:
        gpu_name = str(getattr(hardware, "gpu_name", "") or "").strip()
        gpu_text = f"NVIDIA {gpu_name} GPU with {vram:g} GB VRAM" if gpu_name else f"NVIDIA GPU with {vram:g} GB VRAM"
        # Large models use about 1.5 to 3 GB; keep headroom from the smaller
        # of total and currently free GPU memory.
        if usable_vram >= 6.0:
            model = "large-v3-turbo"
        else:
            model = "medium"
        reason = f"Recommended for your {gpu_text}."
        # Maxwell runs CUDA in 32-bit float, so models use more VRAM. Do not
        # suggest the larger model there unless there is a lot of headroom.
        float32_gpu = str(getattr(hardware, "cuda_compute_type", "") or "") == "float32"
        if vram >= GPU_UPGRADE_MIN_VRAM_GB and (not float32_gpu or vram >= 12.0):
            upgrade = "large-v3"
            reason += " large-v3 is an optional upgrade."
        if not english:
            reason = _language_note(language, output_style) + " " + reason
        return Recommendation(model_name=model, reason=reason, upgrade=upgrade)

    gpu_unusable = bool(getattr(hardware, "gpu_present", False)) and not hardware.cuda_available
    if not english:
        # Language wins: need a multilingual model of small or larger.
        model = "small"
        reason = f"{_language_note(language, output_style)} Recommended for your {hw_text}."
        if ram < LOW_RAM_GB:
            reason += " Low RAM: this multilingual model needs more memory."
    else:
        if ram < VERY_LOW_RAM_GB:
            model = _variant("tiny", True)
            reason = (
                f"Recommended for your {hw_text}. "
                f"Low RAM ({ram:g} GB): tiny model picked for stability."
            )
        elif ram < LOW_RAM_GB:
            model = _variant("base", True)
            reason = (
                f"Recommended for your {hw_text}. "
                f"Low RAM ({ram:g} GB): base model picked for stability."
            )
        elif cpu < CPU_WEAK_MAX_CORES or ram < CPU_WEAK_MAX_RAM_GB:
            model = _variant("base", True)
            reason = f"Recommended for your {hw_text}."
        elif gpu_unusable:
            # GPU exists but cannot run this engine; pick the faster CPU model.
            model = _variant("base", True)
            reason = (
                f"Recommended for your {hw_text}. "
                f"The NVIDIA GPU cannot be used, so a faster CPU model was picked."
            )
        else:
            model = _variant("small", True)
            reason = f"Recommended for your {hw_text}."

    if not hardware.cuda_available:
        prefix = (hardware.reason or CPU_ONLY_REASON).strip().rstrip(".")
        reason = f"{prefix}. {reason}"
    elif usable_vram < GPU_DEFAULT_MIN_VRAM_GB:
        reason = (
            f"CUDA GPU has {usable_vram:g} GB usable VRAM "
            f"(under {GPU_DEFAULT_MIN_VRAM_GB:g} GB), using CPU. {reason}"
        )
    return Recommendation(model_name=model, reason=reason, upgrade=upgrade)


def _language_note(language: Optional[str], output_style: Optional[str]) -> str:
    if not _is_native_style(output_style):
        return "Roman Urdu/Hinglish output needs a multilingual model of small or larger."
    return f"Language '{language or 'en'}' needs a multilingual model of small or larger."
