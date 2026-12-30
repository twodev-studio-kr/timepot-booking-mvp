"""Pytest fixtures: an isolated temp-file SQLite database per test."""
from __future__ import annotations

import datetime as dt
import os
import tempfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import hash_password
from app.database import Base
from app.models import Item, Slot, User


@pytest.fixture()
def engine():
    """A fresh temp-file SQLite engine (file so threads share one database)."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    eng = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()
    os.remove(path)


@pytest.fixture()
def Session(engine):
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@pytest.fixture()
def db(Session):
    s = Session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def sample(db):
    """A user, an admin, an item, and a capacity-1 slot + a capacity-3 slot."""
    user = User(email="u1@example.com", password_hash=hash_password("pw123456"), name="테스터")
    item = Item(name="테스트 스튜디오", category="스튜디오", price=30000, duration_min=60, location="서울")
    db.add_all([user, item])
    db.commit()
    start = dt.datetime.now() + dt.timedelta(days=1)
    slot1 = Slot(item_id=item.id, start_at=start, capacity=1)
    slot3 = Slot(item_id=item.id, start_at=start + dt.timedelta(hours=1), capacity=3)
    db.add_all([slot1, slot3])
    db.commit()
    return {"user": user, "item": item, "slot1": slot1, "slot3": slot3}
