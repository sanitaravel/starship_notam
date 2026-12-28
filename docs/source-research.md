# New source research

Candidate sources for the bot beyond the ones it already checks. Every
endpoint below was called live on **2026-10-14** (the Starship documentary on
**2026-11-08**); sample values come from those responses.

Scope: three sources picked from a wider survey, plus the Starship documentary
added later. Launch Library 2 was dropped (not interesting enough), and the
Federal Register is already implemented (`feat/federal-register`).

| Source | What it adds | Access | Effort |
| --- | --- | --- | --- |
| [Regulations.gov](#1-regulationsgov) | FAA/USCG Starship environmental and safety-zone documents, with PDFs and comment periods | JSON API, free key | Small |
| [USCG Broadcast Notices to Mariners](#2-uscg-broadcast-notices-to-mariners) | Maritime hazard areas for every Starship flight, with coordinates and launch windows | RSS, no key | Medium (coordinate parsing, map card) |
| [SEC EDGAR](#3-sec-edgar-spacex-spcx) | SpaceX's filings as a public company (8-K, 10-Q, 10-K) | JSON / Atom, no key | Small |
| [SpaceX Starship documentary](#4-spacex-starship-documentary) | New episodes of SpaceX's Starship documentary series | HLS playlists at guessable URLs, no key | Small |
| [NAVCEN Local Notice to Mariners (GeoJSON)](#5-navcen-local-notice-to-mariners-geojson) | Coast Guard space-operations areas for US waters and NAVAREAs IV and XII, including Pacific reentry areas that no BNM feed carries | Static GeoJSON, no key | Medium (antimeridian, Pacific map extent, edited items) |
| [AMSA NAVAREA X](#6-indian-ocean-amsa-navarea-x) | Indian Ocean splashdown and debris corridors | HTML text page, no key | Medium (no vehicle name, geographic filter) |
| [US Army Corps of Engineers](#8-us-army-corps-of-engineers-usace) | Wetland and waterway permits for Starbase, Louisiana and Florida, often the first public sign of new construction | JSON APIs and RSS, no key | Medium (three sources to deduplicate, name matching) |
| [NAVAREA XV / XIV](#7-south-pacific-near-chile-navarea-xv--xiv) | South Pacific (Chile, Point Nemo) | Official pages block plain clients | Not worth building yet |

---

## 1. Regulations.gov

> **Implemented** (`feat/regulations-gov`): `src/scrapers/regulations_gov_fetcher.py`
> and `prefill_regulations_gov.py`. The comment-period reminder is not done yet.

The docket system behind federal rulemaking and environmental reviews. It
overlaps with the Federal Register (each FR notice is also posted here), but it
also carries what the FR does not print: final EAs, FONSIs/RODs, draft
documents, attachments, docket-level status, and comment periods.

### Access

- **API:** `https://api.regulations.gov/v4` (JSON:API format). Docs:
  <https://open.gsa.gov/api/regulationsgov/>
- **Key:** free api.data.gov key, sign-up form on the docs page, passed as
  `api_key=` or the `X-Api-Key` header. `DEMO_KEY` works but allowed only
  **10 requests per hour** in testing (`X-Ratelimit-Limit: 10`), so it is
  unusable for the bot. A registered key gets the api.data.gov default
  (about 1,000/hour), which is far above what the bot needs (1–2 calls per
  cycle).
- **Paging:** `page[size]` up to 250, `page[number]` up to 20 (5,000 records
  per query window).

### Endpoints

| Call | Use |
| --- | --- |
| `GET /documents?filter[searchTerm]=…&filter[agencyId]=FAA,USCG&filter[lastModifiedDate][ge]=…&sort=lastModifiedDate&page[size]=250` | Poll for new or changed documents |
| `GET /documents/{documentId}?include=attachments` | Attachments (PDF URLs and sizes) and full metadata |
| `GET /dockets/{docketId}` | Docket title, abstract, status (`category`, e.g. `Pending`) |
| `GET /comments?filter[docketId]=…` | Comment count (`meta.totalElements`) |

**`filter[lastModifiedDate]` is in Eastern Time**, written as
`YYYY-MM-DD HH:MM:SS` (`2020-08-10 11:58:52` = `2020-08-10T15:58:52Z`). Use
`[ge]` with the last seen value and dedupe by id, as the docs recommend.
`filter[postedDate]` takes a plain date.

### Relevant content (2026-10-14)

`searchTerm=Starship` matches 209 documents. About 40 are FAA/USCG Starship
items; the rest are EPA noise (heavy-duty truck rules etc.), so filter by
agency. Recent Starship documents:

| Posted | Document | Docket | What |
| --- | --- | --- | --- |
| 2026-10-14 | `FAA-2026-12808-0001` (Notice, FR 2026-20963) | `FAA-2026-12808` | NOI for a Programmatic EIS: Starship launch/landing at Starbase and expansion of landing and expenditure locations. **Comments open until 2026-12-01.** |
| 2026-09-29 | `FAA-2026-10792-0001` (Notice, FR 2026-19897) | `FAA-2026-10792` | NOI for a Supplemental EIS and scoping: Starship-Super Heavy operations at SLC-37, Cape Canaveral SFS |
| 2026-09-15 | `USCG-2026-1159-0001` (Rule) | `USCG-2026-1159` | Safety zone: Rocket Test Site, Rio Grande River, Boca Chica, TX |
| 2026-07-14 → 09-04 | `FAA-2026-6968-0002/-0019/-0042` (Notices) | `FAA-2026-6968` | EA: Starship reentry contingency operations in the Pacific Ocean (36 public comments) |
| 2026-02-13 | `FAA-2025-3124-0030` (Other) | `FAA-2025-3124` | Final tiered EA + FONSI/ROD: additional launch trajectories and Starship RTLS at Boca Chica |

Notes:

- `searchTerm=Starship` alone misses `USCG-2026-1159` (the rule says
  "Rocket Test Site"). Search **`SpaceX`**, **`Starship`** and
  **`Boca Chica`** (or `Starbase`), then merge by document id.
- `FAA-2013-0259` is a long-running commercial-space docket with
  thousands of documents. Matching documents still show up through the
  search terms; don't subscribe to the whole docket.
- Documents of type `Other` / `Supporting & Related Material` (such as
  `FAA-2025-3124-0030`, the actual final EA and FONSI) have no FR number and
  are **not** in the Federal Register. They are the main value this source
  adds.

### Response shape

```json
{
  "id": "FAA-2026-12808-0001",
  "attributes": {
    "agencyId": "FAA", "docketId": "FAA-2026-12808",
    "documentType": "Notice", "subtype": "Request for Comments",
    "frDocNum": "2026-20963",
    "title": "Notice of Intent To Prepare a Programmatic Environmental Impact Statement ...",
    "postedDate": "2026-10-14T04:00:00Z",
    "lastModifiedDate": "2026-10-14T16:53:17Z",
    "commentStartDate": "2026-10-14T04:00:00Z",
    "commentEndDate": "2026-12-01T04:59:59Z",
    "openForComment": true, "withdrawn": false
  }
}
```

Attachments (`include=attachments`) come back in `included[]` with
`attributes.title` and `attributes.fileFormats[] = {fileUrl, format, size}`.
For example, `FAA-2025-3124-0030` has 4 PDFs at
`https://downloads.regulations.gov/FAA-2025-3124-0030/attachment_{1..4}.pdf`
(English and Spanish EA and FONSI/ROD). The public page for any document is
`https://www.regulations.gov/document/{id}`.

### Implementation notes

- **Key:** document `id`. Store `lastModifiedDate` and `commentEndDate` too.
- **Dedupe against the Federal Register:** if `frDocNum` matches a
  `document_number` already in the Federal Register table, skip the post (or
  edit the FR post to add the docket link). Both use the same value:
  `FAA-2026-12808-0001` has `frDocNum` `2026-20963`, which is the FR
  `document_number`.
- **Posts:** new document → title, agency, type, docket, attachment links.
  Optional: a reminder when a Starship comment period closes within 7 days
  (`commentEndDate`).
- **Config:** `REGULATIONS_GOV_API_KEY` in `.env`. Skip the source with a log
  line when it is unset.
- **First run:** seed with `lastModifiedDate[ge]` = now − 30 days, or prefill as
  COMPASS does, to avoid posting the whole archive.

---

## 2. USCG Broadcast Notices to Mariners

> **Implemented** (`feat/uscg-bnm`): `src/scrapers/uscg_bnm_fetcher.py`
> and `prefill_uscg_bnm.py`. Topics `414` and `422` are read; cancellations
> are posted as their own message, not yet as a reply to the original post.

The maritime counterpart of the FAA NOTAMs. For every Starship flight the
Coast Guard issues BNMs with **hazard-area polygons and launch-day hazard
periods**, then a cancellation that **states the outcome** (e.g. "STARSHIP
FLIGHT 14, SUCCESSFUL LAUNCH."). The existing NOTAM map cards could draw these
areas.

In 2025 the Coast Guard renamed its districts: District 8 → **Heartland
District (CGD-H)**, District 7 → **Southeast District (CGD-SE)**. Older
bulletins use `CCGD8` / `CCGD7`.

### Access: GovDelivery RSS (no key)

NAVCEN lists per-topic RSS feeds at
<https://www.navcen.uscg.gov/subscribe-email-rss-feeds>. Each feed is
`https://public.govdelivery.com/topics/{TOPIC}/feed.rss` and returns the
**last 100 bulletins**. Each `<item>` has `title`, `pubDate`, `guid`, `link`,
and a `description` holding **the full bulletin text as HTML**, so there's no
need to fetch the bulletin page.

| Topic | Feed | Starship relevance |
| --- | --- | --- |
| `USDHSCG_414` | Heartland District BNMs | **Primary.** Texas/Gulf hazard areas for every Starbase flight (Flights 12, 13, 14 found in the current window, back to 2026-03-17) |
| `USDHSCG_422` | Southeast District BNMs | **Primary.** The downrange Gulf / Florida Straits / Caribbean corridor for Starbase flights (Flights 13, 14), and from now on Cape Canaveral launches, so Florida Starship flights will show up here |
| `USDHSCG_427` | Sector Key West BNMs | Older Starship corridor notices (Flights 10, 11 in 2025); now covered by `422` |
| `USDHSCG_421` / `420` | Sector Corpus Christi / Houston/Galveston BNMs | No space items; local navigation only |
| `USDHSCG_424` | Sector Jacksonville BNMs | No space items (Cape notices come under `422`) |
| `USDHSCG_441` | Sector Honolulu BNMs | No Starship items yet; worth adding if Pacific reentry contingency operations (FAA EA `FAA-2026-6968`) start |

Other options checked and rejected:

- The GovDelivery bulletin index (`content.govdelivery.com/accounts/USDHSCG/bulletins`)
  returns 404; only single bulletin pages are public.
- Email subscription plus IMAP works but is unnecessary now that RSS exists.
- NAVCEN's LNM API is "coming soon" according to its FAQ. The weekly LNM
  PDFs cover the same notices with a delay. The LNM items themselves are
  published as GeoJSON, though: see
  [section 5](#5-navcen-local-notice-to-mariners-geojson).
- The NGA MSI API (`msi.nga.mil/api/publications/broadcast-warn`, NAVAREA
  IV/XII, HYDROPAC/HYDROLANT) responds only to a browser User-Agent. On
  2026-12-14 it returned a 503 "under maintenance" page, whose plain-text
  fallback lists (`msi.nga.mil/apology_objects/DailyMem{IV,XII,PAC,LAN,ARC}.txt`)
  are current but carry no Starship warnings. Don't use it.

  > **Revisited** (`feat/nga-navarea-iv`, 2026-12-15): NGA published the
  > Starship Flight 16 Gulf corridor as **NAVAREA IV 2021/26** (20–22 Dec and
  > 4–7 Jan, 2100–2255Z) while no Heartland BNM or Gulf LNM item carried it,
  > so the bot missed it. It is now a source:
  > `src/scrapers/nga_navarea_fetcher.py` reads the API
  > (`?navArea=4&status=active&output=json`, a browser User-Agent) and falls
  > back to `DailyMemIV.txt` while the API returns its 503 maintenance page;
  > `prefill_nga_navarea.py` prefills it. A rocket-launch warning is kept
  > when a polygon vertex lies in `NGA_STARSHIP_BOX` (around Starbase), and
  > recorded without a post when its windows overlap a stored Starship BNM.
  > API items look like `{"msgYear": 2026, "msgNumber": 1194, "navArea":
  > "4", "text": "...", "issueDate": "010125Z DEC 2026", "authority": ...,
  > "cancelDate": ...}` (from an archived response). The API was still in
  > maintenance and the text list stopped at 9 Dec when this was built, so
  > 2021/26's own text was not seen; the parser was checked against the 96
  > warnings in that list (polygons, lettered areas, circles, `DAILY`
  > windows) and a corridor rebuilt from the warning's card.

### Filtering

Across the 100-item windows: Heartland had 4 `SPACE OPERATIONS` items, all
Starship. Southeast had 71, of which 8 were Starship; the rest are Falcon 9,
Dragon and Starlink from the Cape. So:

1. Title contains `SPACE OPERATIONS`.
2. Description contains `STARSHIP`. For cancellations, keep them if the
   cancelled BNM number is one we stored (cancellations name it:
   `CANCEL CGD-SE BNM 9076-26`). The text also says `STARSHIP FLIGHT 14,
   SUCCESSFUL LAUNCH`, so a plain `STARSHIP` match catches these too.

### Bulletin format

Title: `{SAFETY|CANCELLATION}/{region}/SPACE OPERATIONS/{CGD-H|CGD-SE} BNM {NNNN-YY}`

Body (Heartland, BNM 0108-26, abridged):

```text
1. SPACE LAUNCH OPERATIONS, WHICH MAY BE HAZARDOUS TO SURFACE VESSELS, WILL BE
CONDUCTED WITHIN PORTIONS OF THE FOLLOWING HAZARD AREAS FOR STARSHIP FLIGHT 14:
A. HIGH RISK HAZARD AREA
25-12-00N 092-58-00W, 25-31-00N 093-52-00W, ... AND 24-45-00N 092-43-00W.
B. HAZARD AREA
25-58-00N 097-13-00W, 26-02-00N 097-13-00W, ...
2. PRIMARY AND BACKUP LAUNCH DAY HAZARD PERIODS INCLUDE:
13/2315Z OCT 25 TO 14/0122Z OCT 25
...
3. NAVIGATION HAZARDS WITHIN THE HAZARD AREAS MAY INCLUDE FREE FALLING DEBRIS ...
CANCEL AT//200222Z OCT 25//
```

Southeast uses a different vertex syntax:
`A. FROM 25-58-00N/097-13-00W TO 26-02-00N/097-13-00W TO ... TO BEGINNING`
(one combined area, closed by `TO BEGINNING`), with windows under
`2. HAZARD PERIODS FOR PRIMARY LAUNCH DAY AND BACKUP LAUNCH DAYS`.

Reentry (Heartland, BNM 0138-26 and 0149-26) uses a singular heading and one
area without a letter; paragraph 3 gives the landing site, which is not part
of the area:
`... THE FOLLOWING REENTRY HAZARD AREA FOR STARSHIP FLIGHT 16: 25-56-00N 097-09-00W, ... AND 25-58-00N 097-12-00W.`

Cancellation:
`1. CANCEL CGD-SE BNM 9076-26 DTG 271742Z SEP 26 2. STARSHIP FLIGHT 14, SUCCESSFUL LAUNCH. BT`

Heartland titles every cancellation `CANCELLATION/CGD-H BNM 0138-26`, with no
region or `SPACE OPERATIONS`, so only the body or the stored safety notice
tells a Starship one apart: `2. STARSHIP FLIGHT 15 REENTRY COMPLETE. BT`. The
bot records cancellations older than 7 days without posting them.

Fields to extract:

| Field | Pattern |
| --- | --- |
| BNM id | `(CGD-H|CGD-SE|CCGD\d+|CCGD-SE) BNM (\d{4}-\d{2})` in the title |
| Kind | title prefix `SAFETY` / `CANCELLATION` |
| Flight | `STARSHIP FLIGHT (\d+)` |
| Areas | blocks `A.`, `B.` … with their label (`HIGH RISK HAZARD AREA`, `HAZARD AREA`) |
| Vertices | `(\d{2})-(\d{2})-(\d{2}(?:\.\d+)?)([NS])[ /](\d{3})-(\d{2})-(\d{2}(?:\.\d+)?)([EW])`; seconds can be non-zero (`25-11-42N 092-57-51W`) |
| Windows | `(\d{2})/(\d{4})Z? (\w{3}) (\d{2}) TO (\d{2})/(\d{4})Z? (\w{3}) (\d{2})`: Heartland writes `13/2315Z OCT 25`, Southeast `28/1215 SEP 26` (no `Z`, still UTC) |
| Expiry | `CANCEL AT//(\d{6})Z (\w{3}) (\d{2})//`; some Southeast notices omit it, so fall back to the end of the last window |
| Outcome (cancellations) | text after the `CANCEL … DTG …` line, e.g. `SUCCESSFUL LAUNCH` |

### Implementation notes

- **Coordinates:** `parsers/coord_parser.py` reads compact DMS tokens
  (`255400N`) but not the dashed BNM style. Normalise
  `25-54-00N` → `255400N` (strip the dashes in each token) and reuse
  `parse_coord_groups_from_text`, one group per lettered area, so the map
  shows high-risk and hazard areas as separate polygons.
- **Key:** BNM id (`CGD-H BNM 0108-26`) plus kind. Re-issued notices
  (new launch date) get a new BNM number, so treat each as new and link it to
  the flight.
- **Posts:** map card (same renderer as NOTAMs) + flight number + windows
  in UTC. Cancellation → short follow-up replying to the original post, with
  the outcome line.
- **Fetching:** plain `requests` (no Selenium). Fetch `414` and `422` every
  cycle; the feeds are small (100 items) and need no key.

---

## 3. SEC EDGAR (SpaceX, SPCX)

> **Implemented** (`feat/sec-edgar`): `src/scrapers/sec_edgar_fetcher.py`
> and `prefill_sec_edgar.py`. The optional "mentions Starship" tag is not
> done yet.

SpaceX is a public company now: **Space Exploration Technologies Corp**,
Nasdaq **SPCX**, **CIK 0001181412**, incorporated in Texas, HQ Starbase TX,
fiscal year ending 31 December, non-accelerated filer. S-1 filed 2026-05-20,
IPO priced (424B4) 2026-06-12.

### Access

- **No key.** SEC requires a descriptive `User-Agent` with a contact
  (e.g. `starship_notam bot admin@example.org`); requests without one are
  blocked. The fair-access limit is **10 requests/second**.
- **Submissions (primary):** `https://data.sec.gov/submissions/CIK0001181412.json`.
  It holds `filings.recent` as parallel arrays: `accessionNumber`,
  `filingDate`, `acceptanceDateTime`, `form`, `items` (8-K item codes),
  `primaryDocument`, `primaryDocDescription`, `reportDate`. 85 filings
  as of today.
- **Atom alternative:**
  `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001181412&type=8-K&owner=include&count=40&output=atom`
  (works; `type=` filters by form).
- **Document URL:**
  `https://www.sec.gov/Archives/edgar/data/1181412/{accession without dashes}/{primaryDocument}`;
  index page: `…/{accession}-index.htm`.
- **Full-text search:**
  `https://efts.sec.gov/LATEST/search-index?q="Starship"&ciks=0001181412`.
  20 SpaceX filings mention Starship (S-1 and amendments, 424B4, FWPs, the
  10-Q, one 8-K, SEC correspondence).
- **XBRL:** `https://data.sec.gov/api/xbrl/companyfacts/CIK0001181412.json`
  has only standard `us-gaap` concepts (174) and **nothing
  Starship-specific**.

### What SpaceX files (since IPO)

| Date | Form | 8-K items | What |
| --- | --- | --- | --- |
| 2026-08-14 | 8-K | 2.01, 3.02, 9.01 | Completed the acquisition of Anysphere (Cursor) |
| 2026-08-04 | 10-Q | — | Q2 2026 quarterly report |
| 2026-08-04 | 8-K | 2.02, 9.01 | Q2 results release |
| 2026-06-26 | 8-K | 8.01, 9.01 | Senior notes closing (per file name) |
| 2026-06-23 | 8-K | 8.01, 9.01 | Senior notes pricing (per file name) |
| 2026-06-22 | 8-K | 7.01, 8.01, 9.01 | Senior notes offering launch; Reg FD update on cash |
| 2026-06-17 | 8-K | 5.02 | Board elected Roelof Botha as an independent director |
| 2026-06-16 | 8-K | 1.01, 3.02, 9.01 | Cursor merger agreement |
| 2026-06-15 | 8-K | 3.02, 3.03, 5.02, 5.03, 7.01, 8.01, 9.01 | IPO closing: preferred stock conversion, restated charter and bylaws |

Also: Form 3/4/4A/144 (insider holdings and sales), SCHEDULE 13G (5%+
holders), S-8 (employee share plans).

**Starship in the filings.** The 10-Q has a "Starship launches" key-metrics
table (Q2 2026: 1, Q2 2025: 1; H1 2026: 1, H1 2025: 3, next to Falcon
launches 37/45/77/81). It states that all Starship launches so far are
"internal", and says Space-segment R&D "mainly relate[s] to the development,
build, and testing of Starship". Starship numbers are only in the text, not
in XBRL.

### What to post

| Filing | Post? | Why |
| --- | --- | --- |
| 8-K | **Yes**, with the item codes as labels | Material events. Watch items 1.01 (agreements), 2.02 (results), 5.02 (officers), 7.01/8.01 (other events: anomalies or mishaps would usually land here) |
| 10-Q / 10-K | **Yes** | Quarterly Starship launch count and R&D. Q3 2026 10-Q is due by **2026-11-16** (45 days, non-accelerated filer); FY2026 10-K by about 2027-03-31 |
| S-1, S-3, 424B* | Yes, rare | New share or debt offerings |
| Forms 3/4/144, 13G, S-8, D, CORRESP, UPLOAD | No | Volume without Starship relevance |

Optional: run the full-text search for "Starship" on each new 8-K/10-Q and
add a "mentions Starship" tag, or quote the matching sentence.

### Implementation notes

- **Key:** `accessionNumber`.
- **Poll** the submissions JSON once per cycle (one request), filter `form`
  to the allow-list above, and post items not yet in the table.
- **Item labels:** map 8-K codes to names (2.02 "Results of Operations",
  5.02 "Departure/Election of Directors or Officers", 7.01 "Reg FD
  Disclosure", 8.01 "Other Events", …).
- **Config:** `SEC_USER_AGENT` in `.env` (required by SEC; the source is
  disabled when unset).
- **First run:** prefill existing filings as posted, as COMPASS does.

---

## 4. SpaceX Starship documentary

> **Implemented** (`feat/starship-documentary`): `src/scrapers/starship_doc_fetcher.py`,
> `src/parsers/starship_doc_parser.py` and `prefill_starship_doc.py`.

SpaceX publishes a documentary series about Starship as HLS videos on its
content CDN. Researched live on **2026-11-08**, not with the sources above.

### Access

- **No key**, plain `requests`. Served through Cloudflare
  (`Cache-Control` max-age 600, so a new episode can take up to 10 minutes to
  show up everywhere).
- **URL pattern (Ep005 on, seen 2026-12-19):** the folder and every playlist
  name end in `-000`:
  `https://content.spacex.com/cms-assets/content-hub/docuseries/StarshipDoc_Ep{n:03d}-000/`
  holds `StarshipDoc_EpNNN-000.m3u8` (master) and
  `StarshipDoc_EpNNN-720p-000.m3u8`, `-1080p-000.m3u8`, `-4k-000.m3u8`.
  Ep001 to Ep004 answer 404 there, and Ep005 answers 404 under the old pattern.
- **URL pattern (Ep001 to Ep004):** each episode has its own folder,
  `https://content.spacex.com/cms-assets/content-hub/documentary/StarshipDoc_Ep{n:03d}/`,
  holding:

| File | Contents |
| --- | --- |
| `StarshipDoc_EpNNN.m3u8` | Master playlist: 720p, 1080p and 4K renditions |
| `StarshipDoc_EpNNN-720p.m3u8`, `-1080p.m3u8`, `-4k.m3u8` | Media playlists of each rendition, listing the `.ts` segments |

- **No index.** There is no feed or list of episodes, so new ones are found
  by probing episode numbers.
- **Released vs not:** a released episode answers **200** with
  `audio/x-mpegurl`; an unreleased number answers **404** with
  `application/xml` (a storage error page).
- **Date:** the `Last-Modified` header dates the upload
  (`Fri, 06 Nov 2026 13:44:03 GMT` for Ep003).
- **No watch page:** `www.spacex.com` is a single-page app that answers 200
  for any path, so a page URL can't be checked. Posts link the playlists
  instead; they play in Safari and VLC.

### What is online (2026-11-08)

Ep001 to Ep004 answer 200; Ep005 and Ep006 answer 404. Ep004 runs about
21 minutes (sum of the `#EXTINF` durations in its 4K playlist).

Master playlist (Ep004):

```
#EXTM3U
#EXT-X-VERSION:6
#EXT-X-STREAM-INF:BANDWIDTH=5922400,RESOLUTION=1280x720,CODECS="avc1.64001f,mp4a.40.2"
StarshipDoc_Ep004-720p.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=8940800,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"
StarshipDoc_Ep004-1080p.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=38640800,RESOLUTION=3840x2160,CODECS="avc1.640033,mp4a.40.2"
StarshipDoc_Ep004-4k.m3u8
```

4K media playlist (Ep003, head):

```
#EXTM3U
#EXT-X-VERSION:6
#EXT-X-TARGETDURATION:4
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:VOD
#EXT-X-INDEPENDENT-SEGMENTS
#EXTINF:2.002000,
StarshipDoc_Ep003-4k0.ts
#EXTINF:2.002000,
StarshipDoc_Ep003-4k1.ts
#EXTINF:3.795456,
StarshipDoc_Ep003-4k3.ts
```

### Implementation notes

- **Key:** the episode id (`StarshipDoc_Ep004`, without the `-000` suffix), stored in the
  `starship_documentaries` table with the episode number.
- **Probing:** fetch the 4K playlist of each number after the highest stored
  episode, under the new URL pattern and then the old one (`STARSHIP_DOC_URLS`). Stop after `STARSHIP_DOC_LOOKAHEAD` (default 2) numbers in
  a row are not online, so a skipped number doesn't hide later episodes.
  Gaps below the highest stored episode are probed too, so an episode
  released after a later one is still found.
  403/404/410, or a 200 without the `#EXTM3U` header, means "not released";
  any other error fails the whole fetch, so nothing is mistaken for "no new
  episodes".
- **Posts:** episode number, length (sum of `#EXTINF`), upload time from
  `Last-Modified`, and links to the master and 4K playlists.
- **Interval:** 5 minutes (`STARSHIP_DOC_INTERVAL_MINUTES`).
- **First run:** `prefill_starship_doc.py --if-empty` probes from episode 1
  and marks every released episode as posted.

---

## 5. NAVCEN Local Notice to Mariners (GeoJSON)

> **Implemented** (`feat/uscg-lnm-amsa-navarea`): `src/scrapers/uscg_lnm_fetcher.py`
> and `prefill_uscg_lnm.py`. Every file of `spaceOpsPoly_`, `spaceOps_` and
> `spaceOpsLine_` is read each cycle. Items sharing a description are posted
> as one notice (`LNM 59523`); such a split pair is drawn from the vertex list
> in its text, because each half's geometry leaves out the vertices near the
> meridian. An edited item is posted again, marked as updated. Items under
> `NAVAREA IV` (`USCG_LNM_SKIPPED_WATERWAYS`) are left out: they repeat the
> Heartland BNM's Gulf hazard areas, which the BNM source posts with their
> cancellation. The launch-window and Laguna Madre reentry items are kept.

Researched live on **2026-12-14**, after Avid Space posted Coast Guard LNM item
**59524** (a Starship Flight 16 reentry area in NAVAREA XII). The bot missed
it: no BNM feed it reads, nor Sector Honolulu (`USDHSCG_441`), nor the NGA
NAVAREA XII list carried it.

LNM items are the Coast Guard's own records behind the weekly LNM PDFs. Each
has a numeric id (`MSI_UID`); that is the "LNM 59524" trackers quote. They
are not BNMs and have no GovDelivery feed.

### Access: static GeoJSON (no key)

The NAVCEN MSI map (<https://www.navcen.uscg.gov/msi>) loads plain GeoJSON
files that anyone can download with `requests`. No browser and no key are
needed; the files are served with `Content-Type: application/geo+json` and a
`Last-Modified` header.

- Index: `https://www.navcen.uscg.gov/sites/default/files/msi/fileIndexNew.json`
  maps each layer prefix to `{"counter": <number of files>, "timestamp": <unix>}`.
  Layers with over 1000 features are split into `_1`, `_2`, … files.
- Layer file: `https://www.navcen.uscg.gov/sites/default/files/msi/{prefix}{n}.geojson`,
  for example `spaceOpsPoly_1.geojson`.
- `www.navcen.uscg.gov` answers with a 301 to `navcen.uscg.gov:443`; follow
  redirects.
- Both files were regenerated around 22:00 UTC on 2026-12-14 (index
  timestamps within a few minutes of each other), so the data is close to
  live. The exact schedule is unknown; polling every 15–30 minutes is enough.

Space items live in three layers: `spaceOpsPoly_` (areas, 9 features on
2026-12-14), `spaceOps_` (points, 1 feature) and `spaceOpsLine_` (empty).
All 40 non-buoy, non-light-list layers were checked; Starship appeared only in
`spaceOpsPoly_1`. The whole space layer is 20 KB.

### Feature format

Each feature is a GeoJSON `Feature` with the polygon as `geometry` and these
`properties` (LNM 59524, abridged):

```json
{
  "MSI_UID": 59524,
  "ATU": 14,
  "TITLE": "NAVAREA XII/Space Operations/Hazardous Warning Area/Commercial (Hazardous)",
  "STATUS": "Approved",
  "MSI_GROUP": "Space Operations",
  "SUB_CATEGORY": "Hazardous Warning Area",
  "TYPE": "Commercial (Hazardous)",
  "WATERWAY_NAME": "NAVAREA XII",
  "MRN": "urn:mrn:iala:wwy:us:navXII",
  "CREATE_DATE": 1796252123000,
  "MODIFIED_DATE": 1797277594000,
  "BEGIN_DATE": 1797724800000,
  "END_DATE": 1799539199000,
  "DESCRIPTION": "Potential for space debris from the reentry of the Starship-Super Heavy Starship | Flight 16 | Starlink g31-3 Stage 2.\n\nHazardous operations space debris daily from December 20, 2026 to January 8, 2027 between 1032-1716 HST (2032-0316 UTC) and in an area bounded by the following coordinates:\n09-09N 153-46E, \n10-48N 156-18E, \n... \n08-48N 154-06E \n",
  "COORDINATES_TYPE": "Polygon",
  "COORDINATES_JSON": "{\"type\":\"Polygon\",\"coordinates\":[[[-150.26667,30.55],[-161.23333,28.51667], ...]]}"
}
```

- Dates are Unix milliseconds, UTC. Here they are created 2026-12-02 22:55,
  modified 2026-12-14 19:46, valid 2026-12-20 00:00 to 2027-01-09 23:59.
- `ATU` is the Coast Guard district number. On 2026-12-14 the space layer
  held 5, 7, 11 (Southwest, the Pacific coast) and 14 (Oceania, Hawaii);
  Heartland (Starbase) items should carry 8, but none were present to check.
- The polygon is in `geometry` (already decimal degrees) and again as a JSON
  string in `COORDINATES_JSON`. `DESCRIPTION` repeats it in dashed DM form
  (`09-09N 153-46E`).

### What was there on 2026-12-14

| MSI_UID | District | Area | Item |
| --- | --- | --- | --- |
| 59523 | 14 | Sector Honolulu EEZ | Starship Flight 16 reentry, west of 180° |
| 59524 | 14 | NAVAREA XII | Starship Flight 16 reentry, east of 180° |
| 59905 | 11 | Sector Los Angeles | Stratolaunch |
| 60117, 60385 | 11 | Sector San Diego | Falcon 9 launches from Vandenberg |
| 59425–59427, 59435 | 5, 7 | Wallops, Atlantic, NAVAREA IV | Wallops and Atlantic launches |

No Gulf items for Flight 16 were there yet, and the Heartland/Southeast BNM
feeds had no Flight 16 bulletin either; the newest Starship BNM was
`CGD-H BNM 0138-26` (2026-11-12).

### Gulf items for earlier flights

The layer drops expired items, so past Gulf items were checked in the weekly
LNM PDFs (`navcen.uscg.gov/sites/default/files/pdf/lnms/lnm08{WW}g2026.pdf`
for Heartland Gulf, `lnm07{WW}2026.pdf` for Southeast), weeks 37–49 of 2026.
The PDFs reprint the same LNM items with their `TITLE` and `DESCRIPTION`.

Heartland carried three kinds of Starship item per flight (Flight 14 in
weeks 37–38, Flight 15 in week 45):

| Title | Content |
| --- | --- |
| `NAVAREA IV/Space Operations/Hazardous Warning Area/Commercial (Hazardous)` | "Space launch operations … for Starship Flight 15": the high-risk and hazard areas across the Gulf and Caribbean, the same polygons as the BNM |
| `Sector Corpus Christi, Exclusive Economic Zone (EEZ)/Space Operations/…` | "Rocket launching operations are scheduled to take place near Boca Chica, TX", with every backup window. **Does not say Starship** |
| `Sector Corpus Christi, Territorial Sea …/Space Operations/…` (Laguna Madre) | "Space vehicle reentry operations … for Starship Flight 15": the reentry area off Starbase |

Southeast had no Starship items in those weeks (its only "Boca Chica" is the
Florida Keys channel), although its BNM feed did carry the Flight 14
downrange bulletin (`CGD-SE BNM 9076-26`). Gulf LNM items appear about a week
before the first launch date: Flight 14's were in the week-37 LNM (mid
September, first window 22 Sep) while its BNM came on 25 Sep; Flight 15's were
in week 45, the same week as its BNMs.

### Coverage

US waters and the NAVAREAs the US coordinates (IV: western North Atlantic,
Gulf, Caribbean; XII: eastern North Pacific) only. Indian Ocean and South
Pacific areas are in sections 6 and 7.

### Pitfalls

- **Items are edited in place.** 59524 was created on 2026-12-02 for an
  earlier Starship reentry date and rewritten on 2026-12-14 for Flight 16
  (new dates and payload; the id stayed the same). Trackers still quote the
  old text ("Flight 15, Starlink g31-1, 16 Dec"). Key items on `MSI_UID` and
  repost (or post an update) when `MODIFIED_DATE` or `DESCRIPTION` changes.
- **The antimeridian splits one area into two items.** The reentry area
  crosses 180°, so the Coast Guard filed it twice: 59523 (Sector Honolulu,
  the half with east longitudes) and 59524 (NAVAREA XII, the half with west
  longitudes). Each `DESCRIPTION` holds the full 25-point outline, while each
  `geometry` holds only its own half. Post the pair as one card: group items
  whose `DESCRIPTION` is identical, and draw the outline from the description
  on a map centred on 180° (Cartopy `PlateCarree(central_longitude=180)`).
  The current map cards are framed on the Gulf, so they need a Pacific
  extent.
- **Mission names are not reliable.** The text names flights and payloads
  inconsistently ("Starship-Super Heavy Starship | Flight 16 | Starlink g31-3
  Stage 2"). Filter on `STARSHIP` in `DESCRIPTION` and quote the text
  rather than parsing a flight number out of it.
- **Expired items drop out.** The layer only holds items still in force, so
  there is no history to backfill; prefill marks what is there.

### Implementation notes

- **Scope:** fetch `fileIndexNew.json`, then every `spaceOps*_{n}` file it
  lists (normally just `spaceOpsPoly_1` and `spaceOps_1`). Keep features whose
  `DESCRIPTION` contains `STARSHIP`, plus district 8 items whose
  `DESCRIPTION` contains `BOCA CHICA, TX` (the launch item never says
  Starship). Points (`spaceOps_`) have no polygon; post them as text.
- **Overlap with BNMs:** the Gulf hazard areas reach both sources at about
  the same time, with the same polygons. The LNM adds the Starbase reentry
  (Laguna Madre) and launch-window items, which no BNM covers; the BNM adds
  the Southeast downrange bulletin and the cancellation with the outcome.
  Post LNM items as their own source and either accept the duplicate
  NAVAREA IV hazard area or skip LNM items whose polygons match a stored
  BNM.
- **Key and hash:** `MSI_UID` as the key; hash `MODIFIED_DATE` and
  `DESCRIPTION` so an edit is posted as an update.
- **Coordinates:** use `geometry` for the map; parse `DESCRIPTION` with the
  dashed-DM normalisation already used for BNMs only when stitching an
  antimeridian pair.
- **Interval:** 10 minutes (`USCG_LNM_INTERVAL_MINUTES`).

---

## 6. Indian Ocean: AMSA NAVAREA X

> **Implemented** (`feat/uscg-lnm-amsa-navarea`): `src/scrapers/amsa_navarea_fetcher.py`
> and `prefill_amsa_navarea.py`. A warning is kept when it names Starship, or
> when it is a space-debris re-entry with a vertex inside
> `AMSA_STARSHIP_BOX` (20–12°S, 92–100°E); such posts are marked as likely
> Starship.

Researched on **2026-12-14**. The NAVCEN layers in section 5 stop at US
waters and NAVAREAs IV and XII, so Indian Ocean splashdowns need another
source.

Ship splashdowns "northwest of Australia" ended Flights 4, 5, 6, 10, 11 and
13; Flight 3's corridor ran from near Madagascar towards Australia. The
splashdown end (about 15–16°S, 95–98°E) sits on the boundary between
NAVAREA VIII (India: 55–95°E, north of 30°S) and NAVAREA X (Australia, east
of 95°E). NGA HYDROPAC repeats warnings for both.

### Sources checked

| Source | URL | Result |
| --- | --- | --- |
| **AMSA / JRCC Australia (NAVAREA X)** | <https://www.operations.amsa.gov.au/AMSA.Web.MSIPublication/Home> | **Works.** HTML, 22 KB, every NAVAREA X and AUSCOAST warning in force; 200 to both a `python-requests` and a browser User-Agent; current to the hour |
| AMSA MSI database (`www.amsa.gov.au`) | | 403 to plain clients (per the research agent; not retried) |
| Indian Navy Hydrographic Office (NAVAREA VIII) | <https://hydrobharat.gov.in/navarea-warnings> | One PDF, "in force as on 07 Jul 2025": stale, no feed. Not usable |
| NGA HYDROPAC | `msi.nga.mil/apology_objects/DailyMemPAC.txt` | Covers the Indian Ocean, but the API is in maintenance and the text file was last updated 09 Dec |

### Message format (AMSA)

Each warning is a text block between `SECURITE` and `NNNN`, with dashed
decimal-minute coordinates (the BNM style). Live on 2026-12-14:

```text
SECURITE
FM JRCC AUSTRALIA 122226Z DEC 26
NAVAREA X 135/26
CHART AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL
SPACE DEBRIS DANGER AREA BOUNDED BY:
24-57.39S 070-55.71E
27-29.03S 072-07.66E
22-31.79S 085-38.97E
15-55.91S 098-31.41E
15-17.56S 098-14.07E
15-15.89S 095-26.02E
20-42.39S 083-30.04E
24-57.39S 070-55.71E
HAZARDOUS OPERATIONS SPACE DEBRIS RE-ENTRY
BETWEEN 2108 UTC AND 2330 UTC ON
20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027.
NNNN
```

This is very likely Starship Flight 16: the corridor has the shape of earlier
Starship Indian Ocean corridors, ends north-west of Australia, and its daily
window falls just after the Flight 16 launch window (21:00–22:55 UTC from
16 Dec). **The warning never names a vehicle**, so that is an inference.
NAVAREA X 136/26 and 137/26, in force the same day, are other launches'
debris areas.

### Implementation notes

- Fetch the page with `requests`, strip the HTML, split on `NNNN`, keep
  `NAVAREA X` messages with `SPACE DEBRIS` or `RE-ENTRY`.
- **No vehicle name**: a keyword filter also catches Chinese, Indian and
  Falcon 9 debris areas. Filter geographically (a box around 10–30°S,
  70–100°E) and, ideally, match the window to a known Starship launch date
  (FAA NOTAMs the bot already reads). Post as "likely Starship" otherwise.
- Key on the warning number (`NAVAREA X 135/26`). There is no cancellation
  message on the page; warnings drop off when they expire.
- Messages wrap lines like HYDROPAC; join lines before parsing coordinates.

---

## 7. South Pacific near Chile: NAVAREA XV / XIV

Researched on **2026-12-14**.

Flight 14 (28 Sep 2026) was planned to splash down about 1,000–1,200 km off
Chile, near Rapa Nui; Chile's DGAC issued NOTAMs for it
([Meteored](https://www.meteored.cl/noticias/astronomia/por-primera-vez-starship-de-spacex-amerizara-en-el-pacifico-sur-sera-frente-a-las-costas-de-chile-este-lunes.html),
[T13](https://www.t13.cl/noticia/tendencias/starship-spacex-amerizara-frente-las-costas-chile-dgac-emite-aviso-precaucion-27-9-2026)).
The flight was cut short and the ship came down north of Hawaii
([Spaceflight Now](https://spaceflightnow.com/2026/09/28/starship-returns-to-earth-rocket-splashes-down-north-of-hawaii-after-three-hour-flight/)).
No navigational warning naming Starship in the South Pacific was found.
That area is NAVAREA XV (Chile, SHOA); Point Nemo is in or beside
NAVAREA XIV (New Zealand). The exact XIV/XV boundary was not confirmed.

### Sources checked

| Source | URL | Result |
| --- | --- | --- |
| SHOA (NAVAREA XV) | <https://www.shoa.cl/php/radioavisos> | **405** to every client tried (plain and browser User-Agent); `www.shoa.cl/` itself returns 405. Not tested with `curl_cffi` |
| Maritime NZ (NAVAREA XIV) | <https://www.maritimenz.govt.nz/navarea> | **403** to plain and browser User-Agents |
| DHN Peru (NAVAREA XVI) | <https://www.dhn.mil.pe/portal/navarea/radioavisos-warnings> | Works (200, English, ZCZC/NNNN blocks, current). XVI is north of 18°21'S, so it rarely covers this area |
| NGA HYDROPAC | `DailyMemPAC.txt` | Repeats XV and XIV space-debris warnings (e.g. HYDROPAC 3642/26); stale while the API is down |
| SeaLagom (unofficial mirror) | `sealagom.com/navarea/15/messages/` | Current; source of the XV warnings below. Not an official source |

### Warnings seen (via SeaLagom, not confirmed on SHOA)

NAVAREA XV 0184/26, 0185/26 and 0186/26 (11–14 Dec) and NAVAREA XIV 353/26
warn the same 7-point box (27°59'S 122°44'W to 59°58'S 099°05'W):
"SOUTH PACIFIC OCEAN AREA TEMPORARILY DANGEROUS TO NAVIGATION DUE TO SPACE
ELEMENTS FALLING". About 16 similar XV warnings since October use the same
box every few days, which looks like routine upper-stage deorbits (likely
Falcon 9); none names a vehicle.

### Recommendation

There is no Starship traffic here yet and no official source a plain client
can read. Don't build a source now. If a Starship flight targets this area
again, HYDROPAC (once the NGA API is back) is the realistic source: one
English feed that repeats XV and XIV. Expect no vehicle name, duplicate
XIV/XV warnings for one area, and frequent Falcon 9 deorbit boxes to filter
out by date.

---

## 8. US Army Corps of Engineers (USACE)

Researched on **2026-12-28** and **2026-12-29**.

> **Implemented** (`feat/usace`): `src/scrapers/usace_fetcher.py`,
> `src/parsers/usace_parser.py`, `src/data/usace_repo.py` and
> `prefill_usace.py`. Two sources of the loop: `usace_notices` (RRS and the
> feeds) and `usace_permits` (ORM). Design:
> `docs/superpowers/specs/2026-12-29-usace-permits-design.md`.

SpaceX needs Corps permits for work in wetlands and navigable waters: launch
pads, haul roads, gas pipelines, the Louisiana wharf (MVN-2026-00521). Districts:
Galveston (`SWG`, Starbase), New Orleans (`MVN`) and Jacksonville (`SAJ`).

### Access

| Source | Endpoint | Result |
| --- | --- | --- |
| RRS, open notices | `POST https://rrs.usace.army.mil/api/publicnotice/getPublicNotices`, body `{}` | All 125 open notices of the country in one response |
| RRS, one notice | `GET .../api/publicnotice/getPublicNotice?id=<publicNoticeID>` | Adds `urls`, the PDFs (always `null` in the list) |
| District feeds | `https://www.<swg or mvn>.usace.army.mil/DesktopModules/ArticleCS/RSS.ashx?ContentType=4&Site=<437 or 417>&max=50` | Works. Jacksonville's (`saj`, 435) has had nothing new since 2025-10-01 |
| ORM, permit database | `GET https://permits.ops.usace.army.mil/orm-public-api/permits/search?sa=true&max=200&q="a" OR "b"` | GeoJSON, one feature per action |
| District pages and PDFs | `www.<district>.usace.army.mil/...` | **403** to scripts; the posts only link to them |

RRS refused TLS connections for about a minute during testing.

### ORM actions

| `vtype` | Meaning | Date |
| --- | --- | --- |
| `nepa_ea` | Review; a public notice when it has a `pnDate` | `pnDate` (`MM/DD/YYYY`) |
| `issued` | Permit issued | `vdate` (`YYYYMMDD`) |
| `jds` | Wetland (jurisdictional) determination, PDF in `ajdUrl` | `vdate` |
| `wrda`, `emergency`, others | Not posted | |

### Pitfalls

- **ORM's `bbox` ranks results instead of filtering them**, so it cannot be
  used to search an area.
- The search is loose: 12 terms returned 21 files, 8 of them unrelated (Yacht
  Starship, Starship Marina, another Roberts Road). `matches()` in the parser
  decides; the lists are the `USACE_*` settings in `config.py`.
- The Corps spells the name in many ways ("Space X", "Space- X"), and some
  files carry only a subsidiary (Coastal Connect) or a place (Roberts Road).
- New Orleans feed items name neither the company nor the project, only the
  file number and the work, and can appear twice.
- File numbers have suffixes in some sources (`MVN-2026-00521-SGG`).
- The same notice can be dated a few days apart in different sources. Events of
  one file and kind within 14 days are treated as one.
- RRS fields can be `null`, including the company, county, state and
  coordinates. Applicants' personal names are in the data: they are matched
  against and dropped.
- `ajdUrl` sometimes links to a general page instead of a PDF.

### Known gaps

Files withdrawn or pending without a notice, most work under nationwide
permits, denials, and filings by a company missing from the list. New notices
can take days to reach ORM. State permits (Louisiana coastal use, Florida water
districts) are separate systems.
