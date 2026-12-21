from fastapi.testclient import TestClient

from pipeline_demo.api import create_app
from pipeline_demo.models import Document, Run, RunStep


def seeded(session):
    session.add(Document(url="u1", title="<script>alert(1)</script>", body="b", content_hash="h1",
                         category="rule", summary="s", entities=["ACME"], source="fixture"))
    run = Run(status="success", trigger="manual")
    run.steps = [RunStep(name="discover", status="ok", items_in=1, items_out=2, duration_ms=5, log="found 2")]
    session.add(run)
    session.commit()


def client(session, tmp_path):
    return TestClient(create_app(lambda: session, export_dir=tmp_path, trigger=lambda: None))


def test_dashboard_renders_escaped_and_shows_run_chain(session, tmp_path):
    seeded(session)
    html = client(session, tmp_path).get("/").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "discover" in html and "station-ok" in html


def test_category_filter(session, tmp_path):
    seeded(session)
    c = client(session, tmp_path)
    assert "ACME" in c.get("/?category=rule").text
    assert "&lt;script&gt;" not in c.get("/?category=notice").text


def test_run_now_calls_trigger_and_redirects(session, tmp_path):
    calls = []
    app = create_app(lambda: session, export_dir=tmp_path, trigger=lambda: calls.append(1))
    r = TestClient(app).post("/run", follow_redirects=False)
    assert r.status_code == 303 and calls == [1]


def test_export_endpoints(session, tmp_path):
    seeded(session)
    c = client(session, tmp_path)
    r = c.get("/export/documents.csv")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    assert c.get("/export/documents.json").json()[0]["url"] == "u1"
    assert c.get("/health").json() == {"status": "ok"}


def test_run_now_has_cooldown(session, tmp_path):
    calls, t = [], [0.0]
    app = create_app(lambda: session, export_dir=tmp_path, trigger=lambda: calls.append(1),
                     cooldown=300, clock=lambda: t[0])
    c = TestClient(app)
    c.post("/run", follow_redirects=False)
    r = c.post("/run", follow_redirects=False)
    assert calls == [1] and r.headers["location"] == "/?msg=cooldown"
    assert "recently" in c.get("/?msg=cooldown").text
    t[0] = 301.0
    c.post("/run", follow_redirects=False)
    assert calls == [1, 1]


# ---- redesign: fragments, polling, filters, onboarding, brand ----
import time

from pipeline_demo.models import RunStep
from pipeline_demo.pipeline import STEP_NAMES


def seed_running(session, done=2):
    run = Run(status="running", trigger="manual")
    run.steps = [RunStep(name=n, status="ok", items_in=1, items_out=1, duration_ms=3, log=f"log of {n}")
                 for n in STEP_NAMES[:done]]
    session.add(run)
    session.commit()
    return run


def test_page_has_brand_meta_nav_and_onboarding(session, tmp_path):
    html = client(session, tmp_path).get("/").text
    assert 'rel="icon"' in html and "/static/favicon.svg" in html
    assert 'property="og:image"' in html and "og.png" in html
    assert 'name="description"' in html
    for anchor in ("#how", "#run", "#documents", "#about"):
        assert f'href="{anchor}"' in html
    assert "Skip to content" in html
    assert "github.com/devhamza246/pipeline-demo" in html and "hamzacodes.dev" in html
    assert "one run per 5 minutes" in html  # honest public limit stays visible


def test_empty_state_explains_what_to_do(session, tmp_path):
    html = client(session, tmp_path).get("/").text
    assert "No runs yet" in html and "No documents yet" in html


def test_line_fragment_lists_all_stations_with_help_and_logs(session, tmp_path):
    seeded(session)
    html = client(session, tmp_path).get("/fragments/line").text
    for name in STEP_NAMES:
        assert f'data-station="{name}"' in html
    assert "found 2" in html                       # step log is in the panel
    assert "station-ok" in html and "station-skipped" in html  # steps a finished run never recorded
    assert "hx-trigger" not in html                # finished run: no polling


def test_running_run_polls_and_marks_current_station(session, tmp_path):
    seed_running(session, done=2)
    r = client(session, tmp_path).get("/fragments/line")
    assert 'hx-trigger="every 2s"' in r.text
    assert "station-running" in r.text and "station-queued" in r.text
    assert "HX-Trigger" not in r.headers


