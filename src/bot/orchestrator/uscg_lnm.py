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


def _merge(members: list[dict], partial: bool = False) -> dict:
    """One notice from items sharing a description, lowest MSI_UID first.

    An area crossing the 180° meridian is filed as two items, each holding
    part of the polygon (vertices near the meridian are left out, so the
    halves do not meet) and the full outline in its text. Such a notice is
    drawn from the outline in the text when it lists at least three vertices,
    otherwise from both geometries. With *partial* (a layer file failed) a
    lone item may be such a half and is drawn from its outline too.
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
        "areas": _merged_areas(members, partial),
    }


def _outline_areas(item: dict) -> list[dict]:
    """The area whose vertices the item's text lists; empty with fewer than three."""
    outline = item.get("outline") or []
    return [{"label": "", "coords": outline}] if len(outline) >= 3 else []


def _merged_areas(members: list[dict], partial: bool) -> list[dict]:
    outline = _outline_areas(members[0])
    if outline and (len(members) > 1 or partial and members[0].get("areas")):
        return outline
    return [area for item in members for area in item.get("areas") or []]


def _wanted(item: dict) -> bool:
    """Starship items, except those a BNM already announces.

    The Gulf launch hazard areas are filed under NAVAREA IV with the same
    polygons as the Heartland BNM; posting both would show each area twice.
    The launch-window and Starbase reentry items have no BNM and are kept.
    """
    skipped = {w.upper() for w in config.USCG_LNM_SKIPPED_WATERWAYS}
    return bool(item.get("starship")) and (item.get("waterway") or "").upper() not in skipped


def _starship_notices(items: list[dict], partial: bool = False) -> list[dict]:
    """The Starship items as notices, oldest (lowest MSI_UID) first."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        if _wanted(item):
            groups.setdefault(item.get("description") or item["msi_uid"], []).append(item)
    notices = [_merge(members, partial) for members in groups.values()]
    return sorted(notices, key=lambda n: _uid_order({"msi_uid": n["msi_uids"][0]}))


def _same_text(a: dict, b: dict) -> bool:
    """Whether two records are the same notice, whatever items and areas they hold."""
    return bool(a.get("description")) and all(
        (a.get(key) or None) == (b.get(key) or None)
        for key in ("description", "windows", "begin_at", "end_at")
    )


def _without_known(notices: list[dict]) -> list[dict]:
    """*notices* fetched while a layer file failed, without the stored ones.

    A notice split across files would look changed with half of its items, and
    again once the file is back. New and edited notices are kept, so a file
    that stays broken does not hold them back.
    """
    stored = uscg_lnm_notices.stored(config.DB_PATH)
    return [
        n for n in notices
        if not any(_same_text(n, s) or set(n["msi_uids"]) < set(s["msi_uids"]) for s in stored)
    ]


def _complete_partial(notices: list[dict]) -> None:
    """Update the notices first stored while a layer file failed, without a post.

    Such a notice was posted with the full outline of its text; now that every
    file is back, only its items (and so maybe its key) or geometry differ.
    """
    stored = uscg_lnm_notices.stored(config.DB_PATH)
    keys = {s["notice_key"] for s in stored}
    for notice in notices:
        outline = _outline_areas(notice)
        for row in stored:
            if not _same_text(notice, row):
                continue
            ids, stored_ids = set(notice["msi_uids"]), set(row["msi_uids"])
            grown = stored_ids < ids and (
                row["notice_key"] == notice["notice_key"] or notice["notice_key"] not in keys
            )
            redrawn = stored_ids == ids and row["areas"] == outline != notice["areas"]
            if grown or redrawn:
                uscg_lnm_notices.replace(row["notice_key"], notice, config.DB_PATH)
                break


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
        notices = _starship_notices(items, partial=bool(failed))
        if failed:
            notices = _without_known(notices)
        else:
            _complete_partial(notices)
        _save_uscg_lnm_notices(notices)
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
