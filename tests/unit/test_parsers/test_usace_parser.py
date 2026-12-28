"""Tests for the USACE notice and permit parsers, built from real responses.

Applicants' names are replaced by an invented one.
"""

from __future__ import annotations

import json

import pytest

from src.core import config
from src.parsers.usace_parser import (
    ORM_PAGE_URL,
    RRS_PAGE_URL,
    MatchRules,
    file_number,
    matches,
    parse_orm_actions,
    parse_rrs_documents,
    parse_rrs_notices,
    parse_usace_feed,
)

RULES = MatchRules(
    names=config.USACE_NAME_PATTERNS,
    excluded=config.USACE_EXCLUDED_PATTERNS,
    florida_places=config.USACE_FLORIDA_PLACES,
    florida_box=config.USACE_FLORIDA_BOX,
    louisiana_places=config.USACE_LOUISIANA_PLACES,
    applicants=(),
)


@pytest.mark.parametrize(
    "text",
    [
        "SpaceX / Starbase Haul Route / SP / South Bay / Cameron Co.",
        "Space X LC 39A- Landing Zones-Pre-app",
        "Space- X-Project Ignition-NASA",
        "Space Exploration Technologies AJD/NPR / Grande, Rio",
        "Coastal Connect:, LLC.-Natural Gas Pipeline-near FSR 528 to NASA Causeway.",
    ],
)
def test_names_match_anywhere(text):
    assert matches(text, RULES)


@pytest.mark.parametrize(
    "text",
    [
        "CFJM Holdings LLC dba Starship Marina LLC - Marina Bay Marina Expansion",
        "YACHT STARSHIP DINING CRUISES, LLC / REPLACE EXISTING MOORING BARGE",
        "Maintenance Dredging of Dogleg Canal",
        "Kelley Park BAS - Dredging, Boat Ramp, Kayak Launch",
        "a 10-foot space x 20-foot slip",
    ],
)
def test_unrelated_files_do_not_match(text):
    assert not matches(text, RULES)


def test_florida_place_needs_the_box():
    inside, flagler = (-80.66821, 28.54709), (-81.17678, 29.47588)

    assert matches("KSC-Roberts Road Onsite North", RULES, district="SAJ", coordinates=inside)
    assert not matches(
        "Bulldog Drive to Roberts Road", RULES, district="SAJ", coordinates=flagler
    )
    assert not matches("Roberts Road", RULES, district="SAJ")


def test_louisiana_place_counts_only_in_its_feed():
    text = "wharf on the Freshwater Bayou Channel"

    assert matches(text, RULES, district="MVN", feed=True)
    assert not matches(text, RULES, district="MVN")
    assert not matches(text, RULES, district="SWG", feed=True)


def test_known_applicant_matches_only_when_configured():
    assert not matches("Site 12", RULES, applicant="Jane Sample")
    assert matches(
        "Site 12", RULES._replace(applicants=("Jane Sample",)), applicant="jane sample"
    )


def test_company_in_the_applicant_field_matches():
    assert matches("Bank - Rockhands", RULES, applicant="Jane Sample-SpaceX")


def test_file_number_drops_suffixes():
    assert file_number("MVN-2026-00521-SGG") == "MVN-2026-00521"
    assert file_number("Public Notice - SWG-2025-00405 – Rockhands") == "SWG-2025-00405"
    assert file_number("Weir gate") == ""


RRS_NOTICE = {
    "publicNoticeID": 13585319,
    "description": "Construct, operate, and maintain a moderate-draft  Gulf wharf.",
    "districtCode": "MVN",
    "district": "New Orleans",
    "daNumber": "MVN-2026-00521-SGG",
    "projectName": "SpaceX, Southwest Louisiana Infrastructure Improvement Project- Vermilion",
    "actionType": "SP",
    "startDate": "2026-12-28T00:00:00Z",
    "commentsEndDate": "2027-01-27T00:00:00Z",
    "applicantName": "Jane  Sample",
    "applicantCompany": "Space Exploration Technologies Corp.",
    "urls": None,
    "keywords": "SpaceX, Wharf facility, Intermodal dock",
    "latitude": 29.54568,
    "longitude": -92.30988,
    "county": "Vermilion Parish",
    "state": ["LA"],
}
OTHER_NOTICE = {
    **RRS_NOTICE,
    "daNumber": "SAJ-2024-04271",
    "projectName": "Liza Jackson Park Improvements",
    "description": "boat ramp",
    "keywords": None,
    "applicantCompany": "City of Fort Walton Beach",
}


def _rrs(*notices):
    return json.dumps(
        {"status": "Success", "data": {"publicNotices": notices, "totalFilteredCount": 1}}
    )


