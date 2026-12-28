"""Tests for USACE event formatting, posting and prefill."""

from __future__ import annotations

import re
from datetime import date

import pytest

import prefill_usace
from src.bot.formatting import format_usace_event, format_usace_introduction
from src.bot.orchestrator import posting, usace
from src.bot.orchestrator.introductions import post_introduction
from src.core import config
from src.data import source_introductions, usace_events
from src.parsers.usace_parser import ORM_PAGE_URL


def _event(file="MVN-2026-00521", kind="notice", day="2026-12-28", **extra):
    regions = {"SWG": "texas", "MVN": "louisiana", "SAJ": "florida"}
    return {
        "event_key": f"{file}:{kind}:{day}",
        "file_number": file,
        "kind": kind,
        "event_date": day,
        "region": regions.get(file[:3], ""),
        "project_name": f"SpaceX {file}",
        "description": "",
        "place": "",
        "applicant_company": "",
        "permit_type": "",
        "comments_end": "",
        "document_url": "",
        "page_url": "https://example.test/notice",
        "latitude": None,
        "longitude": None,
        "notice_id": "",
        **extra,
    }


LOUISIANA = _event(
    project_name="SpaceX, Southwest Louisiana Infrastructure Improvement Project- Vermilion",
    description="Construct, operate, and maintain a moderate-draft Gulf wharf.",
    place="Vermilion Parish, LA",
    applicant_company="Space Exploration Technologies Corp.",
    comments_end="2027-01-27",
    document_url="https://example.test/pn.pdf",
    latitude=29.54568,
    longitude=-92.30988,
)


def _visible(text):
    return re.sub(r"<[^>]+>", "", text)


def test_format_notice():
    assert format_usace_event(LOUISIANA) == (
        "<b>🏗 Инженерный корпус армии США: новое уведомление</b>\n\n"
        "<b>SpaceX, Southwest Louisiana Infrastructure Improvement Project- Vermilion</b>\n\n"
        "Construct, operate, and maintain a moderate-draft Gulf wharf.\n\n"
        "<b>Дело:</b> MVN-2026-00521\n"
        "<b>Место:</b> Vermilion Parish, LA\n"
        "<b>Заявитель:</b> Space Exploration Technologies Corp.\n"
        "<b>Опубликовано:</b> 28.12.2026\n"
        "<b>Комментарии до:</b> 27.01.2027\n\n"
        '<a href="https://example.test/pn.pdf">Документ (PDF)</a> | '
        '<a href="https://example.test/notice">Открыть уведомление</a> | '
        '<a href="https://www.google.com/maps?q=29.54568,-92.30988">На карте</a>\n\n'
        "#SpaceUpdates #USACE #Louisiana"
    )


def test_format_permit():
    text = _visible(
        format_usace_event(
            _event("SAJ-2024-02307", "permit", "2026-08-21",
                   permit_type="Standard Permit", page_url=ORM_PAGE_URL)
        )
    )

    assert text.startswith("✅ Инженерный корпус армии США: разрешение выдано\n")
    assert "Тип: Standard Permit\nВыдано: 21.08.2026\n" in text
    assert "База разрешений" in text
    assert text.endswith("#Florida")


def test_format_determination():
    text = _visible(format_usace_event(_event("SWG-2026-00287", "determination", "2026-07-02")))

    assert text.startswith(
        "📐 Инженерный корпус армии США: заключение о водно-болотных угодьях\n"
    )
    assert "Дата: 02.07.2026" in text
    assert text.endswith("#BocaChica")


def test_notice_from_the_permit_database_links_to_the_database():
    text = format_usace_event(_event(page_url=ORM_PAGE_URL))

    assert "База разрешений" in text and "Открыть уведомление" not in text


