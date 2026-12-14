"""Tests for AMSA NAVAREA X filtering, formatting, card data, posting and prefill."""

from __future__ import annotations

import pytest

import prefill_amsa_navarea
from src.bot.formatting import format_amsa_navarea_warning
from src.bot.orchestrator import amsa_navarea, posting
from src.core import config
from src.data.amsa_navarea_repo import amsa_navarea_warnings
from src.visualization.image_composer.card_data import navarea_card_data

# NAVAREA X 135/26 (2026-12-12), the likely Starship Flight 16 re-entry corridor.
CORRIDOR = [
    [-24.9565, 70.9285], [-27.483833, 72.127667], [-22.529833, 85.6495],
    [-15.931833, 98.5235], [-15.292667, 98.2345], [-15.264833, 95.433667],
    [-20.7065, 83.500667], [-24.9565, 70.9285],
]


def _warning(number="135/26", issued="2026-12-12T22:26:00Z", **extra):
    return {
        "warning_id": f"NAVAREA X {number}",
        "number": number,
        "issued_at": issued,
        "chart": "AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL",
        "text": (
            "SPACE DEBRIS DANGER AREA BOUNDED BY:\n24-57.39S 070-55.71E\n27-29.03S 072-07.66E\n"
            "HAZARDOUS OPERATIONS SPACE DEBRIS RE-ENTRY\nBETWEEN 2108 UTC AND 2330 UTC ON\n"
            "20 TO 22 DEC 2026."
        ),
        "space_debris": True,
        "reentry": True,
        "starship": False,
        "areas": [{"label": "", "coords": CORRIDOR}],
        "windows": [
            ["2026-12-20T21:08:00Z", "2026-12-20T23:30:00Z"],
            ["2026-12-21T21:08:00Z", "2026-12-21T23:30:00Z"],
        ],
        **extra,
    }


# NAVAREA X 136/26: another launch's fallout area, reaching the same box.
FALLOUT = _warning(
    "136/26", "2026-12-13T05:06:00Z", reentry=False,
    areas=[{"label": "", "coords": [[-13.27, 91.52], [-13.62, 93.2], [-38.44, 87.12]]}],
)
# NAVAREA X 137/26: a re-entry far south of the Starship splashdown.
SOUTHERN = _warning(
    "137/26", "2026-12-14T13:08:00Z",
    areas=[{"label": "", "coords": [[-42.68, 83.13], [-48.72, 99.82], [-51.8, 119.65]]}],
)


# --- filtering ----------------------------------------------------------------


def test_only_reentries_reaching_the_splashdown_or_naming_starship_are_kept():
    named = _warning("140/26", starship=True, reentry=False, areas=[])

    assert [amsa_navarea._is_starship(w) for w in (_warning(), FALLOUT, SOUTHERN, named)] == [
        True, False, False, True,
    ]


# --- formatting ---------------------------------------------------------------


def test_format_likely_starship_warning():
    text = format_amsa_navarea_warning(_warning())

    assert text.startswith("<b>⚓ Навигационное предупреждение NAVAREA X (Австралия)</b>")
    assert "<b>Вероятно, Starship</b>" in text
    assert "<b>Номер:</b> NAVAREA X 135/26 (JRCC Australia)" in text
    assert "<b>Карта:</b> AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL" in text
    assert "• 20.12.2026 21:08–23:30" in text
    assert "24-57.39S" not in text  # vertex lists are cut from the quote
    assert text.endswith("#SpaceUpdates #NAVAREA #Starship")
    assert len(text) <= 1024


def test_format_named_warning_drops_the_hedge():
    text = format_amsa_navarea_warning(_warning(starship=True))

    assert "<b>Starship</b>" in text
    assert "Вероятно" not in text


def test_card_data():
    card = navarea_card_data(_warning())

    assert card["title"] == "NAVAREA X"
    assert card["number"] == "135/26"
    assert card["meta"] == "(ДЛЯ МОРСКОГО ТРАНСПОРТА) JRCC AUSTRALIA"
    assert card["details"].endswith("(ВЕРОЯТНО SPACEX STARSHIP)")
    assert card["coords"] == [[tuple(p) for p in CORRIDOR]]
    assert card["windows"] == ["Декабрь 20, 21:08 - 23:30", "Декабрь 21, 21:08 - 23:30"]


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

    monkeypatch.setattr(amsa_navarea, "plot_navarea_warning", fake_plot)
    monkeypatch.setattr(amsa_navarea, "_MAPS_DIR", tmp_path / "maps")

    def set_page(warnings):
        fetcher = type("F", (), {})()
        fetcher.fetch = lambda: None if warnings is None else [dict(w) for w in warnings]
        monkeypatch.setattr(amsa_navarea, "amsa_navarea_fetcher", fetcher)

    return sent, rendered, set_page


async def test_starship_warnings_are_posted_in_issue_order_once(navarea_env, tmp_path):
    sent, rendered, set_page = navarea_env
    later = _warning("141/26", "2026-12-15T00:00:00Z")
    set_page([later, SOUTHERN, FALLOUT, _warning()])

    await amsa_navarea.process_amsa_navarea_warnings(["chat"])
    await amsa_navarea.process_amsa_navarea_warnings(["chat"])

    assert [kind for kind, _ in sent] == ["photo", "photo"]
    assert rendered == ["NAVAREA X 135/26", "NAVAREA X 141/26"]
    assert list((tmp_path / "maps").iterdir()) == []


async def test_render_failure_falls_back_to_text(navarea_env, monkeypatch):
    sent, _, set_page = navarea_env

    def broken(warning, out_path):
        raise RuntimeError("cartopy")

    monkeypatch.setattr(amsa_navarea, "plot_navarea_warning", broken)
    set_page([_warning()])

    await amsa_navarea.process_amsa_navarea_warnings(["chat"])

    assert [kind for kind, _ in sent] == ["text"]


async def test_failed_fetch_still_posts_stored_warnings(navarea_env):
    sent, _, set_page = navarea_env
    amsa_navarea_warnings.save(_warning(), config.DB_PATH)
    set_page(None)

    await amsa_navarea.process_amsa_navarea_warnings(["chat"])

    assert len(sent) == 1


# --- prefill ------------------------------------------------------------------


def test_prefill_marks_starship_warnings_posted(navarea_env):
    sent, _, set_page = navarea_env
    set_page([_warning(), FALLOUT, SOUTHERN])

    assert amsa_navarea.prefill_amsa_navarea_warnings() == 1
    assert amsa_navarea_warnings.needing_post(config.DB_PATH) == []
    assert amsa_navarea_warnings.count(config.DB_PATH) == 1
    assert sent == []


def test_prefill_fails_when_the_page_fails(navarea_env):
    _, _, set_page = navarea_env
    set_page(None)

    with pytest.raises(RuntimeError):
        amsa_navarea.prefill_amsa_navarea_warnings()


def test_prefill_script_if_empty_skips_known_table(navarea_env):
    _, _, set_page = navarea_env
    set_page([_warning()])
    assert prefill_amsa_navarea.main([]) == 0
    assert amsa_navarea_warnings.count(config.DB_PATH) == 1

    set_page([_warning("150/26")])
    assert prefill_amsa_navarea.main(["--if-empty"]) == 0
    assert amsa_navarea_warnings.count(config.DB_PATH) == 1


def test_prefill_script_reports_failure(navarea_env):
    _, _, set_page = navarea_env
    set_page(None)

    assert prefill_amsa_navarea.main([]) == 1
