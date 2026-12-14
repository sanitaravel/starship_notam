"""Helpers shared by the maritime-warning formatters (USCG LNM, NAVAREA X).

Both quote the warning's own text. Its coordinate lists are already drawn on
the map card, so they are cut out of the quote, and the quote is shortened
until the whole caption fits Telegram's 1024-character photo caption limit.
"""

from __future__ import annotations

import html
import re

CAPTION_LIMIT = 1024

# One vertex: "25-12-00N 092-58-00W", "09-09N 153-46E", "24-57.39S 070-55.71E",
# "A. 13-16.00S 091-31.00E", "025-58-00N/097-13-00W".
_VERTEX = (
    r"(?:\b[A-Z]\.\s+)?\d{1,3}-\d{2}(?:-\d{2}(?:\.\d+)?|\.\d+)?\s*`?\s*[NS]"
    r"[\s,/]*\d{1,3}-\d{2}(?:-\d{2}(?:\.\d+)?|\.\d+)?\s*`?\s*[EW]"
)
# A run of vertices with their separators ("," / "and" / line breaks).
_VERTICES = re.compile(
    rf"{_VERTEX}(?:[\s,;]*(?:\bAND\b|\bTO\b)?[\s,;]*{_VERTEX})*[ \t,;]*",
    re.IGNORECASE,
)


def strip_coordinates(text: str) -> str:
    """Replace each run of vertices in *text* with "…" and tidy the blank lines."""
    text = _VERTICES.sub("…", text or "")
    lines = [line.strip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line in ("", "…") and out and out[-1] in ("", "…"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def fit_quote(before: list[str], quote: str, after: list[str]) -> str:
    """Join *before*, the escaped *quote* in a ``<blockquote>`` and *after*.

    The blocks are separated by blank lines. The quote is shortened (ending in
    "…") until the whole text fits :data:`CAPTION_LIMIT`, and dropped when not
    even a few words fit. *quote* is plain text; the other blocks are HTML.
    """
    def build(q: str) -> str:
        middle = [f"<blockquote>{html.escape(q)}</blockquote>"] if q else []
        return "\n\n".join([*before, *middle, *after])

    quote = (quote or "").strip()
    text = build(quote)
    if len(text) <= CAPTION_LIMIT:
        return text
    overflow = len(text) - CAPTION_LIMIT
    cut = len(quote) - overflow - 1
    while cut > 40:
        candidate = quote[:cut].rstrip() + "…"
        text = build(candidate)
        if len(text) <= CAPTION_LIMIT:
            return text
        cut -= max(1, len(text) - CAPTION_LIMIT)
    return build("")
