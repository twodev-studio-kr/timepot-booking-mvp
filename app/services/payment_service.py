"""Simulated payment with a state machine and idempotent confirmation.

This is a TEST payment module built inside the app. There is no real payment
provider, no card network, no external call. It exists to demonstrate a correct
payment lifecycle:

    pending ──confirm──▶ paid ──refund──▶ refunded
       │
       └──cancel──▶ cancelled

Confirmation is idempotent: calling confirm twice with the same idempotency key
returns the same payment and never charges or transitions twice.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import PAYMENT_APPROVAL_RATE
from ..models import Booking, Payment

# Allowed transitions for the payment state machine.
_TRANSITIONS = {
    "pending": {"paid", "cancelled"},
    "paid": {"refunded"},
    "cancelled": set(),
    "refunded": set(),
}


class PaymentError(Exception):
    """Base class for payment failures."""


class InvalidTransition(PaymentError):
    """Raised when an illegal state change is attempted."""


class PaymentDeclined(PaymentError):
    """Raised when the test module declines the payment."""


def _check_transition(current: str, target: str) -> None:
    if target not in _TRANSITIONS.get(current, set()):
        raise InvalidTransition(f"{current} → {target} 전이는 허용되지 않습니다")


def get_or_create_payment(db: Session, booking: Booking, idempotency_key: str) -> Payment:
    """Return the payment for the booking, creating a pending one if needed.

    The idempotency key is stored on first creation and reused on retries.
    """
    if booking.payment is not None:
        return booking.payment
    payment = Payment(
        booking_id=booking.id,
        idempotency_key=idempotency_key,
        status="pending",
        amount=booking.amount,
        method="test_card",
    )
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent create for the same booking/key: load the winner.
        db.rollback()
        return db.scalar(select(Payment).where(Payment.booking_id == booking.id))
    db.refresh(payment)
    return payment


def confirm_payment(db: Session, booking: Booking, idempotency_key: str) -> Payment:
    """Confirm (approve) the payment for a booking. Idempotent.

    If a payment with this idempotency key is already paid, it is returned as-is
    without any second transition — safe to retry on network/timeout.
    """
    # Idempotent fast path: same key already processed.
    existing = db.scalar(select(Payment).where(Payment.idempotency_key == idempotency_key))
    if existing is not None and existing.status in ("paid", "refunded"):
        return existing

    # A cancelled (e.g. expired) booking has released its seat and must not be paid.
    if booking.status != "paid":
        _check_transition(booking.status, "paid")

    payment = get_or_create_payment(db, booking, idempotency_key)

    if payment.status == "paid":
        return payment
    _check_transition(payment.status, "paid")

    # Test approval logic (no external provider). Deterministic in demo mode.
    import random

    if random.random() > PAYMENT_APPROVAL_RATE:
        raise PaymentDeclined("테스트 결제 모듈에서 승인이 거절되었습니다")

    payment.status = "paid"
    payment.approved_at = dt.datetime.now()
    booking.status = "paid"
    db.commit()
    db.refresh(payment)
    return payment


def refund_payment(db: Session, payment: Payment) -> Payment:
    """Refund a paid payment."""
    if payment.status == "refunded":
        return payment
    _check_transition(payment.status, "refunded")
    payment.status = "refunded"
    payment.refunded_at = dt.datetime.now()
    db.flush()
    return payment


def cancel_payment(db: Session, payment: Payment) -> Payment:
    """Cancel a still-pending payment."""
    if payment.status == "cancelled":
        return payment
    _check_transition(payment.status, "cancelled")
    payment.status = "cancelled"
    db.flush()
    return payment
