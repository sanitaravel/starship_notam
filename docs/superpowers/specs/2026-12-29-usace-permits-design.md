# USACE permits and new-source messages: design

Status: **approved 2026-12-29**, with private alerts removed. API
behaviour below was checked live on 2026-12-28 and 2026-12-29.

## Intent

SpaceX needs US Army Corps of Engineers (USACE) permits for work in wetlands
and navigable waters. These files often show new Starship construction early:
launch pads, the Louisiana wharf, haul roads, gas pipelines. The bot should
post them for all three Starship regions: Boca Chica, Louisiana and Florida.

The bot should also introduce a new source when it is added, with a summary of
what it already found, instead of silently marking that history as posted.

### Goals

- Post new public notices, issued permits and wetland determinations for
  SpaceX and its known companies, once each.
- Catch files that do not say "SpaceX", through company names and place names.
- Post one introduction per new source, reusable for later sources.

### Non-goals

- State permits (Louisiana coastal use, Florida water districts, Texas
  Railroad Commission). Each would be its own source.
- Reading or attaching the PDFs. District sites return 403 to scripts, so
  posts link to them.
- Comment-deadline reminders and posts about extended deadlines.
- Map cards. The post links to a map instead.
- Introductions for the sources the bot already has.
- Alerts about unmatched files near SpaceX sites. Considered and dropped: a
  filing by a company missing from the list is missed until its name is added.

### Must not happen

- The channel fills up with unrelated docks, marinas and road works.
- A private person's name appears in a post, a log line or this public repo.
- Old permits are posted one by one on the first run.

## Approaches

| Approach | Trade-off |
| --- | --- |
| RRS only | Simplest, but on 2026-12-28 it held 2 of the 11 most recent New Orleans feed notices. No approvals. |
| RRS and district feeds | Fast and good for notices. Still no approvals or determinations. |
| **RRS, district feeds and ORM (chosen)** | Covers notices and decisions. More code, and the sources need deduplicating. |

The user chose the combination and the company list, and dropped the private
alerts that were first proposed with them.

## Sources

### 1. RRS: open public notices

The Corps' national Regulatory Request System. No key.

- `POST https://rrs.usace.army.mil/api/publicnotice/getPublicNotices` with body
  `{}` returned all 125 open notices in one response. We fetch everything and
  filter locally.
- `GET .../api/publicnotice/getPublicNotice?id=<publicNoticeID>` adds `urls`,
  the PDF links. The list always has `urls: null`, so call this for matched
  notices only.
- Useful fields: `publicNoticeID`, `daNumber`, `projectName`, `description`,
  `keywords`, `applicantCompany` (often null), `applicantName`, `startDate`,
  `commentsEndDate`, `county`, `state`, `latitude`, `longitude`.
- Only open notices seem to be listed.
- It refused TLS connections for about a minute during testing. Treat that as
  a normal failed fetch.

### 2. District RSS feeds: Galveston and New Orleans

`https://www.<district>.usace.army.mil/DesktopModules/ArticleCS/RSS.ashx?ContentType=4&Site=<id>&max=50`

| District | Host | Site id | Notes |
| --- | --- | --- | --- |
| Galveston | `swg` | 437 | Titles name the applicant; all 4 SpaceX notices since 2021 match |
| New Orleans | `mvn` | 417 | Title is only the file number; the description has no applicant. Items can appear twice |

Jacksonville's feed (site 435) has had nothing new since 2025-10-01, so it is
not used. Its notices are in RRS.

### 3. ORM: decisions and history

The Corps' public permit database. No key. Its index was dated the same day,
so it appears to be refreshed daily. New notices can take longer to appear:
MVN-2026-00521 was missing on the day it was published.

`GET https://permits.ops.usace.army.mil/orm-public-api/permits/search`

- **By name:** `sa=true&max=200&q=<term> OR "<term>" ...` returns one feature
  per action. One request covers every name.
- Useful `properties`: `daNumber`, `vtype`, `permitType`, `projectName`,
  `applicant`, `vdate` (`YYYYMMDD`), `pnDate` (`MM/DD/YYYY`), `actionTaken`,
  `ajdUrl`. Coordinates are in `geometry`.

| `vtype` | Becomes | Date |
| --- | --- | --- |
| `nepa_ea` with a `pnDate` | Notice | `pnDate` |
| `issued` | Permit issued | `vdate` |
| `jds` | Wetland determination | `vdate` |
| `wrda`, `emergency`, others | Ignored for posts | |

