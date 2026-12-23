# pipeline-demo
Purpose: Public demo of a polite scraper -> clean -> LLM enrichment -> Postgres -> CSV/JSON export, scheduled by Celery, with an n8n-style run log dashboard.
Stack: Python 3.12, FastAPI + Jinja (no Node), Celery + Redis, Postgres (SQLAlchemy), httpx, BeautifulSoup, Docker Compose.

## Commands
- Install: `python -m venv .venv && .venv/bin/pip install -e ".[dev]"`
- Test: `.venv/bin/python -m pytest -q` (SQLite in-memory, mocked HTTP, stub enricher; no network)
- Single test: `.venv/bin/python -m pytest tests/test_pipeline.py::test_full_run_stores_docs_and_records_steps -q`
- Run stack: `docker network create ingress_default` (once), `cp .env.example .env`, then `docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait` (dashboard 127.0.0.1:8830; on the server no host port, ingress proxies pipeline-api:8000)
- One run without Celery: `DATABASE_URL=sqlite:///pipeline.db python -m pipeline_demo.runner`
- Lint/format: none configured

## Conventions
- Sources are data in `pipeline_demo/sources.py` (URL + CSS selectors). Add one only after reading its robots.txt and terms; record the date in the README.
- The Fetcher is the only thing that touches the network: robots.txt first (fail closed), honest User-Agent, rate limit, cache.
- Tests use synthetic fixtures only; never hit real sites in tests.
- Enrichment is the stub unless ANTHROPIC_API_KEY is set; per-run call cap (ENRICH_MAX_CALLS) with stub fallback.
- Schema changes need an Alembic migration in `pipeline_demo/migrations/versions`; it runs when the API or worker starts. A test fails if models and migrations differ.
- Dependencies are pinned in `requirements.lock`; regenerate it after editing pyproject.toml (command in the README).
- Read model replies by block type (`reply_text`), never `content[0]`: Haiku 5.5 thinks first. Failures must show in the run log.

## Never
- Scrape a path robots.txt disallows, or add a source whose terms forbid it.
- Commit .env or API keys; log the key.
- Make the dashboard show unescaped scraped text (Jinja autoescape stays on).
