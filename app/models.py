"""ORM models.

Booking integrity: a slot has a capacity (number of seats). Each active booking
holds one seat_no in 1..capacity. A *partial* unique index on
(slot_id, seat_no) that only covers active rows (pending/paid) is what makes
double booking impossible at the database level: two concurrent transactions
that try to grab the same seat cannot both commit. Cancelled/refunded rows drop
out of the index, which frees the seat for a later booking.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# Status vocabularies -------------------------------------------------------
ACTIVE_BOOKING_STATUSES = ("pending", "paid")
BOOKING_STATUSES = ("pending", "paid", "cancelled", "refunded")
PAYMENT_STATUSES = ("pending", "paid", "cancelled", "refunded")

# Predicate of the partial unique index, shared by both database dialects.
_ACTIVE_SEAT_WHERE = text("status IN ('pending','paid')")


def _now() -> dt.datetime:
    return dt.datetime.now()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, nullable=False)

    bookings: Mapped[list[Booking]] = relationship(back_populates="user")


class Item(Base):
    """A bookable studio space or class."""

    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    summary: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)  # per slot, in KRW
    duration_min: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    location: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    emoji: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, nullable=False)

    slots: Mapped[list[Slot]] = relationship(back_populates="item", cascade="all, delete-orphan")


class Slot(Base):
    """A single bookable time window for an item."""

    __tablename__ = "slots"
    __table_args__ = (UniqueConstraint("item_id", "start_at", name="uq_slot_item_start"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False, index=True)
    start_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, index=True)
    capacity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, nullable=False)

    item: Mapped[Item] = relationship(back_populates="slots")
    bookings: Mapped[list[Booking]] = relationship(back_populates="slot")


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        # Partial unique index: only active bookings reserve a seat. This is the
        # hard guard against double booking the same slot/seat.
        Index(
            "uq_active_seat",
            "slot_id",
            "seat_no",
            unique=True,
            sqlite_where=_ACTIVE_SEAT_WHERE,
            postgresql_where=_ACTIVE_SEAT_WHERE,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False, index=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"), nullable=False, index=True)
    seat_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now, nullable=False)

    user: Mapped[User] = relationship(back_populates="bookings")
    item: Mapped[Item] = relationship()
    slot: Mapped[Slot] = relationship(back_populates="bookings")
    payment: Mapped[Payment] = relationship(back_populates="booking", uselist=False)


class Payment(Base):
    """Simulated payment record. No real payment provider is involved."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), unique=True, nullable=False)
    # Idempotency key makes payment confirmation safe to retry.
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(30), default="test_card", nullable=False)
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    refunded_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_now, nullable=False)

    booking: Mapped[Booking] = relationship(back_populates="payment")