Known gaps: files withdrawn or pending without a notice, most work under
nationwide permits, and denials. A review that ends without an `issued` action,
such as mitigation bank SWG-2025-00405, gets no decision post.

## What counts as a match

A pure function decides, in this order. The lists live in `config.py`.

1. **Names, anywhere:** `SpaceX` in any spelling the Corps uses (`Space X`,
   `Space- X`), `Space Exploration Technologies`, `Starbase`, `Starship`,
   `Coastal Connect`, `Lone Star Mineral Development`, `Dogleg Park`,
   `Flats at Mars Crossing`. "Starship Marina" and "Yacht Starship" are
   excluded: both are real, unrelated files.
2. **Places, in one region only:**

   | Region | Terms | Extra condition |
   | --- | --- | --- |
   | Florida | `LC-39A`, `SLC-37`, `Roberts Road` | Inside the box -80.90, 28.35, -80.50, 28.70 (west, south, east, north) |
   | Louisiana | `Freshwater Bayou`, `Freshwater City`, `Pecan Island` | New Orleans feed only |

   The Florida box matters: another Jacksonville file mentions a different
   Roberts Road. Louisiana terms can match unrelated work on the bayou; that is
   accepted because the feed gives nothing better.
3. **Known applicants:** an optional `USACE_APPLICANT_NAMES` setting in `.env`,
   comma-separated and empty by default. It matches people who file for SpaceX
   under a project name that does not mention it. The names stay out of the
   repo. The matched row stores only that it matched, not the name.

xAI, X and Starlink companies are left out on purpose.

**Privacy:** parsers use `applicantName` and ORM's `applicant` only for
matching, then drop them, also from the project name, description and company.
Posts show `applicantCompany` when there is one.

## Events and deduplication

Table `usace_events`, one row per event, through `PostedItemRepository`.

- **File number:** normalised to `MVN-2026-00521`, without suffixes such as
  `-SGG`, because the sources differ.
- **Kinds:** `notice`, `permit`, `determination`.
- **Key:** `<file>:<kind>:<date>`, for example `SWG-2012-00381:permit:2026-01-30`.
- **Same event:** same file and kind, dates at most 14 days apart. The first one
  stored wins. A later event on the same file is new; SWG-2012-00381 has had
  four notices since 2013.
- **Same cycle:** RRS is processed first because it has the deadline and PDF.
  If only the feed has a notice, it is posted without them and not reposted.

## Schedule

Two entries in `_sources`:

| Name | Default interval | Steps |
| --- | --- | --- |
| `usace_notices` | 30 min | Post the introduction, fetch RRS and feeds, post events |
| `usace_permits` | 360 min | Fetch ORM by name, post events |

Each fetch fails on its own: if RRS is down, the feeds are still processed.

## Channel posts

Telegram HTML in Russian. Corps text stays in English, escaped and trimmed.

```
🏗 Инженерный корпус армии США: новое уведомление

SpaceX, Southwest Louisiana Infrastructure Improvement Project- Vermilion

Construct, operate, and maintain a moderate-draft Gulf wharf on the
Freshwater Bayou Channel…

Дело: MVN-2026-00521
Место: Vermilion Parish, LA
Заявитель: Space Exploration Technologies Corp.
Опубликовано: 28.12.2026
Комментарии до: 27.01.2027

Документ (PDF) | Открыть уведомление | На карте

#SpaceUpdates #USACE #Louisiana
```

- **Permit:** `✅ … разрешение выдано`, with permit type and issue date.
- **Determination:** `📐 … заключение о водно-болотных угодьях`, with the date
  and PDF link.
- The region tag is `#BocaChica`, `#Louisiana` or `#Florida`.
- Lines without data are left out.

## New-source introduction

A reusable step: when a source is prefilled for the first time, the bot posts
one message to every destination saying what the source is and what is already
known.

### How it works

1. The source's `prefill_...()` function marks its history as posted, as today.
2. Unless the source was introduced before, it also builds the introduction from the
   prefilled rows and saves it in a new table, `source_introductions` (source
   name, finished HTML text, posted flag).
3. The source's first step in the loop posts any saved introduction through
   `post_pending`, before its normal posts. Failed sends retry as usual.

The text is saved ready-made, so it describes the prefill even if the source
finds more before it is sent.

