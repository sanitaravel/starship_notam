# Starship NOTAM bot

A bot that watches public sources for SpaceX Starship activity and posts
updates to a Telegram channel, a Discord channel, or both. On a fixed
schedule it checks:

| Source | What it tracks |
| --- | --- |
| [FAA NOTAM Search](https://notams.aim.faa.gov/notamSearch/) | NOTAMs mentioning Starship; each one is posted as a map card |
| [FAA ATCSCC advisories](https://www.fly.faa.gov/adv/adv_spt) | Planned launch/re-entry windows |
| [Starbase beach & road access](https://www.starbase.texas.gov/beach-road-access) | Beach and road closures |
| [FCC ELS](https://apps.fcc.gov/oetcf/els/reports/GenericSearch.cfm) | SpaceX experimental licence applications |
| [FAA DRS](https://drs.faa.gov) | Changes to the Starship launch licence |
| [COMPASS (CADENA ATFM)](https://compass.atfm.aero) | New files on the Master Slide Deck page |
| [Federal Register](https://www.federalregister.gov/documents/search?conditions%5Bagencies%5D%5B%5D=federal-aviation-administration&conditions%5Bterm%5D=spacex&order=newest) | New FAA documents mentioning SpaceX (environmental reviews, comment periods, rules) |
| [Regulations.gov](https://www.regulations.gov/search?filter=Starship) | New FAA and USCG docket documents about Starship, with their PDFs: final EAs and FONSIs, safety zones, and other material the Federal Register does not print. Needs a free `REGULATIONS_GOV_API_KEY`; skipped without one |
| [SEC EDGAR](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001181412) | New SpaceX (SPCX) filings: 8-K material events with their item names, 10-Q/10-K reports (with the Starship launch count) and securities offerings. Needs `SEC_USER_AGENT` with a contact address; skipped without one |
| [USCG Broadcast Notices to Mariners](https://www.navcen.uscg.gov/subscribe-email-rss-feeds) | Maritime hazard areas for Starship launches from the Heartland and Southeast District feeds, each posted as a map card with its UTC windows, then the cancellation with the outcome (e.g. a successful launch). Falcon 9 and other Cape launches are left out |
| [USCG Local Notices to Mariners](https://www.navcen.uscg.gov/msi) | Starship space-operations items on the NAVCEN MSI map: launch windows and the reentry area off Starbase (the Gulf hazard areas come from the BNM above) and ship reentry areas in the Pacific (Hawaii, NAVAREA XII), posted as a map card and again when the Coast Guard edits them. An area split at the 180° meridian into two items is posted once |
| [AMSA NAVAREA X](https://www.operations.amsa.gov.au/AMSA.Web.MSIPublication/Home) | Australian warnings for the Indian Ocean: space-debris re-entry areas reaching the Starship splashdown zone west of Australia, posted as a map card. They never name the vehicle, so they are marked as likely Starship |
| [NGA NAVAREA IV](https://msi.nga.mil/NavWarnings) | US warnings for the Gulf and Caribbean: rocket-launch hazard areas starting at Starbase, posted as a map card. NGA often publishes the launch corridor before the Coast Guard BNM; a warning whose windows a stored Starship BNM already covers is not posted again. They never name the vehicle, so they are marked as likely Starship. While the NGA API is down for maintenance, its plain-text list is read instead |
| [US Army Corps of Engineers](https://rrs.usace.army.mil/rrs/public-notices) (USACE) | Public notices, issued permits and wetland determinations for SpaceX's work in wetlands and waterways around Starbase, in Louisiana and in Florida, from the Corps' notice list, two district feeds and its permit database. Files are matched by company and place names, so one filed by an unknown company is missed |
| [SpaceX Starship documentary](https://content.spacex.com/cms-assets/content-hub/documentary/StarshipDoc_Ep001/StarshipDoc_Ep001.m3u8) | New episodes of SpaceX's Starship documentary series, with their length and links to the HLS video (opens in Safari or VLC) |

New or changed items are stored in a database (SQLite or PostgreSQL), so each
one is posted only once.

## Running with Docker (recommended)

[`compose.yaml`](compose.yaml) runs everything the bot needs: the bot and a
PostgreSQL database. You only need Docker.

The steps below run the bot by hand on any machine. To run it on a Linux
server that deploys every release from `main` automatically, follow
[docs/deployment.md](docs/deployment.md) instead.

### 1. Prerequisites

- Docker Engine with the Compose plugin (`docker compose version` should print
  v2.x), or Docker Desktop. It runs on amd64 and arm64.
- At least one place to post to:
  - **Telegram:** a bot and a channel.
    1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
    2. Add the bot to your channel as an **administrator** with permission to
       post messages.
    3. Note the channel's id: its public `@username`, or the numeric `-100…` id
       for a private channel.
  - **Discord:** a webhook for the channel. No bot account is needed.
    1. In the channel's settings, open **Integrations → Webhooks** and click
       **New Webhook**. You need the *Manage Webhooks* permission.
    2. Name it (the name and avatar are what posts show as), then click
       **Copy Webhook URL**.

### 2. Get the code and configure it

```sh
git clone https://github.com/sanitaravel/starship_notam.git
cd starship_notam
cp .env.example .env
```

Open `.env` and fill in the destinations you use and the database password:

```sh
# Telegram: set both, or leave both empty
TELEGRAM_BOT_TOKEN=123456789:AA...        # from @BotFather
TELEGRAM_CHANNEL_ID=@my_starship_channel  # or -1001234567890

# Discord: leave empty to skip
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/123.../AbC...

POSTGRES_PASSWORD=ChooseALongRandomPassword
```

- **Destinations**: with both set, every item goes to both. Posts on Discord
  are the same Russian messages as on Telegram, with NOTAM, BNM, LNM and
  NAVAREA map cards
  attached as images; a message over Discord's 2,000-character limit is
  split in two. If one destination is down, the item is sent to it again on
  the following cycles, for up to 6 hours after the first one got it.
- **`TELEGRAM_ALLOWED_USER_IDS`** (optional) lets you connect more Telegram
  groups and channels; see [More groups and channels](#more-groups-and-channels).
- **`DISCORD_WEBHOOK_URL`** contains the webhook's secret token: anyone with
  it can post to the channel. Keep it out of screenshots and issues; the bot
  never writes it to the log. If it leaks, delete the webhook in Discord and
  create a new one.

- **`POSTGRES_PASSWORD`**: use letters and digits only, because it becomes
  part of a database URL. It is set when the database volume is first
  created, so changing it later in `.env` does not change the database's own
  password. To change it, reset the database (see below) or run
  `ALTER USER` in `psql`.
- **Other settings** in [`.env.example`](.env.example) are optional, such as
  `RUNS_PER_HOUR` and the per-source `<SOURCE>_INTERVAL_MINUTES`.
- **Ignored under Compose:** `DATABASE_URL` and `NOTAM_DB_PATH`.
  Compose sets them for the containers itself, so a `.env` you also use for
  local runs works unchanged.
- **Not in the image:** `.env` is never copied into the image.

### 3. Start the bot

```sh
docker compose up -d --build
```

The services start in this order:

1. **`postgres`** (PostgreSQL 17) starts first. Everything else waits until
   it reports healthy.
2. **`prefill`** runs `prefill_compass.py --if-empty`,
   `prefill_federal_register.py --if-empty`,
   `prefill_regulations_gov.py --if-empty`,
   `prefill_sec_edgar.py --if-empty`,
   `prefill_uscg_bnm.py --if-empty`,
   `prefill_uscg_lnm.py --if-empty`,
   `prefill_amsa_navarea.py --if-empty`,
   `prefill_nga_navarea.py --if-empty`,
   `prefill_usace.py --if-empty` and
   `prefill_starship_doc.py --if-empty` once, and exits. On the very first
   start they record the files already on the COMPASS slide list, the
   documents already in the Federal Register and on Regulations.gov,
   SpaceX's existing SEC filings, the Starship notices to mariners in the
   Coast Guard feeds and on the NAVCEN map, the NAVAREA X and IV warnings, SpaceX's
   Army Corps of Engineers files and the documentary episodes already online
   as posted, so the bot does not announce the whole existing back
   catalogue. Corps notices still open for comment are left for the bot to
   post, after a message that introduces the source. On later starts they do
   nothing, so items published while the bot was down are still announced.
3. **`bot`** starts after `prefill` succeeds. It runs a check cycle
   immediately, then `RUNS_PER_HOUR` times per hour on the clock (by default
   every 5 minutes); each source runs when its own interval has elapsed
   (`<SOURCE>_INTERVAL_MINUTES` in [`.env.example`](.env.example)). It restarts
   automatically unless you stop it.

> **The first cycle posts everything that is currently active.** A new
> database treats all current NOTAMs, FAA advisories, closures and licence
> filings as new, so they are all posted to the channel in one go. After that
> only new or changed items are posted.

### 4. Check that it works

```sh
docker compose ps        # postgres "healthy", prefill "exited (0)", bot "healthy"
docker compose logs -f bot
```

The first cycle takes one to three minutes (later ones run only the sources
that are due). It ends with a line like
`Next run scheduled for 2026-10-13 11:00:00`. By then the first messages
should be in your channel. The bot shows `health: starting` until the first
step of that cycle finishes, then `healthy`. It turns `unhealthy` if it makes
no progress for the wake-up interval (`60 / RUNS_PER_HOUR`, 5 minutes by
default) plus 15 minutes.

`docker compose stop` and `docker compose down` let the bot finish the item
it is posting before it exits, so nothing is posted twice after a restart.
Items it did not reach are posted after the next start.

### Everyday commands

| Task | Command |
| --- | --- |
| Follow the bot's log | `docker compose logs -f bot` |
| Stop everything (data is kept) | `docker compose down` |
| Start again | `docker compose up -d` |
| Restart only the bot | `docker compose restart bot` |
| Update to the latest code | `git pull && docker compose up -d --build` (a server [updates itself](docs/deployment.md)) |
| Open a database shell | `docker compose exec postgres psql -U notam` |
| Back up the database | `docker compose exec postgres pg_dump -U notam notam > backup.sql` |
| Restore a backup into an empty database | `docker compose exec -T postgres psql -U notam notam < backup.sql` |

If you changed `POSTGRES_USER` or `POSTGRES_DB`, use your values instead of
`notam` in the commands above.

### Browsing the database in a GUI

The database listens on `127.0.0.1:5432` of the host only (set
`POSTGRES_HOST_PORT` in `.env` to use another port). To browse it from another
computer, use a database app with an SSH tunnel (TablePlus, Postico, DBeaver):
SSH to the server, then connect to host `127.0.0.1`, port `5432`, database
`notam`.

Log in as a read-only user rather than `notam`: an edited or deleted row can
make the bot post an item again or skip a new one. Create one once in the
database shell (`docker compose exec postgres psql -U notam`):

```sql
CREATE ROLE viewer LOGIN PASSWORD 'ChooseAPassword';
GRANT CONNECT ON DATABASE notam TO viewer;
GRANT USAGE ON SCHEMA public TO viewer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO viewer;
ALTER DEFAULT PRIVILEGES FOR ROLE notam IN SCHEMA public GRANT SELECT ON TABLES TO viewer;
```

Data lives in named Docker volumes:

| Volume | Contents |
| --- | --- |
| `postgres` | The database |
| `maps` | Rendered NOTAM map images |
| `logs` | `notam.log`, overwritten on every start; use `docker compose logs` for history |
| `cartopy` | Natural Earth map data, downloaded on the first render |

To start over with an empty database, run `docker compose down -v`. **This
deletes all volumes.** The next start prefills COMPASS, the Federal
Register, Regulations.gov, SEC EDGAR, the USCG BNM feeds, the NAVCEN LNM
layers, the AMSA NAVAREA X page, the NGA NAVAREA IV warnings, the Army Corps of Engineers files and the Starship documentary again and re-posts everything that is currently active.

### Troubleshooting

- **`required variable POSTGRES_PASSWORD is missing a value`**: set
  `POSTGRES_PASSWORD` in `.env`.
- **`bot` never starts and `prefill` exited with code 1**: check
  `docker compose logs prefill`. The usual cause is that the COMPASS site
  or the Federal Register, Regulations.gov or SEC EDGAR API, a USCG BNM
  feed, the NAVCEN MSI files, the AMSA NAVAREA page, both NGA NAVAREA IV sources, one of the USACE sites
  (`rrs`, `permits.ops`, `www.swg` and `www.mvn.usace.army.mil`) or the SpaceX
  documentary playlists could not be reached (or `REGULATIONS_GOV_API_KEY` is wrong, or SEC rejected
  `SEC_USER_AGENT`). Run
  `docker compose up -d` again once they are reachable.
- **`Unauthorized` in the bot log**: the token in `TELEGRAM_BOT_TOKEN` is
  wrong.
- **`Forbidden` or `chat not found` in the bot log**: the bot is not an admin
  of the channel, or `TELEGRAM_CHANNEL_ID` is wrong. A connected group or
  channel is dropped from the list when this happens; add the bot again.
- **`Discord rejected ... HTTP 401` or `HTTP 404`**: the webhook was deleted
  or `DISCORD_WEBHOOK_URL` is mistyped. Copy the URL again.
- **`No destination configured`** or **`must be set together`**: set
  `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL_ID` together, or
  `DISCORD_WEBHOOK_URL`, or all three.
- **`password authentication failed`**: `POSTGRES_PASSWORD` was changed after
  the database was created (see step 2).
- **Changed `.env`?** Run `docker compose up -d` so the containers are
  recreated with the new values. `restart` keeps the old ones.

## More groups and channels

Besides `TELEGRAM_CHANNEL_ID`, the bot can post to every Telegram group and
channel you add it to:

1. Set `TELEGRAM_ALLOWED_USER_IDS` in `.env` to your numeric Telegram user id
   (several ids are separated by commas) and run `docker compose up -d`. If you
   don't know your id, set any number first and send the bot `/start` in a
   private chat: the bot log shows your id.
2. Add the bot to the chat:
   - **Group:** open `https://t.me/<bot>?startgroup=add`. The bot confirms in the
     group. It needs the right to send messages and photos, not admin rights.
   - **Channel:** open `https://t.me/<bot>?startchannel&admin=post_messages`, or
     add it as an administrator with permission to post. The bot posts no
     confirmation there; the log says `Now posting to channel ...`.

A chat gets the items found from then on. Remove the bot from a chat to
disconnect it. When a user who is not on the list adds the bot, it leaves again.

- **The bot is already in the chat?** Telegram does not report that again. In a
  group, send `/start@<bot>`. In a channel, remove the bot and add it back.
- **Only one running bot per token** can listen for new chats; a second one
  logs `Conflict`. Use a separate test bot for development.

## Running without Docker

Requirements: Python 3.12+. No browser is needed: every source is fetched
over plain HTTP. The NOTAM search and FCC ELS fetchers use `curl_cffi` with
Chrome TLS impersonation, because their Akamai front end blocks plain
`requests`.

```sh
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -e .                  # or ".[lock]" for the fully pinned environment
cp .env.example .env              # then fill in your Telegram and/or Discord settings
```

Then:

```sh
python prefill_compass.py          # once, so the existing COMPASS files are not announced
python prefill_federal_register.py # once, so the existing Federal Register documents are not announced
python prefill_regulations_gov.py  # once (with REGULATIONS_GOV_API_KEY set), likewise for Regulations.gov
python prefill_sec_edgar.py        # once (with SEC_USER_AGENT set), likewise for SpaceX's SEC filings
python prefill_uscg_bnm.py         # once, likewise for the Coast Guard notices to mariners
python prefill_uscg_lnm.py         # once, likewise for the Coast Guard local notices (NAVCEN map)
python prefill_amsa_navarea.py     # once, likewise for the NAVAREA X warnings
python prefill_nga_navarea.py      # once, likewise for the NAVAREA IV warnings
python prefill_usace.py            # once, likewise for the Army Corps of Engineers files
python prefill_starship_doc.py     # once, likewise for the Starship documentary episodes
python -m src                      # or: python main.py, or: starship-notam
```

### Database

By default the bot uses a SQLite file (`NOTAM_DB_PATH`, default `notams.db`).
To use PostgreSQL instead, install the extra and set `DATABASE_URL` in `.env`:

```sh
pip install -e ".[postgres]"
```

```sh
DATABASE_URL=postgresql://notam:secret@localhost:5432/notam
```

The tables are created on startup. Data is not copied from an existing
SQLite file.

## Tests

```sh
pip install -e ".[dev]"
pytest
```

The tests read [`.env.test`](.env.test) instead of `.env`, so they never see
your real token or database. To run a script against the test settings, set
`NOTAM_ENV_FILE`; it then uses `test_notams.db`. Also set `NOTAM_LOG_DIR` so
the bot's own `logs/notam.log` is left alone:

```sh
NOTAM_ENV_FILE=.env.test NOTAM_LOG_DIR=logs/test python prefill_federal_register.py
```

The PostgreSQL tests in `tests/unit/test_data/test_postgres.py` are skipped
unless `TEST_DATABASE_URL` points at a disposable PostgreSQL database. They
drop and recreate the bot's tables. CI runs them against a PostgreSQL service.

## Project layout

```text
src/
  core/           configuration (.env) and logging
  scrapers/       fetch raw data from each source
  parsers/        turn raw HTML/JSON/NOTAM text into dicts
  data/           database schema (SQLite/PostgreSQL) and one repository per source
  visualization/  map rendering and NOTAM card images
  bot/            message formatting, Telegram and Discord transport, main loop
tests/            unit and integration tests (pytest + Hypothesis)
```

`bot/orchestrator/` is the only package that ties the layers together. The
layer boundaries are checked by `tests/integration/test_dependency_boundaries.py`.

## Contributing

Ideas and problems go in [issues](https://github.com/sanitaravel/starship_notam/issues/new/choose).
Use the feature request or bug report form.

All code changes go through pull requests:

1. Branch off `development` (e.g. `feat/...`, `fix/...`) and open a pull
   request into `development`. Run `pytest` locally before opening it. CI
   does not run on pull requests into `development`, but you can start it for
   any branch from the Actions tab (**CI → Run workflow**).
2. To release, open a pull request from `development` into `main`. `main`
   accepts pull requests **only from `development`**: the `source-branch`
   check fails for any other branch. The `tests` check must also pass. Merge
   it with a merge commit (squash and rebase are disabled on `main`) so the
   two branches keep the same history.

Direct pushes, force pushes and deletion are blocked on both `main` and
`development`.
