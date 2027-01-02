"""Booking rules: creation, capacity, cancellation frees the seat."""
from __future__ import annotations

import datetime as dt

import pytest

from app.auth import hash_password
from app.models import ACTIVE_BOOKING_STATUSES, Booking, User
from app.services import booking_service, payment_service


def _count_active(db, slot_id):
    return (
        db.query(Booking)
        .filter(Booking.slot_id == slot_id, Booking.status.in_(ACTIVE_BOOKING_STATUSES))
        .count()
    )


def test_create_booking_pending(db, sample):
    b = booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    assert b.status == "pending"
    assert b.seat_no == 1
    assert b.amount == sample["item"].price
    assert b.code.startswith("TP")


def test_same_user_cannot_double_book_slot(db, sample):
    booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    with pytest.raises(booking_service.AlreadyBookedError):
        booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)


def test_capacity_one_slot_fills(db, sample):
    u2 = User(email="u2@example.com", password_hash=hash_password("pw123456"), name="사용자2")
    db.add(u2)
    db.commit()
    booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    with pytest.raises(booking_service.SlotFullError):
        booking_service.create_booking(db, u2.id, sample["slot1"].id)


def test_capacity_three_allows_three(db, sample):
    for i in range(3):
        u = User(email=f"m{i}@example.com", password_hash=hash_password("pw123456"), name=f"회원{i}")
        db.add(u)
        db.commit()
        booking_service.create_booking(db, u.id, sample["slot3"].id)
    assert _count_active(db, sample["slot3"].id) == 3
    u = User(email="over@example.com", password_hash=hash_password("pw123456"), name="초과")
    db.add(u)
    db.commit()
    with pytest.raises(booking_service.SlotFullError):
        booking_service.create_booking(db, u.id, sample["slot3"].id)


def test_cancel_frees_seat(db, sample):
    b = booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    booking_service.cancel_booking(db, b)
    assert b.status == "cancelled"
    assert _count_active(db, sample["slot1"].id) == 0
    # Seat is free again for a new member.
    u2 = User(email="u2@example.com", password_hash=hash_password("pw123456"), name="사용자2")
    db.add(u2)
    db.commit()
    b2 = booking_service.create_booking(db, u2.id, sample["slot1"].id)
    assert b2.status == "pending"


def test_pending_booking_expires_only_after_limit(db, sample):
    b = booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    limit = b.created_at + dt.timedelta(minutes=10)

    before = limit - dt.timedelta(seconds=1)
    assert booking_service.expire_pending_bookings(db, now=before, expire_minutes=10) == 0
    assert b.status == "pending"
    assert booking_service.seats_remaining(db, sample["slot1"]) == 0

    assert booking_service.expire_pending_bookings(db, now=limit, expire_minutes=10) == 1
    assert b.status == "cancelled"
    assert b.updated_at == limit
    assert booking_service.seats_remaining(db, sample["slot1"]) == 1
    # Already expired: running again changes nothing.
    assert booking_service.expire_pending_bookings(db, now=limit, expire_minutes=10) == 0


def test_expiry_leaves_paid_booking(db, sample):
    b = booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    payment_service.confirm_payment(db, b, "key-paid")
    later = b.created_at + dt.timedelta(days=1)
    assert booking_service.expire_pending_bookings(db, now=later) == 0
    assert b.status == "paid"
