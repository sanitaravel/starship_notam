"""Unit tests for :mod:`src.bot.formatting`.

These tests exercise the four public formatting functions with known input
dictionaries and assert on the produced HTML strings. They also verify
(Requirements 5.1 and 5.5) that the formatting module imports cleanly WITHOUT
the Telegram API (``python-telegram-bot`` / the ``telegram`` package) being
required or pulled in as a side effect of the import.

The formatting layer performs no network or database I/O, so no mocking or
fixtures beyond the plain input dicts are needed.
"""

from __future__ import annotations

import sys

import pytest

from src.bot import formatting


# ---------------------------------------------------------------------------
# Requirement 5.1 / 5.5 — module imports without the Telegram API
# ---------------------------------------------------------------------------
def test_formatting_imports_without_telegram_api():
    """Importing the formatting module must succeed on its own.

    A fresh import of ``src.bot.formatting`` must not fail and must
    expose the public formatting functions. This guards Requirement 5.1: the
    formatting module does not import the Telegram API.
    """
    import importlib

    module = importlib.import_module("src.bot.formatting")

    for name in (
        "build_notam_caption",
        "format_faa_activity",
        "format_road_alert",
        "format_beach_alert",
    ):
        assert hasattr(module, name), f"missing public function {name!r}"
        assert callable(getattr(module, name))


def test_formatting_does_not_pull_in_telegram_package():
    """Importing the formatting module must not import the ``telegram`` package.

    Re-import the module in isolation (after removing it and the ``telegram``
    package from ``sys.modules``) and assert the ``telegram`` package is not
    imported as a side effect. This protects the Bot_Layer decoupling required
    by Requirements 5.1 and 5.5.
    """
    import importlib

    saved = {
        name: mod
        for name, mod in list(sys.modules.items())
        if name == "telegram" or name.startswith("telegram.")
    }
    saved["src.bot.formatting"] = sys.modules.get(
        "src.bot.formatting"
    )

    try:
        for name in list(sys.modules):
            if (
                name == "telegram"
                or name.startswith("telegram.")
                or name == "src.bot.formatting"
            ):
                del sys.modules[name]

        importlib.import_module("src.bot.formatting")

        telegram_modules = [
            name
            for name in sys.modules
            if name == "telegram" or name.startswith("telegram.")
        ]
        assert telegram_modules == [], (
            "formatting import unexpectedly pulled in the Telegram API: "
            f"{telegram_modules}"
        )
    finally:
        # Restore whatever was there before so we don't disturb other tests.
        for name, mod in saved.items():
            if mod is not None:
                sys.modules[name] = mod
        importlib.import_module("src.bot.formatting")


# ---------------------------------------------------------------------------
# build_notam_caption
# ---------------------------------------------------------------------------
def test_build_notam_caption_full(sample_parsed_notam):
    """A fully populated parsed NOTAM produces a complete HTML caption."""
    caption = formatting.build_notam_caption("06_123", sample_parsed_notam)

    assert caption.startswith("<b>Новый NOTAM</b>")
    # underscores in the name are replaced with slashes
    assert "<b>Код NOTAM:</b> 06/123" in caption
    # both dates present -> arrow-separated date line, formatted dd.mm.YYYY
    assert "<b>Даты:</b>" in caption
    assert "08.07.2026" in caption
    assert "16.07.2026" in caption
    assert "→" in caption
    # details rendered as an expandable blockquote
    assert "Подробности:" in caption
    assert "<blockquote expandable>" in caption
    assert "STARSHIP SUPER HEAVY LAUNCH OPERATIONS." in caption
    # the details blockquote is closed before the trailing hashtag line
    assert "</blockquote>" in caption
    # hashtags close out the caption for channel search
    assert caption.rstrip().endswith("#SpaceUpdates #NOTAM #06123")


def test_build_notam_caption_replaces_underscores():
    """Stored-name underscores become slashes in the displayed NOTAM code."""
    caption = formatting.build_notam_caption("A1234_25", {})

    assert "<b>Код NOTAM:</b> A1234/25" in caption


def test_build_notam_caption_escapes_html_in_details():
    """Angle brackets and ampersands in the E field are HTML-escaped."""
    parsed = {"E": "DANGER <script> & AT&T"}
    caption = formatting.build_notam_caption("x", parsed)

    assert "&lt;script&gt;" in caption
    assert "&amp;" in caption
    # the raw unescaped tag must not appear inside the caption body
    assert "<script>" not in caption


def test_build_notam_caption_omits_dates_when_absent():
    """When B and C are missing, no dates line is emitted."""
    caption = formatting.build_notam_caption("x", {"E": "some details"})

    assert "<b>Даты:</b>" not in caption
    assert "Подробности:" in caption


