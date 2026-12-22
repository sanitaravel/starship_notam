"""The left column of a NOTAM card never runs off the canvas.

Regression for A4607/26 (Havana FIR): its E field is a 35-point coordinate
list that matched no title template, so the raw text was drawn line after
line past the bottom edge and pushed the active windows off the card.
"""

from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from src.parsers import parse_notam
from src.visualization.image_composer import render
from src.visualization.image_composer.card_data import notam_from_db_row
from src.visualization.image_composer.layout import CANVAS_H, PADDING
from src.visualization.image_composer.titles import extract_starship_template

A4607 = """A4607/26 NOTAMR A4573/26
Q)MUFH/QRDXX/IV/BO/W/000/999/2107N07944W999
A)MUFH B)2612202100 C)2701072255
D)20 21 22 04 05 06 07 2100/2255
E)DANGER ZONE NOTICE DUE TO SPACE LAUNCH FROM BOCA CHICA IN THE
  AREAS
    AHA-B2 MUFH
    2118N08600W 2204N08532W 2151N08517W 2148N08503W 2146N08453W
    2145N08449W 2132N08357W 2125N08328W 2117N08310W 2116N08308W
    2116N08301W 2114N08254W 2108N08224W 2042N08100W 2000N07916W
    2000N07954W 2029N08212W 2053N08407W 2125N08542W 2200N08600W
    MUFH PT 1
    2200N08600W 2218N08600W 2156N08453W 2141N08358W 2121N08248W
    2116N08223W 2106N08143W 2000N07844W 2000N08200W 2024N08349W
    2109N08534W
    MUFH PT 2
    1936N07740W 1834N07454W 1830N07500W 1930N07730W
  BACKP LAUNCH DATES
  DIC 20 2100 UTC--DIC 20 2255 UTC
  JAN 07 2100 UTC--JAN 07 2255 UTC
F)SFC G)UNL"""


def _drawn_text(monkeypatch, card):
    """Render ``card`` without Cartopy and return every (y, text) drawn."""
    drawn = []
    real_text = ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append((xy[1], text))
        return real_text(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy)
    monkeypatch.setattr(
        render, "render_map", lambda coords, size, **kw: Image.new("RGBA", size)
    )
    monkeypatch.setattr(Image.Image, "save", lambda self, path: None)
    render.render_notam_image(card, output_path="unused.png")
    return drawn


def test_boca_chica_launch_notice_gets_a_short_title():
    assert (
        extract_starship_template(A4607)
        == "ОПАСНАЯ ЗОНА В СВЯЗИ С ЗАПУСКОМ ИЗ БОКА-ЧИКИ"
    )


def test_a4607_card_shows_title_and_every_window(monkeypatch):
    card = notam_from_db_row("A4607_26", parse_notam(A4607))
    texts = [t for _, t in _drawn_text(monkeypatch, card)]

    assert "ОПАСНАЯ ЗОНА В СВЯЗИ С" in " ".join(texts)
    for day in ("Декабрь 20", "Январь 07"):
        assert any(t.startswith(day) for t in texts)


def test_long_details_are_cut_to_fit_with_an_ellipsis(monkeypatch):
    card = notam_from_db_row("A4607_26", parse_notam(A4607))
    card["details"] = " ".join(["2118N08600W"] * 200)

    drawn = _drawn_text(monkeypatch, card)

    bottom = CANVAS_H - PADDING
    assert all(y + 28 <= bottom for y, _ in drawn), max(drawn)
    detail_lines = [t for _, t in drawn if "2118N08600W" in t]
    assert detail_lines[-1].endswith("…")
    assert any(t.startswith("Январь 07") for _, t in drawn)


def test_long_list_of_windows_is_cut_to_fit(monkeypatch):
    parsed = {
        "B": "2612010000", "C": "2612250300", "D": "DAILY 0100-0300",
        "E": A4607, "Q": {"location": "KZHU", "upper": "999"},
    }
    card = notam_from_db_row("A1_26", parsed)
    assert len(card["windows"]) == 25

    drawn = _drawn_text(monkeypatch, card)

    assert all(y + 24 <= CANVAS_H - PADDING for y, _ in drawn), max(drawn)
    shown = [t for _, t in drawn if t.startswith("Декабрь")]
    assert len(shown) >= 7
    assert any(t == f"… и ещё {25 - len(shown)}" for _, t in drawn)


def test_card_number_hides_the_location_suffix():
    assert notam_from_db_row("A0001_26@TTZP", {"E": "X"})["number"] == "A0001/26"


@pytest.mark.parametrize("top", ["999", "UNL"])
def test_unlimited_height(monkeypatch, top):
    card = {"number": "12/423", "details": "X", "top": top, "coords": None}

    assert any(t == "Высота: Неограниченно" for _, t in _drawn_text(monkeypatch, card))
