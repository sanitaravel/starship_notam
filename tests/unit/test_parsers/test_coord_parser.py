"""Unit tests for :mod:`src.parsers.coord_parser`.

Covers DMS, decimal, and polygon coordinate parsing via
``parse_coords_from_text`` plus a determinism check (Requirement 3.6).

Imports only the parsers layer (Requirements 9.1, 9.4).
"""

from __future__ import annotations

import pytest

from src.parsers import parse_coords_from_text


# ---------------------------------------------------------------------------
# DMS parsing
# ---------------------------------------------------------------------------
def test_dms_with_seconds_returns_single_tuple():
    # 25°59'50"N 097°09'21"W
    result = parse_coords_from_text("255950N0970921W")

    assert isinstance(result, tuple)
    lat, lon = result
    assert abs(lat - 25.99722) < 1e-4
    assert abs(lon - (-97.15583)) < 1e-4


def test_dms_without_seconds_ddmm():
    # 25°59'N 097°09'W (4-digit lat DDMM, 5-digit lon DDDMM)
    result = parse_coords_from_text("2559N09709W")

    assert isinstance(result, tuple)
    lat, lon = result
    assert abs(lat - 25.98333) < 1e-4
    assert abs(lon - (-97.15)) < 1e-4


def test_dms_pair_with_separator():
    result = parse_coords_from_text("255950N, 0970921W")

    assert isinstance(result, tuple)
    lat, lon = result
    assert abs(lat - 25.99722) < 1e-4
    assert abs(lon - (-97.15583)) < 1e-4


# ---------------------------------------------------------------------------
# Decimal parsing
# ---------------------------------------------------------------------------
def test_decimal_comma_pair_single_tuple():
    result = parse_coords_from_text("25.99, -97.15")

    assert result == (25.99, -97.15)


def test_decimal_whitespace_pair():
    result = parse_coords_from_text("25.99 -97.15")

    assert result == (25.99, -97.15)


def test_decimal_multiple_pairs_returns_list():
    result = parse_coords_from_text("25.99, -97.15 26.08, -97.08")

    assert result == [(25.99, -97.15), (26.08, -97.08)]


# ---------------------------------------------------------------------------
# Polygon parsing (multiple DMS vertices)
# ---------------------------------------------------------------------------
def test_polygon_dms_chain_returns_list_of_tuples():
    raw = "255950N0970921W TO 260500N0970500W TO 255400N0964800W"
    result = parse_coords_from_text(raw)

    assert isinstance(result, list)
    assert len(result) == 3
    for point in result:
        assert isinstance(point, tuple)
        assert len(point) == 2

    # Spot-check the second and third vertices.
    assert abs(result[1][0] - 26.08333) < 1e-4
    assert abs(result[1][1] - (-97.08333)) < 1e-4
    assert abs(result[2][0] - 25.9) < 1e-4
    assert abs(result[2][1] - (-96.8)) < 1e-4


# ---------------------------------------------------------------------------
# No-match / empty inputs
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw", ["", "no coordinates here", "STARSHIP LAUNCH"])
def test_returns_none_when_no_coordinates(raw):
    assert parse_coords_from_text(raw) is None


# ---------------------------------------------------------------------------
# Determinism (Requirement 3.6)
# ---------------------------------------------------------------------------
def test_parse_coords_is_deterministic():
    raw = "255950N0970921W TO 260500N0970500W TO 255400N0964800W"
    assert parse_coords_from_text(raw) == parse_coords_from_text(raw)


# ---------------------------------------------------------------------------
# Unpaired DMS tokens
# ---------------------------------------------------------------------------
def test_unpaired_dms_token_is_not_a_coordinate():
    assert parse_coords_from_text("2358S 12.5 67.8") is None


def test_unpaired_dms_token_does_not_break_other_areas():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    # Used to raise RecursionError.
    groups = parse_coord_groups_from_text("1500N06500W-1600N06600W AND 2358S")
    assert groups == [[(15.0, -65.0), (16.0, -66.0)]]


