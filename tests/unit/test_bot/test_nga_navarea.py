"""Tests for NGA NAVAREA IV filtering, BNM de-duplication, formatting, card data,
posting and prefill."""

from __future__ import annotations

import pytest

import prefill_nga_navarea
from src.bot.formatting import format_nga_navarea_warning
from src.bot.orchestrator import nga_navarea, posting
from src.core import config
from src.data.nga_navarea_repo import nga_navarea_warnings
from src.data.uscg_bnm_repo import uscg_bnm_notices
from src.visualization.image_composer.card_data import nga_navarea_card_data

# NAVAREA IV 2021/26: the Starship Flight 16 launch areas from Starbase
# (vertices approximate; see test_nga_navarea_parser).
HAZARD = [[25.995, -97.15], [26.0, -96.5], [25.25, -95.0], [25.5, -96.666667]]
CORRIDOR = [
    [25.995, -97.15], [25.916667, -95.833333], [21.833333, -84.0],
    [19.333333, -81.166667], [19.083333, -81.5], [22.5, -91.0],
]
WINDOWS = [
    ["2026-12-20T21:00:00Z", "2026-12-20T22:55:00Z"],
    ["2026-12-21T21:00:00Z", "2026-12-21T22:55:00Z"],
]


def _warning(number="2021/26", issued="2026-12-14T15:30:00Z", **extra):
    return {
        "warning_id": f"NAVAREA IV {number}",
        "number": number,
        "issued_at": issued,
        "authority": "",
        "regions": ["WESTERN NORTH ATLANTIC", "CARIBBEAN SEA", "TEXAS"],
        "text": (
            "WESTERN NORTH ATLANTIC.\nCARIBBEAN SEA.\nTEXAS.\n"
            "1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING\n"
            "2100Z TO 2255Z DAILY 20 THRU 22 DEC\n"
            "AND 04 THRU 07 JAN IN AREAS BOUND BY:\n"
            "A. 25-59.70N 097-09.00W, 26-00.00N 096-30.00W,\n"
            "25-15.00N 095-00.00W, 25-30.00N 096-40.00W.\n"
            "2. CANCEL THIS MSG 080055Z JAN 27."
        ),
        "rocket": True,
        "starship": False,
        "areas": [{"label": "A", "coords": HAZARD}, {"label": "B", "coords": CORRIDOR}],
        "windows": WINDOWS,
        **extra,
    }


# NAVAREA IV 1194/26: a Wallops launch, drawn as circles, so no polygon.
WALLOPS = _warning("1194/26", "2026-12-01T01:25:00Z", areas=[], regions=["NORTH ATLANTIC", "VIRGINIA"])
# A survey area off Texas: in the box, but not a launch.
SURVEY = _warning(
    "933/26", "2026-09-26T13:06:00Z", rocket=False,
    areas=[{"label": "", "coords": [[26.0, -97.0], [26.2, -96.8], [25.9, -96.7]]}],
)


# --- filtering ----------------------------------------------------------------


def test_only_launches_from_starbase_or_naming_starship_are_kept():
    named = _warning("2030/26", starship=True, rocket=False, areas=[])

    assert [nga_navarea._is_starship(w) for w in (_warning(), WALLOPS, SURVEY, named)] == [
        True, False, False, True,
    ]


def test_window_overlap():
    assert nga_navarea._overlaps(WINDOWS, [["2026-12-20T22:00:00Z", "2026-12-20T23:30:00Z"]])
    assert not nga_navarea._overlaps(WINDOWS, [["2026-12-20T22:55:00Z", "2026-12-20T23:30:00Z"]])
    assert not nga_navarea._overlaps(WINDOWS, [])


# --- formatting ---------------------------------------------------------------


def test_format_likely_starship_warning():
    text = format_nga_navarea_warning(_warning())

    assert text.startswith("<b>⚓ Навигационное предупреждение NAVAREA IV (NGA, США)</b>")
    assert "<b>Вероятно, Starship</b>" in text
    assert "<b>Номер:</b> NAVAREA IV 2021/26" in text
    assert "<b>Районы:</b> WESTERN NORTH ATLANTIC, CARIBBEAN SEA, TEXAS" in text
    assert "• 20.12.2026 21:00–22:55" in text
    assert "<blockquote>1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING" in text  # regions cut
    assert "25-59.70N" not in text  # vertex lists are cut from the quote
    assert text.endswith("#SpaceUpdates #NAVAREA #Starship")
    assert len(text) <= 1024


def test_format_named_warning_drops_the_hedge():
    text = format_nga_navarea_warning(_warning(starship=True))

    assert "<b>Starship</b>" in text
    assert "Вероятно" not in text


def test_card_data():
    card = nga_navarea_card_data(_warning())

    assert card["title"] == "NAVAREA IV"
    assert card["number"] == "2021/26"
    assert card["meta"] == "(ДЛЯ МОРСКОГО ТРАНСПОРТА) NGA"
    assert card["details"].endswith("(ВЕРОЯТНО SPACEX STARSHIP)")
    assert card["coords"] == [[tuple(p) for p in HAZARD], [tuple(p) for p in CORRIDOR]]
    assert card["windows"] == ["Декабрь 20, 21:00 - 22:55", "Декабрь 21, 21:00 - 22:55"]


