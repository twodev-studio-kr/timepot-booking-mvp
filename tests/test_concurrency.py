"""Concurrency guard: many requests for one slot, exactly `capacity` win.

This is the core correctness test for the booking engine. We fire N threads,
each a different member, all trying to book the same slot at once. The partial
unique index + per-attempt transaction must let exactly `capacity` commit.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.auth import hash_password
from app.models import ACTIVE_BOOKING_STATUSES, Booking, User
from app.services import booking_service


@pytest.mark.parametrize(("slot_key", "capacity"), [("slot1", 1), ("slot3", 3)])
def test_concurrent_booking_fills_exactly_capacity(Session, sample, slot_key, capacity):
    slot_id = sample[slot_key].id
    n = 30

    # Pre-create N distinct members so each thread books as a different user.
    s0 = Session()
    user_ids = []
    for i in range(n):
        u = User(email=f"rush{i}@example.com", password_hash=hash_password("pw123456"), name=f"러시{i}")
        s0.add(u)
        s0.commit()
        user_ids.append(u.id)
    s0.close()

    barrier = Barrier(n)

    def worker(uid: int) -> str:
        s = Session()
        try:
            # Connect first, then start together so the attempts really overlap.
            s.connection()
            barrier.wait(timeout=30)
            booking_service.create_booking(s, uid, slot_id)
            return "success"
        except booking_service.SlotFullError:
            return "full"
        except booking_service.BookingError:
            return "rejected"
        except Exception as exc:  # noqa: BLE001  (surface any lock errors)
            return f"err:{type(exc).__name__}"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=n) as ex:
        results = list(ex.map(worker, user_ids))

    successes = results.count("success")

    # Verify at the database level, not just by counting return values.
    s = Session()
    active = (
        s.query(Booking)
        .filter(Booking.slot_id == slot_id, Booking.status.in_(ACTIVE_BOOKING_STATUSES))
        .all()
    )
    seats = sorted(b.seat_no for b in active)
    dialect = s.get_bind().dialect.name
    s.close()

    print(
        f"\n[concurrency] db={dialect} capacity={capacity} threads={n} success={successes} "
        f"rejected={results.count('full') + results.count('rejected')} "
        f"active_bookings_in_db={len(active)}"
    )

    assert successes == capacity, f"expected exactly {capacity} winner(s), got {successes}: {results}"
    assert seats == list(range(1, capacity + 1)), f"unexpected active seats in DB: {seats}"
