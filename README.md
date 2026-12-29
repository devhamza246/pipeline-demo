# pipeline-demo

A small, honest demo of a data pipeline (runs on demand; an optional schedule is off by default): **polite scraper → clean → LLM enrichment → Postgres → CSV/JSON export**, with an n8n-style run log on the dashboard.

**Setting up a new server?** Follow the [Quick steps](#quick-steps).

![dashboard](docs/dashboard.png)

The dashboard is a "transit line": the seven steps are stations, coloured by zone (Collect, Shape, Enrich, Deliver). Click a station for its log, pick an older run from the history, press **Run now** and watch it finish live (htmx polling), filter and search the documents, and export the filtered view. Server-rendered Jinja + vendored htmx (no Node), CSP without inline script/style, fonts self-hosted (Bricolage Grotesque, JetBrains Mono, both OFL).

## What it does
On **Run now** (or every `SCHEDULE_HOURS` hours if you set it; default 0 = off), one run reads the next listing page and walks seven steps: `discover → fetch → parse → clean → enrich → store → export`. Each step is recorded (status, items in/out, duration, log, error) and drawn as a node chain on the dashboard; click a node for its log. A failed step stops the run and the remaining nodes show as skipped. Finding no links, pages or matching content is a failure, and a run cut off by a restart is marked failed.

- **Idempotent:** runs de-duplicate by URL and a hash of the normalised text; unchanged documents are not re-enriched or re-stored.
- **Enrichment:** Claude Haiku 5.5 returns `{category, summary, entities}` as JSON (structured output), validated against the source's category list. Without `ANTHROPIC_API_KEY` a deterministic keyword stub is used. A per-run call cap (`ENRICH_MAX_CALLS`, default 30) and a daily cap (`ENRICH_DAILY_MAX_CALLS`, default 60) bound spend. A failed call falls back to the stub, the run log says how often and why, each document records who labelled it (`labelled_by`), and the next run retries keyword labels. A refused key, used-up credit or a model that no longer exists also writes one fixed `HOMELAB_ALERT` line to the worker log (`service_status.py`); homelab reads it and warns in Slack.
- **Exports:** `documents.csv` / `documents.json` (also at `/export/...`); CSV cells that start with `= + - @` are neutralised against spreadsheet formula injection.

## What it scrapes, and why that is allowed
Default source: [books.toscrape.com](https://books.toscrape.com), a sandbox site built for scraping practice. Checked 2026-12-18: `robots.txt` returns 404 (no restrictions); fiction data, no login.
Also checked, **not implemented yet**: federalregister.gov `robots.txt` allows document pages (it disallows search and `/my/` paths); the US Federal Register is public-domain, and legislation.gov.uk is Open Government Licence. Their terms still need a read before adding a selector set.

Rules the code enforces for any source: read `robots.txt` first and **fail closed** (refuse on 401/403/429/5xx, and re-check every redirect), honest `User-Agent` with a repo link, minimum 2 s between requests (or the site's `Crawl-delay` if longer), in-run cache, max 20 items per run. Sources are data (URL + CSS selectors) in `pipeline_demo/sources.py`.

## Run it
```bash
docker network create ingress_default   # once; shared proxy network (any empty network works locally)
cp .env.example .env          # set POSTGRES_PASSWORD (openssl rand -hex 24), optionally ANTHROPIC_API_KEY
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait  # dashboard: http://127.0.0.1:8830 (on the server there is no host port: homelab ingress proxies pipeline-api:8000)
```
Tests (no network, SQLite, mocked HTTP; set `TEST_DATABASE_URL` to a throwaway Postgres to run them there too, as CI does): `python -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/python -m pytest -q`

## Limits (read these)
- The public "Run now" button is limited to one run per 5 minutes (`RUN_COOLDOWN_SECONDS`).
- One source; static HTML only, no JavaScript rendering, logins or captchas.
- The stub classifier is a keyword matcher: it is crude (see the screenshot). LLM labels are better but can still be wrong; nothing here is audited.
- Dates: the default source has no publish date, so that column is empty.
- Alembic migrations (`pipeline_demo/migrations`) run when the API or worker starts. It is a demo, not a production crawler.
- Verified locally: full runs against Postgres 16, a live Celery worker accepting *Run now*, and a live run against the real site. The Compose stack was started from empty on 2026-12-25 (see [Deploy on a new server](#deploy-on-a-new-server)).

## Layout
`fetcher.py` (the only network code) · `parsers.py` · `clean.py` · `enrich.py` · `pipeline.py` (steps + run log) · `exports.py` · `tasks.py` (Celery) · `api.py` + `dashboard.html`.

## Deploy on a new server

This covers only Pipeline demo. The server itself (Docker, networks, nginx, Cloudflare tunnel) is set up in the [homelab README](https://github.com/devhamza246/homelab#set-up-a-new-server) (private repository).

### Quick steps

Do these in order, on the new server. Each step has more details further down.

Do not run steps 4 and 5 where the app already runs: they replace its settings and password.

1. Set up the server first: [homelab README](https://github.com/devhamza246/homelab#set-up-a-new-server), steps 1 to 8. ⚠️
2. Download the code. ⚠️
   ```bash
   gh repo clone devhamza246/pipeline-demo /mnt/Data/Github/pipeline-demo
   ```
3. Go to its folder. ⚠️
   ```bash
   cd /mnt/Data/Github/pipeline-demo
   ```
4. Create the settings file. ✅
   ```bash
   cp .env.example .env && chmod 600 .env
   ```
5. Fill in `POSTGRES_PASSWORD`, the only required setting. This command makes a random one. ✅
   ```bash
   sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
   ```
6. Want labels written by Claude? Open the file with `nano .env` and paste your key after `ANTHROPIC_API_KEY=`. Get the key at [platform.claude.com](https://platform.claude.com), API keys. It costs money. You can skip this step. ⚠️
7. Start the app. ✅
   ```bash
   docker compose --env-file .env up -d --build --wait
   ```
8. Check the containers. All four must say `healthy`. ✅
   ```bash
   docker compose ps
   ```
9. Check the website. It must answer `{"status":"ready"}`. ⚠️
   ```bash
   curl -sS https://pipeline.hamzacodes.dev/ready
   ```
10. Open <https://pipeline.hamzacodes.dev> and press **Run now**. All seven stations must turn green. With a key, this costs a little money. ⚠️

Something wrong? See [Check](#6-check). To update the app later, see [Later deploys](#7-later-deploys-).

### Marks

| Mark | Meaning |
|---|---|
| ✅ | Run on an empty Docker machine on 2026-12-25 (quick steps again on 2026-12-29) with a made-up password and no API key |
| ⚠️ | Not tested on a clean machine. Written from the scripts and Compose files |

### 1. Before you start ⚠️

- Finish homelab steps 1 to 8. This app is part of step 9. It needs no GitHub runner and no other app.
- The shared network must exist: `docker network inspect ingress_default` answers. Homelab step 8 creates it.
- Optional: an Anthropic API key from [platform.claude.com](https://platform.claude.com), API keys. It costs money per run, so set a spend limit there too. Without a key the app works with a simple keyword labeller.

### 2. Get the code ⚠️

Keep this folder: the homelab scripts expect it.

```bash
gh repo clone devhamza246/pipeline-demo /mnt/Data/Github/pipeline-demo
cd /mnt/Data/Github/pipeline-demo
```

### 3. Settings ✅

```bash
cp .env.example .env && chmod 600 .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
```

Git ignores this file; never commit it.

**Required**

| Setting | What it is | Where to get it |
|---|---|---|
| `POSTGRES_PASSWORD` | Database password. Letters and digits only, because it becomes part of a web-style address | The second command above |

**Optional.** The app works without changing any of these.

| Setting | Default | What it is | Where to get it |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | Empty | Turns on Claude labels. Only the worker receives it | [platform.claude.com](https://platform.claude.com), API keys |
| `ENRICH_MAX_CALLS` | `30` | Most model calls in one run | Your choice |
| `ENRICH_DAILY_MAX_CALLS` | `60` | Most model calls per UTC day. `0` means never call the model | Your choice |
| `SOURCE` | `books` | Which site to read: a name from `pipeline_demo/sources.py` | Only `books` exists |
| `MIN_INTERVAL` | `2.0` | Seconds between requests to the site | Do not go lower |
| `SCHEDULE_HOURS` | `0` | Hours between automatic runs. `0` means only the **Run now** button. Keep `0` to save API money | Your choice |
| `RUN_COOLDOWN_SECONDS` | `300` | Shortest time between two **Run now** clicks, for all visitors together | Your choice |
| `POSTGRES_DATA_DIR` | Docker volume | Full path of the folder for the database files, for a faster disk. Stop the app and copy the files there first, otherwise it starts with an empty database | Your choice |

Do not put these in `.env`: Compose or the image sets `DATABASE_URL`, `REDIS_URL` and `EXPORT_DIR`, the deploy script sets `PIPELINE_IMAGE_TAG`, and `USER_AGENT` has a default in the code and is not passed to the containers.

### 4. Database and data ✅

Nothing to do for a fresh start. The tables are created when the app starts, and there is no sample data: the page is empty until the first run.

| Volume | Holds | Copy from the old server? |
|---|---|---|
| `pipeline_pgdata` | Documents and run history | Optional. New runs collect the books again, one listing page per run; the old history is lost |
| `pipeline_exports` | Last CSV and JSON file, and today's count of model calls | No |

Redis keeps nothing on disk. To keep the old history, copy `pipeline_pgdata` before step 5 as described in the homelab README under "Bring data from the old server", and use the old `POSTGRES_PASSWORD`: a database that already exists keeps its old password. Compose then warns that the volume "was not created by Docker Compose"; that is harmless. ✅ (copying from another machine ⚠️)

### 5. First deploy ✅

```bash
docker compose --env-file .env up -d --build --wait
```

It builds the image on the server and starts four containers: `pipeline-db`, `pipeline-redis`, `pipeline-api` and `pipeline-worker`. Use the homelab script only for later deploys, because it does not start the database or Redis.

### 6. Check

1. All four containers are healthy: `docker compose ps` ✅ (or `./scripts/status.sh pipeline` from the homelab folder ✅)
2. The app reaches its database. Expect `{"status":"ready"}`: ✅
   ```bash
   docker exec pipeline-api python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/ready').read().decode())"
   ```
3. The public address answers `{"status":"ready"}` too: `curl -sS https://pipeline.hamzacodes.dev/ready` ⚠️
   - `502`: the app is down, or not in the `ingress_default` network.
   - `530`: the Cloudflare tunnel is down.
   - `404`, or the name is not found: the `pipeline` route is missing in the tunnel (homelab step 8).
4. Open <https://pipeline.hamzacodes.dev> and press **Run now** once. All seven stations turn green and documents appear. With an API key this uses up to `ENRICH_MAX_CALLS` paid calls. ⚠️

If something fails: `docker logs pipeline-api` or `docker logs pipeline-worker`.

### 7. Later deploys ✅

After a merge to main, CI tests, builds, scans and pushes one image for api and worker, `ghcr.io/devhamza246/pipeline-demo-app:<commit>`. It does not deploy. When CI on main is green, run this on the server:

```bash
cd /mnt/Data/Github/homelab
./scripts/pull-deploy-pipeline.sh /mnt/Data/Github/pipeline-demo
```

It moves the checkout to the newest commit on main, pulls that commit's image and replaces only api and worker. If the image cannot be pulled it builds on the server. It stops if the checkout has local changes or if another deploy is running. The site is down for a short time while the containers restart, and a run in progress is marked failed.

Changed something in `.env`? Run the same command: it restarts the containers with the new settings. The exception is `POSTGRES_PASSWORD`, which must first be changed inside the database. Do not use plain `docker compose up` for this once the script has run: it goes back to the image built on this server.

### 8. Rollback ✅

Give the script the full 40-character id of an older commit on main (`git log origin/main`):

```bash
cd /mnt/Data/Github/homelab
./scripts/pull-deploy-pipeline.sh /mnt/Data/Github/pipeline-demo <FULL_COMMIT_ID>
```

If that image is broken, put `PIPELINE_IMAGE_MODE=build` in front of the command to build it on the server instead. ⚠️ The next deploy without an id goes forward to the newest commit again.

A rollback does not undo database changes or bring back data. Before going back past a commit that added a file in `pipeline_demo/migrations/versions`, check with care: from `e4cd5ba` on, an older image refuses to start on a database that a newer one has changed (`Can't locate revision` in the log). If that happens, go forward again.

To remove the app but keep its data: `docker compose down` in its folder. ✅ Never add `-v`: that deletes the database.

## Dependencies

Dependencies are pinned in `requirements.lock`. After editing `pyproject.toml`: `uv pip compile pyproject.toml --python-version 3.12 --universal --generate-hashes -o requirements.lock`.
