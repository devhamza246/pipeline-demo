from __future__ import annotations

import csv
import io
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import config
from .exports import FIELDS, _safe, rows
from .models import Document, Run, utcnow
from .sources import SOURCES

HERE = Path(__file__).parent
STEP_ORDER = ("discover", "fetch", "parse", "clean", "enrich", "store", "export")

# Plain-language explanation of each station, shown in its panel. zone = line colour on the map.
STEP_INFO = {
    "discover": ("collect", "Reads the source's listing page and collects the links to follow."),
    "fetch": ("collect", "Downloads each page politely: robots.txt first, 2 s between requests, honest User-Agent."),
    "parse": ("shape", "Pulls title, date and body text out of the HTML with the source's CSS selectors."),
    "clean": ("shape", "Normalises whitespace, hashes the text and drops duplicates."),
    "enrich": ("enrich", "Labels each new document with a category, a summary and entities (Claude, or a keyword stub)."),
    "store": ("deliver", "Upserts documents into Postgres by URL. Unchanged ones are skipped."),
    "export": ("deliver", "Writes documents.csv and documents.json, the files the download buttons serve."),
}
ZONE_NAMES = {"collect": "Collect", "shape": "Shape", "enrich": "Enrich", "deliver": "Deliver"}
PAGE_SIZE = 10
RUN_TIMEOUT_S = 90  # after Run now: how long to wait for a worker before saying so

env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(default=True))


def _ago(dt: datetime | None) -> str:
    if not dt:
        return ""
    s = int((utcnow() - dt).total_seconds())
    if s < 45:
        return "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "min")):
        if s >= size:
            n = s // size
            return f"{n} {unit}{'s' if n > 1 and unit != 'min' else ''} ago"
    return "just now"


env.filters["ago"] = _ago
env.filters["safe_url"] = lambda u: u if urlsplit(u or "").scheme in ("http", "https") else ""


def _default_trigger() -> None:
    try:
        from .tasks import run_manual
        run_manual.delay()
    except Exception:  # no broker: run in a thread so the demo still works
        from .runner import run_once
        threading.Thread(target=run_once, args=("manual",), daemon=True).start()


def stations_for(run: Run | None) -> list[dict]:
    """All seven stations with a display status. Steps are committed as they finish, so the
    first unrecorded step of a running run is the one executing now."""
    recorded = {s.name: s for s in run.steps} if run else {}
    out, prev_ok, running_marked = [], False, False
    for i, name in enumerate(STEP_ORDER):
        zone, blurb = STEP_INFO[name]
        step = recorded.get(name)
        if step:
            status = step.status  # ok | error | skipped
        elif run and run.status == "running" and not running_marked:
            status, running_marked = "running", True
        elif run and run.status != "running":
            status = "skipped"
        else:
            status = "queued"
        out.append(dict(name=name, n=i + 1, zone=zone, zone_name=ZONE_NAMES[zone], blurb=blurb, status=status,
                        step=step, linked=prev_ok))
        prev_ok = status == "ok"
    for cur, nxt in zip(out, out[1:]):  # `linked` = track into a station is complete; mobile draws the track out of it
        cur["linked_out"] = nxt["linked"]
    out[-1]["linked_out"] = False
    return out


def _filters(stmt, q: str | None):
    if q:
        stmt = stmt.where(or_(Document.title.icontains(q, autoescape=True), Document.summary.icontains(q, autoescape=True)))
    return stmt


