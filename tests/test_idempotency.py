"""Payment confirmation must be idempotent (safe to retry)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.models import Payment
from app.services import booking_service, payment_service


def test_repeated_confirm_same_key_charges_once(db, sample):
    b = booking_service.create_booking(db, sample["user"].id, sample["slot1"].id)
    key = "idem-key-001"

    p1 = payment_service.confirm_payment(db, b, key)
    p2 = payment_service.confirm_payment(db, b, key)
    p3 = payment_service.confirm_payment(db, b, key)

    # Same payment row every time, still exactly one, still a single 'paid'.
    assert p1.id == p2.id == p3.id
    assert p1.status == "paid"
    n = db.query(Payment).filter(Payment.booking_id == b.id).count()
    assert n == 1


def test_concurrent_confirm_same_key_single_payment(Session, sample):
    """Many parallel confirmations with the same key create exactly one paid payment."""
    # Create the booking first in its own session.
    s0 = Session()
    b = booking_service.create_booking(s0, sample["user"].id, sample["slot1"].id)
    code = b.code
    s0.close()

    key = "idem-concurrent-xyz"
    n_threads = 20

    def worker(_):
        s = Session()
        try:
            from app.models import Booking
            booking = s.query(Booking).filter(Booking.code == code).one()
            p = payment_service.confirm_payment(s, booking, key)
            return p.status
        except Exception as exc:  # noqa: BLE001
            return f"err:{type(exc).__name__}"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=n_threads) as ex:
        results = list(ex.map(worker, range(n_threads)))

    s = Session()
    payments = s.query(Payment).all()
    paid = [p for p in payments if p.status == "paid"]
    s.close()

    # Exactly one payment row exists and it is paid, regardless of retries.
    assert len(payments) == 1
    assert len(paid) == 1
    assert all(r == "paid" or r.startswith("err:") for r in results)