def test_build_notam_caption_replaces_percent_zero_marker():
    """The ``%0`` line-break marker is replaced with a space."""
    caption = formatting.build_notam_caption("x", {"E": "LINE1%0LINE2"})

    assert "LINE1 LINE2" in caption
    assert "%0" not in caption


def test_build_notam_caption_truncates_to_1024_with_blockquote_close():
    """Very long captions are truncated to 1024 chars, keeping blockquote valid."""
    parsed = {"E": "X" * 5000}
    caption = formatting.build_notam_caption("x", parsed)

    assert len(caption) <= 1024
    # blockquote must still be closed after truncation
    assert "</blockquote>" in caption
    # the hashtag line survives truncation and closes the caption
    assert caption.rstrip().endswith("#SpaceUpdates #NOTAM #x")


# ---------------------------------------------------------------------------
# format_faa_activity
# ---------------------------------------------------------------------------
def test_format_faa_activity_full():
    """A FAA activity with both windows renders mission and both windows."""
    activity = {
        "mission": "Starship Flight Test",
        "primary_window": "06/24/26 0248Z-0531Z",
        "backup_window": "06/25/26 0300Z-0600Z",
    }
    msg = formatting.format_faa_activity(activity)

    assert "<b>FAA Planned Activity</b>" in msg
    assert "<b>Миссия:</b> Starship Flight Test" in msg
    assert "<b>Основное окно:</b>" in msg
    assert "<b>Запасное окно:</b>" in msg
    # date reformatted to dd.mm.YYYY and times as HH:MM with en-dash, no Z
    assert "24.06.2026 02:48–05:31 UTC" in msg
    assert "25.06.2026 03:00–06:00 UTC" in msg
    assert "Z" not in msg.replace("UTC", "")


def test_format_faa_activity_missing_mission_uses_default():
    """A missing mission falls back to the default label."""
    msg = formatting.format_faa_activity({})

    assert "<b>Миссия:</b> Unknown mission" in msg
    assert "<b>Основное окно:</b>" not in msg
    assert "<b>Запасное окно:</b>" not in msg


def test_format_faa_activity_primary_only():
    """Only a primary window renders the primary line and no backup line."""
    activity = {
        "mission": "Test",
        "primary_window": "06/24/26 0248Z-0531Z",
    }
    msg = formatting.format_faa_activity(activity)

    assert "<b>Основное окно:</b>" in msg
    assert "<b>Запасное окно:</b>" not in msg


# ---------------------------------------------------------------------------
# format_road_alert
# ---------------------------------------------------------------------------
def test_format_road_alert_full():
    """A road alert renders the translated route and formatted time window."""
    alert = {
        "origin": "Production",
        "destination": "Pad",
        "start_utc": "2026-06-25T04:59:00+00:00",
        "end_utc": "2026-06-25T10:00:00+00:00",
    }
    msg = formatting.format_road_alert(alert)

    assert "<b>🚧 Ограничение движения</b>" in msg
    # place names are translated via DEST_TRANSLATION
    assert "Starfactory" in msg
    assert "Пусковые площадки" in msg
    assert "→" in msg
    assert "<b>Время:</b>" in msg
    assert "25.06.2026 04:59 UTC" in msg
    assert "25.06.2026 10:00 UTC" in msg


def test_format_road_alert_untranslated_place_passthrough():
    """A place name not in the translation table is passed through as-is."""
    alert = {"origin": "SomewhereElse", "destination": "Port"}
    msg = formatting.format_road_alert(alert)

    assert "SomewhereElse" in msg
    assert "Порт" in msg


def test_format_road_alert_missing_places_uses_unknown_label():
    """Missing origin/destination fall back to the 'unknown' label."""
    msg = formatting.format_road_alert({})

    assert "Неизвестно" in msg
    # no time line without start/end
    assert "<b>Время:</b>" not in msg


def test_format_road_alert_handles_z_suffix_time():
    """A trailing ``Z`` on the ISO timestamps is accepted."""
    alert = {
        "origin": "Port",
        "destination": "Masseys",
        "start_utc": "2026-06-25T04:59:00Z",
        "end_utc": "2026-06-25T10:00:00Z",
    }
    msg = formatting.format_road_alert(alert)

    assert "25.06.2026 04:59 UTC" in msg
    assert "25.06.2026 10:00 UTC" in msg