def create_app(get_session: Callable[[], Session], export_dir: Path,
               trigger: Callable[[], None] = _default_trigger, cooldown: float = 300.0,
               clock: Callable[[], float] = time.monotonic) -> FastAPI:
    app = FastAPI(title="pipeline-demo", docs_url=None, redoc_url=None, openapi_url=None)
    last_trigger: list[float] = []  # public button: at most one run per cooldown window
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; "
            "connect-src 'self' https://cloudflareinsights.com; img-src 'self' data:; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    def cooldown_left() -> float:
        return max(0.0, cooldown - (clock() - last_trigger[0])) if last_trigger else 0.0

    def cooldown_text(left: float) -> str:
        return f"{max(1, round(left / 60))} min"

    def base_ctx() -> dict:
        mins = max(1, round(cooldown / 60))
        return dict(cooldown_label=f"{mins} minute{'s' if mins != 1 else ''}", schedule_hours=config.SCHEDULE_HOURS,
                    source_host=urlsplit(SOURCES[config.SOURCE].base_url).netloc if config.SOURCE in SOURCES else "")

    def line_ctx(s: Session, run_id: int | None, after: int | None, since: float | None, poll: bool) -> dict:
        latest = s.scalars(select(Run).order_by(Run.id.desc()).limit(1)).first()
        run, waiting, timed_out, viewing_old = latest, False, False, False
        if after is not None and (latest is None or latest.id <= after):  # Run now pressed, worker not started yet
            run, waiting = None, True
            if since is not None and time.time() - since > RUN_TIMEOUT_S:
                run, waiting, timed_out = latest, False, True
        elif run_id is not None and latest and run_id != latest.id:
            picked = s.get(Run, run_id)
            if picked:
                run, viewing_old = picked, True
        st = stations_for(run)
        active = waiting or (run is not None and run.status == "running" and not viewing_old)
        current = next((x["name"] for x in st if x["status"] == "running"), None)
        if run is None and not waiting:
            summary = "No runs yet."
        elif waiting:
            summary = "Run queued. Waiting for a worker."
        else:
            summary = f"Run #{run.id} {run.status}" + (f", now at {current}" if current else "") + "."
        history = s.scalars(select(Run).order_by(Run.id.desc()).limit(10)).all()
        return dict(run=run, stations=st, waiting=waiting, timed_out=timed_out, viewing_old=viewing_old,
                    polling=active, poll_url=(f"/fragments/line?poll=1&after={after}&since={since}"
                                              if waiting and after is not None else "/fragments/line?poll=1"),
                    poll_every="1500ms" if waiting else "2s", latest=latest, history=history, summary=summary,
                    **base_ctx())

    def render_line(s: Session, run_id=None, after=None, since=None, poll=False, notice: str = "") -> HTMLResponse:
        ctx = line_ctx(s, run_id, after, since, poll)
        resp = HTMLResponse(env.get_template("_line.html").render(notice=notice, **ctx))
        run = ctx["run"]
        if poll and run is not None and run.status != "running" and not ctx["viewing_old"]:
            resp.headers["HX-Trigger"] = "runDone"  # tells documents/KPIs to refresh
        return resp

    def docs_ctx(s: Session, category: str | None, q: str | None, limit: int = PAGE_SIZE) -> dict:
        counts = dict(s.execute(_filters(select(Document.category, func.count()), q).group_by(Document.category)).all())
        stmt = _filters(select(Document), q)
        if category:
            stmt = stmt.where(Document.category == category)
        matched = s.scalar(select(func.count()).select_from(stmt.subquery()))
        docs = s.scalars(stmt.order_by(Document.id.desc()).limit(limit)).all()
        grand_total = s.scalar(select(func.count()).select_from(Document))
        return dict(counts=counts, total=sum(counts.values()), docs=docs, matched=matched, grand_total=grand_total,
                    category=category or "", q=q or "", limit=limit, next_limit=min(limit + PAGE_SIZE, 200))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(HERE / "static" / "favicon.ico", media_type="image/x-icon",
                            headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/", response_class=HTMLResponse)
    def dashboard(category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100),
                  msg: str | None = Query(None, max_length=20)):
        s = get_session()
        try:
            line = line_ctx(s, None, None, None, False)
            docs = docs_ctx(s, category, q)
            run_count = s.scalar(select(func.count()).select_from(Run))
            enrich = next((st["step"] for st in line["stations"] if st["name"] == "enrich" and st["step"]), None)
            mode = "claude" if enrich and "mode=claude" in (enrich.log or "") else (
                "stub" if enrich else ("claude" if config.ANTHROPIC_API_KEY else "stub"))
            left = cooldown_left()
            notice = (f"A run was started recently. This public demo allows one run per {line['cooldown_label']}; "
                      f"the next one is free in about {cooldown_text(left or cooldown)}.") if msg == "cooldown" else ""
            return env.get_template("dashboard.html").render(
                **line, **docs, run_count=run_count, mode=mode, notice=notice, cooldown_left=left,
                step_info=STEP_INFO, zone_names=ZONE_NAMES)
        finally:
            s.close()

    @app.get("/fragments/line", response_class=HTMLResponse)
    def line_fragment(run: int | None = None, after: int | None = None, since: float | None = None,
                      poll: int = 0):
        s = get_session()
        try:
            return render_line(s, run, after, since, bool(poll))
        finally:
            s.close()

    @app.get("/fragments/documents", response_class=HTMLResponse)
    def documents_fragment(category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100),
                           limit: int = Query(PAGE_SIZE, ge=1, le=200)):
        s = get_session()
        try:
            return HTMLResponse(env.get_template("_documents.html").render(**docs_ctx(s, category, q, limit)))
        finally:
            s.close()

    @app.post("/run")
    def run_now(request: Request):
        htmx = request.headers.get("HX-Request") == "true"
        now = clock()
        if last_trigger and now - last_trigger[0] < cooldown:
            if not htmx:
                return RedirectResponse("/?msg=cooldown", status_code=303)
            s = get_session()
            try:
                msg = (f"A run was started recently. This public demo allows one run per "
                       f"{base_ctx()['cooldown_label']}; the next one is free in about {cooldown_text(cooldown_left())}.")
                return render_line(s, notice=msg)
            finally:
                s.close()
        last_trigger[:] = [now]
        trigger()
        if not htmx:
            return RedirectResponse("/", status_code=303)
        s = get_session()
        try:
            latest = s.scalars(select(Run).order_by(Run.id.desc()).limit(1)).first()
            return render_line(s, after=latest.id if latest else 0, since=time.time(), poll=False,
                               notice="Run started. Stations light up as each step finishes.")
        finally:
            s.close()

    def export_rows(category: str | None, q: str | None) -> list[dict]:
        s = get_session()
        try:
            data = rows(s)
        finally:
            s.close()
        if category:
            data = [r for r in data if r["category"] == category]
        if q:
            ql = q.lower()
            data = [r for r in data if ql in r["title"].lower() or ql in (r["summary"] or "").lower()]
        return data

    @app.get("/export/documents.csv")
    def export_csv(category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100)):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=FIELDS)
        w.writeheader()
        for r in export_rows(category, q):
            w.writerow({k: _safe("; ".join(r[k]) if k == "entities" else r[k]) for k in FIELDS})
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=documents.csv"})

    @app.get("/export/documents.json")
    def export_json(category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100)):
        return JSONResponse(export_rows(category, q))

    return app


def build_app() -> FastAPI:
    from .db import session_factory
    return create_app(session_factory(), config.EXPORT_DIR, cooldown=config.RUN_COOLDOWN_SECONDS)
