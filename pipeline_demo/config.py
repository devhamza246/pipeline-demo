from __future__ import annotations

import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///pipeline.db")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY") or None
ENRICH_MAX_CALLS = int(os.environ.get("ENRICH_MAX_CALLS", "30"))
ENRICH_DAILY_MAX_CALLS = int(os.environ.get("ENRICH_DAILY_MAX_CALLS", "60"))  # model calls per UTC day, across all runs
SOURCE = os.environ.get("SOURCE", "books")
EXPORT_DIR = Path(os.environ.get("EXPORT_DIR", "exports"))
USER_AGENT = os.environ.get(
    "USER_AGENT", "pipeline-demo/0.1 (+https://github.com/devhamza246/pipeline-demo; portfolio demo)")
MIN_INTERVAL = float(os.environ.get("MIN_INTERVAL", "2.0"))
SCHEDULE_HOURS = int(os.environ.get("SCHEDULE_HOURS", "0"))  # 0 = no automatic runs, manual "Run now" only
RUN_COOLDOWN_SECONDS = int(os.environ.get("RUN_COOLDOWN_SECONDS", "300"))
RUN_TIMEOUT_S = 90  # after Run now: how long to wait for a worker before giving up
