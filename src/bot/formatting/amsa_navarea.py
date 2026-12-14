"""AMSA NAVAREA X (Indian Ocean) warning messages."""

from __future__ import annotations

import html

from src.bot.formatting._common import TAG_COMMON, hashtag_line
from src.bot.formatting._maritime import fit_quote, strip_coordinates
from src.bot.formatting.uscg_bnm import format_bnm_window

_TAGS_NAVAREA = (TAG_COMMON, "#NAVAREA", "#Starship")

# The AMSA page listing every NAVAREA X warning in force.
_AMSA_URL = "https://www.operations.amsa.gov.au/AMSA.Web.MSIPublication/Home"

# At most this many windows are listed.
_WINDOW_LIMIT = 8


def _field(item: dict, key: str) -> str:
    return str(item.get(key) or "").strip()


def format_amsa_navarea_warning(item: dict) -> str:
    """Format a NAVAREA X space-debris warning into a Russian HTML string.

    Sent as the caption of its area map: the warning number, the chart, the
    UTC windows, and the warning's own text without its coordinate lists,
    shortened to fit the 1024-character caption limit. NAVAREA X warnings
    rarely name the vehicle; unless the text says Starship (``starship``),
    the post says the area is only likely Starship's and why. All
    site-supplied text is passed through ``html.escape``.
    """
    parts = ["<b>⚓ Навигационное предупреждение NAVAREA X (Австралия)</b>"]
    if item.get("starship"):
        parts.append("<b>Starship</b>")
    else:
        parts.append(
            "<b>Вероятно, Starship</b>\n"
            "<i>Предупреждение не называет аппарат: это зона падения обломков "
            "при входе в атмосферу у района приводнения Starship в Индийском океане.</i>"
        )

    details = [f"<b>Номер:</b> {html.escape(_field(item, 'warning_id'))} (JRCC Australia)"]
    chart = _field(item, "chart")
    if chart:
        details.append(f"<b>Карта:</b> {html.escape(chart)}")
    parts.append("\n".join(details))

    windows = [w for w in item.get("windows") or [] if len(w) == 2]
    if windows:
        lines = ["<b>Окна опасности (UTC):</b>"]
        lines += [f"• {html.escape(format_bnm_window(*w))}" for w in windows[:_WINDOW_LIMIT]]
        if len(windows) > _WINDOW_LIMIT:
            lines.append(f"… и ещё {len(windows) - _WINDOW_LIMIT}")
        parts.append("\n".join(lines))

    after = [
        f'<a href="{_AMSA_URL}">Предупреждения NAVAREA X</a>',
        hashtag_line(*_TAGS_NAVAREA),
    ]
    return fit_quote(parts, strip_coordinates(_field(item, "text")), after)