def test_rrs_notice():
    events = parse_rrs_notices(_rrs(RRS_NOTICE, OTHER_NOTICE), RULES)

    assert events == [
        {
            "event_key": "MVN-2026-00521:notice:2026-12-28",
            "file_number": "MVN-2026-00521",
            "kind": "notice",
            "event_date": "2026-12-28",
            "region": "louisiana",
            "project_name": RRS_NOTICE["projectName"],
            "description": "Construct, operate, and maintain a moderate-draft Gulf wharf.",
            "place": "Vermilion Parish, LA",
            "applicant_company": "Space Exploration Technologies Corp.",
            "permit_type": "",
            "comments_end": "2027-01-27",
            "document_url": "",
            "page_url": f"{RRS_PAGE_URL}?search=MVN-2026-00521-SGG",
            "latitude": 29.54568,
            "longitude": -92.30988,
            "notice_id": "13585319",
        }
    ]
    assert "Jane" not in repr(events)


def test_rrs_nulls():
    nulls = dict.fromkeys(
        ("applicantCompany", "applicantName", "county", "state", "latitude", "longitude",
         "description", "keywords", "commentsEndDate")
    )

    (event,) = parse_rrs_notices(_rrs({**RRS_NOTICE, **nulls}), RULES)

    assert event["applicant_company"] == event["place"] == event["comments_end"] == ""
    assert event["description"] == ""
    assert event["latitude"] is None and event["longitude"] is None


def test_rrs_documents():
    def body(urls):
        return json.dumps({"status": "Success", "data": {**RRS_NOTICE, "urls": urls}})

    assert parse_rrs_documents(body(["https://example.test/a.pdf"])) == [
        "https://example.test/a.pdf"
    ]
    assert parse_rrs_documents(body(None)) == []


def _item(title, description="", date="Thu, 10 Sep 2026 14:01:18 GMT", link="https://example.test/n"):
    pub = f"<pubDate>{date}</pubDate>" if date else ""
    return (
        f"<item><title>{title}</title><link>{link}</link>"
        f"<description>{description}</description>{pub}</item>"
    )


def _feed(*items):
    return (
        '<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>'
        f"<title>Public Notices</title>{''.join(items)}</channel></rss>"
    )


def test_swg_feed():
    (event,) = parse_usace_feed(
        _feed(
            _item(
                "SWG-2026-00492 (SpaceX / Starbase Haul Route / SP / South Bay / Cameron Co.)",
                "The applicant proposes a 2.7-mile heavy haul route.&lt;br/&gt; \n\n",
            ),
            _item("SWG-2026-00615 (Texas Gateway Project)", "A terminal."),
        ),
        "SWG",
        RULES,
    )

    assert event["event_key"] == "SWG-2026-00492:notice:2026-09-10"
    assert event["region"] == "texas"
    assert event["project_name"] == "SpaceX / Starbase Haul Route / SP / South Bay / Cameron Co."
    assert event["description"] == "The applicant proposes a 2.7-mile heavy haul route."
    assert event["page_url"] == "https://example.test/n"


def test_swg_feed_title_with_dashes():
    (event,) = parse_usace_feed(
        _feed(_item("SWG-2012-00381 - SPACE EXPLORATION TECHNOLOGIES, INC (SPACEX) - wetlands")),
        "SWG",
        RULES,
    )

    assert event["project_name"] == "SPACE EXPLORATION TECHNOLOGIES, INC (SPACEX) - wetlands"


def test_mvn_feed():
    item = _item(
        "MVN-2026-00521-SGG",
        "A Gulf wharf on the Freshwater Bayou  Channel.&lt;br/&gt;",
        "Mon, 28 Dec 2026 11:00:00 GMT",
    )

    (event,) = parse_usace_feed(_feed(item, item), "MVN", RULES)

    assert event["event_key"] == "MVN-2026-00521:notice:2026-12-28"
    assert event["project_name"] == ""
    assert event["description"] == "A Gulf wharf on the Freshwater Bayou Channel."


def test_feed_skips_broken_items():
    events = parse_usace_feed(
        _feed(
            _item("SpaceX notice without a number"),
            _item("SWG-2026-00001 (SpaceX)", date=""),
            _item("SWG-2026-00002 (SpaceX)"),
        ),
        "SWG",
        RULES,
    )

    assert [e["file_number"] for e in events] == ["SWG-2026-00002"]


def _action(number, vtype, name="SpaceX", at=(-97.15477, 25.99624), **properties):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": list(at)},
        "properties": {
            "daNumber": number, "vtype": vtype, "projectName": name, "org": number[:3],
            **properties,
        },
    }


def _orm(*features):
    return json.dumps({"results": {"type": "FeatureCollection", "features": features}})


