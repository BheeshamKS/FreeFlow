"""
FreeFlow Offline Engine UI Adapters
===================================
Defensive, lazy helpers that connect the UI to the optional offline engine
modules (`core.models`, `core.download_manager`, `core.romanize`,
`core.recording_store`). Every import is guarded so the app still runs with
Groq only and no optional dependencies installed.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

NOT_DOWNLOADED = "not_downloaded"
DOWNLOADING = "downloading"
READY = "ready"
ERROR = "error"
CANCELLED = "cancelled"
VALID_STATES = (NOT_DOWNLOADED, DOWNLOADING, READY, ERROR, CANCELLED)

DEFAULT_MODEL_ID = "small"
DEFAULT_RETRANSCRIBE_HOTKEY = "alt+shift+r"

_CACHE: Dict[str, Any] = {}

_FALLBACK_CATALOG: List[Dict[str, str]] = [
    {"id": "tiny", "name": "Tiny", "size": "~40 MB", "notes": "Quick test only, many errors"},
    {"id": "base", "name": "Base", "size": "~80 MB", "notes": "Minimum usable for English"},
    {"id": "small", "name": "Small", "size": "~250 MB", "notes": "Best accuracy per CPU cost"},
    {"id": "medium", "name": "Medium", "size": "~800 MB", "notes": "Slow on CPU"},
    {"id": "large-v3-turbo", "name": "Large v3 Turbo", "size": "~800 MB to 1.6 GB",
     "notes": "Near-large accuracy, much faster"},
    {"id": "large-v3", "name": "Large v3", "size": "~1.5 to 3 GB", "notes": "Only if turbo is not accurate enough"},
    {"id": "distil-large-v3", "name": "Distil Large v3", "size": "~750 MB", "notes": "English only"},
]


def clear_cache() -> None:
    """Clear cached catalog and hardware detection results (used by tests)."""
    _CACHE.clear()


def _get_field(obj: Any, *names: str, default: Any = None) -> Any:
    """Read the first present, non-None field from a dict or object."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        for name in names:
            if name in obj and obj[name] is not None:
                return obj[name]
        return default
    for name in names:
        if hasattr(obj, name):
            value = getattr(obj, name)
            if value is not None:
                return value
    return default


def _fmt_number(value: Any, digits: int = 1) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(num - round(num)) < 0.05:
        return str(int(round(num)))
    return f"{num:.{digits}f}"


def format_size(size_value: Any) -> str:
    """Format a model size given as text or approximate megabytes."""
    if size_value is None:
        return ""
    if isinstance(size_value, str):
        return size_value.strip()
    try:
        mb = float(size_value)
    except (TypeError, ValueError):
        return str(size_value)
    if mb >= 1024:
        return f"~{_fmt_number(mb / 1024.0)} GB"
    if mb >= 100:
        return f"~{int(round(mb))} MB"
    return f"~{_fmt_number(mb)} MB"


def format_model_name(model_id: str) -> str:
    """Turn a model id such as 'large-v3-turbo' into 'Large v3 Turbo'."""
    text = str(model_id or "").replace("_", "-").strip()
    if not text:
        return ""
    parts = [p for p in text.split("-") if p]
    words = []
    for part in parts:
        low = part.lower()
        if low.startswith("v") and low[1:].replace(".", "").isdigit():
            words.append(low)
        elif "." in low:
            words.append(low.capitalize())
        else:
            words.append(part[:1].upper() + part[1:])
    return " ".join(words)


