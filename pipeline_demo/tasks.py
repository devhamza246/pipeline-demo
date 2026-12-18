from __future__ import annotations

from celery import Celery

from . import config

app = Celery("pipeline_demo", broker=config.REDIS_URL, backend=config.REDIS_URL)
# SCHEDULE_HOURS=0 (default) means no automatic runs: beat starts with an empty schedule.
app.conf.beat_schedule = {
    "scheduled-run": {"task": "pipeline_demo.tasks.run_scheduled",
                      "schedule": config.SCHEDULE_HOURS * 3600.0},
} if config.SCHEDULE_HOURS > 0 else {}


@app.task(name="pipeline_demo.tasks.run_scheduled")
def run_scheduled() -> int:
    from .runner import run_once
    return run_once("schedule")


@app.task(name="pipeline_demo.tasks.run_manual")
def run_manual() -> int:
    from .runner import run_once
    return run_once("manual")
