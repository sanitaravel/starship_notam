# USACE Permits and New-Source Messages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Post SpaceX's Army Corps of Engineers notices, permits and wetland determinations, and introduce each new source with a summary of what was prefilled.

**Architecture:** Three fetchers (RRS, district RSS, ORM) feed pure parsers that return one event shape. `usace_events` deduplicates across them, and two scheduled steps post through `post_pending`. Introductions are stored as finished HTML by a source's prefill and posted by a reusable step.

**Tech Stack:** Python 3.12, requests, `xml.etree.ElementTree`, SQLite/PostgreSQL, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-29-usace-permits-design.md`

## Global Constraints

- Follow `AGENTS.md`: layer rules, naming, English code and docs, Russian posts, Conventional Commits.
- Branch from `origin/development`. **PR 1** (`feat/source-introductions`) is Task 1; **PR 2** (`feat/usace`) is Tasks 2-6, branched after PR 1 is merged. Both go into `development`. Never touch `main`.
- The repo is public. No applicant's personal name in code, fixtures, docs, stored rows, posts or logs. Fixtures use `Jane Sample`.
- Never run against the real `.env` or `notams.db`. Manual runs use `NOTAM_ENV_FILE=.env.test NOTAM_LOG_DIR=logs/test`.
- Every source-supplied string goes through `html.escape`, after trimming. Messages are at most 4096 characters.
- Source names and default intervals: `usace_notices` = 30, `usace_permits` = 360.
- Same event = same file number and kind, dates at most **14 days** apart. The first one stored wins and is never updated.
- Run `pytest` in full before each PR.

## Review Focus

1. **RRS or ORM answers 200 with a maintenance page or `"status": "Error"`**: a failed fetch, not "no notices". Otherwise a prefill would succeed with history missing and post it later. Tests in Tasks 2 and 3.
2. **ORM is down while `USACE_APPLICANT_NAMES` is set**: `requests` errors contain the full URL, so the names would reach the log. Test in Task 3.
3. **RRS nulls**: `applicantCompany`, `county`, `state`, `urls` and coordinates can be null. The notice is still parsed and posted without those lines. Tests in Tasks 2 and 5.
4. **One broken feed item** (no file number or date): skipped, the others are kept. Test in Task 2.
5. **The PDF lookup fails**: the notice is still posted, without the link, and is not posted again when the lookup later works. Test in Task 5.

## Event shape

Every parser returns dicts with exactly these keys. Unknown strings are `""`; unknown coordinates are `None`.

| Key | Example |
| --- | --- |
| `event_key` | `MVN-2026-00521:notice:2026-12-28` |
| `file_number` | `MVN-2026-00521` |
| `kind` | `notice`, `permit` or `determination` |
| `event_date` | `2026-12-28` |
| `region` | `texas` (SWG), `louisiana` (MVN), `florida` (SAJ), otherwise `""` |
| `project_name`, `description` | Corps text, whitespace collapsed |
| `place` | `Vermilion Parish, LA` |
| `applicant_company` | `Space Exploration Technologies Corp.` |
| `permit_type` | `Standard Permit` |
| `comments_end` | `2027-01-27` |
| `document_url`, `page_url` | PDF, and the page to open |
| `latitude`, `longitude` | floats |
| `notice_id` | RRS `publicNoticeID` as text; not stored |

---

### Task 1: New-source introductions (PR 1)

**Files:**
- Create: `src/data/source_introductions_repo.py`, `src/bot/formatting/source_introduction.py`, `src/bot/orchestrator/introductions.py`
- Modify: `src/data/schema.py`, `src/data/__init__.py`, `src/bot/formatting/__init__.py`, `src/bot/orchestrator/__init__.py`, `AGENTS.md`
- Test: `tests/unit/test_bot/test_introductions.py`, `tests/unit/test_data/test_postgres.py` (`_TABLES`), `tests/unit/test_data/test_repository_hashes.py`

**Interfaces:**
- Produces:
  - `source_introductions`, a `PostedItemRepository` over table `source_introductions`: key `source`, field `text`, plus the standard timestamp, hash and `telegram_*` columns; `repost_on_change = False`
  - `format_source_introduction(name: str, description: str, summary: str, link_url: str, link_text: str, *tags: str) -> str`. `summary` is ready HTML; the rest is plain text
  - `save_introduction(source: str, text: str) -> None`
  - `async post_introduction(source: str, chat_list: list) -> None`

- [ ] **Step 1: Branch.** `git fetch origin && git switch -c feat/source-introductions origin/development`. Commit the spec and this plan as `docs: design and plan for USACE permits`.

- [ ] **Step 2: Write the failing tests** in `test_introductions.py`, with a `sent` fixture like `edgar_env` in `test_sec_edgar.py`:

```python
def test_format_escapes_text_and_keeps_summary_html():
    text = format_source_introduction(
        "Corps <A&B>", "Что публикуем.", "<b>Уже известно:</b> 2 дела",
        "https://example.test/?a=1&b=2", "Открыть базу", "#USACE",
    )
    assert text == (
        "<b>🆕 Новый источник: Corps &lt;A&amp;B&gt;</b>\n\n"
        "Что публикуем.\n\n"
        "<b>Уже известно:</b> 2 дела\n\n"
        '<a href="https://example.test/?a=1&amp;b=2">Открыть базу</a>\n\n'
        "#SpaceUpdates #USACE #НовыйИсточник"
    )

