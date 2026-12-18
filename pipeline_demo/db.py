from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from . import config
from .models import Base

_engine = None
_factory = None


def session_factory() -> sessionmaker:
    global _engine, _factory
    if _factory is None:
        url = config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
        _engine = create_engine(url, pool_pre_ping=True)
        Base.metadata.create_all(_engine)
        _factory = sessionmaker(_engine)
    return _factory
