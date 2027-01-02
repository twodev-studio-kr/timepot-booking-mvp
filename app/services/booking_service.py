"""Booking logic with an atomic double-booking guard.

The guard has two layers working together:
  1. A short transaction that picks the lowest free seat for the slot.
  2. The partial unique index (slot_id, seat_no over active rows) that makes the
     insert fail if another transaction grabbed the same seat first.

When the insert fails with an IntegrityError we retry with the next free seat.
If every seat is taken the slot is full and we raise SlotFullError. Under heavy
concurrency for a capacity-1 slot this means exactly one request can win.
"""
from __future__ import annotations

import datetime as dt
import secrets
import string

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import PENDING_EXPIRE_MINUTES
from ..models import ACTIVE_BOOKING_STATUSES, Booking, Item, Slot

_CODE_ALPHABET = string.ascii_uppercase + string.digits


class BookingError(Exception):
    """Base class for booking failures."""


class SlotFullError(BookingError):
    """Raised when no seat is available for the slot."""


class AlreadyBookedError(BookingError):
    """Raised when the user already holds an active booking for the slot."""


def _new_code() -> str:
    return "TP" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


def active_booking_count(db: Session, slot_id: int) -> int:
    return db.scalar(
        select(func.count(Booking.id)).where(
            Booking.slot_id == slot_id,
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
    ) or 0


def seats_remaining(db: Session, slot: Slot) -> int:
    return max(0, slot.capacity - active_booking_count(db, slot.id))


def create_booking(db: Session, user_id: int, slot_id: int) -> Booking:
    """Create a pending booking for the user on the slot, atomically.

    Raises SlotFullError or AlreadyBookedError on conflict.
    """
    slot = db.get(Slot, slot_id)
    if slot is None:
        raise BookingError("존재하지 않는 시간대입니다")
    item = db.get(Item, slot.item_id)
    if item is None or not item.active:
        raise BookingError("예약할 수 없는 상품입니다")

    # One active booking per user per slot.
    existing = db.scalar(
        select(Booking).where(
            Booking.slot_id == slot_id,
            Booking.user_id == user_id,
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
    )
    if existing is not None:
        raise AlreadyBookedError("이미 예약한 시간대입니다")

    # Try each seat number until one commits or all are exhausted.
    for seat_no in range(1, slot.capacity + 1):
        taken = db.scalar(
            select(func.count(Booking.id)).where(
                Booking.slot_id == slot_id,
                Booking.seat_no == seat_no,
                Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            )
        )
        if taken:
            continue
        booking = Booking(
            code=_new_code(),
            user_id=user_id,
            item_id=item.id,
            slot_id=slot_id,
            seat_no=seat_no,
            status="pending",
            amount=item.price,
        )
        db.add(booking)
        try:
            db.commit()
        except IntegrityError:
            # Another transaction grabbed this seat first; roll back and retry.
            db.rollback()
            continue
        db.refresh(booking)
        return booking

    raise SlotFullError("해당 시간대는 마감되었습니다")


def cancel_booking(db: Session, booking: Booking) -> Booking:
    """Cancel a booking and free its seat. Refunds a paid booking."""
    from .payment_service import refund_payment

    if booking.status in ("cancelled", "refunded"):
        return booking
    if booking.status == "paid" and booking.payment is not None:
        refund_payment(db, booking.payment)
        booking.status = "refunded"
    else:
        booking.status = "cancelled"
    db.commit()
    db.refresh(booking)
    return booking


def expire_pending_bookings(
    db: Session, now: dt.datetime | None = None, expire_minutes: int = PENDING_EXPIRE_MINUTES
) -> int:
    """Cancel pending bookings created at least expire_minutes ago; return how many.

    A single conditional UPDATE, so a booking paid in the meantime is left alone.
    """
    now = now or dt.datetime.now()
    expired = db.scalars(
        update(Booking)
        .where(
            Booking.status == "pending",
            Booking.created_at <= now - dt.timedelta(minutes=expire_minutes),
        )
        .values(status="cancelled", updated_at=now)
        .returning(Booking.id)
    ).all()
    db.commit()
    return len(expired)
