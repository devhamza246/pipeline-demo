# pipeline-demo

A small, honest demo of a data pipeline (runs on demand; an optional schedule is off by default): **polite scraper → clean → LLM enrichment → Postgres → CSV/JSON export**, with an n8n-style run log on the dashboard.

![dashboard](docs/dashboard.png)

The dashboard is a "transit line": the seven steps are stations, coloured by zone (Collect, Shape, Enrich, Deliver). Click a station for its log, pick an older run from the history, press **Run now** and watch it finish live (htmx polling), filter and search the documents, and export the filtered view. Server-rendered Jinja + vendored htmx (no Node), CSP without inline script/style, fonts self-hosted (Bricolage Grotesque, JetBrains Mono, both OFL).

## What it does
On **Run now** (or every `SCHEDULE_HOURS` hours if you set it; default 0 = off), one run reads the next listing page and walks seven steps: `discover → fetch → parse → clean → enrich → store → export`. Each step is recorded (status, items in/out, duration, log, error) and drawn as a node chain on the dashboard; click a node for its log. A failed step stops the run and the remaining nodes show as skipped. Finding no links, pages or matching content is a failure, and a run cut off by a restart is marked failed.

- **Idempotent:** runs de-duplicate by URL and a hash of the normalised text; unchanged documents are not re-enriched or re-stored.
- **Enrichment:** Claude Haiku 5.5 returns `{category, summary, entities}` as JSON (structured output), validated against the source's category list. Without `ANTHROPIC_API_KEY` a deterministic keyword stub is used. A per-run call cap (`ENRICH_MAX_CALLS`, default 30) and a daily cap (`ENRICH_DAILY_MAX_CALLS`, default 60) bound spend. A failed call falls back to the stub, the run log says how often and why, each document records who labelled it (`labelled_by`), and the next run retries keyword labels.
- **Exports:** `documents.csv` / `documents.json` (also at `/export/...`); CSV cells that start with `= + - @` are neutralised against spreadsheet formula injection.

## What it scrapes, and why that is allowed
Default source: [books.toscrape.com](https://books.toscrape.com), a sandbox site built for scraping practice. Checked 2026-12-18: `robots.txt` returns 404 (no restrictions); fiction data, no login.
Also checked, **not implemented yet**: federalregister.gov `robots.txt` allows document pages (it disallows search and `/my/` paths); the US Federal Register is public-domain, and legislation.gov.uk is Open Government Licence. Their terms still need a read before adding a selector set.

Rules the code enforces for any source: read `robots.txt` first and **fail closed** (refuse on 401/403/429/5xx, and re-check every redirect), honest `User-Agent` with a repo link, minimum 2 s between requests (or the site's `Crawl-delay` if longer), in-run cache, max 20 items per run. Sources are data (URL + CSS selectors) in `pipeline_demo/sources.py`.

## Run it
```bash
docker network create ingress_default   # once; shared proxy network (any empty network works locally)
cp .env.example .env          # set POSTGRES_PASSWORD (openssl rand -base64 24 | tr -d "=+/"), optionally ANTHROPIC_API_KEY
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait  # dashboard: http://127.0.0.1:8830 (on the server there is no host port: homelab ingress proxies pipeline-api:8000)
```
Tests (no network, SQLite, mocked HTTP; set `TEST_DATABASE_URL` to a throwaway Postgres to run them there too, as CI does): `python -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/python -m pytest -q`

## Limits (read these)
- The public "Run now" button is limited to one run per 5 minutes (`RUN_COOLDOWN_SECONDS`).
- One source; static HTML only, no JavaScript rendering, logins or captchas.
- The stub classifier is a keyword matcher: it is crude (see the screenshot). LLM labels are better but can still be wrong; nothing here is audited.
- Dates: the default source has no publish date, so that column is empty.
- Alembic migrations (`pipeline_demo/migrations`) run when the API or worker starts. It is a demo, not a production crawler.
- Verified locally: full runs against Postgres 16, a live Celery worker accepting *Run now*, and a live run against the real site. The Compose stack itself was not run here (no Docker daemon in the build sandbox); CI validates the file and builds the image.

## Layout
`fetcher.py` (the only network code) · `parsers.py` · `clean.py` · `enrich.py` · `pipeline.py` (steps + run log) · `exports.py` · `tasks.py` (Celery) · `api.py` + `dashboard.html`.

## Deploy (server)
CI builds, Trivy-scans and pushes `ghcr.io/devhamza246/pipeline-demo-app:<commit sha>` on main (one image for api and worker), only after the tests pass. On the server, from the homelab repo: `scripts/pull-deploy-pipeline.sh /mnt/Data/Github/pipeline-demo [sha]` pulls that tag and recreates only api and worker. If the pull fails it builds locally; `PIPELINE_IMAGE_MODE=build` forces that.

Dependencies are pinned in `requirements.lock`. After editing `pyproject.toml`: `uv pip compile pyproject.toml --python-version 3.12 --universal --generate-hashes -o requirements.lock`.
