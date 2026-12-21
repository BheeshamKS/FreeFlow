"""
FreeFlow Groq -> local fallback decision.

One-line wiring in app.py (lead's job):
    if should_fall_back(error, self.config, self._local_ready()):
        # start LocalTranscriber(self.config.local_model, ...).transcribe(audio_path, ...)
        # and show the HUD fallback state ("Used offline model")
"""

from __future__ import annotations

from typing import Any, Optional

FALLBACK_KINDS = ("network", "auth", "too_large")

_TOO_LARGE_HINTS = (
    "too_large", "too large", "file_too_large", "payload too large",
    "413", "request entity too large", "exceeds", "size limit", "25 mb",
)
_AUTH_HINTS = (
    "auth", "401", "403", "api key", "api_key", "unauthorized", "forbidden",
    "invalid_api_key", "permission",
)
_NETWORK_HINTS = (
    "network", "connection", "connect", "timeout", "timed out", "dns",
    "name or service", "unreachable", "offline", "proxy", "http",
)


def classify_error(error: Any) -> str:
    """Classify an error object or string as network, auth, too_large or other."""
    kind = getattr(error, "kind", None) or getattr(error, "category", None)
    if kind is not None:
        k = str(kind).strip().lower().replace("-", "_").replace(" ", "_")
        if "large" in k:
            return "too_large"
        if "auth" in k or "key" in k or "permission" in k:
            return "auth"
        if "network" in k or "connect" in k or "timeout" in k:
            return "network"
        if k in ("model_missing", "local_error", "unknown"):
            return "other"

    text = error if isinstance(error, str) else str(error or "")
    low = text.lower()
    if any(hint in low for hint in _TOO_LARGE_HINTS):
        return "too_large"
    if any(hint in low for hint in _AUTH_HINTS):
        return "auth"
    if any(hint in low for hint in _NETWORK_HINTS):
        return "network"
    return "other"


def should_fall_back(
    error: Any,
    config: Optional[Any],
    local_ready: bool,
) -> bool:
    """
    True when Groq failed with a network, auth or too_large error, the
    fallback setting is enabled, and a local model is ready.
    """
    if not local_ready:
        return False
    if config is None:
        return False
    if not bool(getattr(config, "fallback_enabled", True)):
        return False
    return classify_error(error) in FALLBACK_KINDS
