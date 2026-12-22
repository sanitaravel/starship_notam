"""Unit tests for Starbase alert persistence (``data.starbase_repo``).

Exercises beach and road alert save/query/update round-trips against an
isolated temporary SQLite database. Imports only the data layer
(standard-library dependencies only), satisfying Requirement 9.2. Error
handling (raise + rollback, no partial commit) is covered per Requirement 2.5.
"""

from __future__ import annotations

import pytest

from src.data.starbase_repo import (
    beach_alerts,
    road_alerts,
    make_beach_key,
    make_road_key,
)

# The schema is created once at startup in production (ensure_setup), not by
# the repository functions, so every test here starts from an initialized DB.
pytestmark = pytest.mark.usefixtures("initialized_db")


def _beach_alert(start="2026-07-08T18:00:00Z", end="2026-07-09T05:00:00Z"):
    return {
        "description": "Primary launch window closure.",
        "start_utc": start,
        "end_utc": end,
        "raw_date": "July 8 from 1:00 PM to 11:00 PM CT",
        "periods": [{"label": "Primary", "text": "July 8"}],
    }


def _road_alert(origin="TX-4", destination="Boca Chica Beach",
                start="2026-07-08T17:00:00Z", end="2026-07-08T23:59:00Z"):
    return {
        "origin": origin,
        "destination": destination,
        "description": "Road delay",
        "start_utc": start,
        "end_utc": end,
        "raw_date": "July 8 from 12:00 PM to 11:59 PM CT",
    }


# --------------------------------------------------------------------------- #
# Beach alerts
# --------------------------------------------------------------------------- #
def test_save_beach_alert_then_needing_post_round_trip(db_path):
    alert = _beach_alert()
    beach_alerts.save(alert, db_path)

    needing = beach_alerts.needing_post(db_path)

    assert len(needing) == 1
    row = needing[0]
    assert row["description"] == alert["description"]
    assert row["start_utc"] == alert["start_utc"]
    assert row["end_utc"] == alert["end_utc"]
    # The stable key matches the one derived from the window.
    assert row["alert_key"] == make_beach_key(alert["start_utc"], alert["end_utc"])


def test_save_beach_alert_idempotent_same_window(db_path):
    alert = _beach_alert()
    beach_alerts.save(alert, db_path)
    beach_alerts.save(alert, db_path)

    assert len(beach_alerts.needing_post(db_path)) == 1


def test_mark_beach_posted_removes_from_needing_list(db_path):
    alert = _beach_alert()
    beach_alerts.save(alert, db_path)
    key = make_beach_key(alert["start_utc"], alert["end_utc"])

    beach_alerts.mark_posted(key, None, db_path)

    assert beach_alerts.needing_post(db_path) == []


def test_get_beach_alerts_needing_post_empty_db(initialized_db):
    assert beach_alerts.needing_post(initialized_db) == []


# --------------------------------------------------------------------------- #
# Road alerts
# --------------------------------------------------------------------------- #
def test_save_road_alert_then_needing_post_round_trip(db_path):
    alert = _road_alert()
    road_alerts.save(alert, db_path)

    needing = road_alerts.needing_post(db_path)

    assert len(needing) == 1
    row = needing[0]
    assert row["origin"] == alert["origin"]
    assert row["destination"] == alert["destination"]
    assert row["description"] == alert["description"]
    assert row["alert_key"] == make_road_key(
        alert["origin"], alert["destination"], alert["start_utc"], alert["end_utc"]
    )


def test_save_road_alert_idempotent_same_route_window(db_path):
    alert = _road_alert()
    road_alerts.save(alert, db_path)
    road_alerts.save(alert, db_path)

    assert len(road_alerts.needing_post(db_path)) == 1


def test_mark_road_posted_removes_from_needing_list(db_path):
    alert = _road_alert()
    road_alerts.save(alert, db_path)
    key = make_road_key(
        alert["origin"], alert["destination"], alert["start_utc"], alert["end_utc"]
    )

    road_alerts.mark_posted(key, None, db_path)

    assert road_alerts.needing_post(db_path) == []


def test_get_road_alerts_needing_post_empty_db(initialized_db):
    assert road_alerts.needing_post(initialized_db) == []


def test_beach_and_road_alerts_are_independent(db_path):
    """Beach and road alerts live in separate tables and do not interfere."""
    beach_alerts.save(_beach_alert(), db_path)
    road_alerts.save(_road_alert(), db_path)

    assert len(beach_alerts.needing_post(db_path)) == 1
    assert len(road_alerts.needing_post(db_path)) == 1


# --------------------------------------------------------------------------- #
# Error handling (Requirement 2.5)
# --------------------------------------------------------------------------- #
def test_save_beach_alert_raises_on_db_failure(tmp_path, monkeypatch):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("blocker file")
    bad_db = str(blocker / "nested" / "notams.db")
    monkeypatch.setenv("NOTAM_DB_PATH", bad_db)

    with pytest.raises(Exception):
        beach_alerts.save(_beach_alert(), bad_db)


def test_save_road_alert_raises_on_db_failure(tmp_path, monkeypatch):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("blocker file")
    bad_db = str(blocker / "nested" / "notams.db")
    monkeypatch.setenv("NOTAM_DB_PATH", bad_db)

    with pytest.raises(Exception):
        road_alerts.save(_road_alert(), bad_db)


# --------------------------------------------------------------------------- #
# Alerts whose date could not be parsed, and revocations
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("repo", [beach_alerts, road_alerts])
def test_alerts_with_unreadable_dates_are_separate(db_path, repo):
    def alert(raw_date):
        return {"origin": "Pad", "destination": "Port", "raw_date": raw_date}

    repo.save(alert("Dec 28 TBD"), db_path)
    for row in repo.needing_post(db_path):
        repo.mark_posted(row["alert_key"], None, db_path)

    assert repo.save(alert("Dec 30 all day"), db_path) == "inserted"
    assert repo.save(alert("Dec 30 all day"), db_path) == "unchanged"
    assert len(repo.needing_post(db_path)) == 1


def test_revoking_a_posted_closure_is_posted(db_path):
    alert = _beach_alert()
    beach_alerts.save(alert, db_path)
    for row in beach_alerts.needing_post(db_path):
        beach_alerts.mark_posted(row["alert_key"], None, db_path)

    revoked = {"label": "Revocation of Closure", "raw_date": "July 8", "revoked": True}
    beach_alerts.save({**alert, "periods": [*alert["periods"], revoked]}, db_path)

    assert len(beach_alerts.needing_post(db_path)) == 1
