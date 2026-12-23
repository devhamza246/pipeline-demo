from __future__ import annotations

from datetime import timedelta

from celery import Celery
from celery.signals import worker_ready

from . import config

app = Celery("pipeline_demo", broker=config.REDIS_URL)
app.conf.update(
    task_ignore_result=True,  # the run log in Postgres is the result
    task_soft_time_limit=600,  # raised inside the run, which records it as a failed step
    task_time_limit=660,
    broker_connection_timeout=3,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 30},
)
# SCHEDULE_HOURS=0 (default) means no automatic runs: beat starts with an empty schedule.
app.conf.beat_schedule = {
    "scheduled-run": {"task": "pipeline_demo.tasks.run_scheduled",
                      "schedule": config.SCHEDULE_HOURS * 3600.0},
} if config.SCHEDULE_HOURS > 0 else {}


@worker_ready.connect
def fail_interrupted_runs(**_) -> None:
    """There is one worker, so any run still "running" when it starts was cut off by a deploy or crash."""
    from .db import session_factory
    from .pipeline import mark_interrupted
    with session_factory()() as session:
        mark_interrupted(session, timedelta(0))


@app.task(name="pipeline_demo.tasks.run_scheduled")
def run_scheduled() -> int:
    from .runner import run_once
    return run_once("schedule")


@app.task(name="pipeline_demo.tasks.run_manual")
def run_manual() -> int:
    from .runner import run_once
    return run_once("manual")


def queue_manual_run() -> None:
    """Fails fast if Redis is down, and drops the job if no worker takes it before the page stops waiting."""
    run_manual.apply_async(retry=False, expires=config.RUN_TIMEOUT_S)
