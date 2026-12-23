"""Regressions from the 2026-12-23 audit: hidden failures, bad input, politeness gaps."""
import json
from datetime import timedelta
from types import SimpleNamespace as NS

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from pipeline_demo.api import create_app
from pipeline_demo.enrich import ClaudeEnricher, Enrichment, StubEnricher
from pipeline_demo.fetcher import Fetcher, RobotsDenied
from pipeline_demo.models import Document, Run, RunStep, utcnow
from pipeline_demo.pipeline import mark_interrupted, run_pipeline
from tests.test_pipeline import fetcher

GOOD = json.dumps({"category": "rule", "summary": "From Claude.", "entities": ["ACME"]})


class Messages:
    def __init__(self, content=(), stop="end_turn", error=None):
        self.content, self.stop, self.error, self.kwargs = list(content), stop, error, []
        self.messages = self

    def create(self, **kw):
        self.kwargs.append(kw)
        if self.error:
            raise self.error
        return NS(content=self.content, stop_reason=self.stop)


def client(session, trigger=lambda: None, **kw):
    return TestClient(create_app(lambda: session, trigger=trigger, **kw), raise_server_exceptions=False)


def step(run, name):
    return next(s for s in run.steps if s.name == name)


# --- labels ---
def test_reply_that_starts_with_a_thinking_block_is_used():
    # Haiku 5.5 thinks by default, so content[0] can be a thinking block with no .text
    m = Messages([NS(type="thinking", thinking="", signature="x"), NS(type="text", text=GOOD)])
    e = ClaudeEnricher(m)
    assert e.enrich("t", "b").summary == "From Claude."
    assert e.fallbacks == 0


def test_request_constrains_the_reply_to_the_source_categories():
    m = Messages([NS(type="text", text=GOOD)])
    ClaudeEnricher(m).enrich("t", "b")
    cfg = m.kwargs[0]["output_config"]
    assert cfg["effort"] == "low"
    assert cfg["format"]["schema"]["properties"]["category"]["enum"] == ["rule", "notice", "report", "other"]
    assert m.kwargs[0]["max_tokens"] >= 1024  # thinking counts toward the cap


def test_truncated_reply_is_a_fallback():
    e = ClaudeEnricher(Messages([NS(type="text", text=GOOD)], stop="max_tokens"))
    assert e.enrich("t", "b").summary != "From Claude."
    assert e.fallbacks == 1


def test_run_log_names_fallbacks_and_their_cause(session, source, tmp_path):
    run = run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages(error=RuntimeError("k"))), tmp_path)
    log = step(run, "enrich").log
    assert "0 labelled by Claude" in log and "2 by the keyword fallback" in log and "RuntimeError x2" in log


def test_dashboard_only_claims_claude_when_claude_labelled_something(session, source, tmp_path):
    run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages(error=RuntimeError("k"))), tmp_path)
    run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages(error=RuntimeError("k"))), tmp_path)
    assert "<dd>keyword stub</dd>" in client(session).get("/").text
    session.query(Document).delete()
    run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages([NS(type="text", text=GOOD)])), tmp_path)
    run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages([NS(type="text", text=GOOD)])), tmp_path)
    assert "<dd>Claude Haiku</dd>" in client(session).get("/").text


# --- run status ---
class Pages:
    def __init__(self, listing, page=None):
        self.listing, self.page = listing, page

    def get(self, url):
        if url.endswith("/list"):
            return self.listing
        if self.page is None:
            raise RuntimeError("503")
        return self.page


LISTING = '<li class="item"><a href="/doc/1">x</a></li><li class="item"><a href="/doc/2">x</a></li>'


@pytest.mark.parametrize("pages,failing", [
    (Pages("<p>new layout</p>"), "discover"),
    (Pages(LISTING), "fetch"),
    (Pages(LISTING, "<p>new layout</p>"), "parse"),
])
def test_a_run_that_collects_nothing_fails(session, source, tmp_path, pages, failing):
    run = run_pipeline(session, source, pages, StubEnricher(), tmp_path)
    assert run.status == "failed" and step(run, failing).status == "error"


def test_one_bad_row_does_not_lose_the_others(session, source, tmp_path):
    class E:
        mode = "stub"
        n = 0

        def enrich(self, title, body):
            E.n += 1
            return Enrichment(object() if E.n == 1 else "rule", "ok")  # the first one cannot be stored
    run = run_pipeline(session, source, fetcher(), E(), tmp_path)
    assert run.status == "success"
    assert len(session.scalars(select(Document)).all()) == 1
    assert "1 could not be stored" in step(run, "store").log