def normalize_model(entry: Any) -> Dict[str, str]:
    """Normalize a catalog entry from core.models into a plain dict."""
    if isinstance(entry, str):
        mid = entry.strip()
        return {"id": mid, "name": format_model_name(mid), "size": "", "notes": ""}

    id_src = _get_field(entry, "id", "key", "model_id")
    name_src = _get_field(entry, "name", "display_name", "label", "title")
    repo_src = _get_field(entry, "repo_id", "repo")
    mid = str(id_src or name_src or repo_src or "").strip()

    display = ""
    explicit_name = _get_field(entry, "display_name", "label", "title")
    if explicit_name:
        display = str(explicit_name).strip()
    elif name_src:
        name_text = str(name_src).strip()
        display = format_model_name(name_text) if name_text == mid else name_text
    if not display:
        display = format_model_name(mid)

    size_raw = _get_field(entry, "size_label", "approx_size", "size_text", "size_display", "size_human")
    if size_raw is None:
        size_raw = _get_field(entry, "size")
    if size_raw is None:
        size_raw = _get_field(entry, "size_mb", "size_mb_int8", "approx_size_mb")
    size = format_size(size_raw)

    notes = _get_field(entry, "notes", "note", "description", "summary", default="")
    if isinstance(notes, (list, tuple)):
        notes = ", ".join(str(n) for n in notes if str(n).strip())
    notes_text = str(notes or "").strip()

    return {"id": mid, "name": display, "size": size, "notes": notes_text}


def fallback_catalog() -> List[Dict[str, str]]:
    return [dict(item) for item in _FALLBACK_CATALOG]


def load_catalog(force: bool = False) -> List[Dict[str, str]]:
    """Return the normalized model catalog, or a safe fallback list."""
    if not force and "catalog" in _CACHE:
        return [dict(item) for item in _CACHE["catalog"]]

    raw_entries: Any = None
    try:
        import core.models as models_mod  # type: ignore

        producers = []
        for attr in ("get_catalog", "load_catalog", "list_models", "available_models"):
            fn = getattr(models_mod, attr, None)
            if callable(fn):
                producers.append(fn)
        if not producers:
            for attr in ("catalog", "CATALOG", "MODEL_CATALOG", "MODELS", "CATALOG_LIST"):
                value = getattr(models_mod, attr, None)
                if value is not None and not callable(value):
                    producers.append(lambda value=value: value)
        for producer in producers:
            try:
                candidate = producer()
            except Exception:
                continue
            if candidate:
                raw_entries = candidate
                break
    except Exception:
        raw_entries = None

    if raw_entries:
        try:
            normalized = [normalize_model(item) for item in raw_entries]
            normalized = [item for item in normalized if item["id"]]
        except Exception:
            normalized = []
    else:
        normalized = []

    if not normalized:
        normalized = fallback_catalog()

    _CACHE["catalog"] = [dict(item) for item in normalized]
    return [dict(item) for item in normalized]


def _read_system_ram_gb() -> float:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    kb = float(line.split()[1])
                    return round(kb / (1024.0 * 1024.0), 1)
    except Exception:
        pass
    return 8.0


def fallback_hardware() -> Dict[str, Any]:
    return {
        "cores": os.cpu_count() or 2,
        "ram_gb": _read_system_ram_gb(),
        "cuda": False,
        "vram_gb": 0.0,
        "gpu_name": "",
        "gpu_present": False,
        "gpu_failed": False,
        "reason": "No working CUDA GPU found, using CPU",
    }


