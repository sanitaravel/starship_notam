"""US Army Corps of Engineers (USACE) notices, permits and determinations."""

from __future__ import annotations

import html
from datetime import date

from src.bot.formatting._common import TAG_COMMON, hashtag_line
from src.bot.formatting.source_introduction import format_source_introduction
from src.parsers.usace_parser import ORM_PAGE_URL

_TAG_USACE = "#USACE"
_REGION_TAGS = {"texas": "#BocaChica", "louisiana": "#Louisiana", "florida": "#Florida"}

# Event kind -> (icon, headline, label of its date, state in the introduction).
_KINDS = {
    "notice": ("🏗", "новое уведомление", "Опубликовано", "уведомление"),
    "permit": ("✅", "разрешение выдано", "Выдано", "разрешение выдано"),
    "determination": (
        "📐", "заключение о водно-болотных угодьях", "Дата", "заключение"
    ),
}

# Source characters kept, before escaping.
_NAME_LIMIT = 200
_DESCRIPTION_LIMIT = 600

_INTRODUCTION = (
    "Корпус выдаёт разрешения на работы в водно-болотных угодьях и судоходных "
    "водах. Теперь бот публикует уведомления, разрешения и заключения по "
    "объектам SpaceX."
)
_INTRODUCTION_FILES = 20
_INTRODUCTION_NAME_LIMIT = 60
# In the order they are listed; "" is any other district.
_REGION_NAMES = {
    "texas": "Техас",
    "louisiana": "Луизиана",
    "florida": "Флорида",
    "": "Другие регионы",
}


def _trim(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _fmt_date(value: str) -> str:
    """``2026-08-14`` -> ``14.08.2026``; other text is kept."""
    try:
        return date.fromisoformat(value).strftime("%d.%m.%Y")
    except ValueError:
        return value


def _link(url: str, text: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{text}</a>'


def format_usace_event(item: dict) -> str:
    """Format a notice, issued permit or determination into Russian HTML.

    The Corps' own text stays in English, trimmed and passed through
    ``html.escape``. Lines without data are left out.
    """
    def _field(key: str) -> str:
        return str(item.get(key) or "").strip()

    icon, headline, date_label, _ = _KINDS[item["kind"]]
    parts = [f"<b>{icon} Инженерный корпус армии США: {headline}</b>"]

    if name := _field("project_name"):
        parts.append(f"<b>{html.escape(_trim(name, _NAME_LIMIT))}</b>")
    if description := _field("description"):
        parts.append(html.escape(_trim(description, _DESCRIPTION_LIMIT)))

    details = (
        ("Дело", _field("file_number")),
        ("Место", _field("place")),
        ("Заявитель", _field("applicant_company")),
        ("Тип", _field("permit_type")),
        (date_label, _fmt_date(_field("event_date"))),
        ("Комментарии до", _fmt_date(_field("comments_end"))),
    )
    parts.append(
        "\n".join(
            f"<b>{label}:</b> {html.escape(_trim(value, _NAME_LIMIT))}"
            for label, value in details
            if value
        )
    )

    links = []
    if document_url := _field("document_url"):
        links.append(_link(document_url, "Документ (PDF)"))
    if page_url := _field("page_url"):
        text = "База разрешений" if page_url == ORM_PAGE_URL else "Открыть уведомление"
        links.append(_link(page_url, text))
    latitude, longitude = item.get("latitude"), item.get("longitude")
    if latitude is not None and longitude is not None:
        links.append(
            _link(f"https://www.google.com/maps?q={latitude},{longitude}", "На карте")
        )
    if links:
        parts.append(" | ".join(links))

    parts.append(
        hashtag_line(TAG_COMMON, _TAG_USACE, _REGION_TAGS.get(_field("region"), ""))
    )
    return "\n\n".join(parts)


def _files_word(count: int) -> str:
    """Russian plural of "дело" for *count*."""
    if count % 10 == 1 and count % 100 != 11:
        return "дело"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "дела"
    return "дел"


def _file_line(event: dict) -> str:
    name = html.escape(_trim(event["project_name"] or "", _INTRODUCTION_NAME_LIMIT))
    label = f"<b>{event['file_number']}</b>" + (f" {name}" if name else "")
    state = _KINDS[event["kind"]][3]
    return f"• {label}: {state}, {_fmt_date(event['event_date'])}"


def format_usace_introduction(events: list[dict]) -> str:
    """Introduce the source, with one line per file already known.

    Each file is shown with its newest event, newest files first, grouped by
    region. A notice is only called a notice: most sources do not say whether
    its review has ended.
    """
    newest: dict[str, dict] = {}
    for event in sorted(events, key=lambda e: e["event_date"], reverse=True):
        newest.setdefault(event["file_number"], event)
    listed = list(newest.values())[:_INTRODUCTION_FILES]

    paragraphs = []
    if newest:
        paragraphs.append(
            f"<b>Уже известно:</b> {len(newest)} {_files_word(len(newest))}"
        )
    for region, region_name in _REGION_NAMES.items():
        total = sum(e["region"] == region for e in newest.values())
        lines = [_file_line(e) for e in listed if e["region"] == region]
        if lines:
            paragraphs.append("\n".join([f"<b>{region_name} ({total})</b>", *lines]))
    if len(newest) > len(listed):
        paragraphs.append(f"…и ещё {len(newest) - len(listed)}")

    return format_source_introduction(
        "Инженерный корпус армии США",
        _INTRODUCTION,
        "\n\n".join(paragraphs),
        ORM_PAGE_URL,
        "Открыть базу разрешений",
        _TAG_USACE,
    )
