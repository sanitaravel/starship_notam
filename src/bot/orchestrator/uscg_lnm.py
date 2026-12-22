"""USCG Local Notices to Mariners: Starship space-operations areas (NAVCEN GeoJSON)."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from src.bot.formatting import format_uscg_lnm_notice
from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.core.logging import logger
from src.data import (
    init_db,
    uscg_lnm_notices,
)
from src.scrapers import UscgLnmLayerFetcher, uscg_lnm_index
from src.visualization.image_composer import plot_lnm_notice


# Project root is three levels up from this file (see notams.py).
_MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"


def _fetch_items() -> tuple[list[dict], int]:
    """Fetch the file index, then every Space Operations layer file it lists.

    Returns the items of all files and the number of fetches that failed (a
    failed index counts as one and yields no items).
    """
    files = uscg_lnm_index.fetch()
    if files is None:
        return [], 1
    items: list[dict] = []
    failed = 0
    for name in files:
        result = UscgLnmLayerFetcher(name).fetch()
        if result is None:
            failed += 1
            continue
        items.extend(result)
    return items, failed


def _uid_order(item: dict) -> tuple[int, str]:
    uid = str(item.get("msi_uid") or "")
    return (len(uid), uid)


def _merge(members: list[dict]) -> dict:
    """One notice from items sharing a description, lowest MSI_UID first.

    An area crossing the 180° meridian is filed as two items, each holding
    part of the polygon (vertices near the meridian are left out, so the
    halves do not meet) and the full outline in its text. Such a notice is
    drawn from the outline in the text when it lists at least three vertices,
    otherwise from both geometries.
    """
    members = sorted(members, key=_uid_order)
    first = members[0]
    waterways: list[str] = []
    for item in members:
        if item.get("waterway") and item["waterway"] not in waterways:
            waterways.append(item["waterway"])
    begins = [i["begin_at"] for i in members if i.get("begin_at")]
    ends = [i["end_at"] for i in members if i.get("end_at")]
    modified = [i["modified_at"] for i in members if i.get("modified_at")]
    return {
        **first,
        "notice_key": f"LNM {first['msi_uid']}",
        "msi_uids": [i["msi_uid"] for i in members],
        "waterway": "; ".join(waterways),
        "begin_at": min(begins) if begins else "",
        "end_at": max(ends) if ends else "",
        "modified_at": max(modified) if modified else "",
        "areas": _merged_areas(members),
    }


def _merged_areas(members: list[dict]) -> list[dict]:
    outline = members[0].get("outline") or []
    if len(members) > 1 and len(outline) >= 3:
        return [{"label": "", "coords": outline}]
    return [area for item in members for area in item.get("areas") or []]


def _wanted(item: dict) -> bool:
    """Starship items, except those a BNM already announces.

    The Gulf launch hazard areas are filed under NAVAREA IV with the same
    polygons as the Heartland BNM; posting both would show each area twice.
    The launch-window and Starbase reentry items have no BNM and are kept.
    """
    skipped = {w.upper() for w in config.USCG_LNM_SKIPPED_WATERWAYS}
    return bool(item.get("starship")) and (item.get("waterway") or "").upper() not in skipped


def _starship_notices(items: list[dict]) -> list[dict]:
    """The Starship items as notices, oldest (lowest MSI_UID) first."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        if _wanted(item):
            groups.setdefault(item.get("description") or item["msi_uid"], []).append(item)
    notices = [_merge(members) for members in groups.values()]
    return sorted(notices, key=lambda n: _uid_order({"msi_uid": n["msi_uids"][0]}))


def _without_partial(notices: list[dict]) -> list[dict]:
    """*notices* without those of which only some items were fetched.

    Used when a layer file failed: a notice split across files would look
    changed with half of its items, and again once the file is back. New
    notices are kept, so a file that stays broken does not hold them back.
    """
    stored = uscg_lnm_notices.stored_uids(config.DB_PATH)
    return [n for n in notices if not any(set(n["msi_uids"]) < uids for uids in stored)]


def _save_uscg_lnm_notices(notices: list[dict]) -> list[str]:
    """Persist *notices* (oldest first); return their keys."""
    kept = []
    for record in notices:
        try:
            uscg_lnm_notices.save(record, config.DB_PATH)
            kept.append(record["notice_key"])
        except Exception:
            logger.exception(f"Failed to save USCG {record.get('notice_key')}")
    return kept


def _render_map(notice: dict) -> str | None:
    """Draw the area card of a notice; None for text-only posts.

    Point items have no area. A rendering failure also falls back to text, so
    the notice is still announced.
    """
    if not notice.get("areas"):
        return None
    os.makedirs(_MAPS_DIR, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9-]+", "_", notice["notice_key"])
    try:
        return plot_lnm_notice(notice, str(_MAPS_DIR / f"lnm_{name}.png"))
    except Exception:
        logger.exception(f"Failed to render the map of USCG {notice['notice_key']}")
        return None


async def process_uscg_lnm_notices(chat_list: list[str]) -> None:
    """Fetch the NAVCEN Space Operations layers and post new or changed Starship items."""
    logger.info("Refreshing USCG Local Notices to Mariners needing a post")
    try:
        items, failed = await asyncio.to_thread(_fetch_items)
        notices = _starship_notices(items)
        _save_uscg_lnm_notices(_without_partial(notices) if failed else notices)
    except Exception:
        logger.exception("Failed to fetch and parse USCG LNM layers")

    await post_pending(
        uscg_lnm_notices.needing_post(config.DB_PATH),
        chat_list,
        label="USCG LNM",
        format_fn=format_uscg_lnm_notice,
        key_fn=lambda n: n["notice_key"],
        mark_fn=lambda key, ids: uscg_lnm_notices.mark_posted(key, ids, config.DB_PATH),
        photo_fn=_render_map,
    )


def prefill_uscg_lnm_notices() -> int:
    """Record every Starship LNM item in force now as already posted.

    Run once before starting the bot so it announces only items issued or
    changed afterwards. Returns the number of notices marked; raises
    ``RuntimeError`` when the index or any layer file could not be fetched (a
    missing file would have its items posted on the first cycle).
    """
    init_db(config.DB_PATH)
    items, failed = _fetch_items()
    if failed:
        raise RuntimeError(f"Could not fetch {failed} USCG LNM file(s)")
    kept = _save_uscg_lnm_notices(_starship_notices(items))
    return uscg_lnm_notices.mark_many_posted(kept, None, config.DB_PATH)