def detect_hardware(force: bool = False) -> Dict[str, Any]:
    """Return normalized hardware info: cores, ram_gb, cuda, vram_gb, gpu_failed."""
    if not force and "hardware" in _CACHE:
        return dict(_CACHE["hardware"])

    raw_hw = None
    try:
        import core.models as models_mod  # type: ignore

        fn = getattr(models_mod, "detect_hardware_cached", None)
        if callable(fn):
            raw_hw = fn(force=force)
        else:
            fn = getattr(models_mod, "detect_hardware", None)
            if callable(fn):
                raw_hw = fn()
    except Exception:
        raw_hw = None

    if raw_hw is None:
        hw = fallback_hardware()
    else:
        try:
            cores = int(_get_field(raw_hw, "cpu_cores", "cores", "cpu_count", default=os.cpu_count() or 2))
        except (TypeError, ValueError):
            cores = os.cpu_count() or 2
        try:
            ram = float(_get_field(raw_hw, "ram_gb", "total_ram_gb", "memory_gb", "ram", default=8.0))
        except (TypeError, ValueError):
            ram = 8.0
        cuda = bool(_get_field(raw_hw, "cuda", "cuda_available", "has_cuda", "has_working_cuda", default=False))
        try:
            vram = float(_get_field(raw_hw, "vram_gb", "cuda_vram_gb", "gpu_vram_gb", "vram", default=0.0))
        except (TypeError, ValueError):
            vram = 0.0
        gpu_name_raw = _get_field(raw_hw, "gpu_name", "gpu", "cuda_device", "device_name", default="")
        gpu_name = str(gpu_name_raw) if gpu_name_raw else ""
        gpu_present = bool(_get_field(raw_hw, "gpu_present", "has_gpu", "nvidia_gpu", default=False))
        reason_text = str(_get_field(raw_hw, "reason", default="") or "").strip()
        gpu_failed = bool(_get_field(raw_hw, "cuda_failed", "gpu_check_failed", "cuda_error", default=False))
        if not gpu_failed:
            gpu_failed = bool((gpu_present or gpu_name) and not cuda)
        if not gpu_failed:
            if not cuda and "no working cuda" in reason_text.lower():
                gpu_failed = True
        hw = {
            "cores": max(1, cores),
            "ram_gb": max(0.0, ram),
            "cuda": cuda,
            "vram_gb": max(0.0, vram),
            "gpu_name": gpu_name,
            "gpu_present": gpu_present,
            "gpu_failed": gpu_failed,
            "reason": reason_text,
        }

    _CACHE["hardware"] = dict(hw)
    _CACHE["hardware_raw"] = raw_hw
    return dict(hw)


def _language_for_config(config: Any, output_style: Optional[str] = None) -> str:
    language = getattr(config, "language", None) if config is not None else None
    if isinstance(language, str) and language.strip():
        return language.strip()
    style = output_style or (getattr(config, "output_style", "native") if config is not None else "native")
    if style == "roman_urdu":
        return "ur"
    if style == "hinglish":
        return "hi"
    return "en"


def _fallback_reason(hardware: Dict[str, Any]) -> str:
    if hardware.get("cuda") and float(hardware.get("vram_gb", 0.0)) >= 6.0:
        return (
            f"Recommended for your {hardware['cores']}-core CPU, "
            f"{_fmt_number(hardware['ram_gb'])} GB RAM, "
            f"{_fmt_number(hardware['vram_gb'])} GB GPU"
        )
    reason = str(hardware.get("reason") or "").strip().rstrip(".")
    if reason and not hardware.get("cuda"):
        return reason
    if hardware.get("gpu_failed"):
        return "No working CUDA GPU found, using CPU"
    return (
        f"Recommended for your {hardware['cores']}-core CPU, "
        f"{_fmt_number(hardware['ram_gb'])} GB RAM"
    )


def _fallback_recommendation_id(hardware: Dict[str, Any], output_style: str) -> str:
    cores = int(hardware.get("cores", 2))
    ram = float(hardware.get("ram_gb", 8.0))
    cuda = bool(hardware.get("cuda"))
    vram = float(hardware.get("vram_gb", 0.0))
    if cuda and vram >= 6.0:
        model_id = "large-v3-turbo"
    elif cores < 4 or ram < 8.0:
        model_id = "base"
    else:
        model_id = "small"
    if output_style in ("roman_urdu", "hinglish") and model_id in ("tiny", "base", "tiny.en", "base.en"):
        model_id = "small"
    return model_id