# ---------------------------------------------------------------------------
# Areas under their own label lines
# ---------------------------------------------------------------------------
# E field of A4607/26 (Havana FIR): three areas, each under a label line,
# with no AND between them. Trailing launch dates must not become a polygon.
CUBA_LABELLED_AREAS = """DANGER ZONE NOTICE DUE TO SPACE LAUNCH FROM BOCA CHICA IN THE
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
  JAN 07 2100 UTC--JAN 07 2255 UTC"""


def test_label_lines_separate_areas():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(CUBA_LABELLED_AREAS)

    assert [len(g) for g in groups] == [20, 11, 4]
    assert groups[0][0] == (21.3, -86.0)
    assert groups[1][0] == (22.0, -86.0)
    assert groups[2][-1] == (19.5, -77.5)


def test_single_line_chain_stays_one_area():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(
        "AREA BOUNDED BY 1500N06500W-1600N06600W-1600N06500W SFC-UNL"
    )
    assert groups == [[(15.0, -65.0), (16.0, -66.0), (16.0, -65.0)]]


# E field of A2079/26 (Piarco FIR): each area's label shares a line with its
# first coordinates, and the second area starts mid-text.
TRINIDAD_INLINE_LABELS = """DANGER AREA ACTIVATED WITHIN TTZP DUE TO THE SPACE X STARSHIP
FLIGHT 16 LAUNCH. THE PIARCO ACC STRONGLY CAUTIONS AIRCRAFT NOT TO
OPERATE WITHIN THE FOLLOWING AREAS:
AREA 1 CONTINENTAL: 1449N06453W - 1223N05940W - 1105N05706W -
1018N05701W - 1121N06105W - 1135N06136W - 1231N06326W - 1449N06453W
AREA 2 OCEANIC: 1153N05711W - 1046N05503W - 0912N05529W -
0936N05700W - 1008N05700W - 1153N05711W
BACK UP DATES: 261221 261222 261223"""


def test_inline_labels_separate_areas():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(TRINIDAD_INLINE_LABELS)

    assert [len(g) for g in groups] == [8, 6]
    assert groups[0][0] == pytest.approx((14.816667, -64.883333))
    assert groups[1][0] == pytest.approx((11.883333, -57.183333))


def test_chain_continuation_lines_stay_one_area():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(
        "AREA BOUNDED BY 1500N06500W\nTO 1600N06600W\nTHEN 1600N06500W"
    )
    assert len(groups) == 1 and len(groups[0]) == 3


# E field of B6082/26 (Mexico FIR): the text wraps between the latitude and
# the longitude of a pair, so lines start with a bare "10435W".
MEXICO_WRAPPED_PAIRS = """DANGEROUS AREA FOR REENTRY OF ROCKET LAUNCH, SPACEX STARSHIP FLT-16
   LATERAL LIMIT AREA FORMED BY THE UNION OF THE FLW POINTS:

    AREA MX4:
   2930N 10836W- 2951N 10834W - 2930N 10606W - 2923N 10541W - 2911N
   10435W - 2900N 10337W - 2846N 10225W - 2832N 10132W - 2820N 10052W -
   2804N 10001W - 2749N 09952W - 2758N 10017W - 2808N 10059W - 2820N
   10203W - 2838N 10327W - 2900N 10523W - 2904N 10536W - 2913N 10630W -
   2930N 10836W
   FIR MEXICO (MMFR)"""


def test_pairs_wrapped_across_lines_stay_one_area():
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(MEXICO_WRAPPED_PAIRS)

    assert [len(g) for g in groups] == [19]
    assert groups[0][4] == pytest.approx((29 + 11 / 60, -(104 + 35 / 60)))
    assert groups[0][13] == pytest.approx((28 + 20 / 60, -(102 + 3 / 60)))
    assert groups[0][0] == groups[0][-1]


def test_wrapped_longitude_alone_on_last_line_is_kept():
    """B6081/26 ends with a line holding only the last longitude."""
    from src.parsers.coord_parser import parse_coord_groups_from_text

    groups = parse_coord_groups_from_text(
        "AREA MX6:\n2555N 09712W - 2600N 09700W - 2600N 09625W - 2558N 09629W - 2555N\n"
        "   09712W\n   FIR MEXICO (MMFR)"
    )
    assert [len(g) for g in groups] == [5]
    assert groups[0][0] == groups[0][-1]