async def test_introduction_is_posted_once_to_every_chat(sent):
    save_introduction("usace", "hello")
    await post_introduction("usace", ["a", "b"])
    await post_introduction("usace", ["a", "b"])
    assert sent == [("a", "hello"), ("b", "hello")]

async def test_only_the_named_source_is_posted(sent):
    save_introduction("other", "hello")
    await post_introduction("usace", ["a"])
    assert sent == []

async def test_failed_send_is_retried(sent, monkeypatch):
    save_introduction("usace", "hello")
    working = posting.send_message
    async def failing(chat, text): return None
    monkeypatch.setattr(posting, "send_message", failing)
    await post_introduction("usace", ["a"])
    monkeypatch.setattr(posting, "send_message", working)
    await post_introduction("usace", ["a"])
    assert sent == [("a", "hello")]

async def test_saving_again_after_posting_does_not_repost(sent):
    save_introduction("usace", "one")
    await post_introduction("usace", ["a"])
    save_introduction("usace", "two")
    await post_introduction("usace", ["a"])
    assert sent == [("a", "one")]
```

- [ ] **Step 3: Run** `pytest tests/unit/test_bot/test_introductions.py -v`. Expected: import errors.

- [ ] **Step 4: Implement** the repository, formatter and orchestrator module. `post_introduction` filters `needing_post` by `source` and calls `post_pending` with label `"source introduction"`. An empty `summary` leaves out that paragraph.

- [ ] **Step 5: Extend the shared tests.** Add the table to `_TABLES` and a pinned hash case for `{"source": "usace", "text": "hello"}`.

- [ ] **Step 6: Document it in `AGENTS.md`.** Add to "Adding a source", step 6: "When the table was empty before the prefill, build an introduction with `format_source_introduction` and store it with `save_introduction`; make `partial(post_introduction, "<name>", chat_list)` the source's first step."

- [ ] **Step 7: Run** `pytest`. Expected: all pass. Commit `feat(bot): introduce new sources with a summary`, push and open PR 1.

---

### Task 2: USACE parsers and matching (PR 2 starts)

**Files:**
- Create: `src/parsers/usace_parser.py`
- Modify: `src/core/config.py`
- Test: `tests/unit/test_parsers/test_usace_parser.py`

**Interfaces:**
- Produces:
  - `class MatchRules(NamedTuple)`: `names: tuple[str, ...]`, `excluded: tuple[str, ...]`, `florida_places: tuple[str, ...]`, `florida_box: tuple[float, float, float, float]`, `louisiana_places: tuple[str, ...]`, `applicants: tuple[str, ...]`. The pattern fields are case-insensitive regexes; `applicants` are literal names
  - `file_number(text: str) -> str`: normalised number, or `""`
  - `matches(text: str, rules: MatchRules, *, applicant: str = "", district: str = "", coordinates: tuple[float, float] | None = None, feed: bool = False) -> bool`; `coordinates` is `(longitude, latitude)`
  - `parse_rrs_notices(text: str, rules: MatchRules) -> list[dict]`
  - `parse_rrs_documents(text: str) -> list[str]`
  - `parse_usace_feed(text: str, district: str, rules: MatchRules) -> list[dict]`
  - `parse_orm_actions(text: str, rules: MatchRules) -> list[dict]`
  - `RRS_PAGE_URL = "https://rrs.usace.army.mil/rrs/public-notices"`, `ORM_PAGE_URL = "https://permits.ops.usace.army.mil/orm-public"`
  - All parsers raise `ValueError` when the body is not the expected format

- [ ] **Step 1: Branch** `feat/usace` from the updated `origin/development`.

- [ ] **Step 2: Add the configuration:**

```python
USACE_RRS_API_URL = "https://rrs.usace.army.mil/api/publicnotice"
USACE_FEED_URL = ("https://www.{district}.usace.army.mil/DesktopModules/ArticleCS/"
                  "RSS.ashx?ContentType=4&Site={site}&max=50")
