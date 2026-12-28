"""Centralized configuration constants loaded from environment variables.

Uses python-dotenv to load a .env file from the project root. Exposes typed
constants consumed by all other packages.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (two levels up from this file:
# src/core/config.py -> src/ -> project root), or the
# file named by NOTAM_ENV_FILE (the test suite uses .env.test, so tests and
# manual checks never pick up the real token or database).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_dotenv_path = Path(os.environ.get("NOTAM_ENV_FILE") or _PROJECT_ROOT / ".env")
load_dotenv(dotenv_path=str(_dotenv_path), override=True)

# --- Destinations (at least one is required) ---

TELEGRAM_BOT_TOKEN: str = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip().strip('"')

# The Telegram channel the bot always posts to. Set only in .env. Use the
# channel's numeric id (typically the -100... form) or its public @username.
# The bot must be an administrator of the channel with permission to post.
TELEGRAM_CHANNEL_ID: str = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip().strip('"')

if bool(TELEGRAM_BOT_TOKEN) != bool(TELEGRAM_CHANNEL_ID):
    raise RuntimeError(
        "TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID must be set together. "
        "Set both to post to Telegram, or neither to skip it."
    )


def allowed_user_ids(raw: str) -> frozenset[int]:
    """Parse a comma-separated list of Telegram user ids."""
    try:
        return frozenset(int(part) for part in raw.split(",") if part.strip())
    except ValueError:
        raise RuntimeError(
            "TELEGRAM_ALLOWED_USER_IDS must be numeric Telegram user ids "
            f"separated by commas, got {raw!r}"
        ) from None


# Telegram users who may connect the bot to more groups and channels by adding
# it there. While empty, the bot never reads updates and posts only to
# TELEGRAM_CHANNEL_ID.
TELEGRAM_ALLOWED_USER_IDS: frozenset[int] = allowed_user_ids(
    os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").strip().strip('"')
)

if TELEGRAM_ALLOWED_USER_IDS and not TELEGRAM_BOT_TOKEN:
    raise RuntimeError(
        "TELEGRAM_ALLOWED_USER_IDS needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID."
    )

# Discord channel webhook the bot posts to (Channel settings -> Integrations ->
# Webhooks). Leave empty to skip Discord. The URL contains the webhook's
# secret token, so it is never logged.
DISCORD_WEBHOOK_URL: str = os.environ.get("DISCORD_WEBHOOK_URL", "").strip().strip('"')

_DISCORD_WEBHOOK_PREFIXES = tuple(
    f"https://{host}/api/webhooks/"
    for host in ("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com")
)
if DISCORD_WEBHOOK_URL and not DISCORD_WEBHOOK_URL.startswith(_DISCORD_WEBHOOK_PREFIXES):
    raise RuntimeError(
        "DISCORD_WEBHOOK_URL must be a Discord webhook URL "
        "(https://discord.com/api/webhooks/<id>/<token>)."
    )

if not (TELEGRAM_CHANNEL_ID or DISCORD_WEBHOOK_URL):
    raise RuntimeError(
        "No destination configured. Set TELEGRAM_BOT_TOKEN and "
        "TELEGRAM_CHANNEL_ID, or DISCORD_WEBHOOK_URL, or both, in your .env "
        "file or system environment."
    )

# --- Optional configuration with defaults ---

# Database target: a PostgreSQL URL (postgresql://user:pass@host:5432/db) when
# DATABASE_URL is set, otherwise the SQLite file at NOTAM_DB_PATH.
DB_PATH: str = (
    os.environ.get("DATABASE_URL", "").strip()
    or os.environ.get("NOTAM_DB_PATH", "notams.db")
)

KEYWORD: str = os.environ.get("KEYWORD", "STARSHIP")

# The loop wakes on this clock-aligned tick (12 = every 5 minutes); each source
# runs on its own interval below, a multiple of the tick in practice.
RUNS_PER_HOUR: int = int(os.environ.get("RUNS_PER_HOUR", "12"))

# Default poll interval in minutes per source. Override one with
# <SOURCE>_INTERVAL_MINUTES (e.g. FCC_ELS_INTERVAL_MINUTES=60).
DEFAULT_SOURCE_INTERVALS: dict[str, int] = {
    "notams": 10,
    "faa_advisories": 5,
    "fcc_els": 10,
    "faa_drs": 10,
    "compass": 10,
    "federal_register": 10,
    "regulations_gov": 10,
    "sec_edgar": 10,
    "uscg_bnm": 10,
    "uscg_lnm": 10,
    "amsa_navarea": 10,
    "nga_navarea": 10,
    "usace_notices": 30,
    "usace_permits": 360,
    "starship_doc": 5,
    "starbase": 5,
}


def source_intervals(env: Mapping[str, str]) -> dict[str, int]:
    """Return the poll interval per source, applying env overrides.

    An unset or empty ``<SOURCE>_INTERVAL_MINUTES`` keeps the default; any
    other value must be an integer of at least 1, else ``RuntimeError``.
    """
    intervals = {}
    for name, default in DEFAULT_SOURCE_INTERVALS.items():
        var = f"{name.upper()}_INTERVAL_MINUTES"
        raw = env.get(var, "").strip()
        if not raw:
            intervals[name] = default
            continue
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value < 1:
            raise RuntimeError(f"{var} must be an integer >= 1, got {raw!r}")
        intervals[name] = value
    return intervals


SOURCE_INTERVAL_MINUTES: dict[str, int] = source_intervals(os.environ)

# Commit the running image was built from (set by the Dockerfile from the
# GIT_SHA build argument); "dev" outside a CI-built image.
VERSION: str = os.environ.get("NOTAM_VERSION", "dev")

# --- FCC ELS scraper configuration ---

FCC_ELS_SEARCH_URL: str = "https://apps.fcc.gov/oetcf/els/reports/GenericSearch.cfm"

FCC_ELS_SEARCH_TERM: str = "Space Exploration"

FCC_ELS_RECORD_LIMIT: int = 50

# --- FAA DRS launch-license tracker configuration ---

# Base host used to resolve DRS API/document URLs.
FAA_LICENSE_BASE_URL: str = "https://drs.faa.gov"

# The DRS document unique id (DRSDOCID...) for the Starship / Super Heavy
# Vehicle Operator License we track. Overridable via the environment so a
# different license document can be followed without a code change.
FAA_LICENSE_DOC_ID: str = os.environ.get(
    "FAA_LICENSE_DOC_ID",
    "DRSDOCID173891218620231102140506.0001",
).strip()

# The human-facing DRS document viewer URL (the page a reader would open), used
# as the "source" link in Telegram notifications.
FAA_LICENSE_VIEWER_URL: str = (
    f"{FAA_LICENSE_BASE_URL}/browse/excelExternalWindow/{FAA_LICENSE_DOC_ID}"
)

# Guest login: redirects to targetUrl and sets the jwt/user cookies the
# summary API requires.
FAA_LICENSE_GUEST_LOGIN_URL: str = (
    f"{FAA_LICENSE_BASE_URL}/guest/login?targetUrl=/browse"
)

# The DRS JSON summary API returning the document's metadata ("Document
# Details" panel). Needs the guest token in the jwt/user request headers.
FAA_LICENSE_SUMMARY_URL: str = (
    f"{FAA_LICENSE_BASE_URL}"
    f"/api/browse/documents/summaryguiddocview/{FAA_LICENSE_DOC_ID}"
)

# --- COMPASS (CADENA ATFM) Master Slide Deck tracker configuration ---

# Base host of the COMPASS public portal.
COMPASS_BASE_URL: str = "https://compass.atfm.aero"

# The JSON endpoint that fills the "Master Slide Deck" grid on
# vpublic_anspdetail.jsp?view=3 (one row per uploaded file).
COMPASS_SLIDE_LIST_URL: str = (
    f"{COMPASS_BASE_URL}/public_svcdynamic/?key=public_getpublicslidelist"
)

# --- Federal Register (FAA documents mentioning SpaceX) configuration ---

# Public Federal Register search API (no key needed, plain JSON).
FEDERAL_REGISTER_API_URL: str = "https://www.federalregister.gov/api/v1/documents.json"

# Query sent to FEDERAL_REGISTER_API_URL: the newest FAA documents whose text
# mentions SpaceX, with only the fields the bot posts.
FEDERAL_REGISTER_PARAMS: dict = {
    "conditions[agencies][]": "federal-aviation-administration",
    "conditions[term]": "spacex",
    "order": "newest",
    "per_page": 20,
    "fields[]": [
        "document_number",
        "title",
        "type",
        "abstract",
        "publication_date",
        "html_url",
        "pdf_url",
        "comments_close_on",
    ],
}

# --- Regulations.gov (FAA/USCG Starship docket documents) configuration ---

# api.data.gov key for the Regulations.gov API (free sign-up at
# https://open.gsa.gov/api/regulationsgov/). The source is skipped while unset.
REGULATIONS_GOV_API_KEY: str = (
    os.environ.get("REGULATIONS_GOV_API_KEY", "").strip().strip('"')
)

REGULATIONS_GOV_API_URL: str = "https://api.regulations.gov/v4"

# One search per term, merged by document id: "Starship" alone misses e.g. the
# USCG "Rocket Test Site" safety zone at Boca Chica.
REGULATIONS_GOV_SEARCH_TERMS: tuple = ("SpaceX", "Starship", "Boca Chica", "Starbase")

# Query sent with each search term: the newest FAA and USCG documents (other
# agencies, mostly EPA, only add noise for these terms).
REGULATIONS_GOV_PARAMS: dict = {
    "filter[agencyId]": "FAA,USCG",
    "sort": "-postedDate",
    "page[size]": 25,
}

# --- SEC EDGAR (SpaceX filings as a public company) configuration ---

# User-Agent sent to SEC, which blocks requests without a descriptive one
# naming a contact, e.g. "starship_notam bot admin@example.org"
# (https://www.sec.gov/os/accessing-edgar-data). The source is skipped while
# unset.
SEC_USER_AGENT: str = os.environ.get("SEC_USER_AGENT", "").strip().strip('"')

# Space Exploration Technologies Corp (Nasdaq: SPCX).
SEC_EDGAR_CIK: str = "0001181412"

# Every filing of the company, newest first (one request per cycle).
SEC_EDGAR_SUBMISSIONS_URL: str = (
    f"https://data.sec.gov/submissions/CIK{SEC_EDGAR_CIK}.json"
)

# Forms that are posted: material events, periodic reports (with late-filing
# notices) and securities offerings, plus their amendments. Insider forms
# (3/4/144), 13G, S-8, Form D and SEC correspondence are left out: frequent
# and never about Starship.
SEC_EDGAR_FORMS: tuple = (
    "8-K", "8-K/A",
    "10-Q", "10-Q/A", "NT 10-Q",
    "10-K", "10-K/A", "NT 10-K",
    "S-1", "S-1/A", "S-3", "S-3/A",
    "424B1", "424B2", "424B3", "424B4", "424B5", "424B7", "424B8",
)

# --- US Army Corps of Engineers (USACE) permits configuration ---

# Regulatory Request System (RRS): every public notice open for comment.
USACE_RRS_API_URL: str = "https://rrs.usace.army.mil/api/publicnotice"

# Public-notice RSS feeds of the Galveston and New Orleans districts, which
# list notices missing from RRS. The host uses the lowercase district code.
# Jacksonville's feed stopped in October 2025; its notices are in RRS.
USACE_FEED_URL: str = (
    "https://www.{district}.usace.army.mil/DesktopModules/ArticleCS/"
    "RSS.ashx?ContentType=4&Site={site}&max=50"
)
USACE_FEEDS: tuple = (("SWG", 437), ("MVN", 417))

# Permit database (ORM): issued permits, wetland determinations and reviews.
USACE_ORM_SEARCH_URL: str = (
    "https://permits.ops.usace.army.mil/orm-public-api/permits/search"
)

# Phrases searched in the permit database. It returns more than we want
# (every "Roberts Road"); the patterns below decide what is kept.
USACE_ORM_TERMS: tuple = (
    "spacex", "space x", "space exploration technologies", "starbase", "starship",
    "coastal connect", "lone star mineral development", "dogleg park",
    "mars crossing", "roberts road", "39A", "SLC-37",
)

# Names that make a file SpaceX's wherever it is (case-insensitive regexes):
# the company as the Corps spells it ("Space X", "Space- X", but not "a
# 10-foot space x 20-foot slip"), its sites, and
# the companies it files or buys land through.
USACE_NAME_PATTERNS: tuple = (
    r"\bspace[\s-]*x\b(?!-ray|\s*\d)",
    r"space exploration technologies",
    r"starbase",
    r"starship",
    r"coastal connect",
    r"lone star mineral development",
    r"dogleg park",
    r"flats at mars crossing",
)

# Real files that have nothing to do with SpaceX.
USACE_EXCLUDED_PATTERNS: tuple = (r"starship marina", r"yacht starship")

# Place names that count only inside the Florida box (west, south, east,
# north): there is another Roberts Road in the same district.
USACE_FLORIDA_PLACES: tuple = (r"\bLC[\s-]*39A\b", r"\bSLC[\s-]*37\b", r"roberts road")
USACE_FLORIDA_BOX: tuple = (-80.90, 28.35, -80.50, 28.70)

# Place names that count only in the New Orleans feed, which never names the
# applicant.
USACE_LOUISIANA_PLACES: tuple = (r"freshwater bayou", r"freshwater city", r"pecan island")

# People who file for SpaceX under a project name that does not mention it
# (comma-separated). Only matched against, never stored, logged or posted.
USACE_APPLICANT_NAMES: tuple = tuple(
    name.strip()
    for name in os.environ.get("USACE_APPLICANT_NAMES", "").strip().strip('"').split(",")
    if name.strip()
)

# --- SpaceX Starship documentary series configuration ---

# HLS playlist of one episode: {id} is the episode id (StarshipDoc_Ep004) and
# {variant} "" for the master playlist or "-4k" for the 4K rendition. Every
# number is looked up under each pattern in turn: Ep005 moved to the first one,
# Ep001 to Ep004 are only under the second.
STARSHIP_DOC_URLS: tuple[str, ...] = (
    "https://content.spacex.com/cms-assets/content-hub/docuseries/"
    "{id}-000/{id}{variant}-000.m3u8",
    "https://content.spacex.com/cms-assets/content-hub/documentary/"
    "{id}/{id}{variant}.m3u8",
)

# How many consecutive episode numbers past the newest known one are probed
# before giving up, so a skipped number doesn't hide later episodes.
STARSHIP_DOC_LOOKAHEAD: int = int(os.environ.get("STARSHIP_DOC_LOOKAHEAD", "2"))

# --- USCG Broadcast Notices to Mariners (maritime hazard areas) configuration ---

# GovDelivery RSS feed of one Coast Guard bulletin topic; each returns the last
# 100 bulletins with their full text (https://www.navcen.uscg.gov/subscribe-email-rss-feeds).
USCG_BNM_FEED_URL: str = "https://public.govdelivery.com/topics/{topic}/feed.rss"

# Topics read every cycle: Heartland District (Texas, the Starbase launch and
# booster areas) and Southeast District (the downrange Gulf / Caribbean
# corridor, and Cape Canaveral). Only their SPACE OPERATIONS bulletins about
# Starship are kept.
USCG_BNM_TOPICS: tuple = ("USDHSCG_414", "USDHSCG_422")

# --- USCG Local Notices to Mariners (NAVCEN MSI GeoJSON) configuration ---

# Folder of the GeoJSON layers behind the NAVCEN MSI map
# (https://www.navcen.uscg.gov/msi); fileIndexNew.json lists how many files
# each layer has ({"spaceOpsPoly_": {"counter": 1, ...}}), each file is
# <prefix><n>.geojson.
USCG_LNM_BASE_URL: str = "https://www.navcen.uscg.gov/sites/default/files/msi/"
USCG_LNM_INDEX_URL: str = USCG_LNM_BASE_URL + "fileIndexNew.json"

# Layers holding Space Operations items: areas, points and lines.
USCG_LNM_LAYERS: tuple = ("spaceOpsPoly_", "spaceOps_", "spaceOpsLine_")
# LNM items in these waterways are left out: the Gulf and Caribbean launch
# hazard areas (NAVAREA IV) carry the same polygons as the Heartland BNM,
# which the uscg_bnm source already posts with its cancellation.
USCG_LNM_SKIPPED_WATERWAYS: tuple = ("NAVAREA IV",)

# --- AMSA NAVAREA X warnings (Indian Ocean) configuration ---

# Every NAVAREA X and AUSCOAST warning in force, as one HTML page.
AMSA_NAVAREA_URL: str = "https://www.operations.amsa.gov.au/AMSA.Web.MSIPublication/Home"

# NAVAREA X warnings never name the vehicle. A space-debris re-entry warning
# is taken as Starship when one of its vertices falls in this box around the
# ship's Indian Ocean splashdown end (south-west of Cocos (Keeling) Islands,
# where Flights 4-6, 10, 11 and 13 came down):
# (min_lat, max_lat, min_lon, max_lon) in decimal degrees.
AMSA_STARSHIP_BOX: tuple = (-20.0, -12.0, 92.0, 100.0)

# --- NGA NAVAREA IV warnings (Gulf and Caribbean) configuration ---

# NGA broadcast-warning API; answers only a browser User-Agent. The query
# selects the NAVAREA IV warnings in force, as JSON.
NGA_NAVAREA_API_URL: str = "https://msi.nga.mil/api/publications/broadcast-warn"
NGA_NAVAREA_API_PARAMS: dict = {"navArea": "4", "status": "active", "output": "json"}
# Plain-text list of the same warnings, which NGA keeps serving while the API
# is down for maintenance (it can lag the API by days).
NGA_NAVAREA_TEXT_URL: str = "https://msi.nga.mil/apology_objects/DailyMemIV.txt"
NGA_USER_AGENT: str = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# NAVAREA IV warnings never name the vehicle. A rocket-launch warning is taken
# as Starship when one of its vertices falls in this box around Starbase,
# where the launch and booster areas begin:
# (min_lat, max_lat, min_lon, max_lon) in decimal degrees.
NGA_STARSHIP_BOX: tuple = (25.5, 26.5, -97.6, -96.5)
