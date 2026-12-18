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
    assert "discover" in html and "node ok" in html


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
