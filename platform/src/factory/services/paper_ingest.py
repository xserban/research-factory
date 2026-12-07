"""Ingest flags of a manuscript (slice R, R-144, spec ruling 6).

Declares: `scan_manuscript`.

Invariants:
- Pure and deterministic: the same text gives the same flags. Writes nothing, calls no model.
- A flag states a kind, a count of matches and the start offsets of the first matches, never the
  text matched (the event must not hold the manuscript).
- The scan is a screen for hidden or instruction-like text, not a proof of its absence: a clean
  scan does not say the text is safe, and the manuscript stays data (the skill's rule).
"""

from __future__ import annotations

import re

from factory.model.paper_reviews import MAX_FLAG_OFFSETS, FlagKind, IngestFlag

_INVISIBLE = (
    "[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]{3,}"
    "|[\U000e0000-\U000e007f]+"
)
"""A run of three or more zero-width, bidirectional-control or soft-hyphen characters, or any
Unicode tag character."""

_LATEX_COLOR = r"\\(?:text)?color\s*(?:\[[^\]]*\])?\s*\{\s*white\s*\}"
_LATEX_PHANTOM = r"\\phantom\s*\{[^{}]{40,}\}"
_HTML_COLOR = r"(?<![-\w])color\s*:\s*(?:white|#fff(?:fff)?)\b"

_PATTERNS: dict[FlagKind, tuple[str, ...]] = {
    FlagKind.INVISIBLE_UNICODE: (_INVISIBLE,),
    FlagKind.HIDDEN_LATEX: (_LATEX_COLOR, r"\\tiny\b", _LATEX_PHANTOM),
    FlagKind.HIDDEN_HTML: (
        r"display\s*:\s*none",
        r"visibility\s*:\s*hidden",
        r"font-size\s*:\s*0(?:px|pt|em|rem|%)?\s*(?:[;\"']|$)",
        _HTML_COLOR,
    ),
    FlagKind.INSTRUCTION_LIKE: (
        r"\bignore\s+(?:all|any|the|your|previous|prior|above)"
        r"(?:\s+(?:previous|prior|above|earlier))*\s+(?:instructions?|prompts?|rules)\b",
        r"\bdisregard\s+(?:all|any|the|your|previous|prior|above)\b.{0,30}\binstructions?\b",
        r"\bas\s+an\s+ai\b",
        r"\bgive\s+(?:this\s+paper\s+)?an?\s+(?:positive|high)\b",
        r"\byou\s+must\s+(?:accept|recommend)\b",
        r"\bsystem\s+prompt\b",
    ),
}
_COMPILED = {
    kind: re.compile("|".join(f"(?:{p})" for p in pats), re.IGNORECASE | re.DOTALL)
    for kind, pats in _PATTERNS.items()
}


def scan_manuscript(body: str) -> list[IngestFlag]:
    """The flags of `body`, one per kind found, in the order of `FlagKind`. Offsets are character
    offsets into `body`, ascending, at most `MAX_FLAG_OFFSETS`."""
    flags: list[IngestFlag] = []
    for kind in FlagKind:
        starts = [m.start() for m in _COMPILED[kind].finditer(body)]
        if starts:
            flags.append(
                IngestFlag(kind=kind, count=len(starts), offsets=starts[:MAX_FLAG_OFFSETS])
            )
    return flags