USACE_FEEDS = (("SWG", 437), ("MVN", 417))      # the host uses the lowercase code
USACE_ORM_SEARCH_URL = "https://permits.ops.usace.army.mil/orm-public-api/permits/search"
USACE_ORM_TERMS = (
    "spacex", "space x", "space exploration technologies", "starbase", "starship",
    "coastal connect", "lone star mineral development", "dogleg park",
    "mars crossing", "roberts road", "39A", "SLC-37",
)
USACE_NAME_PATTERNS = (
    r"\bspace[\s-]*x\b(?!-ray)", r"space exploration technologies", r"starbase",
    r"starship", r"coastal connect", r"lone star mineral development",
    r"dogleg park", r"flats at mars crossing",
)
USACE_EXCLUDED_PATTERNS = (r"starship marina", r"yacht starship")
USACE_FLORIDA_PLACES = (r"\bLC[\s-]*39A\b", r"\bSLC[\s-]*37\b", r"roberts road")
USACE_FLORIDA_BOX = (-80.90, 28.35, -80.50, 28.70)
USACE_LOUISIANA_PLACES = (r"freshwater bayou", r"freshwater city", r"pecan island")
USACE_APPLICANT_NAMES: tuple[str, ...]   # from env, comma-separated, blanks dropped
```

- [ ] **Step 3: Write the matching tests:**

```python
@pytest.mark.parametrize("text", [
    "SpaceX / Starbase Haul Route / SP / South Bay / Cameron Co.",
    "Space X LC 39A- Landing Zones-Pre-app",
    "Space- X-Project Ignition-NASA",
    "Space Exploration Technologies AJD/NPR / Grande, Rio",
    "Coastal Connect:, LLC.-Natural Gas Pipeline-near FSR 528 to NASA Causeway.",
])
def test_names_match_anywhere(text):
    assert matches(text, RULES)

@pytest.mark.parametrize("text", [
    "CFJM Holdings LLC dba Starship Marina LLC - Marina Bay Marina Expansion",
    "YACHT STARSHIP DINING CRUISES, LLC / REPLACE EXISTING MOORING BARGE",
    "Maintenance Dredging of Dogleg Canal",
    "Kelley Park BAS - Dredging, Boat Ramp, Kayak Launch",
])
def test_unrelated_files_do_not_match(text):
    assert not matches(text, RULES)

def test_florida_place_needs_the_box():
    inside, flagler = (-80.66821, 28.54709), (-81.17678, 29.47588)
    assert matches("KSC-Roberts Road Onsite North", RULES, district="SAJ", coordinates=inside)
    assert not matches("Bulldog Drive to Roberts Road", RULES, district="SAJ", coordinates=flagler)
    assert not matches("Roberts Road", RULES, district="SAJ")

