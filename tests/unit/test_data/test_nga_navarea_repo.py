"""Unit tests for NGA NAVAREA IV persistence (``data.nga_navarea_repo``)."""

from __future__ import annotations

import pytest

from src.data.nga_navarea_repo import nga_navarea_warnings
from src.data.uscg_bnm_repo import uscg_bnm_notices

pytestmark = pytest.mark.usefixtures("initialized_db")


def _warning(**extra):
    return {
        "warning_id": "NAVAREA IV 2021/26",
        "number": "2021/26",
        "issued_at": "2026-12-14T15:30:00Z",
        "authority": "",
        "regions": ["WESTERN NORTH ATLANTIC", "CARIBBEAN SEA", "TEXAS"],
        "text": "WESTERN NORTH ATLANTIC.\nCARIBBEAN SEA.\nTEXAS.\n1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING",
        "starship": False,
        "rocket": True,
        "areas": [{"label": "A", "coords": [[25.995, -97.15], [26.0, -96.5], [25.25, -95.0]]}],
        "windows": [["2026-12-20T21:00:00Z", "2026-12-20T22:55:00Z"]],
        **extra,
    }


def test_new_warning_needs_post_with_json_decoded(db_path):
    assert nga_navarea_warnings.save(_warning(), db_path) == "inserted"

    [row] = nga_navarea_warnings.needing_post(db_path)

    assert row["warning_id"] == "NAVAREA IV 2021/26"
    assert row["starship"] is False
    assert row["regions"] == ["WESTERN NORTH ATLANTIC", "CARIBBEAN SEA", "TEXAS"]
    assert row["areas"][0]["label"] == "A"
    assert row["windows"] == [["2026-12-20T21:00:00Z", "2026-12-20T22:55:00Z"]]
    assert "areas_json" not in row and "regions_json" not in row


def test_posted_warning_is_not_reposted(db_path):
    nga_navarea_warnings.save(_warning(), db_path)
    nga_navarea_warnings.mark_posted("NAVAREA IV 2021/26", "9", db_path)

    assert nga_navarea_warnings.save(_warning(), db_path) == "unchanged"
    assert nga_navarea_warnings.save(_warning(text="CORRECTED"), db_path) == "updated"
    assert nga_navarea_warnings.needing_post(db_path) == []


def test_warning_without_key_is_skipped(db_path):
    assert nga_navarea_warnings.save({"number": "1/26"}, db_path) == "skipped"


def test_bnm_safety_windows_leave_out_cancellations(db_path):
    window = ["2026-12-20T21:00:00Z", "2026-12-20T22:55:00Z"]
    uscg_bnm_notices.save(
        {"notice_key": "SAFETY CGD-H BNM 0140-26", "kind": "SAFETY", "windows": [window]}, db_path
    )
    uscg_bnm_notices.save(
        {"notice_key": "CANCELLATION CGD-H BNM 0140-26", "kind": "CANCELLATION",
         "windows": [["2027-01-01T00:00:00Z", "2027-01-01T01:00:00Z"]]},
        db_path,
    )

    assert uscg_bnm_notices.safety_windows(db_path) == [window]
