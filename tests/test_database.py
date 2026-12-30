"""Database selection and the partial unique index on each dialect."""
from __future__ import annotations

import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex

from app.config import normalize_database_url
from app.models import Booking


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@db/timepot", "postgresql+psycopg://u:p@db/timepot"),
        ("postgresql://u:p@db/timepot", "postgresql+psycopg://u:p@db/timepot"),
        ("postgresql+psycopg://u:p@db/timepot", "postgresql+psycopg://u:p@db/timepot"),
        ("sqlite:///timepot.db", "sqlite:///timepot.db"),
    ],
)
def test_normalize_database_url(url, expected):
    assert normalize_database_url(url) == expected


@pytest.mark.parametrize("dialect", [sqlite.dialect(), postgresql.dialect()], ids=["sqlite", "postgresql"])
def test_active_seat_index_is_partial(dialect):
    index = next(i for i in Booking.__table__.indexes if i.name == "uq_active_seat")
    ddl = str(CreateIndex(index).compile(dialect=dialect))
    assert "UNIQUE" in ddl
    assert ddl.endswith("WHERE status IN ('pending','paid')")


def test_index_rejects_only_active_duplicates(db, sample):
    """Bypass the service checks so that only the index can reject the row."""

    def add(code: str, status: str) -> None:
        db.add(Booking(code=code, user_id=user_id, item_id=item_id, slot_id=slot_id, seat_no=1,
                       status=status, amount=30000))
        db.commit()

    user_id, item_id, slot_id = sample["user"].id, sample["item"].id, sample["slot1"].id
    add("TP1", "cancelled")
    add("TP2", "refunded")
    add("TP3", "paid")
    with pytest.raises(IntegrityError):
        add("TP4", "pending")
