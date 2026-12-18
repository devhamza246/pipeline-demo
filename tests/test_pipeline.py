import csv
import json

import httpx
from sqlalchemy import select

from pipeline_demo.enrich import StubEnricher
from pipeline_demo.exports import export_all
from pipeline_demo.fetcher import Fetcher
from pipeline_demo.models import Document, Run
from pipeline_demo.pipeline import STEP_NAMES, run_pipeline
from tests.conftest import page

PAGES = {"/list": "listing.html", "/doc/1": "doc1.html", "/doc/2": "doc2.html"}


def fetcher(robots="User-agent: *\nAllow: /\n"):
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if req.url.path in PAGES:
            return httpx.Response(200, text=page(PAGES[req.url.path]))
        return httpx.Response(404)
    return Fetcher(httpx.Client(transport=httpx.MockTransport(h)), "t", 0, sleep=lambda s: None)


def test_full_run_stores_docs_and_records_steps(session, source, tmp_path):
    run = run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    assert run.status == "success"
    assert [s.name for s in run.steps] == list(STEP_NAMES)
    assert all(s.status == "ok" for s in run.steps)
    docs = session.scalars(select(Document)).all()
    assert {d.category for d in docs} == {"rule", "notice"}
    assert run.steps[0].items_out == 2


def test_second_run_adds_no_duplicates(session, source, tmp_path):
    run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    r2 = run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    assert len(session.scalars(select(Document)).all()) == 2
    store = next(s for s in r2.steps if s.name == "store")
    assert store.items_out == 0


def test_robots_denied_run_fails_at_fetch_with_no_docs(session, source, tmp_path):
    run = run_pipeline(session, source, fetcher("User-agent: *\nDisallow: /\n"), StubEnricher(), tmp_path)
    assert run.status == "failed"
    failed = [s for s in run.steps if s.status == "error"]
    assert failed and "robots" in failed[0].error.lower()
    assert session.scalars(select(Document)).all() == []
    assert [s.status for s in run.steps if s.name == "enrich"] == ["skipped"]


def test_unparseable_page_is_counted_not_fatal(session, source, tmp_path):
    PAGES["/doc/2"] = "listing.html"  # no article h1
    try:
        run = run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    finally:
        PAGES["/doc/2"] = "doc2.html"
    parse = next(s for s in run.steps if s.name == "parse")
    assert parse.items_in == 2 and parse.items_out == 1
    assert run.status == "success"


def test_exports_csv_and_json(session, source, tmp_path):
    run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    rows = list(csv.DictReader((tmp_path / "documents.csv").open()))
    assert len(rows) == 2 and {"url", "title", "category", "summary"} <= set(rows[0])
    assert len(json.loads((tmp_path / "documents.json").read_text())) == 2


def test_csv_neutralises_formula_injection(session, tmp_path):
    session.add(Document(url="u", title="=HYPERLINK(\"x\")", body="b", content_hash="h",
                         category="other", summary="+cmd", entities=[], source="s"))
    session.commit()
    export_all(session, tmp_path)
    row = next(csv.DictReader((tmp_path / "documents.csv").open()))
    assert row["title"].startswith("'=") and row["summary"].startswith("'+")
