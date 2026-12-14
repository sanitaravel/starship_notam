"""Unit tests for USCG Local Notice to Mariners parsing (``parsers.uscg_lnm_parser``)."""

from __future__ import annotations

import json

from src.parsers.uscg_lnm_parser import parse_lnm_file_index, parse_uscg_lnm_layer

LAYERS = ("spaceOpsPoly_", "spaceOps_", "spaceOpsLine_")


def _feature(uid, description, geometry=None, atu=14, waterway="NAVAREA XII", **props):
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {
            "ESRI_OID": uid,
            "MSI_UID": uid,
            "ATU": atu,
            "TITLE": f"{waterway}/Space Operations/Hazardous Warning Area/Commercial (Hazardous)",
            "STATUS": "Approved",
            "MSI_GROUP": "Space Operations",
            "SUB_CATEGORY": "Hazardous Warning Area",
            "TYPE": "Commercial (Hazardous)",
            "WATERWAY_NAME": waterway,
            "CREATE_DATE": 1796252123000,
            "MODIFIED_DATE": 1797277594000,
            "BEGIN_DATE": 1797724800000,
            "END_DATE": 1799539199000,
            "DESCRIPTION": description,
            "COORDINATES_TYPE": "Polygon",
            **props,
        },
    }


def _layer(*features):
    return json.dumps({"type": "FeatureCollection", "features": list(features)})


# spaceOpsPoly_1.geojson on 2026-12-14, LNM 59524, vertex list trimmed.
REENTRY_TEXT = (
    "Potential for space debris from the reentry of the Starship-Super Heavy Starship | "
    "Flight 16 | Starlink g31-3 Stage 2.\n\nHazardous operations space debris daily from "
    "December 20, 2026 to January 8, 2027 between 1032-1716 HST (2032-0316 UTC) and in an "
    "area bounded by the following coordinates:\n09-09N 153-46E, \n10-48N 156-18E, \n"
    "08-48N 154-06E \n"
)
REENTRY = _feature(
    59524,
    REENTRY_TEXT,
    {
        "type": "Polygon",
        "coordinates": [[
            [-150.26667, 30.55], [-161.23333, 28.51667], [-179.11667, 20.2],
            [-150.25, 29.38333], [-150.26667, 30.55],
        ]],
    },
)

# Weekly LNM, Heartland Gulf, week 45 of 2026 (Starship Flight 15), abridged.
LAUNCH_TEXT = (
    "On November 13, 2026, between 2245Z and 0040Z, on November 14, 2026, rocket "
    "launching operations are scheduled to take place near Boca Chica, TX. Back-up launch "
    "dates and times include the following: • 142245Z NOV 26 to 150040Z NOV 26 • "
    "152245Z NOV 26 to 160040Z NOV 26 • Navigation hazards from rocket launching activity "
    "may include, free falling debris."
)
LANDING_TEXT = (
    "Space vehicle reentry operations, which may be hazardous to surface vessels, may take "
    "place within portions of the following hazard area for Starship Flight 15: A. Reentry "
    "Hazard Area: 25-56-00N 097-09-00W, 25-56-00N 097-05-00W and 25-58-00N 097-12-00W. "
    "Primary and backup reentry day hazard periods include: • 14/2108Z Nov 26 to "
    "15/0014Z Nov 26 • 15/2108Z Nov 26 to 16/0014Z Nov 26 •"
)

FALCON_TEXT = (
    "Hazardous operations will be conducted for Space X, Starlink g15-21 Launch Operations."
)


def test_file_index_lists_each_file_of_the_layers():
    index = json.dumps({
        "spaceOps_": {"counter": 1, "timestamp": 1795608002},
        "spaceOpsLine_": {"counter": 0, "timestamp": 1785159382},
        "spaceOpsPoly_": {"counter": 2, "timestamp": 1797285604},
        "buoys_": {"counter": 12, "timestamp": 1797285604},
    })

    assert parse_lnm_file_index(index, LAYERS) == [
        "spaceOpsPoly_1.geojson",
        "spaceOpsPoly_2.geojson",
        "spaceOps_1.geojson",
    ]


