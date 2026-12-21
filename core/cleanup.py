"""
FreeFlow Light Text Cleanup
Pure, dependency-free cleanup for dictation output: removes filler words
("um" / "uh") and fixes basic sentence capitalization.
"""

from __future__ import annotations

import re

# Filler word boundaries treat letters, digits, underscores and hyphens as word
# characters so "umbrella" and "uh-huh" are never touched.
_B = r"(?<![\w-])(?:um|uh)(?![\w-])"


def _remove_fillers(text: str) -> str:
    # Parenthetical filler: "I was, um, thinking" -> "I was thinking"
    text = re.sub(r"(?i),\s*" + _B + r"\s*,", "", text)
    # Sentence-start filler with comma: "Um, hello" / "Hi. Uh, hello"
    text = re.sub(r"(?i)(^|[.!?]\s+)" + _B + r"\s*,\s*", r"\1", text)
    # Trailing filler before end or terminal punctuation: "hello, um." -> "hello."
    text = re.sub(r"(?i),?\s*" + _B + r"(?=\s*(?:[.!?]|$))", "", text)
    # Filler followed by a comma: "um, hello" / "hello um, world"
    text = re.sub(r"(?i)" + _B + r"\s*,\s*", "", text)
    # Remaining standalone filler words
    text = re.sub(r"(?i)" + _B, "", text)
    return text


def _tidy_punctuation(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    # No space before punctuation
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    # Drop duplicated commas and commas before terminal punctuation
    text = re.sub(r",\s*(?=[,.!?;:])", "", text)
    text = re.sub(r"([.!?;:])\s*,", r"\1", text)
    # Leading punctuation left behind by a removed filler
    text = re.sub(r"^[\s,;:.!?]+", "", text)
    return text.strip()


def _fix_capitalization(text: str) -> str:
    # Pronoun "i" and contractions ("i'm", "i've", "i'll", "i'd"), skip "i.e."
    text = re.sub(
        r"(?<![A-Za-z])i(?=(?:['\u2019](?:m|ve|ll|d))?\b)(?!\.\w)",
        "I",
        text,
    )
    # First letter of the text (allowing leading quotes/brackets)
    text = re.sub(
        r"^([^A-Za-z]*)([a-z])",
        lambda m: m.group(1) + m.group(2).upper(),
        text,
    )
    # First letter after a sentence terminator
    text = re.sub(
        r"([.!?]\s+)([a-z])",
        lambda m: m.group(1) + m.group(2).upper(),
        text,
    )
    return text


def clean_text(text: str) -> str:
    """Remove "um"/"uh" fillers and fix basic sentence capitalization."""
    if not text or not text.strip():
        return ""

    cleaned = _remove_fillers(text)
    cleaned = _tidy_punctuation(cleaned)
    if not cleaned:
        return ""
    cleaned = _fix_capitalization(cleaned)
    return cleaned
