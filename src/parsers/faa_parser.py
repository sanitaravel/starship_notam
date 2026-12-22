"""FAA advisory HTML parsing.

Extracts planned launch/reentry information from the FAA System Operations
advisory page HTML. This module is a pure-function parser: it accepts an HTML
string and returns structured data without performing any network, database,
or filesystem operations.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup


def _join_windows(first: str | None, second: str | None) -> str | None:
    """Both windows as ``"a; b"``; an empty or repeated one is left out."""
    windows = first.split("; ") if first else []
    if second and second not in windows:
        windows.append(second)
    return "; ".join(windows) or None


def _merge_same_mission(launches: list[dict]) -> list[dict]:
    """Join the entries of a mission that is listed more than once.

    Activities are stored by mission, so two entries with different windows
    would overwrite each other and be posted again on every fetch.
    """
    merged: dict[str, dict] = {}
    for launch in launches:
        known = merged.setdefault(launch["mission"], launch)
        if known is not launch:
            for key in ("primary_window", "backup_window"):
                known[key] = _join_windows(known[key], launch[key])
    return list(merged.values())


def parse_faa_advisory_html(html: str) -> list[dict]:
    """Parse FAA advisory HTML and return a list of launch dictionaries.

    Parameters
    ----------
    html : str
        Raw HTML content from the FAA advisory page.

    Returns
    -------
    list[dict]
        Each dict contains keys: ``mission`` (str), ``primary_window``
        (str | None), and ``backup_window`` (str | None). A mission listed
        more than once is one dict with its windows joined by ``"; "``.
    """
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n")

    # Extract the launch block from either advisory layout.
    launch_block_patterns = [
        r"PLANNED LAUNCH/REENTRY:\s*(.*?)(?:FLIGHT CHECK\(S\):|VIP MOVEMENT\(S\):|$)",
        r"AIRSPACE FLOW PROGRAM\(S\) PLANNED:\s*(?:NONE\s*)?(.*?)(?:FLIGHT CHECK\(S\):|VIP MOVEMENT\(S\):|$)",
    ]

    block: str | None = None
    for pattern in launch_block_patterns:
        match = re.search(pattern, text, re.DOTALL)
        if match:
            block = match.group(1)
            break

    if not block:
        return []

    # Parse individual launches from the block text.
    launches: list[dict] = []
    current: dict | None = None
    launch_started = False

    for line in block.splitlines():
        line = line.strip()
        if not line:
            continue

        if line == "NONE":
            continue

        if line.startswith("PRIMARY:"):
            if not current:
                continue
            current["primary_window"] = line.replace("PRIMARY:", "").strip()

        elif line.startswith("BACKUP:"):
            if not current:
                continue
            current["backup_window"] = line.replace("BACKUP:", "").strip()

        else:
            if not launch_started and "," not in line:
                continue

            # New launch entry
            if current:
                launches.append(current)

            current = {
                "mission": line,
                "primary_window": None,
                "backup_window": None,
            }
            launch_started = True

    if current:
        launches.append(current)

    return _merge_same_mission(launches)