def test_finished_poll_fires_run_done_event(session, tmp_path):
    seeded(session)
    r = client(session, tmp_path).get("/fragments/line?poll=1")
    assert r.headers["HX-Trigger"] == "runDone"
    assert "HX-Trigger" not in client(session, tmp_path).get("/fragments/line").headers


def test_select_older_run_shows_banner_and_no_polling(session, tmp_path):
    seeded(session)
    old = session.scalars(__import__("sqlalchemy").select(Run)).first()
    seed_running(session, done=1)
    html = client(session, tmp_path).get(f"/fragments/line?run={old.id}").text
    assert f"Run #{old.id}" in html and "Back to latest" in html and "hx-trigger" not in html


def test_htmx_run_now_returns_waiting_line_then_real_run(session, tmp_path):
    seeded(session)
    calls = []
    app = create_app(lambda: session, export_dir=tmp_path, trigger=lambda: calls.append(1))
    c = TestClient(app)
    r = c.post("/run", headers={"HX-Request": "true"})
    assert r.status_code == 200 and calls == [1]
    assert "Waiting for a worker" in r.text and 'hx-trigger="every 1500ms"' in r.text
    prev = session.scalars(__import__("sqlalchemy").select(Run)).all()[-1].id
    waiting = c.get(f"/fragments/line?after={prev}&since={time.time()}&poll=1").text
    assert "Waiting for a worker" in waiting
    timed_out = c.get(f"/fragments/line?after={prev}&since=0&poll=1").text
    assert "did not pick it up" in timed_out and "hx-trigger" not in timed_out
    seed_running(session, done=1)
    assert "station-running" in c.get(f"/fragments/line?after={prev}&since={time.time()}&poll=1").text


def test_htmx_run_now_cooldown_keeps_line_and_explains(session, tmp_path):
    seeded(session)
    t = [0.0]
    app = create_app(lambda: session, export_dir=tmp_path, trigger=lambda: None, cooldown=300, clock=lambda: t[0])
    c = TestClient(app)
    c.post("/run", headers={"HX-Request": "true"})
    t[0] = 60.0
    r = c.post("/run", headers={"HX-Request": "true"})
    assert "recently" in r.text and "4 min" in r.text and "line-card" in r.text


def test_documents_fragment_filters_by_category_and_search(session, tmp_path):
    seeded(session)
    session.add(Document(url="u2", title="Murder in Lahore", body="detective story", content_hash="h2",
                         category="crime", summary="A detective.", entities=["Lahore"], source="fixture"))
    session.commit()
    c = client(session, tmp_path)
    assert "Murder in Lahore" in c.get("/fragments/documents").text
    only = c.get("/fragments/documents?category=crime").text
    assert "Murder in Lahore" in only and "&lt;script&gt;" not in only
    assert "Murder in Lahore" in c.get("/fragments/documents?q=lahore").text
    assert "Murder in Lahore" not in c.get("/fragments/documents?q=zzz").text
    assert "No documents match" in c.get("/fragments/documents?q=zzz").text
    assert "100%" not in c.get("/fragments/documents?q=%25").text  # % is literal, not a wildcard
    assert "No documents match" in c.get("/fragments/documents?q=%25").text


def test_filtered_exports(session, tmp_path):
    seeded(session)
    session.add(Document(url="u2", title="Other", body="b", content_hash="h2", category="crime",
                         summary="s", entities=[], source="fixture"))
    session.commit()
    c = client(session, tmp_path)
    assert [r["url"] for r in c.get("/export/documents.json?category=crime").json()] == ["u2"]
    assert len(c.get("/export/documents.json").json()) == 2
    assert "u2" in c.get("/export/documents.csv?q=oth").text and "u1" not in c.get("/export/documents.csv?q=oth").text


def test_static_assets_brand_and_security_headers(session, tmp_path):
    c = client(session, tmp_path)
    for path, ctype in [("/static/favicon.svg", "image/svg+xml"), ("/static/og.png", "image/png"),
                        ("/static/htmx.min.js", "javascript"), ("/static/app.css", "text/css"),
                        ("/static/app.js", "javascript"), ("/static/logo.svg", "image/svg+xml"),
                        ("/static/apple-touch-icon.png", "image/png")]:
        r = c.get(path)
        assert r.status_code == 200 and ctype in r.headers["content-type"], path
    assert c.get("/favicon.ico", follow_redirects=False).status_code in (200, 301, 307, 308)
    h = c.get("/").headers
    assert "script-src" in h.get("content-security-policy", "") or "default-src" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"


