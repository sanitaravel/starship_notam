"""Round-trip every repository against a real PostgreSQL database.

The rest of the data-layer suite runs on SQLite. These tests run only when
``TEST_DATABASE_URL`` points at a PostgreSQL database the tests may freely
drop tables in, e.g.::

    TEST_DATABASE_URL=postgresql://notam@localhost:5432/notam_test pytest
"""

import os

import pytest

from src.data import (
    beach_alerts,
    compass_files,
    get_connection,
    faa_activities,
    faa_licenses,
    fcc_els_applications,
    get_notams_needing_images,
    road_alerts,
    init_db,
    load_all_notams,
    mark_image_generated,
    save_notam,
    starship_documentaries,
    telegram_chats,
    telegram_deliveries,
    uscg_lnm_notices,
)
from src.data.connection import is_postgres
from src.data.schema import _ADDED_COLUMNS

PG_URL = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not is_postgres(PG_URL), reason="TEST_DATABASE_URL is not a PostgreSQL URL"
)

_TABLES = (
    "notams",
    "faa_activities",
    "starbase_beach",
    "starbase_road",
    "fcc_els_applications",
    "faa_licenses",
    "compass_files",
    "federal_register_documents",
    "regulations_gov_documents",
    "sec_edgar_filings",
    "uscg_bnm_notices",
    "uscg_lnm_notices",
    "amsa_navarea_warnings",
    "nga_navarea_warnings",
    "starship_documentaries",
    "usace_events",
    "source_introductions",
    "telegram_chats",
    "telegram_deliveries",
)


@pytest.fixture
def pg():
    """Return the URL of an empty, freshly initialized PostgreSQL schema."""
    conn = get_connection(PG_URL)
    try:
        conn.execute(f"DROP TABLE IF EXISTS {', '.join(_TABLES)}")
        conn.commit()
    finally:
        conn.close()
    init_db(PG_URL)
    return PG_URL


def test_init_db_is_idempotent(pg):
    init_db(pg)


def test_init_db_adds_missing_columns(pg):
    conn = get_connection(pg)
    conn.execute("ALTER TABLE notams DROP COLUMN parsed_hash")
    conn.commit()
    conn.close()

    init_db(pg)

    conn = get_connection(pg)
    cur = conn.cursor()
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
        ("notams",),
    )
    columns = {r["column_name"] for r in cur.fetchall()}
    conn.close()
    assert set(_ADDED_COLUMNS["notams"]) <= columns
    assert {"A", "Q_location"} <= columns


def test_notam_round_trip(pg, sample_parsed_notam):
    save_notam("A0001/26", sample_parsed_notam, pg)
    save_notam("A0001/26", sample_parsed_notam, pg)

    assert load_all_notams(pg) == [("A0001/26", sample_parsed_notam)]
    assert [n for n, _ in get_notams_needing_images(pg)] == ["A0001/26"]
    mark_image_generated("A0001/26", pg)
    assert get_notams_needing_images(pg) == []


def test_faa_activity_round_trip(pg):
    activity = {
        "mission": "Starship Flight Test",
        "primary_window": "08 JUL 25 1350-2359Z",
        "backup_window": "09 JUL 25 1350-2359Z",
    }
    faa_activities.save(activity, pg)

    assert faa_activities.needing_post(pg) == [activity]
    faa_activities.mark_posted(activity["mission"], 12345, pg)
    assert faa_activities.needing_post(pg) == []


def test_starbase_round_trip(pg):
    beach_alerts.save(
        {
            "description": "Primary launch window closure.",
            "start_utc": "2026-07-08T18:00:00Z",
            "end_utc": "2026-07-09T05:00:00Z",
            "raw_date": "July 8",
            "periods": [{"label": "Primary", "text": "July 8"}],
        },
        pg,
    )
    road_alerts.save(
        {
            "origin": "TX-4",
            "destination": "Boca Chica Beach",
            "description": "Road delay",
            "start_utc": "2026-07-08T17:00:00Z",
            "end_utc": "2026-07-08T23:59:00Z",
            "raw_date": "July 8",
        },
        pg,
    )

    (beach,) = beach_alerts.needing_post(pg)
    (road,) = road_alerts.needing_post(pg)
    beach_alerts.mark_posted(beach["alert_key"], None, pg)
    road_alerts.mark_posted(road["alert_key"], None, pg)
    assert beach_alerts.needing_post(pg) == []
    assert road_alerts.needing_post(pg) == []


