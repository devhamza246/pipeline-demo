from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .clean import clean_document
from .enrich import Enrichment
from .exports import export_all
from .fetcher import Fetcher
from .models import Document, Run, RunStep, utcnow
from .parsers import discover_urls, parse_document
from .sources import Source

STEP_NAMES = ("discover", "fetch", "parse", "clean", "enrich", "store", "export")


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

    def fetch(step):
        from .fetcher import RobotsDenied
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

    def parse(step):
        c.raw = [d for u, h in c.pages.items() if (d := parse_document(h, u, source))]
        step.items_in, step.items_out = len(c.pages), len(c.raw)
        step.log = f"{len(c.pages) - len(c.raw)} page(s) did not match selectors"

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
        existing = {d.url: d.content_hash for d in session.scalars(select(Document))}
        c.new = [d for d in c.clean if existing.get(d.url) != d.content_hash]
        for d in c.new:
            c.enriched[d.url] = enricher.enrich(d.title, d.body)
        step.items_in, step.items_out = len(c.new), len(c.new)
        step.log = f"mode={getattr(enricher, 'mode', '?')}; {len(c.clean) - len(c.new)} unchanged skipped" + (
            "; call cap reached, stub used for the rest" if getattr(enricher, "capped", False) else "")

    def store(step):
        n = 0
        for d in c.new:
            e: Enrichment = c.enriched[d.url]
            row = session.scalar(select(Document).where(Document.url == d.url)) or Document(url=d.url)
            row.title, row.published, row.body, row.content_hash = d.title, d.published, d.body, d.content_hash
            row.category, row.summary, row.entities, row.source = e.category, e.summary, e.entities, source.name
            session.add(row)
            n += 1
        session.commit()
        c.stored = n
        step.items_in, step.items_out = len(c.new), n
        step.log = f"{n} inserted or updated"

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
                session.rollback()
                failed = True
                step.status, step.error = "error", f"{type(exc).__name__}: {exc}"
                step.log = step.log or "step failed"
            step.duration_ms = int((time.perf_counter() - t0) * 1000)
        session.add(step)
        session.commit()
    run.status = "failed" if failed else "success"
    run.finished = utcnow()
    session.commit()
    return run
