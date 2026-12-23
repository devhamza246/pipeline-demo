"""Wires config into a real pipeline run (used by Celery and the CLI)."""
from __future__ import annotations

from dataclasses import replace

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .db import session_factory
from .enrich import DailyBudget, build_enricher
from .fetcher import Fetcher
from .models import Run
from .pipeline import run_pipeline
from .sources import SOURCES, Source


def next_page(session: Session, source: Source) -> Source:
    """The source pointed at the next listing page, so each run has something new to collect. Wraps at the end."""
    done = session.scalar(select(func.count()).select_from(Run).where(Run.status == "success"))
    n = done % source.pages + 1
    return source if n == 1 else replace(source, listing_url=source.page_url.format(n=n))


def run_once(trigger: str = "schedule") -> int:
    source = SOURCES[config.SOURCE]
    with httpx.Client() as client, session_factory()() as session:
        fetcher = Fetcher(client, config.USER_AGENT, config.MIN_INTERVAL)
        enricher = build_enricher(config.ANTHROPIC_API_KEY, config.ENRICH_MAX_CALLS,
                                  source.categories, source.category_rules,
                                  DailyBudget(config.EXPORT_DIR / ".model-calls.json", config.ENRICH_DAILY_MAX_CALLS))
        return run_pipeline(session, next_page(session, source), fetcher, enricher, config.EXPORT_DIR, trigger).id


if __name__ == "__main__":
    print("run", run_once("manual"))