def test_nul_bytes_in_a_page_are_removed(session, source, tmp_path):
    page = '<article><h1>A\x00B</h1><div class="body">te\x00xt</div></article>'
    run = run_pipeline(session, source, Pages(LISTING, page), StubEnricher(), tmp_path)
    assert run.status == "success"
    assert all("\x00" not in d.title + d.body for d in session.scalars(select(Document)))


def test_database_errors_are_not_published(session, source, tmp_path):
    class E:
        def enrich(self, *a):
            raise RuntimeError("password=hunter2 at db:5432")
    run = run_pipeline(session, source, fetcher(), E(), tmp_path)
    err = step(run, "enrich").error
    assert "hunter2" not in err and "RuntimeError" in err


def test_old_running_run_is_shown_as_failed(session):
    run = Run(status="running", trigger="manual", started=utcnow() - timedelta(hours=3))
    run.steps = [RunStep(name="discover", status="ok")]
    session.add(run)
    session.commit()
    html = client(session).get("/fragments/line").text
    assert "hx-trigger" not in html and "failed" in html and "interrupted" in html.lower()
    assert run.finished is not None


def test_mark_interrupted_leaves_fresh_and_finished_runs(session):
    session.add_all([Run(status="running"), Run(status="success", started=utcnow() - timedelta(days=1))])
    session.commit()
    assert mark_interrupted(session, timedelta(minutes=20)) == 0
    assert mark_interrupted(session, timedelta(0)) == 1


# --- API input ---
@pytest.mark.parametrize("path", ["/?q=%00", "/fragments/documents?q=a%00", "/fragments/documents?category=%00",
                                  "/export/documents.csv?q=%00", "/export/documents.json?category=%00"])
def test_nul_in_search_is_not_a_server_error(session, path):
    assert client(session).get(path).status_code == 200


@pytest.mark.parametrize("path", ["/fragments/line?run=99999999999999999999", "/fragments/line?run=99999999999",
                                  "/fragments/line?after=99999999999", "/fragments/line?after=5&since=nan"])
def test_out_of_range_ids_are_rejected(session, path):
    session.add(Run(status="success"))
    session.commit()
    assert client(session).get(path).status_code == 422


def test_show_more_stops_at_the_page_limit(session):
    session.add_all([Document(url=f"p{i}", title=f"D{i}", body="b", content_hash=str(i), source="f") for i in range(205)])
    session.commit()
    html = client(session).get("/fragments/documents?limit=200").text
    assert "Show more" not in html and "download" in html.lower()


# --- Run now ---
def test_run_now_reports_an_unreachable_queue_and_keeps_the_slot(session):
    def boom():
        raise ConnectionError("redis")
    c = client(session, trigger=boom)
    for _ in range(2):  # a failed start does not use up the cooldown
        r = c.post("/run", headers={"HX-Request": "true"})
        assert r.status_code == 200 and "queue is not reachable" in r.text
    assert c.post("/run", follow_redirects=False).headers["location"] == "/?msg=queue"


def test_cooldown_survives_a_restart(session):
    session.add(Run(status="success", trigger="manual", started=utcnow() - timedelta(seconds=60)))
    session.commit()
    calls = []
    r = client(session, trigger=lambda: calls.append(1)).post("/run", headers={"HX-Request": "true"})
    assert calls == [] and "4 min" in r.text


def test_ready_checks_the_database(session):
    assert client(session).get("/ready").status_code == 200

    def broken():
        raise RuntimeError("secret host")
    r = TestClient(create_app(broken, trigger=lambda: None)).get("/ready")
    assert r.status_code == 503 and "secret" not in r.text


def test_static_urls_change_with_content(session):
    html = client(session).get("/").text
    assert "/static/app.js?v=" in html and "/static/app.css?v=" in html


# --- politeness ---
def polite(handler, sleeps=None):
    return Fetcher(httpx.Client(transport=httpx.MockTransport(handler)), "pipeline-demo/0.1", 2.0,
                   sleep=(sleeps if sleeps is not None else []).append, clock=lambda: 0.0)


def test_redirect_to_a_disallowed_path_is_refused():
    seen = []

    def h(req):
        seen.append(req.url.path)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\nCrawl-delay: 7")
        if req.url.path == "/moved":
            return httpx.Response(302, headers={"location": "/private/x"})
        if req.url.path == "/ok":
            return httpx.Response(301, headers={"location": "/new"})
        return httpx.Response(200, text="fine")
    sleeps = []
    f = polite(h, sleeps)
    assert f.get("https://a.test/ok") == "fine"
    with pytest.raises(RobotsDenied):
        f.get("https://a.test/moved")
    assert "/private/x" not in seen
    assert 7 in sleeps  # Crawl-delay wins over our shorter default


