"""Unit tests for NGA NAVAREA IV warning parsing (``parsers.nga_navarea_parser``)."""

from __future__ import annotations

import json

from src.parsers.nga_navarea_parser import parse_nga_navarea_api, parse_nga_navarea_text

# msi.nga.mil/apology_objects/DailyMemIV.txt on 2026-12-15 (in force as of
# 9 Dec), abridged: the header, a broadcast outage, a Wallops rocket launch
# (circles, a primary day plus alternate days) and a survey polygon.
TEXT_LIST = """NAVAREA IV IN FORCE AS OF 091440Z DEC.

To receive Broadcast Warning messages via email, go to
msi.nga.mil and click on the 'NAVIGATION WARNINGS' button
under the 'Subscription Services' section.

091347Z DEC 26
NAVAREA IV 1196/26.
WESTERN NORTH ATLANTIC.
STRAITS OF FLORIDA.
FLORIDA.
USCG REMOTE COMMUNICATION FACILITY MIAMI (A)
25-30.00N 080-23.00W NAVTEX SERVICES OFF AIR,
DSC AND HF SERVICES UNRELIABLE.

010125Z DEC 26
NAVAREA IV 1194/26.
NORTH ATLANTIC.
VIRGINIA.
1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING
   141730Z TO 142315Z DEC, ALTERNATE
   1730Z TO 2315Z DAILY 15 THRU 17 DEC
   IN AREAS WITHIN:
   A. 11 MILES OF 37-45.92N 075-19.38W.
   B. 106 MILES OF 35-06.89N 070-49.28W.
   C. 256 MILES OF 28-31.61N 061-58.80W.
   D. 446 MILES OF 09-12.35N 041-36.43W.
2. CANCEL THIS MSG 180015Z DEC 26.

082214Z DEC 26
NAVAREA IV 1188/26.
NORTH ATLANTIC.
1. UNDERWATER OPERATIONS IN PROGRESS UNTIL
   31 DEC BY M/V NORMAND SAMSON
   IN AREA BOUND BY
   08-08.28N 056-59.56W, 08-08.27N 056-55.13W,
   08-02.83N 056-55.13W, 08-02.83N 056-59.56W.
   WIDE BERTH REQUESTED.
2. CANCEL THIS MSG 010001Z JAN 27.
"""

# The Starship Flight 16 launch corridor, NAVAREA IV 2021/26, as the
# broadcast-warning API would return it. The API was down for maintenance
# when this source was written, so the text and authority are rebuilt from the warning's
# published card (number, regions, windows, two areas from Starbase to the
# Yucatan Channel) in NGA's rocket-launch wording; the vertices are
# approximate. The fields are those of a real API response (an archived
# HYDROPAC warning), and the second item is a HYDROPAC warning the
# navArea filter must drop.
STARSHIP_TEXT = (
    "WESTERN NORTH ATLANTIC.\n"
    "CARIBBEAN SEA.\n"
    "TEXAS.\n"
    "1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING\n"
    "   2100Z TO 2255Z DAILY 20 THRU 22 DEC\n"
    "   AND 04 THRU 07 JAN IN AREAS BOUND BY:\n"
    "   A. 25-59.70N 097-09.00W, 26-00.00N 096-30.00W,\n"
    "      25-15.00N 095-00.00W, 25-30.00N 096-40.00W.\n"
    "   B. 25-59.70N 097-09.00W, 25-55.00N 095-50.00W,\n"
    "      21-50.00N 084-00.00W, 19-20.00N 081-10.00W,\n"
    "      19-05.00N 081-30.00W, 22-30.00N 091-00.00W.\n"
    "2. CANCEL THIS MSG 080055Z JAN 27.\n"
)
API_RESPONSE = json.dumps({
    "broadcast-warn": [
        {
            "msgYear": 2026, "msgNumber": 2021, "navArea": "4", "subregion": "26,11",
            "text": STARSHIP_TEXT, "status": "A", "issueDate": "141530Z DEC 2026",
            "authority": "SPACEX 0/26 141500Z DEC 26.", "cancelDate": None,
            "cancelNavArea": None, "cancelMsgYear": None, "cancelMsgNumber": None,
            "number": 2021, "year": 2026, "area": "4",
        },
        {
            "msgYear": 2022, "msgNumber": 3765, "navArea": "P", "subregion": "75",
            "text": "GREAT AUSTRALIAN BIGHT.\nAUSTRALIA.\nDNC 05.\n", "status": "C",
            "issueDate": "312256Z DEC 2022", "authority": "JRCC AUSTRALIA 8846/22.",
        },
    ]
})


