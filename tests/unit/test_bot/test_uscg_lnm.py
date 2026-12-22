"""Tests for USCG LNM formatting, card data, posting and prefill."""

from __future__ import annotations

import pytest

import prefill_uscg_lnm
from src.bot.formatting import format_uscg_lnm_notice
from src.bot.orchestrator import posting, uscg_lnm
from src.core import config
from src.data.uscg_lnm_repo import uscg_lnm_notices
from src.visualization.image_composer.card_data import lnm_card_data

# LNM 59523/59524 (2026-12-14), abridged: one area filed as two items.
DESCRIPTION = (
    "Potential for space debris from the reentry of the Starship-Super Heavy Starship | "
    "Flight 16 | Starlink g31-3 Stage 2.\n\nHazardous operations space debris daily from "
    "December 20, 2026 to January 8, 2027 between 1032-1716 HST (2032-0316 UTC) and in an "
    "area bounded by the following coordinates:\n09-09N 153-46E,\n22-43N 179-15E,\n"
    "24-51N 176-13W,\n30-33N 150-16W,\n20-12N 179-07W,\n08-48N 154-06E"
)
OUTLINE = [
    [9.15, 153.766667], [22.716667, 179.25], [24.85, -176.216667],
    [30.55, -150.266667], [20.2, -179.116667], [8.8, 154.1],
]


def _item(uid="59524", waterway="NAVAREA XII", description=DESCRIPTION, **extra):
    return {
        "msi_uid": uid,
        "district": "14",
        "title": f"{waterway}/Space Operations/Hazardous Warning Area/Commercial (Hazardous)",
        "waterway": waterway,
        "sub_category": "Hazardous Warning Area",
        "status": "Approved",
        "description": description,
        "begin_at": "2026-12-20T00:00:00Z",
        "end_at": "2027-01-09T23:59:59Z",
        "modified_at": "2026-12-14T19:46:34Z",
        "flight": "16",
        "starship": True,
        "areas": [{"label": "", "coords": [[30.55, -150.27], [20.2, -179.12], [29.38, -150.25]]}],
        "outline": OUTLINE,
        "windows": [],
        **extra,
    }


def _split_pair():
    return [
        _item("59523", "Sector Honolulu",
              areas=[{"label": "", "coords": [[22.72, 179.25], [9.15, 153.77], [8.8, 154.1]]}]),
        _item(),
    ]


def _notice(**extra):
    return {**uscg_lnm._merge(_split_pair()), "is_new": True, **extra}


# --- grouping ------------------------------------------------------------------


def test_split_pair_is_one_notice_drawn_from_the_text_outline():
    [notice] = uscg_lnm._starship_notices(list(reversed(_split_pair())))

    assert notice["notice_key"] == "LNM 59523"
    assert notice["msi_uids"] == ["59523", "59524"]
    assert notice["waterway"] == "Sector Honolulu; NAVAREA XII"
    assert notice["areas"] == [{"label": "", "coords": OUTLINE}]


def test_single_item_keeps_its_geometry_and_other_items_are_dropped():
    gulf = _item("60002", "Laguna Madre", description="Reentry area for Starship Flight 15")
    falcon = _item("60385", description="Starlink g15-21", starship=False)

    [notice] = uscg_lnm._starship_notices([falcon, gulf])

    assert notice["notice_key"] == "LNM 60002"
    assert notice["areas"] == gulf["areas"]


def test_gulf_hazard_areas_are_left_to_the_bnm_source():
    hazard = _item("60000", "NAVAREA IV", district="8",
                   description="Space launch operations for Starship Flight 15")
    launch = _item("60001", "Sector Corpus Christi, Exclusive Economic Zone (EEZ)", district="8",
                   description="Rocket launching operations near Boca Chica, TX")
    landing = _item("60002", "Laguna Madre", district="8",
                    description="Reentry area for Starship Flight 15")

    notices = uscg_lnm._starship_notices([hazard, launch, landing])

    assert [n["notice_key"] for n in notices] == ["LNM 60001", "LNM 60002"]