def test_louisiana_place_counts_only_in_its_feed():
    text = "wharf on the Freshwater Bayou Channel"
    assert matches(text, RULES, district="MVN", feed=True)
    assert not matches(text, RULES, district="MVN")
    assert not matches(text, RULES, district="SWG", feed=True)

def test_known_applicant_matches_only_when_configured():
    assert not matches("Site 12", RULES, applicant="Jane Sample")
    assert matches("Site 12", RULES._replace(applicants=("Jane Sample",)), applicant="jane sample")

def test_file_number_drops_suffixes():
    assert file_number("MVN-2026-00521-SGG") == "MVN-2026-00521"
    assert file_number("Public Notice - SWG-2025-00405 – Rockhands") == "SWG-2025-00405"
    assert file_number("Weir gate") == ""
```

- [ ] **Step 4: Write the parser tests** from short real samples, one fixture string per format:

| Test | Asserts |
| --- | --- |
| `test_rrs_notice` | The whole event for `MVN-2026-00521-SGG`, equal to the "Event shape" examples. `page_url` is `RRS_PAGE_URL` plus `?search=MVN-2026-00521-SGG`; `notice_id == "13585319"`; `Jane Sample` is not in `repr(event)` |
| `test_rrs_nulls` | Null `applicantCompany`, `county`, `state` and coordinates: strings are `""`, coordinates are `None` |
| `test_rrs_documents` | `urls` list returned; `null` gives `[]` |
| `test_swg_feed` | Title `SWG-2026-00492 (SpaceX / Starbase Haul Route / SP / South Bay / Cameron Co.)`: `project_name` is the text in the outer parentheses, `event_date == "2026-09-10"`, `page_url` is the item link |
| `test_mvn_feed` | Title is only a number: `project_name == ""`, `description` has no HTML. The same item listed twice gives one event |
| `test_feed_skips_broken_items` | An item without a file number and one without `pubDate` are skipped; the good one is returned |
| `test_orm_actions` | For `SWG-2012-00381`: permits dated `2014-09-30`, `2024-04-15`, `2026-01-30` and a notice dated `2025-08-27`; `page_url == ORM_PAGE_URL` |
| `test_orm_determination` | `SWG-2026-00287`: kind `determination`, date `2026-07-02`, `document_url` is `ajdUrl` |
| `test_orm_ignores_other_actions` | `wrda`, `emergency` and `nepa_ea` without `pnDate` give nothing |
| `test_wrong_format_raises` | `"<html>"`, `"{}"` and `{"status": "Error", "data": null}` raise `ValueError` in both JSON parsers; `"<html>"` raises it in the feed parser |

- [ ] **Step 5: Run** `pytest tests/unit/test_parsers/test_usace_parser.py -v`. Expected: import errors.

- [ ] **Step 6: Implement.** `RULES` in the tests is built from the config values. RRS matches on `projectName`, `description`, `keywords` and `applicantCompany`; feeds on title and description; ORM on `projectName`. Pass `applicantName` or ORM `applicant` only as `applicant`; `matches` also checks it against the name patterns, because ORM writes `<person>-SpaceX`. Never copy it into an event. `ET.ParseError` becomes `ValueError`. `page_url` for RRS and ORM comes from two module constants in the parser, `RRS_PAGE_URL` and `ORM_PAGE_URL`, so the parser does not import `config`.

- [ ] **Step 7: Run** the file again, expect PASS. Commit `feat(parsers): read USACE notices and permits`.

---

### Task 3: USACE fetchers

**Files:**
- Create: `src/scrapers/usace_fetcher.py`
- Modify: `src/scrapers/http_fetcher.py`, `src/scrapers/__init__.py`
- Test: `tests/unit/test_scrapers/test_http_fetcher.py`, `tests/unit/test_scrapers/test_usace_fetcher.py`

**Interfaces:**
- Consumes: the parsers and `MatchRules` from Task 2.
- Produces:
  - `HttpFetcher.json_body(self) -> dict | None` (default `None`; a dict makes the request a `requests.post(..., json=body)`)
  - `HttpFetcher.private_params: bool = False` (when true, a failed request logs the fetcher name and exception class only, with no traceback)
  - `usace_rrs_fetcher`, `usace_feed_fetchers` (tuple, one per `USACE_FEEDS`), `usace_orm_fetcher`: `.fetch() -> list[dict] | None`
  - `UsaceNoticeDocuments(notice_id: str).fetch() -> list[str] | None`

- [ ] **Step 1: Write the failing tests:**

```python
def test_json_body_is_posted(monkeypatch): ...
    # fetcher with json_body() == {}: requests.post called once with json={}, requests.get never

