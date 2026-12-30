"""Concurrency guard: many requests for one slot, exactly one wins.

This is the core correctness test for the booking engine. We fire N threads,
each a different member, all trying to book the same capacity-1 slot at once.
The partial unique index + per-attempt transaction must let exactly one commit.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.auth import hash_password
from app.models import ACTIVE_BOOKING_STATUSES, Booking, User
from app.services import booking_service


def test_single_slot_exactly_one_winner(Session, sample):
    slot_id = sample["slot1"].id  # capacity 1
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

    def worker(uid: int) -> str:
        s = Session()
        try:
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
        .count()
    )
    s.close()

    print(
        f"\n[concurrency] threads={n} success={successes} "
        f"rejected={results.count('full') + results.count('rejected')} "
        f"active_bookings_in_db={active}"
    )

    assert successes == 1, f"expected exactly 1 winner, got {successes}: {results}"
    assert active == 1, f"expected exactly 1 active booking in DB, got {active}"