# --- formatting ---------------------------------------------------------------


def test_format_notice():
    text = format_uscg_lnm_notice(_notice())

    assert text.startswith("<b>⚓ Извещение мореплавателям USCG (LNM)</b>")
    assert "<b>Starship Flight 16</b>" in text
    assert "<b>Номер:</b> LNM 59523, 59524" in text
    assert "Sector Honolulu; NAVAREA XII, Округ 14 (Oceania)" in text
    assert "<b>Действует:</b> 20.12.2026 – 09.01.2027" in text
    assert "22-43N 179-15E" not in text  # vertex lists are cut from the quote
    assert '<a href="https://www.navcen.uscg.gov/msi">' in text
    assert text.endswith("#SpaceUpdates #LNM #Starship #Flight16")
    assert len(text) <= 1024


def test_format_update_and_long_text_fit_a_caption():
    text = format_uscg_lnm_notice(_notice(is_new=False, description="HAZARD " * 400))

    assert "обновлено" in text.splitlines()[0]
    assert len(text) <= 1024


def test_card_data():
    card = lnm_card_data(_notice())

    assert card["title"] == "ОПОВЕЩЕНИЕ LNM"
    assert card["number"] == "59523/59524"
    assert card["meta"] == "(ДЛЯ МОРСКОГО ТРАНСПОРТА) USCG D14"
    assert card["details"] == "ЗОНА ПАДЕНИЯ ОБЛОМКОВ ПРИ ВХОДЕ В АТМОСФЕРУ SPACEX STARSHIP FLT-16"
    assert card["coords"] == [[tuple(p) for p in OUTLINE]]
    assert card["start"] == "20.12.2026, 00:00 UTC"
    assert card["windows"] == []


# --- posting ------------------------------------------------------------------


@pytest.fixture
def lnm_env(initialized_db, monkeypatch, tmp_path):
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

    def fake_plot(notice, out_path):
        rendered.append(notice["notice_key"])
        open(out_path, "wb").close()
        return out_path

    monkeypatch.setattr(uscg_lnm, "plot_lnm_notice", fake_plot)
    monkeypatch.setattr(uscg_lnm, "_MAPS_DIR", tmp_path / "maps")

    def set_layers(*layers, index_ok=True):
        files = {f"spaceOpsPoly_{n}.geojson": layer for n, layer in enumerate(layers, 1)}
        index = type("I", (), {})()
        index.fetch = lambda: list(files) if index_ok else None

        class Layer:
            def __init__(self, name):
                self.name = name

            def fetch(self):
                layer = files[self.name]
                return None if layer is None else [dict(i) for i in layer]

        monkeypatch.setattr(uscg_lnm, "uscg_lnm_index", index)
        monkeypatch.setattr(uscg_lnm, "UscgLnmLayerFetcher", Layer)

    return sent, rendered, set_layers


async def test_notice_is_posted_once_and_again_when_edited(lnm_env, tmp_path):
    sent, rendered, set_layers = lnm_env
    set_layers(_split_pair())

    await uscg_lnm.process_uscg_lnm_notices(["chat"])
    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert [kind for kind, _ in sent] == ["photo"]
    assert rendered == ["LNM 59523"]
    assert list((tmp_path / "maps").iterdir()) == []

    edited = [{**i, "end_at": "2027-01-12T23:59:59Z"} for i in _split_pair()]
    set_layers(edited)
    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert len(sent) == 2
    assert "обновлено" in sent[1][1]
    assert "12.01.2027" in sent[1][1]


async def test_point_item_is_posted_as_text(lnm_env):
    sent, rendered, set_layers = lnm_env
    set_layers([_item(areas=[], outline=[])])

    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert [kind for kind, _ in sent] == ["text"]
    assert rendered == []


async def test_render_failure_falls_back_to_text(lnm_env, monkeypatch):
    sent, _, set_layers = lnm_env

    def broken(notice, out_path):
        raise RuntimeError("cartopy")

    monkeypatch.setattr(uscg_lnm, "plot_lnm_notice", broken)
    set_layers([_item()])

    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert [kind for kind, _ in sent] == ["text"]