def test_private_params_stay_out_of_the_log(monkeypatch, caplog):
    # requests.get raises ConnectionError("https://x.test/?q=Jane+Sample")
    assert fetcher.fetch() is None
    assert "Jane" not in caplog.text and "ConnectionError" in caplog.text

@pytest.mark.parametrize("body", ["<html>maintenance</html>", '{"status": "Error", "data": null}'])
def test_unexpected_body_is_a_failed_fetch(monkeypatch, body):
    # 200 response with body
    assert usace_rrs_fetcher.fetch() is None

def test_orm_query_has_every_term_and_applicant(monkeypatch):
    # USACE_APPLICANT_NAMES = ("Jane Sample",)
    params = usace_orm_fetcher.params()
    assert params["sa"] == "true" and params["max"] == 200
    assert params["q"].startswith('"spacex" OR "space x" OR ')
    assert params["q"].endswith(' OR "Jane Sample"')
```

Capture logs the way the existing scraper tests do if the project logger does not propagate to `caplog`.

- [ ] **Step 2: Run** `pytest tests/unit/test_scrapers -v`. Expected: the new tests fail.

- [ ] **Step 3: Implement.** A `_UsaceFetcher(HttpFetcher)` base returns `None` from `failure()` and overrides `fetch()` to turn a parser's `ValueError` into a logged failure. Only the ORM fetcher sets `private_params = True`. Match rules are built from `config` per fetch. The existing GET path must not change.

- [ ] **Step 4: Run** `pytest tests/unit/test_scrapers tests/integration/test_dependency_boundaries.py -v`, expect PASS.

- [ ] **Step 5: Check live**, then remove `logs/test`:

```sh
NOTAM_ENV_FILE=.env.test NOTAM_LOG_DIR=logs/test .venv/bin/python -c "
from src.scrapers import usace_rrs_fetcher, usace_feed_fetchers, usace_orm_fetcher
for f in (usace_rrs_fetcher, *usace_feed_fetchers, usace_orm_fetcher):
    print(f.name, sorted({e['file_number'] for e in f.fetch() or []}))"
```

Expected from ORM: the 13 files `SAJ-2024-01890`, `SAJ-2024-02307`, `SAJ-2026-01167`, `SAJ-2026-02393`, `SAJ-2026-02850`, `SWG-2012-00381`, `SWG-2023-00654`, `SWG-2023-00705`, `SWG-2023-00726`, `SWG-2025-00405`, `SWG-2025-00473`, `SWG-2026-00287`, `SWG-2026-00492`, plus any filed since. `MVN-2026-00521` should be in RRS while its comments are open. Explain any other difference before going on.

- [ ] **Step 6: Commit** `feat(scrapers): fetch USACE notices and permits`.

---

### Task 4: USACE storage

**Files:**
- Create: `src/data/usace_repo.py`
- Modify: `src/data/schema.py`, `src/data/__init__.py`
- Test: `tests/unit/test_data/test_usace_repo.py`, `test_postgres.py`, `test_repository_hashes.py`

**Interfaces:**
- Consumes: the event shape.
- Produces: `usace_events`, a `PostedItemRepository` over table `usace_events` with key `event_key`, every event field except `notice_id`, `order_by = "event_date, id"`, and:
  - `has_same_event(record: dict, db_path=None) -> bool`
  - `save(record, db_path=None) -> str`, which returns `"duplicate"` and writes nothing when `has_same_event` is true

- [ ] **Step 1: Write the failing tests.** `_event(file="MVN-2026-00521", kind="notice", day="2026-12-28", **extra)` builds a full event:

```python
@pytest.mark.parametrize("day, result", [
    ("2026-12-28", "duplicate"), ("2027-01-11", "duplicate"),   # 14 days
    ("2026-12-14", "duplicate"), ("2027-01-12", "inserted"),    # 15 days
])
def test_same_event_window(db_path, day, result):
    usace_events.save(_event(), db_path)
    assert usace_events.save(_event(day=day), db_path) == result

