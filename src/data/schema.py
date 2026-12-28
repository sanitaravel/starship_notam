"""Database schema: table definitions, column migrations and :func:`init_db`.

The schema is written for SQLite and adapted to PostgreSQL at run time.
Columns added after a table was first released are listed in
:data:`_ADDED_COLUMNS` and added with ``ALTER TABLE`` on start-up.
"""

from typing import Dict, Optional

from src.core.logging import logger
from src.data.connection import get_connection, transaction


# Written for SQLite; _schema_for() adapts it to PostgreSQL. The NOTAM field
# columns are quoted so PostgreSQL keeps their case (it lowercases unquoted
# names); SQLite treats the quoted and unquoted forms as the same column.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS notams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    "A" TEXT, "B" TEXT, "C" TEXT, "D" TEXT, "E" TEXT, "F" TEXT, "G" TEXT,
    "Q_location" TEXT, "Q_q_code" TEXT, "Q_traffic" TEXT, "Q_traffic_rule" TEXT,
    "Q_lower" TEXT, "Q_upper" TEXT, "Q_coordinates" TEXT, "Q_radius_nm" TEXT,
    parsed_hash TEXT,
    image_generated INTEGER DEFAULT 0,
    image_generated_at TEXT
);

CREATE TABLE IF NOT EXISTS faa_activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    mission TEXT NOT NULL,
    primary_window TEXT,
    backup_window TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT,

    UNIQUE(mission, primary_window)
);

CREATE TABLE IF NOT EXISTS starbase_beach (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    alert_key TEXT UNIQUE NOT NULL,

    description TEXT,

    is_closed INTEGER DEFAULT 0,

    start_utc TEXT,
    end_utc TEXT,

    raw_date TEXT,
    periods_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    processed INTEGER DEFAULT 0,
    processed_at TEXT
);

CREATE TABLE IF NOT EXISTS starbase_road (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    alert_key TEXT UNIQUE NOT NULL,

    origin TEXT,
    destination TEXT,

    description TEXT,

    start_utc TEXT,
    end_utc TEXT,

    raw_date TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    processed INTEGER DEFAULT 0,
    processed_at TEXT
);

CREATE TABLE IF NOT EXISTS fcc_els_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    file_number TEXT UNIQUE NOT NULL,

    application_seq TEXT,
    applicant_name TEXT,
    call_sign TEXT,
    receipt_date TEXT,
    status TEXT,
    status_date TEXT,

    current_detail_url TEXT,
    detail_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- Tracks a single FAA DRS launch (Vehicle Operator) license document.
-- doc_unique_id is the stable DRSDOCID identifier (UNIQUE key);
-- content_guid is the underlying content object id which changes when the
-- file is re-uploaded; details_json holds the ordered "Document Details"
-- panel. Change detection uses payload_hash and resets telegram_posted to 0
-- on any change (see faa_license_repo).
CREATE TABLE IF NOT EXISTS faa_licenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    doc_unique_id TEXT UNIQUE NOT NULL,

    content_guid TEXT,
    doc_number TEXT,
    doc_name TEXT,
    doc_type_label TEXT,

    status TEXT,
    revision_number TEXT,
    issue_date TEXT,
    expiration_date TEXT,

    details_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- Files seen in the COMPASS (CADENA ATFM) "Master Slide Deck" list.
-- file_uuid is the site's fileuuid (UNIQUE key); a row is posted once, when
-- the file first appears (see compass_repo).
CREATE TABLE IF NOT EXISTS compass_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    file_uuid TEXT UNIQUE NOT NULL,

    filename TEXT,
    uploaded_at TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- FAA documents mentioning SpaceX found in the Federal Register.
-- document_number is the Federal Register document number (UNIQUE key);
-- a row is posted once, when the document first appears (see
-- federal_register_repo).
CREATE TABLE IF NOT EXISTS federal_register_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    document_number TEXT UNIQUE NOT NULL,

    title TEXT,
    doc_type TEXT,
    abstract TEXT,
    publication_date TEXT,
    comments_close_on TEXT,
    html_url TEXT,
    pdf_url TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- FAA/USCG Regulations.gov documents matching the Starship search terms.
-- document_id is the Regulations.gov document id (UNIQUE key); a row is
-- posted once, when the document first appears (see regulations_gov_repo).
-- fr_doc_num links it to federal_register_documents.document_number.
CREATE TABLE IF NOT EXISTS regulations_gov_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    document_id TEXT UNIQUE NOT NULL,

    docket_id TEXT,
    agency_id TEXT,
    document_type TEXT,
    subtype TEXT,
    title TEXT,
    fr_doc_num TEXT,
    posted_date TEXT,
    comment_end_date TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- SpaceX filings on SEC EDGAR of the posted form types (config.SEC_EDGAR_FORMS).
