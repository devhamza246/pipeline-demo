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
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as s:
        yield s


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