Existing sources get no introduction: they do not build one, and their prefill
is skipped because their tables are not empty. On a new installation only
sources that define an introduction post one.

### Content

Every introduction has the same frame: source name, one or two sentences on
what will be posted, the summary, a link and hashtags. The summary is written
per source, because a list of permits and a list of map warnings need different
things.

For USACE, one line per file, newest first, grouped by region, showing the
latest known state:

```
🆕 Новый источник: Инженерный корпус армии США

Корпус выдаёт разрешения на работы в водно-болотных угодьях и судоходных
водах. Теперь бот публикует уведомления, разрешения и заключения по
объектам SpaceX.

Уже известно: 13 дел

Техас (8)
• SWG-2026-00492 SpaceX / Starbase Haul Route / SP / South Bay…: уведомление, 10.09.2026
• SWG-2012-00381 Space Exploration Technologies/SpaceX/SP…: разрешение выдано, 30.01.2026
…
Флорида (5)
• SAJ-2026-02393 Space- X-Project Ignition-NASA: уведомление, 23.10.2026
• SAJ-2024-02307 Space X LC 39A- Landing Zones-Pre-app: разрешение выдано, 21.08.2026
…

Открыть базу разрешений

#SpaceUpdates #USACE #НовыйИсточник
```

A notice is shown as "уведомление", not "на рассмотрении": most sources do not
say whether its review has ended.

The 13 are the files found so far that the three sources can return, without
the still-open Louisiana notice. The text must fit Telegram's 4096 characters:
at most 20 files are listed, then "…и ещё N".

### For later sources

`AGENTS.md`, "Adding a source", gets a step: write the source's introduction
and save it from the prefill function.

## First run

`prefill_usace.py --if-empty` stores everything the three sources return and
marks it as posted, **except notices whose comment period is still open**. Those
follow the introduction as normal posts. If deployed by 2027-01-27, the
Louisiana wharf notice will be one of them.

The introduction is stored last and marks the prefill as finished, so an
interrupted one is completed on the next start. Later, events more than 90 days
old are recorded without a post, except notices still open for comment: they
turn up when a company is added to the list.

Every fetch must succeed, or the history would be posted later as news. The
script tries each one three times with a short pause, then fails like the other
prefill scripts. **A failed prefill keeps the bot from starting**, so check that
RRS is reachable before the first deployment. Later starts skip this step.

## Changes by layer

| Layer | Change |
| --- | --- |
| `core/config.py` | URLs, feeds, terms, the Florida box, two intervals, `USACE_APPLICANT_NAMES` |
| `scrapers/` | `usace_fetcher.py`. RRS needs a JSON POST, which `HttpFetcher` lacks |
| `parsers/` | `usace_parser.py`: three formats into one event shape, matching, file numbers |
| `data/` | `usace_repo.py`, `source_introductions_repo.py`, two tables |
| `bot/formatting/` | `usace.py`, `source_introduction.py` (shared frame) |
| `bot/orchestrator/` | `usace.py`, `introductions.py`, two entries in `loop.py` |
| Root | `prefill_usace.py`, `Dockerfile`, `compose.yaml` |
| Docs | `README.md`, `AGENTS.md`, `.env.example`, a section in `docs/source-research.md` |

No new dependencies. Two pull requests into `development`: the introduction
feature first, then the USACE source that uses it.

## Tests

- **Parsers:** real samples from RRS, both feeds and ORM, with personal names
  replaced by invented ones.
- **Matching:** every known file matches; "Yacht Starship", "Starship Marina",
  "Dogleg Canal" and the other Roberts Road do not.
- **Deduplication:** one notice seen in all three sources gives one post; the
  2024 and 2025 notices for SWG-2012-00381 give two.
- **Privacy:** applicant names appear in no stored row or post.
- **Introduction:** posted once, before the source's first post, retried after a
  failure, within 4096 characters, absent for existing sources.
- **Prefill:** open notices stay pending, a failed fetch marks nothing.
- The usual repository, PostgreSQL, hash and main-loop cases from `AGENTS.md`.
- A live check of all three fetchers with `NOTAM_ENV_FILE=.env.test`.

## Confirmed choices

1. Introductions go to the public channel and every connected chat.
2. Wetland determinations are posted, although they are neither requests nor
   approvals. They are often the first public sign of a new site.
3. Existing sources do not get a late introduction.
4. Open notices are posted after the introduction instead of being prefilled.
