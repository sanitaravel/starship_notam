"""Starbase road-delay and beach-closure alerts."""

from __future__ import annotations

import html

from src.bot.formatting._common import (
    TAG_COMMON,
    coerce_json,
    fmt_utc,
    hashtag_line,
    labelled,
)


_TAGS_ROAD = (TAG_COMMON, "#Дорога", "#Перекрытие")
_TAGS_BEACH = (TAG_COMMON, "#Пляж", "#Перекрытие")


# Translation table for Starbase place names (used by road alert formatting).
DEST_TRANSLATION = {
    "Production": "Starfactory",
    "Pad": "Пусковые площадки",
    "Masseys": "Мэссис",
    "Huddleston": "Хаддлстон",
    "Port": "Порт",
}


def translate_place(name: str) -> str:
    """Translate a Starbase place name to its display label."""
    if not name:
        return "Неизвестно"
    return DEST_TRANSLATION.get(name, name)


def format_road_alert(alert: dict) -> str:
    """Format a road-delay alert dict into an HTML message string."""

    origin = translate_place(alert.get("origin"))
    destination = translate_place(alert.get("destination"))

    parts = []
    parts.append("<b>🚧 Ограничение движения</b>")
    parts.append(f"<b>Маршрут:</b> {html.escape(origin)} → {html.escape(destination)}")

    if alert.get("start_utc") and alert.get("end_utc"):
        parts.append(
            f"<b>Время:</b> {html.escape(fmt_utc(alert['start_utc']))} – {html.escape(fmt_utc(alert['end_utc']))}"
        )
    elif alert.get("raw_date"):
        parts.append(f"<b>Время:</b> {html.escape(str(alert['raw_date']))}")

    parts.append(hashtag_line(*_TAGS_ROAD))

    return "\n\n".join(parts)


def format_beach_alert(alert: dict) -> str:
    """Format a beach-closure alert dict into an HTML message string."""

    def period_text(period: dict) -> str:
        start_utc = period.get("start_utc")
        end_utc = period.get("end_utc")
        if start_utc and end_utc:
            return f"{fmt_utc(start_utc)} – {fmt_utc(end_utc)}"

        raw_date = period.get("raw_date")
        return html.escape(str(raw_date)) if raw_date else ""

    periods = coerce_json(alert.get("periods_json"), [])

    if not periods:
        periods = [{key: alert.get(key) for key in ("start_utc", "end_utc", "raw_date")}]

    # A period of several days is stored as one entry per day, all with the
    # label of the period; the first closed period is the primary one.
    closed = [p for p in periods if not p.get("revoked")]
    primary = [
        p for i, p in enumerate(closed)
        if i == 0 or (p.get("label") and p["label"] == closed[0].get("label"))
    ]
    groups = [
        ("Основной период", primary),
        ("Запасной период", [p for p in closed if p not in primary]),
        ("Перекрытие отменено", [p for p in periods if p.get("revoked")]),
    ]

    parts = []
    parts.append("<b>🏖️ Перекрытие пляжа</b>")

    for label, group in groups:
        lines = [text for text in map(period_text, group) if text]
        if lines:
            parts.append(labelled(label, lines))

    parts.append(hashtag_line(*_TAGS_BEACH))

    return "\n\n".join(parts)
