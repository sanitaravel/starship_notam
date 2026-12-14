"""Unit tests for USCG LNM persistence (``data.uscg_lnm_repo``)."""

from __future__ import annotations

import pytest

from src.data.uscg_lnm_repo import uscg_lnm_notices

pytestmark = pytest.mark.usefixtures("initialized_db")


def _notice(**extra):
    return {
        "notice_key": "LNM 59523",
        "msi_uids": ["59523", "59524"],
        "district": "14",
        "title": "NAVAREA XII/Space Operations/Hazardous Warning Area/Commercial (Hazardous)",
        "waterway": "Sector Honolulu; NAVAREA XII",
        "sub_category": "Hazardous Warning Area",
        "status": "Approved",
        "description": "Potential for space debris from the reentry of Starship Flight 16.",
        "begin_at": "2026-12-20T00:00:00Z",
        "end_at": "2027-01-09T23:59:59Z",
        "modified_at": "2026-12-14T19:46:34Z",
        "flight": "16",
        "starship": True,
        "areas": [{"label": "", "coords": [[30.55, -150.27], [20.2, -179.12], [30.55, -150.27]]}],
        "windows": [],
        **extra,
    }


def test_new_notice_needs_post_with_json_decoded(db_path):
    assert uscg_lnm_notices.save(_notice(), db_path) == "inserted"

    [row] = uscg_lnm_notices.needing_post(db_path)

    assert row["msi_uids"] == ["59523", "59524"]
    assert row["areas"][0]["coords"][1] == [20.2, -179.12]
    assert row["windows"] == []
    assert row["flight"] == "16"
    assert row["is_new"] is True
    assert "areas_json" not in row and "msi_uids_json" not in row


def test_edited_notice_is_posted_again_as_an_update(db_path):
    uscg_lnm_notices.save(_notice(), db_path)
    uscg_lnm_notices.mark_posted("LNM 59523", "7", db_path)

    # modified_at and status alone do not count as a change.
    assert uscg_lnm_notices.save(
        _notice(modified_at="2026-12-15T00:00:00Z", status="Published"), db_path
    ) == "unchanged"
    assert uscg_lnm_notices.needing_post(db_path) == []

    assert uscg_lnm_notices.save(_notice(end_at="2027-01-12T23:59:59Z"), db_path) == "updated"
    [row] = uscg_lnm_notices.needing_post(db_path)
    assert row["end_at"] == "2027-01-12T23:59:59Z"
    assert row["is_new"] is False


def test_notice_without_key_is_skipped(db_path):
    assert uscg_lnm_notices.save({"msi_uids": ["1"]}, db_path) == "skipped"