def get_recommendation(
    config: Any = None,
    hardware: Optional[Dict[str, Any]] = None,
    catalog: Optional[List[Dict[str, str]]] = None,
    output_style: Optional[str] = None,
) -> Dict[str, str]:
    """Return {'id', 'reason'} for the current hardware and language settings."""
    hw = hardware if hardware is not None else detect_hardware()
    style = output_style or (getattr(config, "output_style", "native") if config is not None else "native")
    language = _language_for_config(config, style)

    raw_hw = _CACHE.get("hardware_raw") if hardware is None else None
    result = None
    try:
        import core.models as models_mod  # type: ignore

        fn = getattr(models_mod, "recommend_model", None)
        if callable(fn):
            hw_arg = raw_hw if raw_hw is not None else hw
            hw_cls = getattr(models_mod, "HardwareInfo", None)
            if isinstance(hw_arg, dict):
                if hw_cls is not None:
                    hw_arg = hw_cls(
                        cpu_cores=int(hw_arg.get("cores", hw_arg.get("cpu_cores", os.cpu_count() or 2))),
                        total_ram_gb=float(hw_arg.get("ram_gb", hw_arg.get("total_ram_gb", 8.0))),
                        cuda_available=bool(hw_arg.get("cuda", hw_arg.get("cuda_available", False))),
                        cuda_vram_gb=float(hw_arg.get("vram_gb", hw_arg.get("cuda_vram_gb", 0.0))),
                        reason=str(hw_arg.get("reason", "") or ""),
                    )
                else:
                    hw_arg = None
            if hw_arg is not None:
                try:
                    result = fn(hw_arg, language, style)
                except TypeError:
                    try:
                        result = fn(hw_arg, language=language, output_style=style)
                    except Exception:
                        result = None
                except Exception:
                    result = None
    except Exception:
        result = None

    model_id = ""
    reason = ""
    if isinstance(result, str):
        model_id = result.strip()
    elif result is not None:
        raw_id = _get_field(result, "model_name", "id", "model_id", "model", "name")
        if raw_id is not None and not isinstance(raw_id, (dict, list, tuple)):
            model_id = str(raw_id).strip()
        reason_raw = _get_field(result, "reason", "explanation", "why", "message", default="")
        if isinstance(reason_raw, str):
            reason = reason_raw.strip()

    entries = catalog if catalog is not None else load_catalog()
    valid_ids = {m["id"] for m in entries}
    if not model_id or (valid_ids and model_id not in valid_ids):
        fallback_id = _fallback_recommendation_id(hw, style)
        if valid_ids and fallback_id not in valid_ids:
            for candidate in ("small", "base", "tiny"):
                if candidate in valid_ids:
                    fallback_id = candidate
                    break
            else:
                fallback_id = sorted(valid_ids)[0]
        model_id = fallback_id

    if not reason:
        reason = _fallback_reason(hw)
    return {"id": model_id, "reason": reason}


def models_dir() -> Path:
    """Return the folder where local models are stored."""
    try:
        import core.models as models_mod  # type: ignore

        fn = getattr(models_mod, "models_dir", None)
        if callable(fn):
            path = fn()
            if path:
                return Path(str(path))
    except Exception:
        pass
    from core.platform import get_cache_dir
    return get_cache_dir() / "models"


# ==============================================================================
# Download Manager Adapter
# ==============================================================================
def normalize_state(value: Any) -> str:
    text = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    mapping = {
        "not_downloaded": NOT_DOWNLOADED,
        "absent": NOT_DOWNLOADED,
        "missing": NOT_DOWNLOADED,
        "none": NOT_DOWNLOADED,
        "not_installed": NOT_DOWNLOADED,
        "downloading": DOWNLOADING,
        "in_progress": DOWNLOADING,
        "active": DOWNLOADING,
        "started": DOWNLOADING,
        "queued": DOWNLOADING,
        "ready": READY,
        "downloaded": READY,
        "complete": READY,
        "completed": READY,
        "done": READY,
        "installed": READY,
        "error": ERROR,
        "failed": ERROR,
        "cancelled": CANCELLED,
        "canceled": CANCELLED,
        "aborted": CANCELLED,
    }
    return mapping.get(text, text if text in VALID_STATES else NOT_DOWNLOADED)


def _find_core_manager() -> Any:
    try:
        import core.download_manager as dm  # type: ignore
    except Exception:
        return None

    for fn_name in ("get_manager", "get_download_manager", "instance"):
        fn = getattr(dm, fn_name, None)
        if callable(fn):
            try:
                obj = fn()
                if obj is not None:
                    return obj
            except Exception:
                pass
    for attr in ("manager", "download_manager", "MANAGER"):
        obj = getattr(dm, attr, None)
        if obj is not None and not isinstance(obj, type):
            return obj
    for cls_name in ("DownloadManager", "ModelDownloadManager"):
        cls = getattr(dm, cls_name, None)
        if isinstance(cls, type):
            try:
                return cls(models_dir())
            except TypeError:
                try:
                    return cls()
                except Exception:
                    pass
            except Exception:
                pass
    return dm