def test_file_index_junk_is_none():
    assert parse_lnm_file_index("<html>maintenance</html>", LAYERS) is None
    assert parse_lnm_file_index("[1, 2]", LAYERS) is None


def test_reentry_item():
    [item] = parse_uscg_lnm_layer(_layer(REENTRY))

    assert item["msi_uid"] == "59524"
    assert item["district"] == "14"
    assert item["waterway"] == "NAVAREA XII"
    assert item["sub_category"] == "Hazardous Warning Area"
    assert item["status"] == "Approved"
    assert item["starship"] is True
    assert item["flight"] == "16"
    assert item["begin_at"] == "2026-12-20T00:00:00Z"
    assert item["end_at"] == "2027-01-09T23:59:59Z"
    assert item["modified_at"] == "2026-12-14T19:46:34Z"
    assert item["description"].startswith("Potential for space debris")
    assert item["description"].endswith("08-48N 154-06E")
    # GeoJSON [lon, lat] becomes [lat, lon].
    assert item["areas"] == [{"label": "", "coords": [
        [30.55, -150.26667], [28.51667, -161.23333], [20.2, -179.11667],
        [29.38333, -150.25], [30.55, -150.26667],
    ]}]
    assert item["windows"] == []


def test_launch_item_without_starship_named_counts_by_boca_chica():
    [item] = parse_uscg_lnm_layer(_layer(_feature(60001, LAUNCH_TEXT, atu=8)))

    assert item["starship"] is True
    assert item["flight"] == ""
    assert item["windows"] == [
        ["2026-11-13T22:45:00Z", "2026-11-14T00:40:00Z"],
        ["2026-11-14T22:45:00Z", "2026-11-15T00:40:00Z"],
        ["2026-11-15T22:45:00Z", "2026-11-16T00:40:00Z"],
    ]


def test_landing_item_windows_and_flight():
    [item] = parse_uscg_lnm_layer(_layer(_feature(60002, LANDING_TEXT, atu=8)))

    assert item["starship"] is True
    assert item["flight"] == "15"
    assert item["windows"] == [
        ["2026-11-14T21:08:00Z", "2026-11-15T00:14:00Z"],
        ["2026-11-15T21:08:00Z", "2026-11-16T00:14:00Z"],
    ]


def test_other_launches_are_not_starship():
    [item] = parse_uscg_lnm_layer(_layer(_feature(60385, FALCON_TEXT, atu=11)))

    assert item["starship"] is False


def test_multipolygon_gives_one_area_per_polygon_and_points_none():
    multi = {"type": "MultiPolygon", "coordinates": [
        [[[-97.0, 26.0], [-96.0, 26.0], [-96.0, 25.0], [-97.0, 26.0]]],
        [[[-90.0, 24.0], [-89.0, 24.0], [-89.0, 23.0], [-90.0, 24.0]]],
    ]}
    point = {"type": "Point", "coordinates": [-97.15, 25.99]}

    items = parse_uscg_lnm_layer(_layer(
        _feature(1, LANDING_TEXT, multi), _feature(2, LANDING_TEXT, point),
    ))

    assert [len(i["areas"]) for i in items] == [2, 0]
    assert items[0]["areas"][1]["coords"][0] == [24.0, -90.0]


def test_feature_without_uid_is_skipped():
    feature = _feature(None, REENTRY_TEXT)

    assert parse_uscg_lnm_layer(_layer(feature, REENTRY))[0]["msi_uid"] == "59524"
    assert len(parse_uscg_lnm_layer(_layer(feature, REENTRY))) == 1


def test_junk_layer_is_none_and_empty_layer_is_empty():
    assert parse_uscg_lnm_layer("<html>maintenance</html>") is None
    assert parse_uscg_lnm_layer('{"type": "Feature"}') is None
    assert parse_uscg_lnm_layer(_layer()) == []


def test_text_outline_in_both_vertex_styles():
    [reentry, landing] = parse_uscg_lnm_layer(_layer(
        REENTRY, _feature(60002, LANDING_TEXT, atu=8),
    ))

    assert reentry["outline"] == [[9.15, 153.766667], [10.8, 156.3], [8.8, 154.1]]
    assert landing["outline"] == [
        [25.933333, -97.15], [25.933333, -97.083333], [25.966667, -97.2],
    ]
