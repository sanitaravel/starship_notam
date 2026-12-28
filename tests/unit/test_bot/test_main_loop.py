"""The bot stops between items, never between a send and its "posted" mark.

A deploy or ``docker stop`` sends SIGTERM. ``post_pending`` sends a message
first and marks it posted afterwards, so a kill in between posts the same item
twice on the next start. After a stop request the item in progress finishes,
the rest of the cycle is skipped, and the loop exits.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys

import pytest

from src.bot.orchestrator import StepScheduler, loop, posting, shutdown

POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="event loop signal handlers are POSIX-only"
)


@pytest.fixture
def loop_harness(monkeypatch):
    """Stub set-up and the heartbeat; record cycle steps and heartbeats."""
    events: list[str] = []
    monkeypatch.setattr(loop, "ensure_setup", lambda: None)
    monkeypatch.setattr(
        loop, "write_heartbeat", lambda: events.append("heartbeat")
    )

    def set_cycle(cycle):
        monkeypatch.setattr(loop, "generate_and_send", cycle)

    return set_cycle, events


def capture_stop_event(monkeypatch) -> dict:
    """Replace the signal handlers; expose the loop's stop event instead."""
    captured: dict = {}

    def install(stop):
        captured["stop"] = stop
        return lambda: None

    monkeypatch.setattr(shutdown, "install_stop_handlers", install)
    return captured


async def test_stop_during_cycle_lets_the_running_step_finish(monkeypatch, loop_harness):
    set_cycle, events = loop_harness
    captured = capture_stop_event(monkeypatch)

    async def cycle(*args):
        events.append("start")
        captured["stop"].set()
        await asyncio.sleep(0)
        events.append("end")

    async def must_not_sleep(stop):
        raise AssertionError("loop slept after a stop request")

    set_cycle(cycle)
    monkeypatch.setattr(loop, "sleep_until_next_run", must_not_sleep)

    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert events == ["start", "end", "heartbeat"]


async def test_stop_during_sleep_exits_without_waiting(monkeypatch, loop_harness):
    set_cycle, events = loop_harness
    captured = capture_stop_event(monkeypatch)

    async def cycle(*args):
        events.append("cycle")
        asyncio.get_running_loop().call_later(0.05, captured["stop"].set)

    set_cycle(cycle)

    # The real sleep lasts until the next wake-up slot unless stopped.
    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert events == ["cycle", "heartbeat"]


async def test_failed_cycle_still_writes_heartbeat(monkeypatch, loop_harness):
    set_cycle, events = loop_harness
    captured = capture_stop_event(monkeypatch)

    async def cycle(*args):
        captured["stop"].set()
        raise RuntimeError("source down")

    set_cycle(cycle)

    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert events == ["heartbeat"]


async def test_heartbeat_write_error_does_not_stop_the_loop(monkeypatch, loop_harness):
    set_cycle, events = loop_harness
    captured = capture_stop_event(monkeypatch)
    cycles = []

    def broken_heartbeat():
        raise OSError("read-only file system")

    async def cycle(*args):
        cycles.append(1)
        if len(cycles) == 2:
            captured["stop"].set()

    async def no_sleep(stop):
        pass

    set_cycle(cycle)
    monkeypatch.setattr(loop, "write_heartbeat", broken_heartbeat)
    monkeypatch.setattr(loop, "sleep_until_next_run", no_sleep)

    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert len(cycles) == 2


async def test_stop_while_posting_finishes_the_item_and_skips_the_rest(monkeypatch):
    stop = asyncio.Event()
    monkeypatch.setattr(shutdown, "_stop", stop)
    monkeypatch.setattr(posting, "_SEND_PAUSE_SECONDS", 0)
    sent, marked = [], []

    async def send(chat_id, text):
        sent.append(text)
        stop.set()
        return 42

    monkeypatch.setattr(posting, "send_message", send)

    await posting.post_pending(
        [{"id": "a"}, {"id": "b"}],
        ["chat"],
        label="items",
        format_fn=lambda item: item["id"],
        key_fn=lambda item: item["id"],
        mark_fn=lambda key, ids: marked.append(key),
    )

    assert sent == ["a"]
    assert marked == ["a"]