class CoreDownloadBackend:
    """Thin adapter around core.download_manager with tolerant method lookup."""

    def __init__(self, manager: Any = None):
        self._manager = manager if manager is not None else _find_core_manager()
        self.available = self._manager is not None

    def _call_first(self, names, model_id: str, *args):
        manager = self._manager
        if manager is None:
            return None
        for name in names:
            fn = getattr(manager, name, None)
            if callable(fn):
                try:
                    return fn(model_id, *args)
                except TypeError:
                    try:
                        return fn(*args)
                    except Exception:
                        continue
        return None

    def _state_object(self, model_id: str):
        manager = self._manager
        if manager is None:
            return None
        for name in ("get_state", "state_for", "model_state", "get_model_state"):
            fn = getattr(manager, name, None)
            if callable(fn):
                try:
                    return fn(model_id)
                except Exception:
                    return None
        return None

    def get_state(self, model_id: str) -> str:
        obj = self._state_object(model_id)
        if obj is not None:
            if isinstance(obj, str):
                return normalize_state(obj)
            state_val = _get_field(obj, "state", "status")
            if state_val is not None:
                return normalize_state(state_val)
            return normalize_state(obj)
        manager = self._manager
        if manager is None:
            return NOT_DOWNLOADED
        for attr in ("states", "model_states", "_states", "state"):
            value = getattr(manager, attr, None)
            if isinstance(value, dict) and model_id in value:
                item = value[model_id]
                if isinstance(item, str):
                    return normalize_state(item)
                state_val = _get_field(item, "state", "status")
                return normalize_state(state_val if state_val is not None else item)
        return NOT_DOWNLOADED

    def get_progress(self, model_id: str) -> int:
        manager = self._manager
        if manager is None:
            return 0
        raw = None
        obj = self._state_object(model_id)
        if obj is not None:
            raw = _get_field(obj, "progress", "percent")
        if raw is None:
            for name in ("get_progress", "progress_for", "model_progress"):
                fn = getattr(manager, name, None)
                if callable(fn):
                    try:
                        raw = fn(model_id)
                        break
                    except Exception:
                        pass
        if raw is None:
            for attr in ("progress", "progresses", "model_progress", "_progress"):
                value = getattr(manager, attr, None)
                if isinstance(value, dict) and model_id in value:
                    raw = _get_field(value[model_id], "progress", "percent", default=value[model_id])
                    break
        if raw is None:
            return 0
        try:
            number = float(raw)
        except (TypeError, ValueError):
            return 0
        if 0.0 < number < 1.0:
            number *= 100.0
        return max(0, min(100, int(round(number))))

    def get_error(self, model_id: str) -> str:
        manager = self._manager
        if manager is None:
            return ""
        obj = self._state_object(model_id)
        if obj is not None:
            value = _get_field(obj, "error", "error_message", "message", default="")
            return str(value) if value else ""
        for name in ("get_error", "error_for", "model_error", "last_error_for"):
            fn = getattr(manager, name, None)
            if callable(fn):
                try:
                    value = fn(model_id)
                    if value:
                        return str(value)
                except Exception:
                    pass
        for attr in ("errors", "model_errors", "_errors"):
            value = getattr(manager, attr, None)
            if isinstance(value, dict) and model_id in value and value[model_id]:
                item = value[model_id]
                value_text = _get_field(item, "error", default=item)
                return str(value_text)
        return ""

    def download(self, model_id: str) -> None:
        manager = self._manager
        if manager is None:
            raise RuntimeError("Downloads are not available.")
        for name in ("download", "download_model", "start_download"):
            fn = getattr(manager, name, None)
            if callable(fn):
                fn(model_id)
                return
        raise RuntimeError("Downloads are not available.")

    def cancel(self, model_id: str) -> None:
        self._call_first(("cancel", "cancel_download", "stop_download"), model_id)

    def delete(self, model_id: str) -> None:
        manager = self._manager
        if manager is None:
            return
        for name in ("delete", "delete_model", "remove_model", "remove"):
            fn = getattr(manager, name, None)
            if callable(fn):
                fn(model_id)
                return