-- accession_number is the EDGAR accession number (UNIQUE key); a row is
-- posted once, when the filing first appears (see sec_edgar_repo).
CREATE TABLE IF NOT EXISTS sec_edgar_filings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    accession_number TEXT UNIQUE NOT NULL,

    form TEXT,
    items TEXT,
    filing_date TEXT,
    report_date TEXT,
    acceptance_datetime TEXT,
    description TEXT,
    document_url TEXT,
    index_url TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);
-- Episodes of SpaceX's Starship documentary series, found by probing the HLS
-- playlist URLs (config.STARSHIP_DOC_URLS). episode_id is the episode name
-- (UNIQUE key, e.g. "StarshipDoc_Ep004"); a row is posted once, when the
-- episode first appears (see starship_doc_repo).
CREATE TABLE IF NOT EXISTS starship_documentaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    episode_id TEXT UNIQUE NOT NULL,

    episode INTEGER,
    duration_seconds INTEGER,
    published_at TEXT,
    master_url TEXT,
    playlist_url TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);
-- Starship space-operations bulletins from the USCG Broadcast Notices to
-- Mariners feeds (config.USCG_BNM_TOPICS). notice_key is the kind plus the
-- BNM number (UNIQUE key, e.g. "SAFETY CGD-H BNM 0108-26"); a row is posted
-- once, when the bulletin first appears (see uscg_bnm_repo). areas_json and
-- windows_json hold the hazard polygons and the UTC launch windows.
CREATE TABLE IF NOT EXISTS uscg_bnm_notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    notice_key TEXT UNIQUE NOT NULL,

    bnm_id TEXT,
    kind TEXT,
    region TEXT,
    title TEXT,
    flight TEXT,
    mission TEXT,
    areas_json TEXT,
    windows_json TEXT,
    cancel_at TEXT,
    cancels TEXT,
    outcome TEXT,
    published_at TEXT,
    link TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);
-- Starship space-operations items from the USCG Local Notices to Mariners
-- GeoJSON layers (config.USCG_LNM_LAYERS). notice_key is "LNM" plus the lowest
-- MSI_UID of the item (UNIQUE key, e.g. "LNM 59523"); items with the same
-- description (an area split at the 180° meridian) share one row, their ids in
-- msi_uids_json. Items are edited in place, so a changed row is posted again
-- (see uscg_lnm_repo). areas_json and windows_json hold the polygons and the
-- UTC launch windows written in the text.
CREATE TABLE IF NOT EXISTS uscg_lnm_notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    notice_key TEXT UNIQUE NOT NULL,

    msi_uids_json TEXT,
    district TEXT,
    title TEXT,
    waterway TEXT,
    sub_category TEXT,
    status TEXT,
    description TEXT,
    begin_at TEXT,
    end_at TEXT,
    modified_at TEXT,
    flight TEXT,
    areas_json TEXT,
    windows_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);
-- NAVAREA X warnings from the AMSA page (config.AMSA_NAVAREA_URL) taken as
-- Starship's: space-debris re-entry areas reaching config.AMSA_STARSHIP_BOX.
-- warning_id is the warning number (UNIQUE key, e.g. "NAVAREA X 135/26"); a
-- row is posted once, when the warning first appears (see amsa_navarea_repo).
CREATE TABLE IF NOT EXISTS amsa_navarea_warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    warning_id TEXT UNIQUE NOT NULL,

    number TEXT,
    issued_at TEXT,
    chart TEXT,
    text TEXT,
    starship_named INTEGER DEFAULT 0,
    areas_json TEXT,
    windows_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);
-- NAVAREA IV warnings from NGA (config.NGA_NAVAREA_API_URL, or the text list
-- at config.NGA_NAVAREA_TEXT_URL) taken as Starship's: rocket-launch areas
-- starting in config.NGA_STARSHIP_BOX. warning_id is the warning number
-- (UNIQUE key, e.g. "NAVAREA IV 2021/26"); a row is posted once, when the
-- warning first appears, unless a Starship BNM already covered its windows
-- (see nga_navarea_repo and the nga_navarea orchestrator).
CREATE TABLE IF NOT EXISTS nga_navarea_warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    warning_id TEXT UNIQUE NOT NULL,

    number TEXT,
    issued_at TEXT,
    authority TEXT,
    regions_json TEXT,
    text TEXT,
    starship_named INTEGER DEFAULT 0,
    areas_json TEXT,
    windows_json TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- US Army Corps of Engineers notices, permits and wetland determinations of
-- SpaceX's files. event_key is "<file number>:<kind>:<date>" (UNIQUE key); a
-- row never changes and is posted once (see usace_repo).
CREATE TABLE IF NOT EXISTS usace_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    event_key TEXT UNIQUE NOT NULL,

    file_number TEXT,
    kind TEXT,
    event_date TEXT,
    region TEXT,
    project_name TEXT,
    description TEXT,
    place TEXT,
    applicant_company TEXT,
    permit_type TEXT,
    comments_end TEXT,
    document_url TEXT,
    page_url TEXT,
    latitude REAL,
    longitude REAL,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- Messages introducing a newly added source, written by its prefill. source is