def test_rate_limited_robots_fails_closed_and_redirect_loops_end():
    with pytest.raises(RobotsDenied):
        polite(lambda r: httpx.Response(429)).get("https://a.test/x")

    def loop(req):
        return httpx.Response(404) if req.url.path == "/robots.txt" else httpx.Response(302, headers={"location": "/x"})
    with pytest.raises(httpx.TooManyRedirects):
        polite(loop).get("https://a.test/x")


def test_queue_settings_do_not_hang_or_run_late(monkeypatch):
    from pipeline_demo import tasks
    sent = {}
    monkeypatch.setattr(tasks.run_manual, "apply_async", lambda **kw: sent.update(kw))
    tasks.queue_manual_run()
    assert sent["retry"] is False and sent["expires"] <= 90
    assert tasks.app.conf.task_soft_time_limit and tasks.app.conf.task_time_limit


# --- who labelled what, and retrying keyword labels ---
def test_keyword_labels_are_retried_and_claude_labels_are_not(session, source, tmp_path):
    down = ClaudeEnricher(Messages(error=RuntimeError("k")))
    run_pipeline(session, source, fetcher(), down, tmp_path)
    assert {d.labelled_by for d in session.scalars(select(Document))} == {"stub"}
    m = Messages([NS(type="text", text=GOOD)])
    run = run_pipeline(session, source, fetcher(), ClaudeEnricher(m), tmp_path)
    assert {(d.labelled_by, d.summary) for d in session.scalars(select(Document))} == {("claude", "From Claude.")}
    assert "2 keyword labels retried" in step(run, "enrich").log
    run_pipeline(session, source, fetcher(), ClaudeEnricher(m), tmp_path)
    assert len(m.kwargs) == 2  # the third run paid for nothing


def test_labels_with_no_recorded_author_are_retried_even_when_not_on_this_page(session, source, tmp_path):
    session.add(Document(url="https://example.test/old", title="Old", body="b", content_hash="h", category="other",
                         summary="s", source="fixture"))
    session.commit()
    run_pipeline(session, source, fetcher(), ClaudeEnricher(Messages([NS(type="text", text=GOOD)])), tmp_path)
    assert session.scalar(select(Document).where(Document.title == "Old")).labelled_by == "claude"


def test_stub_mode_does_not_relabel(session, source, tmp_path):
    run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    run = run_pipeline(session, source, fetcher(), StubEnricher(), tmp_path)
    assert step(run, "store").items_out == 0


def test_keyword_labels_are_marked_on_the_page_and_in_exports(session):
    session.add(Document(url="u", title="T", body="b", content_hash="h", labelled_by="stub"))
    session.add(Document(url="v", title="T", body="b", content_hash="h", labelled_by="claude"))
    session.commit()
    c = client(session)
    assert c.get("/fragments/documents").text.count("keyword label") == 1
    assert "Claude Haiku, 1 of 2" in c.get("/").text
    assert [r["labelled_by"] for r in c.get("/export/documents.json").json()] == ["stub", "claude"]


# --- a new listing page each run ---
def test_each_successful_run_moves_to_the_next_listing_page(session):
    from pipeline_demo.runner import next_page
    from pipeline_demo.sources import SOURCES
    books = SOURCES["books"]
    assert next_page(session, books).listing_url == books.listing_url
    session.add_all([Run(status="success"), Run(status="failed")])
    session.commit()
    assert next_page(session, books).listing_url.endswith("/page-2.html")
    session.add_all([Run(status="success") for _ in range(books.pages - 1)])
    session.commit()
    assert next_page(session, books).listing_url == books.listing_url  # wraps


# --- migrations ---
def _engine(tmp_path):
    from sqlalchemy import create_engine
    return create_engine(f"sqlite:///{tmp_path}/m.db")


def test_migrations_build_the_models(tmp_path):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from pipeline_demo.db import migrate
    from pipeline_demo.models import Base
    engine = _engine(tmp_path)
    migrate(engine)
    migrate(engine)  # every process does this at start
    with engine.connect() as c:
        assert compare_metadata(MigrationContext.configure(c), Base.metadata) == []


def test_migration_adopts_a_database_made_by_create_all(tmp_path):
    from sqlalchemy import text
    from pipeline_demo.db import migrate
    from pipeline_demo.models import Base
    engine = _engine(tmp_path)
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("alter table documents drop column labelled_by"))
        c.execute(text("insert into documents (url,title,body,content_hash,category,summary,entities,source,first_seen)"
                       " values ('u','t','b','h','other','s','[]','books','2026-12-18 00:00:00')"))
    migrate(engine)
    with engine.connect() as c:
        assert c.execute(text("select title, labelled_by from documents")).all() == [("t", None)]