def test_api_keeps_navarea_iv_only():
    [warning] = parse_nga_navarea_api(API_RESPONSE)

    assert warning["warning_id"] == "NAVAREA IV 2021/26"
    assert warning["number"] == "2021/26"
    assert warning["issued_at"] == "2026-12-14T15:30:00Z"
    assert warning["authority"] == "SPACEX 0/26 141500Z DEC 26."
    assert warning["regions"] == ["WESTERN NORTH ATLANTIC", "CARIBBEAN SEA", "TEXAS"]
    assert warning["rocket"] is True
    assert warning["starship"] is False


def test_api_daily_windows_roll_into_the_next_year():
    [warning] = parse_nga_navarea_api(API_RESPONSE)

    assert warning["windows"] == [
        ["2026-12-20T21:00:00Z", "2026-12-20T22:55:00Z"],
        ["2026-12-21T21:00:00Z", "2026-12-21T22:55:00Z"],
        ["2026-12-22T21:00:00Z", "2026-12-22T22:55:00Z"],
        ["2027-01-04T21:00:00Z", "2027-01-04T22:55:00Z"],
        ["2027-01-05T21:00:00Z", "2027-01-05T22:55:00Z"],
        ["2027-01-06T21:00:00Z", "2027-01-06T22:55:00Z"],
        ["2027-01-07T21:00:00Z", "2027-01-07T22:55:00Z"],
    ]


def test_api_lettered_areas():
    [warning] = parse_nga_navarea_api(API_RESPONSE)

    assert [a["label"] for a in warning["areas"]] == ["A", "B"]
    assert warning["areas"][0]["coords"][0] == [25.995, -97.15]
    assert len(warning["areas"][1]["coords"]) == 6


def test_api_maintenance_page_is_none():
    assert parse_nga_navarea_api("<!DOCTYPE html><html>under maintenance</html>") is None
    assert parse_nga_navarea_api('{"other": []}') is None


def test_text_list_blocks():
    warnings = parse_nga_navarea_text(TEXT_LIST)

    assert [w["warning_id"] for w in warnings] == [
        "NAVAREA IV 1196/26", "NAVAREA IV 1194/26", "NAVAREA IV 1188/26",
    ]
    assert warnings[0]["issued_at"] == "2026-12-09T13:47:00Z"
    assert warnings[0]["regions"] == ["WESTERN NORTH ATLANTIC", "STRAITS OF FLORIDA", "FLORIDA"]
    assert warnings[0]["authority"] == ""


def test_text_rocket_launch_with_circles_and_alternate_days():
    launch = parse_nga_navarea_text(TEXT_LIST)[1]

    assert launch["rocket"] is True
    assert launch["areas"] == []  # circles are not drawn
    assert launch["windows"] == [
        ["2026-12-14T17:30:00Z", "2026-12-14T23:15:00Z"],
        ["2026-12-15T17:30:00Z", "2026-12-15T23:15:00Z"],
        ["2026-12-16T17:30:00Z", "2026-12-16T23:15:00Z"],
        ["2026-12-17T17:30:00Z", "2026-12-17T23:15:00Z"],
    ]
    assert launch["text"].startswith("NORTH ATLANTIC.\nVIRGINIA.\n1. HAZARDOUS OPERATIONS")


def test_text_unlabelled_polygon():
    survey = parse_nga_navarea_text(TEXT_LIST)[2]

    assert survey["rocket"] is False
    [area] = survey["areas"]
    assert area["label"] == ""
    assert area["coords"][0] == [8.138, -56.992667]
    assert len(area["coords"]) == 4
    assert survey["windows"] == []


def test_text_without_header_is_none():
    assert parse_nga_navarea_text("<html>error</html>") is None