# ---------------------------------------------------------------------------
# format_beach_alert
# ---------------------------------------------------------------------------
def test_format_beach_alert_with_periods_list():
    """A beach alert with a periods list renders primary and secondary periods."""
    alert = {
        "periods_json": [
            {
                "start_utc": "2026-07-08T18:00:00+00:00",
                "end_utc": "2026-07-09T04:00:00+00:00",
            },
            {
                "start_utc": "2026-07-09T18:00:00+00:00",
                "end_utc": "2026-07-10T04:00:00+00:00",
            },
        ]
    }
    msg = formatting.format_beach_alert(alert)

    assert "<b>🏖️ Перекрытие пляжа</b>" in msg
    assert "<b>Основной период:</b>" in msg
    assert "<b>Запасной период:</b>" in msg
    assert "08.07.2026 18:00 UTC" in msg
    assert "10.07.2026 04:00 UTC" in msg


def test_format_beach_alert_with_json_string_periods():
    """A periods_json provided as a JSON string is parsed and rendered."""
    alert = {
        "periods_json": (
            '[{"start_utc": "2026-07-08T18:00:00+00:00", '
            '"end_utc": "2026-07-09T04:00:00+00:00"}]'
        )
    }
    msg = formatting.format_beach_alert(alert)

    assert "<b>Основной период:</b>" in msg
    assert "08.07.2026 18:00 UTC" in msg
    assert "<b>Запасной период:</b>" not in msg


def test_format_beach_alert_fallback_to_top_level_fields():
    """With no periods, the top-level start/end fields form the primary period."""
    alert = {
        "start_utc": "2026-07-08T18:00:00+00:00",
        "end_utc": "2026-07-09T04:00:00+00:00",
    }
    msg = formatting.format_beach_alert(alert)

    assert "<b>Основной период:</b>" in msg
    assert "08.07.2026 18:00 UTC" in msg


def test_format_beach_alert_uses_raw_date_when_no_utc():
    """When only a raw_date is available, it is shown (HTML-escaped)."""
    alert = {"raw_date": "July 8 <special>"}
    msg = formatting.format_beach_alert(alert)

    assert "<b>Основной период:</b>" in msg
    assert "July 8 &lt;special&gt;" in msg


def test_format_beach_alert_invalid_json_string_is_tolerated():
    """An unparseable periods_json string does not raise; header still emitted."""
    alert = {"periods_json": "not-valid-json"}
    msg = formatting.format_beach_alert(alert)

    assert "<b>🏖️ Перекрытие пляжа</b>" in msg
    # no valid period data -> no period lines
    assert "<b>Основной период:</b>" not in msg


# ---------------------------------------------------------------------------
# build_notam_caption — per-day schedule breakdown (field D)
# ---------------------------------------------------------------------------
def test_build_notam_caption_lists_per_day_schedule_from_d_field():
    """When D holds a schedule, dates render as one line per active day.

    Mirrors the image layout: an interleaved ``<day> BTN <window>`` schedule
    (W3078/26) becomes a ``Даты (UTC):`` block, not a single ``B → C`` line.
    """
    parsed = {
        "B": "2026-09-26T13:43:00Z",
        "C": "2026-10-02T15:58:00Z",
        "D": (
            "SEP 26 BTN 1343-1721  27 BTN 1436-1707  28 BTN 1315-1653  \n"
            "29 BTN 1301-1639  30 BTN 1247-1625\n"
            "OCT 01 BTN 1234-1612  02 BTN 1220-1558"
        ),
    }
    caption = formatting.build_notam_caption("W3078_26", parsed)

    assert "<b>Даты (UTC):</b>" in caption
    assert "Сентябрь 26, 13:43 - 17:21" in caption
    assert "Октябрь 02, 12:20 - 15:58" in caption
    # The single-span arrow line is not used when a schedule breakdown exists.
    assert "<b>Даты:</b>" not in caption


def test_build_notam_caption_daily_schedule_expands_across_period():
    """A ``DLY`` schedule lists every day of the B..C period (B1882/26)."""
    parsed = {
        "B": "2026-09-28T12:15:00Z",
        "C": "2026-10-04T14:14:00Z",
        "D": "DLY 1215-1414",
    }
    caption = formatting.build_notam_caption("B1882_26", parsed)

    assert "<b>Даты (UTC):</b>" in caption
    assert "Сентябрь 28, 12:15 - 14:14" in caption
    assert "Октябрь 04, 12:15 - 14:14" in caption


def test_build_notam_caption_falls_back_to_span_without_d_field():
    """Without a parseable D field the caption keeps the ``B → C`` line."""
    parsed = {"B": "2026-07-08T00:00:00Z", "C": "2026-07-16T00:00:00Z"}
    caption = formatting.build_notam_caption("X0001_26", parsed)

    assert "<b>Даты:</b>" in caption
    assert "08.07.2026" in caption
    assert "16.07.2026" in caption
    assert "→" in caption


