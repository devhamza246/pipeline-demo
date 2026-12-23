from __future__ import annotations

import logging
import time
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .clean import CleanDocument, clean_document
from .enrich import Enrichment
from .exports import export_all
from .fetcher import Fetcher, RobotsDenied
from .models import Document, Run, RunStep, utcnow
from .parsers import discover_urls, parse_document
from .sources import Source

STEP_NAMES = ("discover", "fetch", "parse", "clean", "enrich", "store", "export")


log = logging.getLogger(__name__)


class StepFailed(Exception):
    """A step finished but produced nothing usable. The message is safe to show publicly."""


def public_error(exc: Exception) -> str:
    """Error text for the public run log. Unknown errors can carry SQL, hosts or data: name the type only."""
    if isinstance(exc, (StepFailed, RobotsDenied, httpx.HTTPError)):
        return f"{type(exc).__name__}: {exc}"
    return f"{type(exc).__name__}: details are in the server log"


def mark_interrupted(session: Session, older_than: timedelta) -> int:
    """Fail runs still marked running after `older_than`: their worker died, so nothing else will finish them."""
    runs = session.scalars(select(Run).where(Run.status == "running", Run.started <= utcnow() - older_than)).all()
    for run in runs:
        done = {s.name for s in run.steps}
        name = next((n for n in STEP_NAMES if n not in done), None)
        if name:
            run.steps.append(RunStep(name=name, status="error", error="Interrupted: the worker stopped during this step."))
        run.status, run.finished = "failed", utcnow()
    if runs:
        session.commit()
    return len(runs)


class _Ctx:
    """Carries data between steps; each step records its own RunStep row."""


def run_pipeline(session: Session, source: Source, fetcher: Fetcher, enricher,
                 export_dir: Path, trigger: str = "manual") -> Run:
    run = Run(status="running", trigger=trigger)
    session.add(run)
    session.commit()
    c = _Ctx()
    c.urls, c.pages, c.raw, c.clean, c.new, c.enriched, c.stored = [], {}, [], [], [], {}, 0

    def discover(step):
        html = fetcher.get(source.listing_url)
        c.urls = discover_urls(html, source)
        step.items_in, step.items_out = 1, len(c.urls)
        step.log = f"listing {source.listing_url}: {len(c.urls)} links"
        if not c.urls:
            raise StepFailed("the listing page had no matching links; its layout may have changed")

    def fetch(step):
        denied = failed = 0
        for u in c.urls:
            try:
                c.pages[u] = fetcher.get(u)
            except RobotsDenied:
                denied += 1
            except Exception:
                failed += 1
        step.items_in, step.items_out = len(c.urls), len(c.pages)
        step.log = f"fetched {len(c.pages)}, robots-denied {denied}, errors {failed}"
        if not c.pages:
            raise StepFailed(f"no page could be fetched ({denied} denied by robots.txt, {failed} errors)")

    def parse(step):
        c.raw = [d for u, h in c.pages.items() if (d := parse_document(h, u, source))]
        step.items_in, step.items_out = len(c.pages), len(c.raw)
        step.log = f"{len(c.pages) - len(c.raw)} page(s) did not match selectors"
        if not c.raw:
            raise StepFailed("no page matched the selectors; the site's layout may have changed")

    def clean(step):
        seen, out = set(), []
        for d in map(clean_document, c.raw):
            if d.content_hash not in seen:
                seen.add(d.content_hash)
                out.append(d)
        c.clean = out
        step.items_in, step.items_out = len(c.raw), len(out)
        step.log = f"{len(c.raw) - len(out)} duplicate(s) dropped"

    def enrich(step):
        existing = dict(session.execute(select(Document.url, Document.content_hash)).all())
        c.new = [d for d in c.clean if existing.get(d.url) != d.content_hash]
        skipped, retried = len(c.clean) - len(c.new), []
        if getattr(enricher, "mode", "") == "claude":  # earlier keyword fallbacks get another chance, oldest first
            fresh = {d.url for d in c.new}
            weak = select(Document).where(or_(Document.labelled_by.is_(None), Document.labelled_by != "claude"),
                                          Document.source == source.name).order_by(Document.id)
            retried = [CleanDocument(d.url, d.title, d.published, d.body, d.content_hash)
                       for d in session.scalars(weak) if d.url not in fresh]
            c.new = retried + c.new
        for d in c.new:
            c.enriched[d.url] = enricher.enrich(d.title, d.body)
        step.items_in, step.items_out = len(c.new), len(c.new)
        step.log = f"mode={getattr(enricher, 'mode', '?')}; {skipped} unchanged skipped"
        if getattr(enricher, "mode", "") == "claude":
            step.log += f"; {enricher.labelled} labelled by Claude, {len(c.new) - enricher.labelled} by the keyword fallback"
            if retried:
                step.log += f"; {len(retried)} keyword labels retried"
            if enricher.errors:
                step.log += " (" + ", ".join(f"{name} x{n}" for name, n in enricher.errors.most_common()) + ")"
            if enricher.capped:
                step.log += "; call cap reached"

    def store(step):
        n = failed = 0
        for d in c.new:
            e: Enrichment = c.enriched[d.url]
            try:
                with session.begin_nested():  # one bad row must not lose the labels already paid for
                    row = session.scalar(select(Document).where(Document.url == d.url)) or Document(url=d.url)
                    row.title, row.published, row.body, row.content_hash = d.title, d.published, d.body, d.content_hash
                    row.category, row.summary, row.entities, row.source = e.category, e.summary, e.entities, source.name
                    row.labelled_by = e.labelled_by
                    session.add(row)
                n += 1
            except SQLAlchemyError:
                log.exception("could not store %s", d.url)
                failed += 1
        session.commit()
        c.stored = n
        step.items_in, step.items_out = len(c.new), n
        step.log = f"{n} inserted or updated" + (f", {failed} could not be stored" if failed else "")
        if failed and not n:
            raise StepFailed("no document could be stored")

    def export(step):
        n = export_all(session, export_dir)
        step.items_in = step.items_out = n
        step.log = f"wrote documents.csv and documents.json ({n} rows)"

    fns = dict(zip(STEP_NAMES, (discover, fetch, parse, clean, enrich, store, export)))
    failed = False
    for name in STEP_NAMES:
        step = RunStep(name=name)
        run.steps.append(step)
        if failed:
            step.status = "skipped"
        else:
            t0 = time.perf_counter()
            try:
                fns[name](step)
            except Exception as exc:  # recorded, never raised: the run log is the product
                log.exception("step %s failed", name)
                session.rollback()
                failed = True
                step.status, step.error = "error", public_error(exc)
                step.log = step.log or "step failed"
            step.duration_ms = int((time.perf_counter() - t0) * 1000)
        session.add(step)
        session.commit()
    run.status = "failed" if failed else "success"
    run.finished = utcnow()
    session.commit()
    return run