def test_no_inline_script_or_style_attributes(session, tmp_path):
    import re
    seeded(session)
    html = client(session, tmp_path).get("/").text
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert not re.search(r"\sstyle=", html) and "<style" not in html
    assert not re.search(r"\son(click|load|error)=", html)


def test_scraped_text_never_rendered_raw_in_new_views(session, tmp_path):
    session.add(Document(url="javascript:alert(1)", title="<b>x</b>", body="<img src=x onerror=alert(1)>",
                         content_hash="h3", category="other", summary="<i>s</i>", entities=["<u>e</u>"], source="f"))
    session.commit()
    html = client(session, tmp_path).get("/").text + client(session, tmp_path).get("/fragments/documents").text
    assert "<img src=x" not in html and "<b>x</b>" not in html and "<u>e</u>" not in html
    assert 'href="javascript:' not in html


def test_documents_paginate_with_show_more(session, tmp_path):
    for i in range(23):
        session.add(Document(url=f"p{i}", title=f"Doc {i}", body="b", content_hash=f"x{i}", category="other",
                             summary="s", entities=[], source="f"))
    session.commit()
    c = client(session, tmp_path)
    first = c.get("/fragments/documents").text
    assert first.count('class="doc"') == 10 and "Show more (13 left)" in first and "limit=20" in first
    assert c.get("/fragments/documents?limit=30").text.count('class="doc"') == 23
    assert "Show more" not in c.get("/fragments/documents?limit=30").text


def test_csp_allows_only_cloudflare_analytics_beyond_self(session, tmp_path):
    csp = client(session, tmp_path).get("/").headers["content-security-policy"]
    assert "script-src 'self' https://static.cloudflareinsights.com;" in csp
    assert "connect-src 'self' https://cloudflareinsights.com;" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp and "default-src 'self'" in csp


def test_dashboard_has_tour_hooks_and_static_script(session, tmp_path):
    import re
    c = client(session, tmp_path)
    html = c.get("/").text
    assert '<script src="/static/tour.js" defer></script>' in html
    assert html.count("data-start-tour") >= 2  # visible replay buttons
    targets = re.findall(r'data-tour="([a-z-]+)"', html)
    assert targets == ["stats", "run", "line", "export", "search"]
    r = c.get("/static/tour.js")
    assert r.status_code == 200 and "pipeline-tour-seen" in r.text
    assert "inline" not in r.headers["content-security-policy"]  # policy stays strict
    assert "<script>" not in html.replace("<script src", "")  # no inline script


def test_manual_only_copy_when_schedule_is_off(session, tmp_path, monkeypatch):
    from pipeline_demo import config
    monkeypatch.setattr(config, "SCHEDULE_HOURS", 0)
    html = client(session, tmp_path).get("/").text
    assert "every 0" not in html and "Manual only" in html
    assert 'data-tour-body="' in html and "Run now" in html
    monkeypatch.setattr(config, "SCHEDULE_HOURS", 6)
    assert "every 6 h" in client(session, tmp_path).get("/").text


def test_schedule_off_by_default_and_beat_entry_only_when_enabled(monkeypatch):
    import importlib
    from pipeline_demo import config, tasks
    assert config.SCHEDULE_HOURS == 0 and config.ENRICH_DAILY_MAX_CALLS == 60
    assert tasks.app.conf.beat_schedule == {}
    monkeypatch.setattr(config, "SCHEDULE_HOURS", 6)
    try:
        importlib.reload(tasks)
        assert tasks.app.conf.beat_schedule["scheduled-run"]["schedule"] == 6 * 3600.0
    finally:
        monkeypatch.undo(); importlib.reload(tasks)


def test_line_card_exposes_run_status_for_auto_scroll(session, tmp_path):
    c = client(session, tmp_path)
    html = c.get("/fragments/line").text
    assert 'id="line-card"' in html and "data-run-status=" in html


def test_auto_scroll_script_respects_reduced_motion_and_user_scrolling(session, tmp_path):
    c = client(session, tmp_path)
    js = c.get("/static/app.js").text
    assert "runDone" in js and "data-run-now" in js
    assert "prefers-reduced-motion" in js  # instant jump instead of smooth scroll
    assert "wheel" in js and "touchstart" in js  # a visitor who scrolls themselves wins
    assert "preventScroll" in js  # focus moves to the results without a second jump
    assert 'id="documents"' in c.get("/").text and 'tabindex="-1"' in c.get("/").text