# ---------------------------------------------------------------------------
# Hashtags — every message type carries category tags for channel search
# ---------------------------------------------------------------------------
def test_notam_caption_includes_hashtags_with_code_tag():
    """The NOTAM caption ends with common + NOTAM tags and a code-derived tag."""
    caption = formatting.build_notam_caption(
        "B1882_26", {"B": "2026-09-28T12:15:00Z", "C": "2026-10-04T14:14:00Z"}
    )

    assert caption.rstrip().endswith("#SpaceUpdates #NOTAM #B188226")


def test_faa_activity_includes_hashtags():
    msg = formatting.format_faa_activity({"mission": "Flight"})

    assert msg.rstrip().endswith("#SpaceUpdates #FAA #Запуск")


def test_road_alert_includes_hashtags():
    msg = formatting.format_road_alert({"origin": "Pad", "destination": "Port"})

    assert msg.rstrip().endswith("#SpaceUpdates #Дорога #Перекрытие")


def test_beach_alert_includes_hashtags():
    msg = formatting.format_beach_alert({"raw_date": "July 8"})

    assert msg.rstrip().endswith("#SpaceUpdates #Пляж #Перекрытие")


def test_fcc_application_includes_hashtags():
    msg = formatting.format_fcc_els_application(
        {"applicant_name": "SpaceX", "file_number": "1", "status": "Granted"}
    )

    assert msg.rstrip().endswith("#SpaceUpdates #FCC #Заявка")


def test_faa_license_includes_hashtags():
    msg = formatting.format_faa_license({"is_new": True, "doc_number": "X"})

    assert msg.rstrip().endswith("#SpaceUpdates #FAA #Лицензия")


# ---------------------------------------------------------------------------
# Beach closures over several days, FAA windows, NOTAM names
# ---------------------------------------------------------------------------
def test_format_beach_alert_groups_days_and_names_the_revocation():
    def period(label, day, **extra):
        return {
            "label": label,
            "start_utc": f"2026-12-{day}T15:15:00+00:00",
            "end_utc": f"2026-12-{day + 1}T03:00:00+00:00",
            **extra,
        }

    msg = formatting.format_beach_alert({
        "periods_json": [
            period("Primary Closure Period", 22),
            period("Primary Closure Period", 23),
            period("Revocation of Closure", 23, revoked=True),
        ]
    })

    assert (
        "<b>Основной период:</b>\n"
        "22.12.2026 15:15 UTC – 23.12.2026 03:00 UTC\n"
        "23.12.2026 15:15 UTC – 24.12.2026 03:00 UTC"
    ) in msg
    assert "<b>Перекрытие отменено:</b> 23.12.2026 15:15 UTC – 24.12.2026 03:00 UTC" in msg
    assert "Запасной" not in msg


def test_format_beach_alert_shows_every_backup_period():
    msg = formatting.format_beach_alert({
        "periods_json": [{"label": f"P{i}", "raw_date": f"day {i}"} for i in range(3)]
    })

    assert "<b>Запасной период:</b>\nday 1\nday 2" in msg


def test_format_road_alert_shows_an_unreadable_date_as_published():
    msg = formatting.format_road_alert(
        {"origin": "Pad", "destination": "Port", "raw_date": "next week, <TBD>"}
    )

    assert "<b>Время:</b> next week, &lt;TBD&gt;" in msg


@pytest.mark.parametrize(
    "window, expected",
    [
        ("12/23/26\t2002Z-0045Z", "<b>Запасное окно:</b> 23.12.2026 20:02–00:45 UTC"),
        ("TBD <1>", "<b>Запасное окно:</b> TBD &lt;1&gt;"),
        ("13/45/26 0100Z-0200Z", "<b>Запасное окно:</b> 13/45/26 0100Z-0200Z"),
        (
            "12/23/26 0100Z-0200Z, 12/24/26 0100Z-0200Z",
            "<b>Запасное окно:</b>\n23.12.2026 01:00–02:00 UTC\n24.12.2026 01:00–02:00 UTC",
        ),
    ],
)
def test_format_faa_activity_backup_window(window, expected):
    msg = formatting.format_faa_activity(
        {"mission": "X", "primary_window": None, "backup_window": window}
    )

    assert expected in msg


def test_format_faa_activity_omits_a_none_window():
    msg = formatting.format_faa_activity(
        {"mission": "X", "primary_window": "12/22/26 0100Z-0200Z", "backup_window": "NONE"}
    )

    assert "Запасное" not in msg


def test_notam_caption_hides_the_location_that_tells_equal_numbers_apart():
    caption = formatting.build_notam_caption("A0001_26@TTZP", {"E": "X"})

    assert "<b>Код NOTAM:</b> A0001/26\n" in caption
    assert caption.endswith("#A000126")
