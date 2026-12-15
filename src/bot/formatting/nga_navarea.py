"""NGA NAVAREA IV (Gulf and Caribbean) warning messages."""

from __future__ import annotations

import html

from src.bot.formatting._common import TAG_COMMON, hashtag_line
from src.bot.formatting._maritime import fit_quote, strip_coordinates
from src.bot.formatting.uscg_bnm import format_bnm_window

_TAGS_NAVAREA = (TAG_COMMON, "#NAVAREA", "#Starship")

# NGA's page of the navigational warnings in force.
_NGA_URL = "https://msi.nga.mil/NavWarnings"

# At most this many windows are listed.
_WINDOW_LIMIT = 8


def _field(item: dict, key: str) -> str:
    return str(item.get(key) or "").strip()


def format_nga_navarea_warning(item: dict) -> str:
    """Format a NAVAREA IV rocket-launch warning into a Russian HTML string.

    Sent as the caption of its area map: the warning number, its regions, the
    UTC windows, and the warning's own text without its region lines and
    coordinate lists, shortened to fit the 1024-character caption limit.
    NAVAREA IV warnings don't name the vehicle; unless the text says Starship
    (``starship``), the post says the area is only likely Starship's and
    why. All source-supplied text is passed through ``html.escape``.
    """
    parts = ["<b>⚓ Навигационное предупреждение NAVAREA IV (NGA, США)</b>"]
    if item.get("starship"):
        parts.append("<b>Starship</b>")
    else:
        parts.append(
            "<b>Вероятно, Starship</b>\n"
            "<i>Предупреждение не называет аппарат: это зона опасности при запуске "
            "ракеты, начинающаяся у Starbase на побережье Техаса.</i>"
        )

    details = [f"<b>Номер:</b> {html.escape(_field(item, 'warning_id'))}"]
    regions = [str(r).strip() for r in item.get("regions") or [] if str(r).strip()]
    if regions:
        details.append(f"<b>Районы:</b> {html.escape(', '.join(regions))}")
    parts.append("\n".join(details))

    windows = [w for w in item.get("windows") or [] if len(w) == 2]
    if windows:
        lines = ["<b>Окна опасности (UTC):</b>"]
        lines += [f"• {html.escape(format_bnm_window(*w))}" for w in windows[:_WINDOW_LIMIT]]
        if len(windows) > _WINDOW_LIMIT:
            lines.append(f"… и ещё {len(windows) - _WINDOW_LIMIT}")
        parts.append("\n".join(lines))

    # The region lines open the text and are already listed above.
    text_lines = _field(item, "text").splitlines()
    body = "\n".join(text_lines[len(regions):]) if regions else "\n".join(text_lines)

    after = [
        f'<a href="{_NGA_URL}">Предупреждения NGA</a>',
        hashtag_line(*_TAGS_NAVAREA),
    ]
    return fit_quote(parts, strip_coordinates(body), after)