-- the source name (UNIQUE key); a row is posted once (see
-- source_introductions_repo).
CREATE TABLE IF NOT EXISTS source_introductions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    source TEXT UNIQUE NOT NULL,

    text TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    payload_hash TEXT,

    telegram_posted INTEGER DEFAULT 0,
    telegram_posted_at TEXT,
    telegram_message_id TEXT
);

-- Groups and channels the bot was added to, besides the configured channel
-- (see telegram_chats_repo). Chat ids exceed 32 bits, so they are text.
CREATE TABLE IF NOT EXISTS telegram_chats (
    chat_id TEXT PRIMARY KEY,

    chat_type TEXT,
    title TEXT,
    username TEXT,

    state TEXT NOT NULL,
    added_by TEXT,
    migrated_from TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Destinations that already got an item still pending for another one.
CREATE TABLE IF NOT EXISTS telegram_deliveries (
    source TEXT NOT NULL,
    item_key TEXT NOT NULL,
    version TEXT NOT NULL,
    destination TEXT NOT NULL,

    message_id TEXT,
    sent_at TEXT NOT NULL,

    PRIMARY KEY (source, item_key, version, destination)
);
"""

# Columns added after a table was first released. Databases created before
# then get them via ALTER TABLE ... ADD COLUMN (no table rebuild needed).
_ADDED_COLUMNS = {
    "notams": {
        "parsed_hash": "TEXT",
        "image_generated": "INTEGER DEFAULT 0",
        "image_generated_at": "TEXT",
    },
    "starbase_beach": {
        "periods_json": "TEXT",
    },
    "fcc_els_applications": {
        "application_seq": "TEXT",
        "applicant_name": "TEXT",
        "call_sign": "TEXT",
        "receipt_date": "TEXT",
        "status": "TEXT",
        "status_date": "TEXT",
        "current_detail_url": "TEXT",
        "detail_json": "TEXT",
        "payload_hash": "TEXT",
        "telegram_posted": "INTEGER DEFAULT 0",
        "telegram_posted_at": "TEXT",
        "telegram_message_id": "TEXT",
    },
    "faa_licenses": {
        "content_guid": "TEXT",
        "doc_number": "TEXT",
        "doc_name": "TEXT",
        "doc_type_label": "TEXT",
        "status": "TEXT",
        "revision_number": "TEXT",
        "issue_date": "TEXT",
        "expiration_date": "TEXT",
        "details_json": "TEXT",
        "payload_hash": "TEXT",
        "telegram_posted": "INTEGER DEFAULT 0",
        "telegram_posted_at": "TEXT",
        "telegram_message_id": "TEXT",
    },
}


def _schema_for(conn) -> str:
    """Return :data:`_SCHEMA` in the SQL dialect of *conn*."""
    if getattr(conn, "is_postgres", False):
        return _SCHEMA.replace(
            "INTEGER PRIMARY KEY AUTOINCREMENT",
            "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
        )
    return _SCHEMA


def _existing_columns(conn, cur, table: str) -> set:
    """Return the column names of *table*."""
    if getattr(conn, "is_postgres", False):
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = ?",
            (table,),
        )
        return {r["column_name"] for r in cur.fetchall()}
    cur.execute(f"PRAGMA table_info({table})")
    return {r["name"] for r in cur.fetchall()}


def _ensure_columns(conn, cur, table: str, spec: Dict[str, str]) -> None:
    """Add each column in *spec* (name -> SQL type) that *table* lacks."""
    existing = _existing_columns(conn, cur, table)
    for col_name, col_def in spec.items():
        if col_name not in existing:
            logger.info("Adding %s column to %s table", col_name, table)
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db(db_path: Optional[str] = None) -> None:
    """Create the database tables if they don't exist and add missing columns.

    Ensures that all required tables (notams, faa_activities, starbase_beach,
    starbase_road, fcc_els_applications, faa_licenses, compass_files,
    federal_register_documents, regulations_gov_documents, sec_edgar_filings,
    uscg_bnm_notices, uscg_lnm_notices, amsa_navarea_warnings,
    nga_navarea_warnings, starship_documentaries, telegram_chats,
    telegram_deliveries)
    exist and have every column listed in ``_ADDED_COLUMNS``.

    On failure, any pending transaction is rolled back so the database is never
    left in a partially committed state.
    """
    conn = get_connection(db_path)
    with transaction(conn) as cur:
        conn.executescript(_schema_for(conn))
        for table, spec in _ADDED_COLUMNS.items():
            _ensure_columns(conn, cur, table, spec)