def test_missing_fields_leave_no_empty_lines():
    text = format_usace_event(
        {
            "event_key": "NWO-2026-00001:notice:2026-12-28",
            "file_number": "NWO-2026-00001",
            "kind": "notice",
            "event_date": "2026-12-28",
        }
    )

    assert text == (
        "<b>🏗 Инженерный корпус армии США: новое уведомление</b>\n\n"
        "<b>Дело:</b> NWO-2026-00001\n"
        "<b>Опубликовано:</b> 28.12.2026\n\n"
        "#SpaceUpdates #USACE"
    )


def test_long_text_is_trimmed_then_escaped():
    text = format_usace_event(_event(description="&" * 10_000))

    assert "&amp;" * 599 + "…" in text
    assert "&amp;" * 600 not in text
    assert len(text) <= 4096


def test_introduction_groups_files():
    text = _visible(
        format_usace_introduction(
            [
                _event("SAJ-2024-02307", "permit", "2026-08-21"),
                _event("SWG-2012-00381", "notice", "2025-08-27"),
                _event("SWG-2012-00381", "permit", "2026-01-30"),
            ]
        )
    )

    assert "Уже известно: 2 дела" in text
    assert text.index("Техас (1)") < text.index("Флорида (1)")
    assert text.count("SWG-2012-00381 ") == 1
    assert "• SWG-2012-00381 SpaceX SWG-2012-00381: разрешение выдано, 30.01.2026" in text
    assert "Луизиана" not in text
    assert text.endswith("#SpaceUpdates #USACE #НовыйИсточник")


def test_introduction_states():
    text = format_usace_introduction(
        [
            _event("SWG-2026-00492", "notice", "2026-09-10"),
            _event("SWG-2012-00381", "permit", "2026-01-30"),
            _event("SWG-2026-00287", "determination", "2026-07-02"),
        ]
    )

    states = re.findall(r": ([^:\n]+, \d\d\.\d\d\.\d{4})", text)
    assert states == [  # newest first
        "уведомление, 10.09.2026",
        "заключение, 02.07.2026",
        "разрешение выдано, 30.01.2026",
    ]


@pytest.mark.parametrize(
    "count, words",
    [(1, "1 дело"), (2, "2 дела"), (5, "5 дел"), (11, "11 дел"), (21, "21 дело")],
)
def test_introduction_counts(count, words):
    events = [_event(f"SWG-2026-{n:05}") for n in range(count)]

    assert f"</b> {words}\n" in format_usace_introduction(events)


def test_introduction_fits_one_message():
    events = [
        _event(f"SWG-2026-{n:05}", project_name="x" * 300, day=f"2026-{n // 28 + 1:02}-{n % 28 + 1:02}")
        for n in range(60)
    ]

    text = format_usace_introduction(events)

    assert len(text) <= 4096
    assert text.count("•") == 20
    assert "…и ещё 40\n" in text
    assert "SWG-2026-00059" in text and "SWG-2026-00039" not in text


def test_introduction_without_events():
    assert "Уже известно" not in format_usace_introduction([])


TODAY = date(2026, 12, 29)


class Sources:
    """What each stubbed USACE source answers; None is a failed fetch."""

    def __init__(self):
        self.rrs, self.swg, self.mvn, self.orm = [], [], [], []
        self.documents = ["https://example.test/rrs.pdf"]
        self.lookups = []


