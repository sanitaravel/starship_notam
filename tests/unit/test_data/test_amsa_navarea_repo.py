"""Unit tests for AMSA NAVAREA X persistence (``data.amsa_navarea_repo``)."""

from __future__ import annotations

import pytest

from src.data.amsa_navarea_repo import amsa_navarea_warnings

pytestmark = pytest.mark.usefixtures("initialized_db")


def _warning(**extra):
    return {
        "warning_id": "NAVAREA X 135/26",
        "number": "135/26",
        "issued_at": "2026-12-12T22:26:00Z",
        "chart": "AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL",
        "text": "SPACE DEBRIS DANGER AREA BOUNDED BY:\n24-57.39S 070-55.71E",
        "starship": False,
        "reentry": True,
        "space_debris": True,
        "areas": [{"label": "", "coords": [[-24.9565, 70.9285], [-15.93, 98.52], [-15.29, 98.23]]}],
        "windows": [["2026-12-20T21:08:00Z", "2026-12-20T23:30:00Z"]],
        **extra,
    }


def test_new_warning_needs_post_with_json_decoded(db_path):
    assert amsa_navarea_warnings.save(_warning(), db_path) == "inserted"

    [row] = amsa_navarea_warnings.needing_post(db_path)

    assert row["warning_id"] == "NAVAREA X 135/26"
    assert row["starship"] is False
    assert row["areas"][0]["coords"][0] == [-24.9565, 70.9285]
    assert row["windows"] == [["2026-12-20T21:08:00Z", "2026-12-20T23:30:00Z"]]
    assert "areas_json" not in row


def test_named_warning_keeps_its_flag(db_path):
    amsa_navarea_warnings.save(_warning(starship=True), db_path)

    [row] = amsa_navarea_warnings.needing_post(db_path)

    assert row["starship"] is True


def test_posted_warning_is_not_reposted(db_path):
    amsa_navarea_warnings.save(_warning(), db_path)
    amsa_navarea_warnings.mark_posted("NAVAREA X 135/26", "9", db_path)

    assert amsa_navarea_warnings.save(_warning(), db_path) == "unchanged"
    assert amsa_navarea_warnings.save(_warning(text="CORRECTED"), db_path) == "updated"
    assert amsa_navarea_warnings.needing_post(db_path) == []


def test_warning_without_key_is_skipped(db_path):
    assert amsa_navarea_warnings.save({"number": "1/26"}, db_path) == "skipped"