def test_orm_actions():
    applicant = "Jane Sample-SpaceX, Space Exploration Technologies Corp."
    issued = {"permitType": "Standard Permit", "applicant": applicant}

    events = parse_orm_actions(
        _orm(
            _action("SWG-2012-00381", "issued", vdate="20140930", **issued),
            _action("SWG-2012-00381", "issued", vdate="20260130", **issued),
            _action("SWG-2012-00381", "issued", vdate="20240415", **issued),
            _action("SWG-2012-00381", "nepa_ea", pnDate="08/27/2025", applicant=applicant),
            _action("SAJ-2011-02968", "issued", name="Bulldog Drive to Roberts Road",
                    at=(-81.17678, 29.47588), vdate="20130110"),
        ),
        RULES,
    )

    assert [e["event_key"] for e in events] == [
        "SWG-2012-00381:permit:2014-09-30",
        "SWG-2012-00381:permit:2026-01-30",
        "SWG-2012-00381:permit:2024-04-15",
        "SWG-2012-00381:notice:2025-08-27",
    ]
    assert events[0]["permit_type"] == "Standard Permit"
    assert events[0]["page_url"] == ORM_PAGE_URL
    assert (events[0]["longitude"], events[0]["latitude"]) == (-97.15477, 25.99624)
    assert "Jane" not in repr(events)


def test_orm_determination():
    (event,) = parse_orm_actions(
        _orm(_action("SWG-2026-00287", "jds", vdate="20260702", ajdUrl="https://example.test/jd.pdf")),
        RULES,
    )

    assert event["event_key"] == "SWG-2026-00287:determination:2026-07-02"
    assert event["document_url"] == "https://example.test/jd.pdf"


def test_determination_link_to_a_general_page_is_dropped():
    page = "https://www.sad.usace.army.mil/Missions/Regulatory/Florida/"

    (event,) = parse_orm_actions(
        _orm(_action("SAJ-2026-01167", "jds", vdate="20260608", ajdUrl=page)), RULES
    )

    assert event["document_url"] == ""


def test_orm_ignores_other_actions():
    assert (
        parse_orm_actions(
            _orm(
                _action("SWG-2026-00001", "wrda", vdate="20260702"),
                _action("SWG-2026-00002", "emergency", vdate="20260702"),
                _action("SWG-2026-00003", "nepa_ea"),
                _action("SWG-2026-00004", "issued", vdate="soon"),
            ),
            RULES,
        )
        == []
    )


def test_applicant_name_is_removed_from_the_text():
    notice = {
        **RRS_NOTICE,
        "applicantName": "Jane Sample",
        "projectName": "Sample, Jane / SpaceX dock",
        "description": "Jane Q. Sample proposes a dock. JANE  SAMPLE lives nearby.",
        "applicantCompany": "Jane Sample",
    }

    (event,) = parse_rrs_notices(_rrs(notice), RULES)

    assert event["project_name"] == "SpaceX dock"
    assert event["description"] == "proposes a dock. lives nearby."
    assert event["applicant_company"] == ""


def test_configured_name_is_removed_from_every_source():
    rules = RULES._replace(applicants=("Jane Sample",))
    action = _action("SWG-2026-00001", "issued", name="Sample, Jane / Site 12",
                     vdate="20260702", applicant="Jane Sample")
    item = _item("SWG-2026-00002 (SpaceX / Jane Sample / SP)", "By Jane Sample.")

    events = parse_orm_actions(_orm(action), rules) + parse_usace_feed(_feed(item), "SWG", rules)

    assert events[0]["project_name"] == "Site 12"
    assert len(events) == 2
    assert not any(
        "Jane" in e["project_name"] + e["description"] for e in events
    )


def test_company_in_the_name_field_is_kept_in_the_text():
    company = "Space Exploration Technologies"
    notice = {**RRS_NOTICE, "applicantName": company, "applicantCompany": company}

    (event,) = parse_rrs_notices(_rrs(notice), RULES)

    assert event["applicant_company"] == company


def test_answers_without_any_entry_raise():
    """The country always has open notices, and the search known files."""
    with pytest.raises(ValueError):
        parse_rrs_notices(_rrs(), RULES)
    with pytest.raises(ValueError):
        parse_orm_actions(_orm(), RULES)
    with pytest.raises(ValueError):
        parse_usace_feed(_feed(), "SWG", RULES)


def test_rrs_error_status_raises():
    body = json.dumps({"status": "Error", "data": {"publicNotices": [RRS_NOTICE]}})

    with pytest.raises(ValueError):
        parse_rrs_notices(body, RULES)


@pytest.mark.parametrize("body", ["<html>", "{}", "[]", '{"status": "Error", "data": null}'])
def test_wrong_format_raises(body):
    with pytest.raises(ValueError):
        parse_rrs_notices(body, RULES)
    with pytest.raises(ValueError):
        parse_orm_actions(body, RULES)
    with pytest.raises(ValueError):
        parse_rrs_documents(body)


@pytest.mark.parametrize("body", ["<html>", "<html><body>Access Denied</body></html>"])
def test_feed_in_a_wrong_format_raises(body):
    with pytest.raises(ValueError):
        parse_usace_feed(body, "SWG", RULES)
