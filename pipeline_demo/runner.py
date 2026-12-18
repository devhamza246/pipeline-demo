"""Wires config into a real pipeline run (used by Celery and the CLI)."""
from __future__ import annotations

import httpx

from . import config
from .db import session_factory
from .enrich import DailyBudget, build_enricher
from .fetcher import Fetcher
from .pipeline import run_pipeline
from .sources import SOURCES


def run_once(trigger: str = "schedule") -> int:
    source = SOURCES[config.SOURCE]
    with httpx.Client(follow_redirects=True) as client, session_factory()() as session:
        fetcher = Fetcher(client, config.USER_AGENT, config.MIN_INTERVAL)
        enricher = build_enricher(config.ANTHROPIC_API_KEY, config.ENRICH_MAX_CALLS,
                                  source.categories, source.category_rules,
                                  DailyBudget(config.EXPORT_DIR / ".model-calls.json", config.ENRICH_DAILY_MAX_CALLS))
        return run_pipeline(session, source, fetcher, enricher, config.EXPORT_DIR, trigger).id


if __name__ == "__main__":
    print("run", run_once("manual"))