def test_kind_and_file_are_separate_events(db_path):
    usace_events.save(_event(), db_path)
    assert usace_events.save(_event(kind="permit"), db_path) == "inserted"
    assert usace_events.save(_event(file="MVN-2026-00092"), db_path) == "inserted"

def test_first_version_wins(db_path):
    usace_events.save(_event(comments_end="2027-01-27"), db_path)
    usace_events.save(_event(comments_end=""), db_path)
    assert usace_events.needing_post(db_path)[0]["comments_end"] == "2027-01-27"

def test_oldest_event_first(db_path):
    usace_events.save(_event(day="2026-12-28"), db_path)
    usace_events.save(_event(file="SAJ-2024-02307", kind="permit", day="2026-08-21"), db_path)
    assert [r["event_date"] for r in usace_events.needing_post(db_path)] == ["2026-08-21", "2026-12-28"]
```

- [ ] **Step 2: Run** `pytest tests/unit/test_data/test_usace_repo.py -v`. Expected: import errors.
- [ ] **Step 3: Implement.** Coordinates are `REAL`, everything else `TEXT`. Compare dates in Python so SQLite and PostgreSQL behave the same.
- [ ] **Step 4: Add** the table to `_TABLES`, and a pinned hash case.
- [ ] **Step 5: Run** `pytest tests/unit/test_data -v`, expect PASS. Commit `feat(data): store USACE events`.

---

### Task 5: Posts, schedule and introduction text

**Files:**
- Create: `src/bot/formatting/usace.py`, `src/bot/orchestrator/usace.py`
- Modify: both package `__init__.py` files, `src/bot/orchestrator/loop.py`, `src/core/config.py` (intervals)
- Test: `tests/unit/test_bot/test_usace.py`, `tests/unit/test_bot/test_main_loop.py`

**Interfaces:**
- Consumes: Task 1's `post_introduction` and `format_source_introduction`; Task 3's fetchers; Task 4's `usace_events`.
- Produces:
  - `format_usace_event(item: dict) -> str`
  - `format_usace_introduction(events: list[dict]) -> str`
  - `async process_usace_notices(chat_list) -> None`, `async process_usace_permits(chat_list) -> None`

- [ ] **Step 1: Write the formatting tests:**

```python
def test_format_notice():
    assert format_usace_event(LOUISIANA) == (
        "<b>🏗 Инженерный корпус армии США: новое уведомление</b>\n\n"
        "<b>SpaceX, Southwest Louisiana Infrastructure Improvement Project- Vermilion</b>\n\n"
        "Construct, operate, and maintain a moderate-draft Gulf wharf.\n\n"
        "<b>Дело:</b> MVN-2026-00521\n"
        "<b>Место:</b> Vermilion Parish, LA\n"
        "<b>Заявитель:</b> Space Exploration Technologies Corp.\n"
        "<b>Опубликовано:</b> 28.12.2026\n"
        "<b>Комментарии до:</b> 27.01.2027\n\n"
        '<a href="https://example.test/pn.pdf">Документ (PDF)</a> | '
        '<a href="https://example.test/notice">Открыть уведомление</a> | '
        '<a href="https://www.google.com/maps?q=29.54568,-92.30988">На карте</a>\n\n'
        "#SpaceUpdates #USACE #Louisiana"
    )
