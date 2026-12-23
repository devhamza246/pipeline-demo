from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from . import config

BASELINE = "0001"  # the schema create_all() made before Alembic
MIGRATION_LOCK = 72110883

_engine = None
_factory = None


def migrate(engine: Engine) -> None:
    """Upgrade to the newest schema. Every process calls this at start; the lock makes them take turns."""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("select pg_advisory_xact_lock(:k)"), {"k": MIGRATION_LOCK})
        cfg.attributes["connection"] = conn
        tables = inspect(conn).get_table_names()
        if "documents" in tables and "alembic_version" not in tables:
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")


def session_factory() -> sessionmaker:
    global _engine, _factory
    if _factory is None:
        url = config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
        _engine = create_engine(url, pool_pre_ping=True)
        migrate(_engine)
        _factory = sessionmaker(_engine)
    return _factory
