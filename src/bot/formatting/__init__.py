"""Message formatting for Telegram posts.

Pure formatting functions extracted from the flat ``telegram_bot.py`` module.
This package produces HTML-formatted caption/message strings from plain Python
dictionaries. It performs NO network I/O and does NOT import the Telegram API.

Only standard library modules are used. Each source has its own submodule;
shared helpers live in ``_common`` (and ``_maritime`` for the quoted
maritime warnings):

    notam             build_notam_caption(name, parsed) -> str
    faa               format_faa_activity(activity) -> str
                      format_faa_license(item) -> str
    starbase          format_road_alert(alert) -> str
                      format_beach_alert(alert) -> str
    chats             format_chat_connected() -> str
    fcc_els           format_fcc_els_application(app) -> str
    compass           format_compass_file(item) -> str
    federal_register  format_federal_register_document(item) -> str
    regulations_gov   format_regulations_gov_document(item) -> str
    sec_edgar         format_sec_edgar_filing(item) -> str
    uscg_bnm          format_uscg_bnm_notice(item) -> str
    uscg_lnm          format_uscg_lnm_notice(item) -> str
    amsa_navarea      format_amsa_navarea_warning(item) -> str
    nga_navarea       format_nga_navarea_warning(item) -> str
    starship_doc      format_starship_documentary(item) -> str
    usace             format_usace_event(item) -> str
                      format_usace_introduction(events) -> str
    source_introduction  format_source_introduction(name, ...) -> str
"""

from src.bot.formatting.amsa_navarea import format_amsa_navarea_warning
from src.bot.formatting.chats import format_chat_connected
from src.bot.formatting.compass import format_compass_file
from src.bot.formatting.faa import format_faa_activity, format_faa_license
from src.bot.formatting.fcc_els import format_fcc_els_application
from src.bot.formatting.federal_register import (
    format_federal_register_document,
)
from src.bot.formatting.nga_navarea import format_nga_navarea_warning
from src.bot.formatting.notam import _CAPTION_LIMIT, build_notam_caption
from src.bot.formatting.regulations_gov import format_regulations_gov_document
from src.bot.formatting.sec_edgar import format_sec_edgar_filing
from src.bot.formatting.source_introduction import format_source_introduction
from src.bot.formatting.starbase import (
    DEST_TRANSLATION,
    format_beach_alert,
    format_road_alert,
    translate_place,
)
from src.bot.formatting.starship_doc import format_starship_documentary
from src.bot.formatting.usace import format_usace_event, format_usace_introduction
from src.bot.formatting.uscg_bnm import format_uscg_bnm_notice
from src.bot.formatting.uscg_lnm import format_uscg_lnm_notice

__all__ = [
    "format_chat_connected",
    "DEST_TRANSLATION",
    "build_notam_caption",
    "format_beach_alert",
    "format_compass_file",
    "format_faa_activity",
    "format_faa_license",
    "format_fcc_els_application",
    "format_federal_register_document",
    "format_regulations_gov_document",
    "format_road_alert",
    "format_sec_edgar_filing",
    "format_usace_event",
    "format_usace_introduction",
    "format_uscg_bnm_notice",
    "format_uscg_lnm_notice",
    "format_amsa_navarea_warning",
    "format_nga_navarea_warning",
    "format_source_introduction",
    "format_starship_documentary",
    "translate_place",
]