@pytest.fixture
def env(initialized_db, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", initialized_db)
    monkeypatch.setattr(posting, "_SEND_PAUSE_SECONDS", 0)
    monkeypatch.setattr(usace, "_PREFILL_RETRY_SECONDS", 0)
    monkeypatch.setattr(usace, "_today", lambda: TODAY)
    sent = []

    async def fake_send(chat_id, text):
        sent.append(text)
        return len(sent)

    monkeypatch.setattr(posting, "send_message", fake_send)

    sources = Sources()
    monkeypatch.setattr(usace.usace_rrs_fetcher, "fetch", lambda: sources.rrs)
    monkeypatch.setattr(usace.usace_feed_fetchers[0], "fetch", lambda: sources.swg)
    monkeypatch.setattr(usace.usace_feed_fetchers[1], "fetch", lambda: sources.mvn)
    monkeypatch.setattr(usace.usace_orm_fetcher, "fetch", lambda: sources.orm)

    class Documents:
        def __init__(self, notice_id):
            sources.lookups.append(notice_id)

        def fetch(self):
            return sources.documents

    monkeypatch.setattr(usace, "UsaceNoticeDocuments", Documents)
    return sources, sent


RRS_NOTICE = {**LOUISIANA, "document_url": "", "notice_id": "13585319"}


async def test_notice_in_all_sources_is_posted_once(env):
    sources, sent = env
    sources.rrs = [RRS_NOTICE]
    sources.mvn = [_event(day="2026-12-29")]
    sources.orm = [_event(day="2026-12-27", page_url=ORM_PAGE_URL)]

    await usace.process_usace_notices(["chat"])
    await usace.process_usace_permits(["chat"])

    (text,) = sent
    assert "27.01.2027" in text and "https://example.test/rrs.pdf" in text


async def test_feed_notice_is_not_reposted_when_rrs_follows(env):
    sources, sent = env
    sources.mvn = [_event()]
    await usace.process_usace_notices(["chat"])

    sources.rrs = [RRS_NOTICE]
    await usace.process_usace_notices(["chat"])

    assert len(sent) == 1


async def test_later_notice_on_the_same_file_is_posted(env):
    sources, sent = env
    sources.orm = [
        _event("SWG-2012-00381", day="2026-12-20"),
        _event("SWG-2012-00381", day="2026-10-10"),
    ]

    await usace.process_usace_permits(["chat"])

    assert ["10.10.2026" in sent[0], "20.12.2026" in sent[1]] == [True, True]
    assert len(sent) == 2


async def test_feeds_work_when_rrs_is_down(env):
    sources, sent = env
    sources.rrs = None
    sources.swg = None
    sources.mvn = [_event()]

    await usace.process_usace_notices(["chat"])

    assert len(sent) == 1


async def test_failed_pdf_lookup_does_not_block_or_repeat(env):
    sources, sent = env
    sources.rrs = [RRS_NOTICE]
    sources.documents = None
    await usace.process_usace_notices(["chat"])

    sources.documents = ["https://example.test/rrs.pdf"]
    await usace.process_usace_notices(["chat"])

    (text,) = sent
    assert "Документ (PDF)" not in text


async def test_pdf_is_looked_up_only_for_new_notices(env):
    sources, _ = env
    sources.rrs = [RRS_NOTICE]

    await usace.process_usace_notices(["chat"])
    await usace.process_usace_notices(["chat"])

    assert sources.lookups == ["13585319"]


async def test_one_bad_event_does_not_block_the_others(env):
    sources, sent = env
    sources.swg = [_event("SWG-2026-00001", day="not a date")]
    sources.mvn = [_event()]

    await usace.process_usace_notices(["chat"])

    assert len(sent) == 1


def _pending():
    return [row["file_number"] for row in usace_events.needing_post()]


async def _run_notices():
    await post_introduction("usace", ["chat"])
    await usace.process_usace_notices(["chat"])


def test_prefill_keeps_open_notices_pending(env):
    sources, _ = env
    closed = _event("SAJ-2026-02850", day="2026-12-08", comments_end="2026-12-28")
    sources.rrs = [RRS_NOTICE, closed]
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-08-21")]

    assert usace.prefill_usace_events(TODAY) == 2

    (row,) = usace_events.needing_post()
    assert row["file_number"] == "MVN-2026-00521"
    assert row["document_url"] == "https://example.test/rrs.pdf"


def test_open_notice_stays_pending_when_other_sources_have_it(env):
    sources, _ = env
    sources.rrs = [RRS_NOTICE]
    sources.mvn = [_event()]  # same key, no deadline
    sources.orm = [_event(day="2026-12-20")]

    assert usace.prefill_usace_events(TODAY) == 0
    assert _pending() == ["MVN-2026-00521"]


def test_notice_closing_today_is_still_open(env):
    sources, _ = env
    sources.rrs = [{**RRS_NOTICE, "comments_end": "2026-12-29"}]

    usace.prefill_usace_events(TODAY)

    assert _pending() == ["MVN-2026-00521"]


def test_notice_without_deadline_is_prefilled(env):
    sources, _ = env
    sources.mvn = [_event()]

    assert usace.prefill_usace_events(TODAY) == 1
    assert _pending() == []


async def test_introduction_comes_before_the_open_notice(env):
    sources, sent = env
    sources.rrs = [RRS_NOTICE]
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-08-21")]

    usace.prefill_usace_events(TODAY)
    await _run_notices()

    introduction, notice = sent
    assert "Новый источник" in introduction and "SAJ-2024-02307" in introduction
    assert "MVN-2026-00521" not in introduction
    assert "MVN-2026-00521" in notice


async def test_second_prefill_adds_no_introduction(env):
    sources, sent = env
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-08-21")]
    usace.prefill_usace_events(TODAY)
    await _run_notices()

    usace.prefill_usace_events(TODAY)
    await _run_notices()

    assert len(sent) == 1


@pytest.mark.parametrize("down", ["rrs", "swg", "mvn", "orm"])
def test_failed_fetch_marks_nothing(env, down):
    sources, _ = env
    sources.rrs = [RRS_NOTICE]
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-08-21")]
    setattr(sources, down, None)

    with pytest.raises(RuntimeError):
        usace.prefill_usace_events(TODAY)

    assert usace_events.count() == 0
    assert source_introductions.count() == 0


def test_fetch_is_tried_three_times(env, monkeypatch):
    answers = [None, None, [_event("SAJ-2024-02307", "permit", "2026-08-21")]]
    monkeypatch.setattr(usace.usace_orm_fetcher, "fetch", lambda: answers.pop(0))

    assert usace.prefill_usace_events(TODAY) == 1


async def test_script_if_empty(env):
    sources, sent = env
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-08-21")]
    assert prefill_usace.main(["--if-empty"]) == 0
    assert _pending() == []

    # The table now has rows, so a second run must not suppress this one.
    sources.swg = [_event("SWG-2026-00492", day="2026-12-10")]
    assert prefill_usace.main(["--if-empty"]) == 0
    await usace.process_usace_notices(["chat"])

    assert len(sent) == 1


@pytest.mark.parametrize("step", ["mark_many_posted", "save_introduction"])
async def test_interrupted_prefill_is_finished_by_the_next_start(env, monkeypatch, step):
    sources, sent = env
    sources.rrs = [RRS_NOTICE]
    sources.orm = [_event("SAJ-2024-02307", "permit", "2026-12-01")]

    def interrupted(*args):
        raise OSError("disk full")

    with monkeypatch.context() as broken:
        target = usace_events if step == "mark_many_posted" else usace
        broken.setattr(target, step, interrupted)
        assert prefill_usace.main(["--if-empty"]) == 1

    assert prefill_usace.main(["--if-empty"]) == 0
    await _run_notices()

    introduction, notice = sent
    assert "SAJ-2024-02307" in introduction
    assert "MVN-2026-00521" in notice


async def test_old_events_found_later_are_not_posted(env):
    """For example after a company or an applicant was added to the settings."""
    sources, sent = env
    sources.orm = [
        _event("SWG-2012-00381", "permit", "2014-09-30"),
        _event("SWG-2026-00001", "permit", "2026-09-29"),  # 91 days
        _event("SWG-2026-00002", "permit", "2026-09-30"),
    ]

    await usace.process_usace_permits(["chat"])

    (text,) = sent
    assert "SWG-2026-00002" in text
    assert _pending() == []


async def test_old_notice_still_open_is_posted(env):
    sources, sent = env
    sources.rrs = [{**RRS_NOTICE, "event_date": "2026-06-01"}]

    await usace.process_usace_notices(["chat"])

    assert len(sent) == 1


def test_script_reports_a_failed_fetch(env):
    sources, _ = env
    sources.rrs = None

    assert prefill_usace.main([]) == 1
