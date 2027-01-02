"""Payment state machine: valid transitions, guards, refund."""
from __future__ import annotations

import datetime as dt

import pytest

from app.services import booking_service, payment_service


def _booking(db, sample):
    return booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)


def test_confirm_moves_pending_to_paid(db, sample):
    b = _booking(db, sample)
    p = payment_service.confirm_payment(db, b, "key-abc123")
    assert p.status == "paid"
    assert p.approved_at is not None
    assert b.status == "paid"


def test_refund_moves_paid_to_refunded(db, sample):
    b = _booking(db, sample)
    p = payment_service.confirm_payment(db, b, "key-abc123")
    payment_service.refund_payment(db, p)
    db.commit()
    assert p.status == "refunded"
    assert p.refunded_at is not None


def test_cannot_refund_pending(db, sample):
    b = _booking(db, sample)
    p = payment_service.get_or_create_payment(db, b, "key-pending")
    with pytest.raises(payment_service.InvalidTransition):
        payment_service.refund_payment(db, p)


def test_cannot_repay_refunded(db, sample):
    b = _booking(db, sample)
    p = payment_service.confirm_payment(db, b, "key-1")
    payment_service.refund_payment(db, p)
    db.commit()
    # A fresh idempotency key but the payment is already refunded -> no transition.
    result = payment_service.confirm_payment(db, b, "key-1")
    assert result.status == "refunded"


def test_cancel_booking_refunds_paid(db, sample):
    b = _booking(db, sample)
    payment_service.confirm_payment(db, b, "key-9")
    booking_service.cancel_booking(db, b)
    assert b.status == "refunded"
    assert b.payment.status == "refunded"


def test_cannot_pay_expired_booking(db, sample):
    b = _booking(db, sample)
    booking_service.expire_pending_bookings(db, now=b.created_at + dt.timedelta(days=1))
    with pytest.raises(payment_service.InvalidTransition):
        payment_service.confirm_payment(db, b, "key-late")
    assert b.status == "cancelled"
    assert b.payment is None