async def test_stop_skips_the_remaining_steps(monkeypatch):
    stop = asyncio.Event()
    monkeypatch.setattr(shutdown, "_stop", stop)
    ran = []

    async def refresh():
        ran.append("refresh")
        stop.set()

    async def later_step(*args):
        ran.append("later")

    monkeypatch.setattr(loop, "refresh_notams_from_source", refresh)
    for name in (
        "process_notam_images",
        "process_faa_activities",
        "process_fcc_els_applications",
        "process_faa_licenses",
        "process_compass_files",
        "process_federal_register_documents",
        "process_regulations_gov_documents",
        "process_sec_edgar_filings",
        "process_uscg_bnm_notices",
        "process_uscg_lnm_notices",
        "process_amsa_navarea_warnings",
        "process_nga_navarea_warnings",
        "post_introduction",
        "process_usace_notices",
        "process_usace_permits",
        "process_starship_documentaries",
        "ingest_starbase_alerts",
        "process_beach_alerts",
        "process_road_alerts",
    ):
        monkeypatch.setattr(loop, name, later_step)

    await loop.generate_and_send()

    assert ran == ["refresh"]


async def test_heartbeat_after_every_step(monkeypatch):
    events = []
    monkeypatch.setattr(loop, "write_heartbeat", lambda: events.append("heartbeat"))

    async def step(*args):
        events.append("step")

    for name in (
        "refresh_notams_from_source",
        "process_notam_images",
        "process_faa_activities",
        "process_fcc_els_applications",
        "process_faa_licenses",
        "process_compass_files",
        "process_federal_register_documents",
        "process_regulations_gov_documents",
        "process_sec_edgar_filings",
        "process_uscg_bnm_notices",
        "process_uscg_lnm_notices",
        "process_amsa_navarea_warnings",
        "process_nga_navarea_warnings",
        "post_introduction",
        "process_usace_notices",
        "process_usace_permits",
        "process_starship_documentaries",
        "ingest_starbase_alerts",
        "process_beach_alerts",
        "process_road_alerts",
    ):
        monkeypatch.setattr(loop, name, step)

    await loop.generate_and_send()

    assert events == ["step", "heartbeat"] * 20


async def test_stop_flag_is_cleared_after_the_loop(monkeypatch, loop_harness):
    set_cycle, _ = loop_harness
    captured = capture_stop_event(monkeypatch)

    async def cycle(*args):
        captured["stop"].set()

    set_cycle(cycle)

    await loop.main_loop()

    assert shutdown._stop is None
    assert not shutdown.stopping()


@POSIX_ONLY
async def test_sigterm_finishes_cycle_then_exits(loop_harness):
    set_cycle, events = loop_harness

    async def cycle(*args):
        events.append("start")
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(0.05)
        events.append("end")

    set_cycle(cycle)

    await asyncio.wait_for(asyncio.create_task(loop.main_loop()), timeout=5)

    assert events == ["start", "end", "heartbeat"]


@POSIX_ONLY
async def test_second_signal_stops_immediately(loop_harness):
    set_cycle, events = loop_harness

    async def cycle(*args):
        events.append("start")
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(0.05)
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(10)
        events.append("end")

    set_cycle(cycle)

    await asyncio.wait_for(asyncio.create_task(loop.main_loop()), timeout=5)

    assert events == ["start"]


@POSIX_ONLY
async def test_signal_handlers_are_removed_on_exit(loop_harness):
    set_cycle, _ = loop_harness

    async def cycle(*args):
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(0.05)

    set_cycle(cycle)

    await asyncio.create_task(loop.main_loop())

    assert not asyncio.get_running_loop().remove_signal_handler(signal.SIGTERM)


STEP_NAMES = (
    "refresh_notams_from_source",
    "process_notam_images",
    "process_faa_activities",
    "process_fcc_els_applications",
    "process_faa_licenses",
    "process_compass_files",
    "process_federal_register_documents",
    "process_regulations_gov_documents",
    "process_sec_edgar_filings",
    "process_uscg_bnm_notices",
    "process_uscg_lnm_notices",
    "process_amsa_navarea_warnings",
    "process_nga_navarea_warnings",
    "post_introduction",
    "process_usace_notices",
    "process_usace_permits",
    "process_starship_documentaries",
    "ingest_starbase_alerts",
    "process_beach_alerts",
    "process_road_alerts",
)


