"""Output conversion for Roman Urdu / Hinglish.

Two methods only:

* ``"groq"``  - Groq API key is set: ask a Groq Llama model to convert the
  transcript, keeping English words in English.
* ``"rules"`` - No key, or the Groq call failed: deterministic rules from
  ``core.romanize.to_roman``.

The conversion never fails a dictation. Any error falls back to the rules.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional, Tuple

from core.romanize import DEFAULT_STYLE, normalize_style, to_roman

logger = logging.getLogger("FreeFlow.Convert")

STYLE_NATIVE = "native"
STYLE_ROMAN_URDU = "roman_urdu"
STYLE_HINGLISH = "hinglish"

LATIN_STYLES = (STYLE_ROMAN_URDU, STYLE_HINGLISH)

# Groq Llama models used for conversion, in fallback order.
CONVERSION_MODELS = (
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
)
DEFAULT_TIMEOUT_SECONDS = 8.0

# A groq_call takes (text, style, api_key) and returns the converted text.
GroqCall = Callable[[str, str, str], str]


def build_prompt(style: str) -> str:
    """Return the system prompt for the requested output style."""
    style = normalize_style(style)
    if style == STYLE_HINGLISH:
        target = "natural Hinglish"
    else:
        target = "natural Roman Urdu"
    return (
        f"Convert this text to {target}. "
        "Keep English words in English, and keep the meaning the same. "
        "Keep punctuation and numbers. "
        "Output only the converted text."
    )


def _config_value(config: Any, name: str, default: Any = "") -> Any:
    if config is None:
        return default
    if isinstance(config, dict):
        return config.get(name, default)
    return getattr(config, name, default)


def is_latin_style(style: Optional[str]) -> bool:
    """True when the output style needs Latin-script conversion."""
    return isinstance(style, str) and style.strip().lower() in LATIN_STYLES


def active_method(config: Any) -> str:
    """Return ``"groq"`` when a Groq API key is present, else ``"rules"``."""
    key = _config_value(config, "groq_api_key", "")
    if isinstance(key, str) and key.strip():
        return "groq"
    return "rules"


def transcription_language(style: Optional[str]) -> Optional[str]:
    """Whisper language for an output style.

    roman_urdu -> "ur", hinglish -> "hi". Other styles return None so the
    caller keeps its normal language setting.
    """
    if not isinstance(style, str):
        return None
    s = style.strip().lower()
    if s == STYLE_ROMAN_URDU:
        return "ur"
    if s == STYLE_HINGLISH:
        return "hi"
    return None


def _default_groq_call(text: str, style: str, api_key: str) -> str:
    """Convert text with a Groq Llama chat completion."""
    from groq import Groq  # Lazy import: rules path needs no dependency.

    client = Groq(api_key=api_key, timeout=DEFAULT_TIMEOUT_SECONDS)
    system_prompt = build_prompt(style)
    last_error: Optional[Exception] = None

    for model in CONVERSION_MODELS:
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                temperature=0.1,
                max_tokens=1500,
                timeout=DEFAULT_TIMEOUT_SECONDS,
            )
            content = completion.choices[0].message.content
            if content and content.strip():
                return content.strip()
            raise ValueError("Empty response from Groq")
        except Exception as exc:  # Try the next model, then give up.
            last_error = exc
            logger.warning("Groq conversion model '%s' failed: %s", model, exc)

    if last_error is not None:
        raise last_error
    raise RuntimeError("Groq conversion failed")


def convert_text(
    text: str,
    style: str,
    config: Any,
    groq_call: Optional[GroqCall] = None,
) -> Tuple[str, str]:
    """Convert ``text`` to Roman Urdu or Hinglish.

    Returns ``(converted, method)`` where method is ``"groq"`` or ``"rules"``.
    Native style, empty input and any Groq error return the rules result.
    """
    if not isinstance(text, str) or not text.strip():
        return (text if isinstance(text, str) else "", "rules")

    requested_style = normalize_style(style) if is_latin_style(style) else (style or "")
    if not is_latin_style(requested_style):
        # Native script (or no style): nothing to convert.
        return (text, "rules")

    if active_method(config) == "groq":
        caller = groq_call or _default_groq_call
        api_key = str(_config_value(config, "groq_api_key", "")).strip()
        try:
            converted = caller(text, requested_style, api_key)
            if isinstance(converted, str) and converted.strip():
                return (converted.strip(), "groq")
            logger.warning("Groq conversion returned empty text; using rules.")
        except Exception as exc:
            logger.warning("Groq conversion failed (%s); using rules.", exc)

    try:
        return (to_roman(text, requested_style), "rules")
    except Exception as exc:  # to_roman should never raise, keep dictation safe.
        logger.warning("Rule conversion failed (%s); keeping raw text.", exc)
        return (text, "rules")