```

| Test | Asserts |
| --- | --- |
| `test_format_permit` | Header `✅ Инженерный корпус армии США: разрешение выдано`; lines `Тип: Standard Permit` and `Выдано: 21.08.2026`; page link text `База разрешений`; tag `#Florida` |
| `test_format_determination` | Header `📐 Инженерный корпус армии США: заключение о водно-болотных угодьях`; line `Дата: 02.07.2026`; tag `#BocaChica` |
| `test_missing_fields_leave_no_empty_lines` | An event with only the required keys: no `None`, no empty label, no region tag, no `\n\n\n` |
| `test_long_text_is_trimmed_then_escaped` | 10,000 `&` in the description: length ≤ 4096, no cut `&am`. The limit is 600 source characters, ending in `…` |
| `test_introduction_groups_files` | Two SWG events for one file and one SAJ file: `Уже известно:</b> 2 дела`, `Техас (1)` before `Флорида (1)`, and each file once with its newest state |
| `test_introduction_states` | `уведомление, 10.09.2026`, `разрешение выдано, 30.01.2026`, `заключение, 02.07.2026` |
| `test_introduction_counts` | 1 `дело`, 2 `дела`, 5 `дел`, 11 `дел`, 21 `дело` |
| `test_introduction_fits_one_message` | 60 files with 300-character names: ≤ 4096, 20 bullets, ends its list with `…и ещё 40` |
| `test_introduction_without_events` | No `Уже известно` paragraph |

Each introduction bullet is `• <b>SWG-2026-00492</b> <project name, at most 60 characters>: <state>`. Groups run Техас, Луизиана, Флорида, `Другие регионы`; empty groups are left out. The 20-file limit takes the newest files overall, before grouping. A notice's state is only "уведомление", since the feeds and RRS do not say whether its review has ended.

- [ ] **Step 2: Write the posting tests**, with fetchers and `send_message` stubbed:

| Test | Asserts |
| --- | --- |
| `test_notice_in_all_sources_is_posted_once` | Same notice from RRS, feed and ORM: one message, with the deadline and PDF from RRS |
| `test_feed_notice_is_not_reposted_when_rrs_follows` | Feed only in cycle 1, RRS too in cycle 2: one message |
| `test_later_notice_on_the_same_file_is_posted` | `SWG-2012-00381` notices of 2024-02-22 and 2025-08-27: two messages, oldest first |
| `test_feeds_work_when_rrs_is_down` | RRS returns `None`: the feed notice is posted |
| `test_failed_pdf_lookup_does_not_block_or_repeat` | Lookup returns `None`, then a URL next cycle: one message, without a PDF link |
| `test_pdf_is_looked_up_only_for_new_notices` | Two cycles: one lookup |

- [ ] **Step 3: Run** `pytest tests/unit/test_bot/test_usace.py -v`. Expected: import errors.

- [ ] **Step 4: Implement.** Save order is RRS, then feeds. For a new RRS notice (`not has_same_event`), look up the PDF **before** saving and store the first URL as `document_url`. Never change a stored event: `post_pending` treats a changed item as a new version and would send it again. Both steps post through one helper with label `"USACE event"`. Fetches run in `asyncio.to_thread`.

- [ ] **Step 5: Wire the loop.** After `nga_navarea` in `_sources` and in `DEFAULT_SOURCE_INTERVALS`:

```python
("usace_notices", (partial(post_introduction, "usace", chat_list),
                   partial(process_usace_notices, chat_list))),
("usace_permits", (partial(process_usace_permits, chat_list),)),
```

In `test_main_loop.py`, add `post_introduction`, `process_usace_notices` and `process_usace_permits` to each step list, and change `* 17` to `* 20`.

- [ ] **Step 6: Run** `pytest tests/unit/test_bot tests/unit/test_core_intervals.py -v`, expect PASS. Commit `feat(bot): post USACE notices, permits and determinations`.

