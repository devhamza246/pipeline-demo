from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from jinja2 import Environment, select_autoescape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .exports import rows, write_csv
from .models import Document, Run

STEP_ORDER = ("discover", "fetch", "parse", "clean", "enrich", "store", "export")

env = Environment(autoescape=select_autoescape(default=True))
PAGE = env.from_string(Path(__file__).with_name("dashboard.html").read_text())


def _default_trigger() -> None:
    try:
        from .tasks import run_manual
        run_manual.delay()
    except Exception:  # no broker: run in a thread so the demo still works
        from .runner import run_once
        threading.Thread(target=run_once, args=("manual",), daemon=True).start()


def create_app(get_session: Callable[[], Session], export_dir: Path,
               trigger: Callable[[], None] = _default_trigger, cooldown: float = 300.0,
               clock: Callable[[], float] = time.monotonic) -> FastAPI:
    app = FastAPI(title="pipeline-demo")
    last_trigger: list[float] = []  # public button: at most one run per cooldown window

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def dashboard(category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100),
                  msg: str | None = Query(None, max_length=20)):
        s = get_session()
        try:
            counts = dict(s.execute(select(Document.category, func.count()).group_by(Document.category)).all())
            stmt = select(Document).order_by(Document.id.desc()).limit(200)
            if category:
                stmt = stmt.where(Document.category == category)
            if q:
                stmt = stmt.where(Document.title.ilike(f"%{q}%"))
            docs = s.scalars(stmt).all()
            runs = s.scalars(select(Run).order_by(Run.id.desc()).limit(10)).all()
            return PAGE.render(counts=counts, total=sum(counts.values()), docs=docs, runs=runs,
                               latest=runs[0] if runs else None, category=category or "", q=q or "", cooldown=(msg == "cooldown"))
        finally:
            s.close()

    @app.post("/run")
    def run_now():
        now = clock()
        if last_trigger and now - last_trigger[0] < cooldown:
            return RedirectResponse("/?msg=cooldown", status_code=303)
        last_trigger[:] = [now]
        trigger()
        return RedirectResponse("/", status_code=303)

    @app.get("/export/documents.csv")
    def export_csv():
        s = get_session()
        try:
            import io, csv
            from .exports import FIELDS, _safe
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=FIELDS)
            w.writeheader()
            for r in rows(s):
                w.writerow({k: _safe("; ".join(r[k]) if k == "entities" else r[k]) for k in FIELDS})
            return Response(buf.getvalue(), media_type="text/csv",
                            headers={"Content-Disposition": "attachment; filename=documents.csv"})
        finally:
            s.close()

    @app.get("/export/documents.json")
    def export_json():
        s = get_session()
        try:
            return JSONResponse(rows(s))
        finally:
            s.close()

    return app


def build_app() -> FastAPI:
    from . import config
    from .db import session_factory
    return create_app(session_factory(), config.EXPORT_DIR, cooldown=config.RUN_COOLDOWN_SECONDS)
