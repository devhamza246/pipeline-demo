import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from pipeline_demo.models import Base
from pipeline_demo.sources import Source

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def session():
    """SQLite by default; set TEST_DATABASE_URL to a throwaway Postgres (CI does) to test against the real thing."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        engine = create_engine(url)
        Base.metadata.drop_all(engine)
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def source():
    return Source(
        name="fixture",
        base_url="https://example.test",
        listing_url="https://example.test/list",
        item_selector="li.item a",
        title_selector="article h1",
        date_selector="article time",
        body_selector="div.body",
    )


def page(name: str) -> str:
    return (FIX / name).read_text()
