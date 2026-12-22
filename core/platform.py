"""
FreeFlow Cross-Platform Environment & OS Abstraction Layer
Provides unified platform detection, system paths, and OS-specific primitives
for Linux, Windows, and macOS.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path


def is_linux() -> bool:
    """Return True if running on Linux / BSD."""
    return sys.platform.startswith("linux") or sys.platform.startswith("freebsd")


def is_windows() -> bool:
    """Return True if running on Microsoft Windows."""
    return sys.platform == "win32" or sys.platform == "cygwin"


def is_macos() -> bool:
    """Return True if running on Apple macOS (Darwin)."""
    return sys.platform == "darwin"


def get_platform() -> str:
    """Return normalized platform identifier: 'windows', 'macos', or 'linux'."""
    if is_windows():
        return "windows"
    elif is_macos():
        return "macos"
    return "linux"


def get_config_dir() -> Path:
    """
    Return platform-standard application configuration directory:
    - Windows: %APPDATA%/FreeFlow
    - macOS: ~/Library/Application Support/FreeFlow
    - Linux: $XDG_CONFIG_HOME/freeflow or ~/.config/freeflow
    """
    if is_windows():
        appdata = os.environ.get("APPDATA")
        if appdata:
            path = Path(appdata) / "FreeFlow"
        else:
            path = Path.home() / "AppData" / "Roaming" / "FreeFlow"
    elif is_macos():
        path = Path.home() / "Library" / "Application Support" / "FreeFlow"
    else:
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        if xdg_config:
            path = Path(xdg_config) / "freeflow"
        else:
            path = Path.home() / ".config" / "freeflow"

    try:
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "freeflow_config"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_history_file() -> Path:
    """Return path to history.json in configuration directory."""
    return get_config_dir() / "history.json"


def get_cache_dir() -> Path:
    """
    Return platform-standard cache directory:
    - Windows: %LOCALAPPDATA%/FreeFlow/cache
    - macOS: ~/Library/Caches/FreeFlow
    - Linux: $XDG_CACHE_HOME/freeflow or ~/.cache/freeflow
    """
    if is_windows():
        local = os.environ.get("LOCALAPPDATA")
        if local:
            path = Path(local) / "FreeFlow" / "cache"
        else:
            path = Path.home() / "AppData" / "Local" / "FreeFlow" / "cache"
    elif is_macos():
        path = Path.home() / "Library" / "Caches" / "FreeFlow"
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
        path = (Path(xdg_cache) / "freeflow") if xdg_cache else (Path.home() / ".cache" / "freeflow")
    try:
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "freeflow_cache"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_data_dir() -> Path:
    """
    Return per-user application data directory for optional engines:
    - Windows: %LOCALAPPDATA%/FreeFlow
    - macOS: ~/Library/Application Support/FreeFlow
    - Linux: ~/.local/share/freeflow
    """
    if is_windows():
        local = os.environ.get("LOCALAPPDATA")
        if local:
            path = Path(local) / "FreeFlow"
        else:
            path = Path.home() / "AppData" / "Local" / "FreeFlow"
    elif is_macos():
        path = Path.home() / "Library" / "Application Support" / "FreeFlow"
    else:
        # Keep the released Linux path exactly as before.
        path = Path.home() / ".local" / "share" / "freeflow"
    try:
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "freeflow_data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_log_file() -> Path:
    """Return the log file path used by the app and the tray log viewer."""
    return Path(tempfile.gettempdir()) / "freeflow.log"


def get_display_name() -> str:
    """Return a human-readable platform name."""
    if is_windows():
        return "Windows"
    if is_macos():
        return "macOS"
    return "Linux"


def find_ffmpeg() -> Optional[str]:
    """Return the ffmpeg executable path, or None when it is not available.

    Checks PATH first, then the common install and bundled locations for each
    platform. FreeFlow works without ffmpeg; it falls back to WAV uploads.
    """
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = []
    try:
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
            candidates.extend([base / "ffmpeg.exe", base / "ffmpeg", base / "bin" / "ffmpeg"])
        if is_windows():
            local = os.environ.get("LOCALAPPDATA")
            if local:
                candidates.append(Path(local) / "FreeFlow" / "ffmpeg" / "bin" / "ffmpeg.exe")
            candidates.extend([
                Path("C:/ffmpeg/bin/ffmpeg.exe"),
                Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
            ])
        elif is_macos():
            candidates.extend([
                Path("/opt/homebrew/bin/ffmpeg"),
                Path("/usr/local/bin/ffmpeg"),
                Path.home() / "Library" / "Application Support" / "FreeFlow" / "ffmpeg" / "ffmpeg",
            ])
    except Exception:
        pass
    for candidate in candidates:
        try:
            if candidate.is_file() and os.access(str(candidate), os.X_OK):
                return str(candidate)
        except Exception:
            continue
    return None


def get_audio_temp_path() -> str:
    """Return safe cross-platform temporary WAV audio buffer path."""
    return str(Path(tempfile.gettempdir()) / "freeflow_audio.wav")


def get_recovery_audio_path() -> Path:
    """Return persistent cross-platform path to temporary audio recovery buffer."""
    try:
        cache_dir = get_config_dir() / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / "recovery_recording.wav"
    except Exception:
        fallback_cache = Path(tempfile.gettempdir()) / "freeflow_cache"
        fallback_cache.mkdir(parents=True, exist_ok=True)
        return fallback_cache / "recovery_recording.wav"