async def test_failed_layer_does_not_stop_the_others(lnm_env):
    sent, _, set_layers = lnm_env
    set_layers(None, [_item()])

    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert len(sent) == 1


# --- prefill ------------------------------------------------------------------


def test_prefill_marks_starship_notices_posted(lnm_env):
    sent, _, set_layers = lnm_env
    set_layers(_split_pair(), [_item("60385", description="Starlink", starship=False)])

    assert uscg_lnm.prefill_uscg_lnm_notices() == 1
    assert uscg_lnm_notices.needing_post(config.DB_PATH) == []
    assert sent == []


@pytest.mark.parametrize("index_ok, layers", [(False, ([],)), (True, (None,))])
def test_prefill_fails_when_a_fetch_fails(lnm_env, index_ok, layers):
    _, _, set_layers = lnm_env
    set_layers(*layers, index_ok=index_ok)

    with pytest.raises(RuntimeError):
        uscg_lnm.prefill_uscg_lnm_notices()


def test_prefill_script_if_empty_skips_known_table(lnm_env):
    _, _, set_layers = lnm_env
    set_layers([_item()])
    assert prefill_uscg_lnm.main([]) == 0
    assert uscg_lnm_notices.count(config.DB_PATH) == 1

    set_layers([_item("60000", description="Starship Flight 17")])
    assert prefill_uscg_lnm.main(["--if-empty"]) == 0
    assert uscg_lnm_notices.count(config.DB_PATH) == 1


def test_prefill_script_reports_failure(lnm_env):
    _, _, set_layers = lnm_env
    set_layers(None)

    assert prefill_uscg_lnm.main([]) == 1


@pytest.mark.parametrize("half", [0, 1])
async def test_failed_layer_does_not_repost_half_of_a_split_notice(lnm_env, half):
    sent, _, set_layers = lnm_env
    first, second = _split_pair()
    set_layers([first], [second])
    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    set_layers(*(None if i == half else [item] for i, item in enumerate((first, second))))
    await uscg_lnm.process_uscg_lnm_notices(["chat"])
    set_layers([first], [second])
    await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert len(sent) == 1


@pytest.mark.parametrize("missing", [0, 1])
async def test_split_notice_first_seen_during_a_failure_is_posted_once(lnm_env, missing):
    sent, _, set_layers = lnm_env
    pair = _split_pair()
    set_layers(*(None if i == missing else [item] for i, item in enumerate(pair)))
    await uscg_lnm.process_uscg_lnm_notices(["chat"])
    assert len(sent) == 1

    # The other half alone, the whole notice, and the whole notice again.
    set_layers(*([item] if i == missing else None for i, item in enumerate(pair)))
    await uscg_lnm.process_uscg_lnm_notices(["chat"])
    for _ in range(2):
        set_layers(*([item] for item in pair))
        await uscg_lnm.process_uscg_lnm_notices(["chat"])
    assert len(sent) == 1
    (row,) = uscg_lnm_notices.stored(config.DB_PATH)
    assert row["notice_key"] == "LNM 59523"
    assert row["msi_uids"] == ["59523", "59524"]

    # A real change is still announced.
    set_layers(*([{**item, "end_at": "2027-01-12T23:59:59Z"}] for item in pair))
    await uscg_lnm.process_uscg_lnm_notices(["chat"])
    assert len(sent) == 2
    assert "обновлено" in sent[1][1]


def test_lone_half_is_drawn_from_the_text_outline_during_a_failure():
    [half] = uscg_lnm._starship_notices([_item()], partial=True)

    assert half["areas"] == [{"label": "", "coords": OUTLINE}]


async def test_complete_single_item_is_not_reposted_around_a_failure(lnm_env):
    sent, _, set_layers = lnm_env
    for layers in ((None, [_item()]), ([], [_item()]), (None, [_item()]), ([], [_item()])):
        set_layers(*layers)
        await uscg_lnm.process_uscg_lnm_notices(["chat"])

    assert len(sent) == 1
