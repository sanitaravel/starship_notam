"""Data layer package — database schema, connections, and one repository per source.

Re-exports the public entry points. Items posted to Telegram are stored
through :class:`~src.data.repository.PostedItemRepository`
instances (``faa_activities.save(...)``, ``.needing_post()``,
``.mark_posted()``); NOTAMs have their own functions.
"""

from src.data.amsa_navarea_repo import amsa_navarea_warnings
from src.data.compass_repo import compass_files
from src.data.connection import get_connection
from src.data.faa_license_repo import faa_licenses
from src.data.faa_repo import faa_activities
from src.data.fcc_els_repo import fcc_els_applications
from src.data.federal_register_repo import federal_register_documents
from src.data.nga_navarea_repo import nga_navarea_warnings
from src.data.notam_repo import (
    get_notams_needing_images,
    load_all_notams,
    mark_image_generated,
    save_notam,
)
from src.data.regulations_gov_repo import regulations_gov_documents
from src.data.schema import init_db
from src.data.sec_edgar_repo import sec_edgar_filings
from src.data.source_introductions_repo import source_introductions
from src.data.starbase_repo import beach_alerts, road_alerts
from src.data.starship_doc_repo import starship_documentaries
from src.data.telegram_chats_repo import telegram_chats, telegram_deliveries
from src.data.usace_repo import is_same_event, usace_events
from src.data.uscg_bnm_repo import uscg_bnm_notices
from src.data.uscg_lnm_repo import uscg_lnm_notices

__all__ = [
    "get_connection",
    "init_db",
    "save_notam",
    "get_notams_needing_images",
    "mark_image_generated",
    "load_all_notams",
    "faa_activities",
    "fcc_els_applications",
    "faa_licenses",
    "compass_files",
    "federal_register_documents",
    "regulations_gov_documents",
    "sec_edgar_filings",
    "is_same_event",
    "usace_events",
    "uscg_bnm_notices",
    "uscg_lnm_notices",
    "amsa_navarea_warnings",
    "nga_navarea_warnings",
    "starship_documentaries",
    "beach_alerts",
    "road_alerts",
    "source_introductions",
    "telegram_chats",
    "telegram_deliveries",
]
