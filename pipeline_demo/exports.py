from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import TextIO

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from .models import Document

FIELDS = ["url", "title", "published", "category", "summary", "entities", "labelled_by", "source", "first_seen"]


def _safe(value) -> str:
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def rows(session: Session, stmt=None) -> list[dict]:
    """Documents as plain dicts. `stmt` narrows which ones; the scraped body is never loaded or exported."""
    stmt = select(Document) if stmt is None else stmt
    docs = session.scalars(stmt.options(defer(Document.body)).order_by(Document.id)).all()
    return [{
        "url": d.url, "title": d.title, "published": d.published.isoformat() if d.published else None,
        "category": d.category, "summary": d.summary, "entities": d.entities or [],
        "labelled_by": d.labelled_by, "source": d.source, "first_seen": d.first_seen.isoformat(),
    } for d in docs]


def write_csv(data: list[dict], fh: TextIO) -> None:
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    w.writeheader()
    for r in data:
        w.writerow({k: _safe("; ".join(r[k]) if k == "entities" else r[k]) for k in FIELDS})


def export_all(session: Session, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = rows(session)
    with (out_dir / "documents.csv").open("w", newline="") as fh:
        write_csv(data, fh)
    (out_dir / "documents.json").write_text(json.dumps(data, indent=2))
    return len(data)