def stub_steps(monkeypatch, on_run=None) -> tuple[list[str], list[str]]:
    """Replace every step with a recorder; return (ran, heartbeats)."""
    ran: list[str] = []
    heartbeats: list[str] = []
    monkeypatch.setattr(loop, "write_heartbeat", lambda: heartbeats.append("hb"))

    def make(name):
        async def step(*args):
            ran.append(name)
            if on_run:
                on_run(name)

        return step

    for name in STEP_NAMES:
        monkeypatch.setattr(loop, name, make(name))
    return ran, heartbeats


class DueFor:
    """Scheduler double: due only for the given sources; records marks."""

    def __init__(self, *names):
        self.names = set(names)
        self.marked: list[str] = []

    def due(self, name, interval_minutes):
        return name in self.names

    def mark_ran(self, name):
        self.marked.append(name)


async def test_scheduler_skips_sources_not_due(monkeypatch):
    ran, heartbeats = stub_steps(monkeypatch)
    scheduler = DueFor("starbase")

    await loop.generate_and_send(scheduler)

    assert ran == [
        "ingest_starbase_alerts",
        "process_beach_alerts",
        "process_road_alerts",
    ]
    assert len(heartbeats) == 3
    assert scheduler.marked == ["starbase"]


async def test_due_sources_keep_cycle_order(monkeypatch):
    ran, _ = stub_steps(monkeypatch)

    await loop.generate_and_send(
        DueFor("regulations_gov", "federal_register", "notams")
    )

    assert ran == [
        "refresh_notams_from_source",
        "process_notam_images",
        "process_federal_register_documents",
        "process_regulations_gov_documents",
    ]


async def test_stop_mid_cycle_does_not_mark_later_sources(monkeypatch):
    stop = asyncio.Event()
    monkeypatch.setattr(shutdown, "_stop", stop)
    now = [0.0]
    sched = StepScheduler(5, clock=lambda: now[0])
    stub_steps(
        monkeypatch,
        on_run=lambda name: stop.set()
        if name == "refresh_notams_from_source"
        else None,
    )

    await loop.generate_and_send(sched)

    assert not sched.due("notams", 10)
    assert sched.due("faa_advisories", 5)


async def test_main_loop_reuses_one_scheduler(monkeypatch, loop_harness):
    set_cycle, _ = loop_harness
    captured = capture_stop_event(monkeypatch)
    seen = []

    async def cycle(scheduler=None):
        seen.append(scheduler)
        if len(seen) == 2:
            captured["stop"].set()

    async def no_sleep(stop):
        pass

    set_cycle(cycle)
    monkeypatch.setattr(loop, "sleep_until_next_run", no_sleep)

    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert len(seen) == 2 and seen[0] is seen[1]
    assert isinstance(seen[0], StepScheduler)


def test_sources_match_the_configured_intervals():
    # A name missing from the config would KeyError every cycle.
    names = [name for name, _ in loop._sources([])]

    assert names == list(loop.config.DEFAULT_SOURCE_INTERVALS)


@pytest.mark.parametrize("allowed, watched", [(frozenset({1}), True), (frozenset(), False)])
async def test_updates_are_read_only_with_an_allowlist(
    monkeypatch, loop_harness, allowed, watched
):
    set_cycle, _ = loop_harness
    captured = capture_stop_event(monkeypatch)
    events = []

    async def watch():
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")

    async def cycle(*args):
        await asyncio.sleep(0)
        captured["stop"].set()

    set_cycle(cycle)
    monkeypatch.setattr(loop, "watch_chats", watch)
    monkeypatch.setattr(loop.config, "TELEGRAM_ALLOWED_USER_IDS", allowed)

    await asyncio.wait_for(loop.main_loop(), timeout=5)

    assert events == (["started", "stopped"] if watched else [])


async def test_failing_step_does_not_stop_the_later_ones(monkeypatch):
    def fail(name):
        if name == "process_faa_activities":
            raise RuntimeError("database is locked")

    ran, heartbeats = stub_steps(monkeypatch, on_run=fail)

    await loop.generate_and_send()

    assert set(ran) == set(STEP_NAMES)
    assert len(heartbeats) == len(STEP_NAMES)
