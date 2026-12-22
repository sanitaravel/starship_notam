"""CARF polygons must convert every coordinate precision correctly.

Regression test for fix-plan step 3: ``notam_parser`` had its own DMS
converter that treated the last four digits as minutes+seconds, so a
``DDMM``/``DDDMM`` token like ``1700N07140W`` became 0.28°N 1.19°W.
"""

from __future__ import annotations

import pytest

from src.parsers.notam_parser import parse_carf_message


def _polygon(chain: str):
    msg = (
        "!CARF 09/001 ZHU SPACEX OPS WI AN AREA DEFINED AS "
        f"{chain} SFC-UNL 2609281427-2609281833"
    )
    return [(p["lat"], p["lon"]) for p in parse_carf_message(msg)["polygon"]]


def test_degrees_minutes_tokens():
    pts = _polygon("1700N07140W TO 1626N07140W TO 1626N07300W")

    assert pts == [
        pytest.approx((17.0, -71 - 40 / 60)),
        pytest.approx((16 + 26 / 60, -71 - 40 / 60)),
        pytest.approx((16 + 26 / 60, -73.0)),
    ]


def test_degrees_minutes_seconds_tokens():
    pts = _polygon("260000N0955500W TO 255930N0954800W TO 282800N1650000E")

    assert pts == [
        pytest.approx((26.0, -(95 + 55 / 60))),
        pytest.approx((25 + 59 / 60 + 30 / 3600, -(95 + 48 / 60))),
        pytest.approx((28 + 28 / 60, 165.0)),
    ]


@pytest.mark.parametrize(
    "text, lower, upper",
    [
        # 12/423 (2026-12-22): "31-3" is the Starlink mission.
        ("STLK 31-3 STNR ALT RESERVATION WI {area} SFC-UNL", "SFC", "UNL"),
        ("STLK 31-3 WI {area} SFC-18000FT", "SFC", "18000 FT"),
        ("WI {area} 5000-10000FT", "5000 FT", "10000 FT"),
        ("WI {area} FL180-UNL", "FL180", "UNL"),
        ("STLK 31-3 WI {area}", None, None),
    ],
)
def test_altitude_is_not_read_from_the_mission_name(text, lower, upper):
    area = "273700N1394700W TO 282800N1363500W TO 293200N1300600W"
    parsed = parse_carf_message(
        f"!CARF 12/423 ZLA AIRSPACE {text.format(area=area)} 2612221924-2612222128"
    )

    assert (parsed["Q"].get("lower"), parsed["Q"].get("upper")) == (lower, upper)
