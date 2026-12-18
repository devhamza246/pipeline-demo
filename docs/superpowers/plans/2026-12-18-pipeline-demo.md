# pipeline-demo implementation plan (as built)

**Goal:** public demo of a polite scrape → enrich → store → export pipeline with a node-style run log.
**Architecture:** one `run_pipeline()` function executes seven named steps and records a `RunStep` row per step; Celery beat and the dashboard button both call it via `runner.run_once()`. The Fetcher is the only network code.
**Stack:** Python 3.12, FastAPI+Jinja, Celery+Redis, SQLAlchemy+Postgres, httpx, BeautifulSoup, Claude Haiku 5.5 (stub fallback).

Tasks (each TDD, tests in `tests/`):
1. Fetcher: robots.txt (fail closed), UA, rate limit, cache — `test_fetcher.py`
2. Parse + clean: selectors, whitespace, date, content hash — `test_parse_clean.py`
3. Enrich: stub, JSON validation, call cap, fallback — `test_enrich.py`
4. Pipeline + exports: step log, idempotency, robots-denied run, CSV injection — `test_pipeline.py`
5. Dashboard/API: escaping, filter, run-now, exports — `test_api.py`
6. Celery schedule, Docker/Compose, CI, README, CLAUDE.md.

Deferred: Alembic, a second (legal) source, gauge eval of the classifier, public hostname.
