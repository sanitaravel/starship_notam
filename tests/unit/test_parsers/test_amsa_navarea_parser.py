"""Unit tests for AMSA NAVAREA X warning parsing (``parsers.amsa_navarea_parser``)."""

from __future__ import annotations

from src.parsers.amsa_navarea_parser import parse_amsa_navarea_page

# The AMSA MSI page on 2026-12-14, abridged: one safety message header,
# NAVAREA X 135/26 (likely Starship Flight 16), 136/26 (another launch's
# fallout), part of 137/26 (a re-entry with a listed schedule) and one
# AUSCOAST warning.
PAGE = """
<html><body><div>
    <hr/>
    <p>Part 1. Safety Messages:</p>
    <hr/>
    <p>Part 2. NAVAREA X warnings:</p>
<br />SECURITE<br />FM JRCC AUSTRALIA 122226Z DEC 26<br />NAVAREA X 135/26<br />CHART AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL<br />SPACE DEBRIS DANGER AREA BOUNDED BY:<br />24-57.39S 070-55.71E<br />27-29.03S 072-07.66E<br />22-31.79S 085-38.97E<br />15-55.91S 098-31.41E<br />15-17.56S 098-14.07E<br />15-15.89S 095-26.02E<br />20-42.39S 083-30.04E<br />24-57.39S 070-55.71E<br />HAZARDOUS OPERATIONS SPACE DEBRIS RE-ENTRY<br />BETWEEN 2108 UTC AND 2330 UTC ON<br />20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027.<br />NNNNNNNN                <br/>
<br />SECURITE<br />FM JRCC AUSTRALIA 130506Z DEC 26<br />NAVAREA X 136/26<br />CHART AUS 4070 - INDIAN OCEAN SOUTHERN PART<br />1. SPACE DEBRIS DANGER AREA BOUNDED BY:<br />A. 13-16.00S 091-31.00E<br />B. 13-37.00S 093-12.00E<br />C. 38-26.00S 087-07.00E<br />D. 38-02.00S 085-01.00E<br />E. 13-16.00S 091-31.00E<br />2. HAZARDOUS OPERATIONS ROCKET LAUNCH FALLOUT<br />DAILY FROM 18 DEC 2026 TO 16 JAN 2027<br />BETWEEN 0255 UTC AND 0411 UTC.<br />NNNN                <br/>
<br />SECURITE<br />FM JRCC AUSTRALIA 141308Z DEC 26<br />NAVAREA X 137/26<br />CHART AUS 4070 - INDIAN OCEAN SOUTHERN PART<br />1. SPACE DEBRIS DANGER AREA 90NM EITHER SIDE OF<br />CENTRELINE, INCLUDING 90NM RADIUS AROUND ENDPOINTS:<br />A. 42-41.00S 083-08.00E<br />B. 48-43.00S 099-49.00E<br />C. 51-48.00S 119-39.00E<br />2. HAZARDOUS OPERATIONS SPACE DEBRIS RE-ENTRY<br />BETWEEN:<br />1114 UTC AND 1430 UTC ON 19 DEC 2026,<br />1047 UTC AND 1403 UTC ON 20 DEC 2026.<br />NNNN                <br/>
        <hr />
        <p>Part 3. Coastal warnings:</p>
            <p>AUSCOAST coastal warning - area A: nil</p>
<br />SECURITE<br />FM JRCC AUSTRALIA 052222Z AUG 26<br />AUSCOAST WARNING 267/26<br />DRILL RIG JANSZ FCS/995031119 IN POSITION 19-52.73S 114-36.50E<br />2.5 NM CLEARANCE REQUESTED.<br />NNNN        <br/>
</div></body></html>
"""


def test_navarea_warnings_only():
    warnings = parse_amsa_navarea_page(PAGE)

    assert [w["warning_id"] for w in warnings] == [
        "NAVAREA X 135/26", "NAVAREA X 136/26", "NAVAREA X 137/26",
    ]


def test_reentry_corridor():
    warning = parse_amsa_navarea_page(PAGE)[0]

    assert warning["number"] == "135/26"
    assert warning["issued_at"] == "2026-12-12T22:26:00Z"
    assert warning["chart"] == "AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL"
    assert warning["text"].startswith("SPACE DEBRIS DANGER AREA BOUNDED BY:\n24-57.39S 070-55.71E")
    assert warning["text"].endswith("20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027.")
    assert warning["reentry"] is True
    assert warning["space_debris"] is True
    assert warning["starship"] is False
    [area] = warning["areas"]
    assert len(area["coords"]) == 8
    assert area["coords"][0] == [-24.9565, 70.9285]
    assert area["coords"][3] == [-15.931833, 98.523500]
    # 20, 21, 22 Dec and 4, 5, 6, 7 Jan.
    assert len(warning["windows"]) == 7
    assert warning["windows"][0] == ["2026-12-20T21:08:00Z", "2026-12-20T23:30:00Z"]
    assert warning["windows"][3] == ["2027-01-04T21:08:00Z", "2027-01-04T23:30:00Z"]


def test_fallout_area_is_not_a_reentry():
    warning = parse_amsa_navarea_page(PAGE)[1]

    assert warning["reentry"] is False
    assert warning["space_debris"] is True
    assert warning["areas"][0]["coords"][1] == [-13.616667, 93.2]
    assert warning["windows"] == []  # "DAILY FROM ... BETWEEN" without "ON"


def test_listed_schedule_windows():
    warning = parse_amsa_navarea_page(PAGE)[2]

    assert warning["windows"] == [
        ["2026-12-19T11:14:00Z", "2026-12-19T14:30:00Z"],
        ["2026-12-20T10:47:00Z", "2026-12-20T14:03:00Z"],
    ]


def test_window_past_midnight_ends_next_day():
    page = (
        "<br />SECURITE<br />FM JRCC AUSTRALIA 010000Z DEC 26<br />NAVAREA X 140/26<br />"
        "SPACE DEBRIS RE-ENTRY BETWEEN 2330 UTC AND 0115 UTC ON 05 DEC 2026.<br />NNNN"
    )

    [warning] = parse_amsa_navarea_page(page)

    assert warning["windows"] == [["2026-12-05T23:30:00Z", "2026-12-06T01:15:00Z"]]
    assert warning["chart"] == ""
    assert warning["areas"] == []


def test_page_without_messages_is_none():
    assert parse_amsa_navarea_page("<html><p>Service unavailable</p></html>") is None
    assert parse_amsa_navarea_page("") is None