# ==============================================================================
# Speed Test Adapter
# ==============================================================================
def _normalize_speed_result(result: Any) -> Optional[Dict[str, Any]]:
    if result is None:
        return None
    if isinstance(result, str):
        return {"message": result.strip()}
    if isinstance(result, (int, float)):
        return {"seconds": float(result)}
    if isinstance(result, (tuple, list)):
        if len(result) >= 2:
            try:
                seconds = float(result[0])
                clip = float(result[1])
                return {"seconds": seconds, "clip_seconds": clip}
            except (TypeError, ValueError):
                return {"message": str(result[-1])}
        if len(result) == 1:
            return _normalize_speed_result(result[0])
        return None
    seconds = _get_field(result, "seconds", "elapsed_s", "duration_s", "time_s", "elapsed", "time")
    clip = _get_field(result, "clip_seconds", "clip_duration_s", "audio_seconds", "audio_duration_s")
    message = _get_field(result, "message", "text", "summary", "result", default="")
    too_slow = _get_field(result, "too_slow", "slow", default=None)
    data: Dict[str, Any] = {}
    if seconds is not None:
        try:
            data["seconds"] = float(seconds)
        except (TypeError, ValueError):
            pass
    if clip is not None:
        try:
            data["clip_seconds"] = float(clip)
        except (TypeError, ValueError):
            pass
    if message:
        data["message"] = str(message)
    if too_slow is not None:
        data["too_slow"] = bool(too_slow)
    return data or None


def run_speed_test(model_id: str, config: Any = None) -> Optional[Dict[str, Any]]:
    """Run the real speed test from core.speed_test and normalize the result."""
    if not model_id:
        return None
    try:
        from core.speed_test import run_speed_test as _core_run_speed_test, SPEED_TEST_SECONDS
    except Exception:
        return None
    result = _core_run_speed_test(model_id)
    if isinstance(result, tuple) and len(result) == 2:
        seconds, warning = result
        data: Dict[str, Any] = {}
        if seconds is not None:
            try:
                data["seconds"] = float(seconds)
            except (TypeError, ValueError):
                pass
            data["clip_seconds"] = float(SPEED_TEST_SECONDS)
        if warning:
            data["message"] = str(warning).strip()
        return data or None
    return _normalize_speed_result(result)


def format_speed_result(result: Optional[Dict[str, Any]]) -> str:
    """Render a short one-line speed test summary."""
    if not result:
        return "Speed test is not available."
    message = str(result.get("message") or "").strip()
    if message:
        return message
    seconds = result.get("seconds")
    clip = result.get("clip_seconds")
    if seconds is None:
        return "Speed test is not available."
    if clip is not None:
        line = f"{float(seconds):.1f} s for a {_fmt_number(clip)} s clip"
        if result.get("too_slow") is True or float(seconds) > float(clip):
            line += ". Too slow for this machine. Try a smaller model."
        return line
    return f"{float(seconds):.1f} s for the test clip"


# ==============================================================================
# Output Method Indicator
# ==============================================================================
def output_method_line(
    config: Any,
    has_api_key: Optional[bool] = None,
    style: Optional[str] = None,
) -> str:
    """Return the one-line conversion method indicator for Settings."""
    if style is None:
        style = getattr(config, "output_style", "native") if config is not None else "native"
    if style not in ("roman_urdu", "hinglish"):
        return "Native script (no conversion)"
    if has_api_key is None:
        method = "groq" if bool(str(getattr(config, "groq_api_key", "") or "").strip()) else "rules"
        try:
            from core.convert import active_method as _core_active_method  # type: ignore
            method = str(_core_active_method(config) or "").strip().lower() or method
        except Exception:
            pass
    else:
        method = "groq" if has_api_key else "rules"
    return "Using Groq for conversion" if method == "groq" else "Using offline rules"


