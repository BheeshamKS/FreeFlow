"""
FreeFlow Maxwell GPU Worker.

This script runs inside the private Python 3.12 GPU speech environment that
FreeFlow installs automatically for Maxwell NVIDIA GPUs (compute capability
5.0 / 5.2). It uses the CTranslate2 build with Maxwell CUDA kernels and loads
the CUDA libraries from that environment before importing CTranslate2.

Protocol:
    python maxwell_worker.py --probe
        Prints one JSON line: {"ok": bool, "cuda": bool, "device_count": int,
        "compute_types": [...], "version": "...", "error": "..."}

    python maxwell_worker.py --serve
        Reads one JSON request per line on stdin and writes one JSON reply per
        line on stdout. One Whisper model stays loaded between requests.

This module only uses the standard library at import time, so the app can
import it for constants and helpers without the GPU environment.
"""

from __future__ import annotations

import ctypes
import glob
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# When this file is run as a script, Python puts its folder first on
# sys.path. That folder has a core/platform.py that would shadow the standard
# library platform module for third-party packages. Remove it.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if sys.path and os.path.abspath(sys.path[0] or "") == _SCRIPT_DIR:
    sys.path.pop(0)

COMPUTE_TYPE_ORDER = (
    "float16",
    "int8_float16",
    "bfloat16",
    "int8_bfloat16",
    "float32",
    "int8_float32",
)


def preferred_compute_type(available: List[str]) -> Optional[str]:
    """Pick the fastest compute type that this GPU and build support."""
    names = {str(item) for item in available}
    for candidate in COMPUTE_TYPE_ORDER:
        if candidate in names:
            return candidate
    return sorted(names)[0] if names else None


def _site_packages() -> Optional[Path]:
    prefix = Path(sys.prefix)
    for pattern in ("lib/python3.12/site-packages", "lib/python*/site-packages", "lib64/python*/site-packages"):
        for path in sorted(prefix.glob(pattern)):
            if path.is_dir():
                return path
    return None


def _library_dirs() -> List[str]:
    sp = _site_packages()
    if sp is None:
        return []
    dirs: List[str] = []
    nvidia = sp / "nvidia"
    if nvidia.is_dir():
        for sub in sorted(nvidia.iterdir()):
            if not sub.is_dir():
                continue
            for name in ("lib", "bin"):
                d = sub / name
                if d.is_dir():
                    dirs.append(str(d))
    ct2_libs = sp / "ctranslate2.libs"
    if ct2_libs.is_dir():
        dirs.append(str(ct2_libs))
    return dirs


def configure_cuda_libraries() -> List[str]:
    """Add this environment's CUDA library folders and preload them."""
    dirs = _library_dirs()
    if not dirs:
        return []
    current = os.environ.get("LD_LIBRARY_PATH", "")
    parts = [p for p in current.split(":") if p]
    os.environ["LD_LIBRARY_PATH"] = ":".join(dirs + [p for p in parts if p not in dirs])
    mode = getattr(ctypes, "RTLD_GLOBAL", 0)
    seen: set = set()
    for folder in dirs:
        for path in sorted(glob.glob(os.path.join(folder, "*.so*"))):
            base = os.path.basename(path).lower()
            if not any(key in base for key in ("cublas", "cudnn", "nvrtc", "gfortran")):
                continue
            if base in seen:
                continue
            seen.add(base)
            try:
                ctypes.CDLL(path, mode=mode)
            except Exception as exc:
                print(f"preload skipped {base}: {exc}", file=sys.stderr, flush=True)
    return dirs


def _load_ctranslate2():
    import ctranslate2  # type: ignore

    return ctranslate2


def run_probe() -> Dict[str, Any]:
    """Check that CTranslate2 can see the Maxwell GPU and move data to it."""
    result: Dict[str, Any] = {
        "ok": False,
        "cuda": False,
        "device_count": 0,
        "compute_types": [],
        "version": "",
        "error": "",
    }
    try:
        configure_cuda_libraries()
        ctranslate2 = _load_ctranslate2()
        result["version"] = str(getattr(ctranslate2, "__version__", ""))
        count = int(ctranslate2.get_cuda_device_count())
        result["device_count"] = count
        if count <= 0:
            result["error"] = "No CUDA device found"
            return result
        try:
            types = sorted(str(t) for t in ctranslate2.get_supported_compute_types("cuda"))
        except Exception as exc:
            result["error"] = f"compute_types: {exc}"
            return result
        result["compute_types"] = types
        try:
            import numpy as np  # type: ignore

            view = ctranslate2.StorageView.from_array(np.ones((1, 1), dtype=np.float32))
            cuda_view = view.to_device(ctranslate2.Device.cuda)
            cuda_view.to_device(ctranslate2.Device.cpu)
        except Exception as exc:
            result["error"] = f"cuda_runtime: {exc}"
            return result
        result["ok"] = True
        result["cuda"] = True
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def _write_json(payload: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


class _ModelHolder:
    def __init__(self):
        self.key = ""
        self.model = None
        self.compute_type = ""

    def get(self, model_path: str):
        from faster_whisper import WhisperModel  # type: ignore

        if self.model is not None and self.key == model_path:
            return self.model, self.compute_type
        import ctranslate2  # type: ignore

        types = [str(t) for t in ctranslate2.get_supported_compute_types("cuda")]
        compute_type = preferred_compute_type(types)
        if compute_type is None:
            raise RuntimeError("This GPU build reports no CUDA compute types")
        self.model = None
        self.key = ""
        model = WhisperModel(model_path, device="cuda", compute_type=compute_type)
        self.model = model
        self.key = model_path
        self.compute_type = compute_type
        return model, compute_type


def _handle_request(holder: _ModelHolder, request: Dict[str, Any]) -> Dict[str, Any]:
    started = time.perf_counter()
    try:
        model, compute_type = holder.get(str(request.get("model", "")))
        kwargs: Dict[str, Any] = {
            "vad_filter": bool(request.get("vad_filter", True)),
        }
        language = request.get("language")
        if language:
            kwargs["language"] = str(language)
        prompt = request.get("initial_prompt")
        if prompt:
            kwargs["initial_prompt"] = str(prompt)
        if request.get("beam_size") is not None:
            kwargs["beam_size"] = int(request["beam_size"])
        segments, _info = model.transcribe(str(request.get("audio", "")), **kwargs)
        parts = []
        for segment in segments:
            text = (getattr(segment, "text", "") or "").strip()
            if text:
                parts.append(text)
        return {
            "ok": True,
            "text": " ".join(parts).strip(),
            "elapsed": round(time.perf_counter() - started, 3),
            "device": "cuda",
            "compute_type": compute_type,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "kind": "local_error",
        }


def serve() -> int:
    configure_cuda_libraries()
    holder = _ModelHolder()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except Exception as exc:
            _write_json({"ok": False, "error": f"Bad request: {exc}", "kind": "local_error"})
            continue
        command = str(request.get("cmd", "transcribe"))
        if command == "quit":
            _write_json({"ok": True})
            break
        if command == "load":
            try:
                _model, compute_type = holder.get(str(request.get("model", "")))
                _write_json({"ok": True, "device": "cuda", "compute_type": compute_type})
            except Exception as exc:
                _write_json({"ok": False, "error": f"{type(exc).__name__}: {exc}", "kind": "local_error"})
            continue
        _write_json(_handle_request(holder, request))
    return 0


def main(argv: List[str]) -> int:
    if "--probe" in argv:
        _write_json(run_probe())
        return 0
    if "--serve" in argv:
        return serve()
    print("Usage: maxwell_worker.py --probe | --serve", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