# --- posting ------------------------------------------------------------------


@pytest.fixture
def navarea_env(initialized_db, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", initialized_db)
    monkeypatch.setattr(posting, "_SEND_PAUSE_SECONDS", 0)
    sent = []

    async def fake_send_message(chat_id, text):
        sent.append(("text", text))
        return len(sent)

    async def fake_send_photo(chat_id, path, caption=None):
        sent.append(("photo", caption))
        return len(sent)

    monkeypatch.setattr(posting, "send_message", fake_send_message)
    monkeypatch.setattr(posting, "send_photo", fake_send_photo)

    rendered = []

    def fake_plot(warning, out_path):
        rendered.append(warning["warning_id"])
        open(out_path, "wb").close()
        return out_path

    monkeypatch.setattr(nga_navarea, "plot_nga_navarea_warning", fake_plot)
    monkeypatch.setattr(nga_navarea, "_MAPS_DIR", tmp_path / "maps")

    def fetcher(warnings):
        f = type("F", (), {})()
        f.fetch = lambda: None if warnings is None else [dict(w) for w in warnings]
        return f

    def set_sources(api, text=None):
        monkeypatch.setattr(nga_navarea, "nga_navarea_fetcher", fetcher(api))
        monkeypatch.setattr(nga_navarea, "nga_navarea_text_fetcher", fetcher(text))

    return sent, rendered, set_sources


async def test_starship_warnings_are_posted_in_issue_order_once(navarea_env, tmp_path):
    sent, rendered, set_sources = navarea_env
    later = _warning("2040/26", "2026-12-16T00:00:00Z")
    set_sources([later, WALLOPS, SURVEY, _warning()])

    await nga_navarea.process_nga_navarea_warnings(["chat"])
    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert [kind for kind, _ in sent] == ["photo", "photo"]
    assert rendered == ["NAVAREA IV 2021/26", "NAVAREA IV 2040/26"]
    assert list((tmp_path / "maps").iterdir()) == []


async def test_text_list_stands_in_while_the_api_is_down(navarea_env):
    sent, rendered, set_sources = navarea_env
    set_sources(None, [_warning()])

    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert rendered == ["NAVAREA IV 2021/26"]


async def test_warning_repeating_a_stored_bnm_is_not_posted(navarea_env):
    sent, _, set_sources = navarea_env
    uscg_bnm_notices.save(
        {"notice_key": "SAFETY CGD-H BNM 0140-26", "kind": "SAFETY", "starship": True,
         "windows": [["2026-12-20T21:00:00Z", "2026-12-20T22:56:00Z"]]},
        config.DB_PATH,
    )
    set_sources([_warning()])

    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert sent == []
    assert nga_navarea_warnings.count(config.DB_PATH) == 1
    assert nga_navarea_warnings.needing_post(config.DB_PATH) == []


async def test_bnm_arriving_later_does_not_unpost_a_known_warning(navarea_env):
    sent, _, set_sources = navarea_env
    set_sources([_warning()])
    nga_navarea_warnings.save(_warning(), config.DB_PATH)
    uscg_bnm_notices.save(
        {"notice_key": "SAFETY CGD-H BNM 0140-26", "kind": "SAFETY", "windows": WINDOWS},
        config.DB_PATH,
    )

    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert len(sent) == 1


async def test_render_failure_falls_back_to_text(navarea_env, monkeypatch):
    sent, _, set_sources = navarea_env

    def broken(warning, out_path):
        raise RuntimeError("cartopy")

    monkeypatch.setattr(nga_navarea, "plot_nga_navarea_warning", broken)
    set_sources([_warning()])

    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert [kind for kind, _ in sent] == ["text"]


async def test_failed_fetch_still_posts_stored_warnings(navarea_env):
    sent, _, set_sources = navarea_env
    nga_navarea_warnings.save(_warning(), config.DB_PATH)
    set_sources(None, None)

    await nga_navarea.process_nga_navarea_warnings(["chat"])

    assert len(sent) == 1


# --- prefill ------------------------------------------------------------------


def test_prefill_marks_starship_warnings_posted(navarea_env):
    sent, _, set_sources = navarea_env
    set_sources([_warning(), WALLOPS, SURVEY])

    assert nga_navarea.prefill_nga_navarea_warnings() == 1
    assert nga_navarea_warnings.needing_post(config.DB_PATH) == []
    assert nga_navarea_warnings.count(config.DB_PATH) == 1
    assert sent == []


def test_prefill_fails_when_both_sources_fail(navarea_env):
    _, _, set_sources = navarea_env
    set_sources(None, None)

    with pytest.raises(RuntimeError):
        nga_navarea.prefill_nga_navarea_warnings()


def test_prefill_script_if_empty_skips_known_table(navarea_env):
    _, _, set_sources = navarea_env
    set_sources([_warning()])
    assert prefill_nga_navarea.main([]) == 0
    assert nga_navarea_warnings.count(config.DB_PATH) == 1

    set_sources([_warning("2050/26")])
    assert prefill_nga_navarea.main(["--if-empty"]) == 0
    assert nga_navarea_warnings.count(config.DB_PATH) == 1


def test_prefill_script_reports_failure(navarea_env):
    _, _, set_sources = navarea_env
    set_sources(None, None)

    assert prefill_nga_navarea.main([]) == 1