# ==============================================================================
# Hotkey Combo Parsing (for the retranscribe hotkey)
# ==============================================================================
_MODIFIER_ORDER = ("Alt", "Shift", "Ctrl", "Super")
_MODIFIER_EVDEV = {
    "Alt": "KEY_LEFTALT",
    "Shift": "KEY_LEFTSHIFT",
    "Ctrl": "KEY_LEFTCTRL",
    "Super": "KEY_LEFTMETA",
}


def _modifier_name(token: str) -> str:
    up = str(token or "").upper().replace("KEY_", "")
    if "ALT" in up:
        return "Alt"
    if "SHIFT" in up:
        return "Shift"
    if "CTRL" in up or "CONTROL" in up:
        return "Ctrl"
    if "META" in up or "SUPER" in up or "WIN" in up:
        return "Super"
    return ""


def _key_to_evdev(token: str) -> str:
    raw = str(token or "").strip().upper().replace("KEY_", "")
    if not raw:
        return "KEY_R"
    if raw == "RETURN":
        raw = "ENTER"
    return f"KEY_{raw}"


def parse_hotkey_combo(value: Any) -> tuple:
    """Parse a combo string into (modifier, key, uses_evdev).

    Accepts 'alt+shift+r', 'Alt + Shift + R', or
    'KEY_LEFTALT+KEY_LEFTSHIFT+KEY_R'. A (modifier, key) tuple also works.
    """
    if isinstance(value, (tuple, list)) and len(value) >= 2:
        modifier = str(value[0] or "").strip() or "KEY_LEFTALT+KEY_LEFTSHIFT"
        key = str(value[1] or "").strip() or "KEY_R"
        return modifier, key, "KEY_" in modifier.upper()

    raw = str(value or "").strip()
    uses_evdev = "KEY_" in raw.upper()
    if not raw:
        raw = DEFAULT_RETRANSCRIBE_HOTKEY
    tokens = [t.strip() for t in raw.split("+") if t.strip()]
    if len(tokens) == 1 and "-" in tokens[0]:
        tokens = [t.strip() for t in tokens[0].split("-") if t.strip()]

    modifiers = []
    key_token = ""
    for token in tokens:
        if _modifier_name(token):
            name = _modifier_name(token)
            if name not in modifiers:
                modifiers.append(name)
        else:
            key_token = token
    if not key_token and modifiers:
        key_token = modifiers.pop()
    if not modifiers:
        modifiers = ["Alt", "Shift"]

    ordered = [m for m in _MODIFIER_ORDER if m in modifiers]
    modifier_str = "+".join(m if uses_evdev else m.lower() for m in ordered)
    if uses_evdev:
        modifier_str = "+".join(_MODIFIER_EVDEV[m] for m in ordered)
    key_str = _key_to_evdev(key_token) if uses_evdev else key_token.lower()
    return modifier_str, key_str, uses_evdev


def format_hotkey_combo(modifier: str, key: str, uses_evdev: bool = False) -> str:
    """Build a config string from a recorded modifier string and key."""
    modifier = str(modifier or "").strip()
    key = str(key or "").strip()
    if not key:
        key = "R"
    parts = [p.strip() for p in modifier.split("+") if p.strip()]
    names = []
    for part in parts:
        name = _modifier_name(part)
        if name and name not in names:
            names.append(name)
    names = [m for m in _MODIFIER_ORDER if m in names]
    if not names:
        names = ["Alt", "Shift"]

    key_token = key.strip()
    if key_token.upper().startswith("KEY_"):
        key_token = key_token[4:]
    key_token = key_token.upper().replace("RETURN", "ENTER")
    if key_token == "SPACE":
        key_token = "Space"
    elif len(key_token) == 1:
        key_token = key_token.upper()
    else:
        key_token = key_token.capitalize()

    if uses_evdev:
        return "+".join([_MODIFIER_EVDEV[m] for m in names] + [f"KEY_{key_token.upper()}"])
    return "+".join([m.lower() for m in names] + [key_token.lower()])