def test_fcc_els_round_trip(pg):
    fcc_els_applications.save(
        {
            "file_number": "0123-EX-ST-2025",
            "application_seq": "12345",
            "applicant_name": "Space Exploration Technologies Corp.",
            "status": "Granted",
            "detail": {"Frequency": "2000 MHz"},
        },
        pg,
    )

    (app,) = fcc_els_applications.needing_post(pg)
    assert app["file_number"] == "0123-EX-ST-2025"
    fcc_els_applications.mark_posted("0123-EX-ST-2025", 12345, pg)
    assert fcc_els_applications.needing_post(pg) == []


def test_faa_license_round_trip(pg):
    faa_licenses.save(
        {"doc_unique_id": "DRSDOC1", "status": "Active", "details": {"a": "b"}}, pg
    )

    (lic,) = faa_licenses.needing_post(pg)
    assert lic["details"] == {"a": "b"}
    assert lic["is_new"]
    faa_licenses.mark_posted("DRSDOC1", 12345, pg)
    assert faa_licenses.needing_post(pg) == []


def test_compass_round_trip(pg):
    record = {"file_uuid": "u1", "filename": "deck.pptx", "uploaded_at": "05/Oct/2026"}
    assert compass_files.save(record, pg) == "inserted"
    assert compass_files.save(record, pg) == "unchanged"

    assert [r["file_uuid"] for r in compass_files.needing_post(pg)] == ["u1"]
    compass_files.mark_posted("u1", 12345, pg)
    assert compass_files.needing_post(pg) == []


def test_telegram_chat_round_trip(pg):
    chat = {"chat_id": "-5", "chat_type": "group", "title": "Pad", "username": None}
    telegram_chats.save(chat, "active", added_by="1", db_path=pg)
    telegram_deliveries.record("FCC", "F1", "v1", "-5", 7, pg)

    assert telegram_chats.migrate("-5", "-1001234567890", pg)

    assert [c["chat_id"] for c in telegram_chats.active(pg)] == ["-1001234567890"]
    assert list(telegram_deliveries.sent("FCC", "F1", "v1", pg)) == ["-1001234567890"]
    telegram_deliveries.clear("FCC", "F1", pg)
    assert telegram_deliveries.sent("FCC", "F1", "v1", pg) == {}


def test_equal_notam_numbers_of_two_locations(pg):
    for _ in range(2):
        for location in ("MUFH", "TTZP"):
            save_notam("A0001_26", {"A": location, "E": "X"}, pg)

    assert [n for n, _ in load_all_notams(pg)] == ["A0001_26", "A0001_26@TTZP"]


def test_queries_for_incomplete_fetches(pg):
    app = {"file_number": "F1", "detail": {"a": "b"}}
    fcc_els_applications.save(app, pg)
    assert fcc_els_applications.save({**app, "detail": {}}, pg) == "unchanged"

    uscg_lnm_notices.save({"notice_key": "LNM 1", "msi_uids": ["1", "2"]}, pg)
    uscg_lnm_notices.replace("LNM 1", {"notice_key": "LNM 0", "msi_uids": ["0", "1", "2"]}, pg)
    (row,) = uscg_lnm_notices.stored(pg)
    assert (row["notice_key"], row["msi_uids"]) == ("LNM 0", ["0", "1", "2"])

    starship_documentaries.save({"episode_id": "StarshipDoc_Ep003", "episode": 3}, pg)
    assert starship_documentaries.missing_episodes(pg) == [1, 2]
