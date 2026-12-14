"""USCG Local Notice to Mariners messages."""

from __future__ import annotations

import html
from datetime import datetime

from src.bot.formatting._common import TAG_COMMON, hashtag_line
from src.bot.formatting._maritime import fit_quote, strip_coordinates
from src.bot.formatting.uscg_bnm import format_bnm_window

_TAGS_LNM = (TAG_COMMON, "#LNM", "#Starship")

# NAVCEN MSI map, where every item in force is shown.
_MSI_MAP_URL = "https://www.navcen.uscg.gov/msi"

# Coast Guard districts by number (renamed in 2025).
_DISTRICTS = {
    "7": "Southeast",
    "8": "Heartland",
    "11": "Southwest",
    "14": "Oceania",
}

_SUB_CATEGORIES = {
    "HAZARDOUS WARNING AREA": "опасная зона",
    "SAFETY ZONE": "зона безопасности",
}

# At most this many windows are listed.
_WINDOW_LIMIT = 6


def _field(item: dict, key: str) -> str:
    return str(item.get(key) or "").strip()


def _date(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d.%m.%Y")
    except ValueError:
        return value


def _district(number: str) -> str:
    if not number:
        return ""
    name = _DISTRICTS.get(number)
    return f"Округ {number} ({name})" if name else f"Округ {number}"


def format_uscg_lnm_notice(item: dict) -> str:
    """Format a Starship LNM item into a Russian HTML string.

    Sent as the caption of its area map: the flight, the LNM number(s), the
    waterway and district, the kind of area, the validity dates, the launch
    windows written in the item, and the item's own text without its
    coordinate lists, shortened to fit the 1024-character caption limit. An
    item that changed after it was first posted (``is_new`` False) gets an
    "updated" title. All site-supplied text is passed through ``html.escape``.
    """
    title = "⚓ Извещение мореплавателям USCG (LNM)"
    if item.get("is_new") is False:
        title += " — обновлено"
    parts = [f"<b>{title}</b>"]
    flight = _field(item, "flight")
    if flight:
        parts.append(f"<b>Starship Flight {html.escape(flight)}</b>")

    uids = [str(u) for u in item.get("msi_uids") or []] or [
        _field(item, "notice_key").removeprefix("LNM ").strip()
    ]
    details = [f"<b>Номер:</b> LNM {html.escape(', '.join(u for u in uids if u))}"]
    waterway = _field(item, "waterway")
    district = _district(_field(item, "district"))
    if waterway or district:
        place = ", ".join(p for p in (waterway, district) if p)
        details.append(f"<b>Район:</b> {html.escape(place)}")
    sub_category = _field(item, "sub_category")
    if sub_category:
        kind = _SUB_CATEGORIES.get(sub_category.upper(), sub_category)
        details.append(f"<b>Тип:</b> {html.escape(kind)}")
    begin, end = _field(item, "begin_at"), _field(item, "end_at")
    if begin or end:
        span = " – ".join(_date(v) for v in (begin, end) if v)
        details.append(f"<b>Действует:</b> {html.escape(span)}")
    parts.append("\n".join(details))

    windows = [w for w in item.get("windows") or [] if len(w) == 2]
    if windows:
        lines = ["<b>Окна (UTC):</b>"]
        lines += [f"• {html.escape(format_bnm_window(*w))}" for w in windows[:_WINDOW_LIMIT]]
        if len(windows) > _WINDOW_LIMIT:
            lines.append(f"… и ещё {len(windows) - _WINDOW_LIMIT}")
        parts.append("\n".join(lines))

    after = [
        f'<a href="{_MSI_MAP_URL}">Карта NAVCEN MSI</a>',
        hashtag_line(*_TAGS_LNM, f"#Flight{flight}" if flight else ""),
    ]
    return fit_quote(parts, strip_coordinates(_field(item, "description")), after)