---

### Task 6: Prefill, deployment and docs

**Files:**
- Create: `prefill_usace.py`
- Modify: `src/bot/orchestrator/usace.py`, `src/bot/orchestrator/__init__.py`, `Dockerfile`, `compose.yaml`, `.env.example`, `README.md`, `AGENTS.md`, `docs/source-research.md`
- Test: `tests/unit/test_bot/test_usace.py`

**Interfaces:**
- Consumes: everything above, including `save_introduction`.
- Produces: `prefill_usace_events(today: date | None = None) -> int`, the number of events marked as posted; raises `RuntimeError` when a fetch fails.

- [ ] **Step 1: Write the failing tests:**

| Test | Asserts |
| --- | --- |
| `test_prefill_keeps_open_notices_pending` | `today=2026-12-29`; Louisiana notice (comments to 2027-01-27) stays in `needing_post`, a permit and a closed notice do not |
| `test_notice_closing_today_is_still_open` | `comments_end == today`: pending |
| `test_notice_without_deadline_is_prefilled` | Feed or ORM notice with no `comments_end`: marked as posted |
| `test_introduction_comes_before_the_open_notice` | Prefill, then run both `usace_notices` steps: two messages, introduction first; its summary does not list the Louisiana file |
| `test_second_prefill_adds_no_introduction` | Introduction posted, prefill run again: nothing more is sent |
| `test_failed_fetch_marks_nothing` | Each fetcher in turn returns `None`: `RuntimeError`, table empty, no introduction |
| `test_fetch_is_tried_three_times` | `None, None, [event]` succeeds. Patch the module's `_PREFILL_RETRY_SECONDS` (default 5) to 0 |
| `test_script_if_empty` | Same shape as `test_prefill_script_if_empty_runs_only_on_empty_table` |

- [ ] **Step 2: Run** them, expect FAIL.

- [ ] **Step 3: Implement** `prefill_usace_events`: complete every fetch before saving anything; save RRS, feeds, then ORM; look up PDFs only for notices that stay pending; mark the rest; then, if the table was empty at the start, save the introduction built from the marked events. `prefill_usace.py` follows `prefill_sec_edgar.py` without its key check.

- [ ] **Step 4: Run** `pytest tests/unit/test_bot/test_usace.py -v`, expect PASS.

- [ ] **Step 5: Deployment files.** Add `prefill_usace.py` to the `COPY` line in `Dockerfile` and `&& python prefill_usace.py --if-empty` to `compose.yaml`, and update the comment above that service.

- [ ] **Step 6: Docs.**
  - `.env.example`: `# USACE_NOTICES_INTERVAL_MINUTES=30`, `# USACE_PERMITS_INTERVAL_MINUTES=360`, and an empty `USACE_APPLICANT_NAMES` with a comment saying the names are only matched, never posted
  - `README.md`: sources table row, both prefill lists, and a note that the first start needs all three USACE sites reachable
  - `AGENTS.md`: source list in "What this is"
  - `docs/source-research.md`: a USACE section with the endpoints, `vtype` table, known gaps and the `> **Implemented**` note, taken from the spec. Include that ORM's `bbox` ranks results instead of filtering

- [ ] **Step 7: Dry run on the test database.** Check that `NOTAM_DB_PATH` in `.env.test` is `test_notams.db`, then:

```sh
NOTAM_ENV_FILE=.env.test NOTAM_LOG_DIR=logs/test .venv/bin/python prefill_usace.py
sqlite3 test_notams.db "select text from source_introductions; select event_key from usace_events where telegram_posted = 0"
rm -f test_notams.db; rm -rf logs/test
```

Expected: a readable introduction with at least the 13 known files, and only notices still open for comment left pending. Show the introduction text to the user before opening the PR.

- [ ] **Step 8: Run** `pytest` in full, expect all pass. Check `git diff origin/development` for personal names. Commit `feat: prefill and document the USACE source`, push and open PR 2.
