"""Seed the database with realistic sample data.

Creates an admin, sample members with obviously fake names, bookable items,
time slots spanning a few weeks, and bookings backdated across the last ~30
days (mostly paid, some pending/cancelled/refunded) with matching payment
records. Run:  .venv/bin/python seed.py
"""
from __future__ import annotations

import datetime as dt
import random

from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models import Booking, Item, Payment, Slot, User

random.seed(42)  # reproducible sample data

MEMBERS = [
    ("김하늘", "haneul.kim@example.com"),
    ("이서준", "seojun.lee@example.com"),
    ("박지우", "jiwoo.park@example.com"),
    ("최민서", "minseo.choi@example.com"),
    ("정예은", "yeeun.jung@example.com"),
    ("강도현", "dohyun.kang@example.com"),
    ("윤수아", "sua.yoon@example.com"),
    ("임하준", "hajun.lim@example.com"),
    ("한지민", "jimin.han@example.com"),
    ("오서현", "seohyun.oh@example.com"),
    ("신우진", "woojin.shin@example.com"),
    ("권나윤", "nayoon.kwon@example.com"),
]

ITEMS = [
    ("빛 스튜디오 A룸", "촬영 스튜디오", "자연광이 드는 화이트 톤 촬영 공간", 40000, 60, "서울 성수", "📷", 1),
    ("사운드 연습실 1관", "음악 연습실", "방음 설비를 갖춘 밴드 합주실", 22000, 60, "서울 합정", "🎸", 1),
    ("도자기 원데이 클래스", "공예 클래스", "물레 성형부터 유약까지 하루 완성", 55000, 120, "서울 연남", "🏺", 8),
    ("바리스타 입문 클래스", "클래스", "핸드드립과 에스프레소 기초 과정", 48000, 90, "서울 용산", "☕", 6),
    ("요가 모닝 클래스", "운동 클래스", "하루를 여는 60분 빈야사 요가", 18000, 60, "서울 강남", "🧘", 10),
    ("공유 회의실 7인실", "모임 공간", "화상 장비를 갖춘 소규모 회의 공간", 15000, 60, "서울 역삼", "💼", 1),
    ("쿠킹 스튜디오", "요리 클래스", "제철 재료로 만드는 가정식 클래스", 52000, 120, "서울 망원", "🍳", 6),
    ("플라워 클래스", "공예 클래스", "계절 꽃으로 만드는 플라워 어레인지먼트", 45000, 90, "서울 서촌", "💐", 8),
]

SLOT_HOURS = [10, 11, 13, 14, 16, 18, 19]

# Shared boilerplate appended to each item's description.
ITEM_DESC_SUFFIX = (
    ".\n\n편안한 분위기에서 진행되며, 예약 시간 10분 전부터 입장 가능합니다. "
    "주차 공간이 마련되어 있습니다."
)


def main() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    # --- users -------------------------------------------------------------
    admin = User(
        email="admin@example.com",
        password_hash=hash_password("admin1234"),
        name="운영자",
        is_admin=True,
    )
    db.add(admin)
    members = []
    for name, email in MEMBERS:
        u = User(email=email, password_hash=hash_password("test1234"), name=name,
                 phone=f"010-{random.randint(1000,9999)}-{random.randint(1000,9999)}")
        members.append(u)
        db.add(u)
    db.commit()

    # --- items -------------------------------------------------------------
    items = []
    for name, cat, summary, price, dur, loc, emoji, _cap in ITEMS:
        it = Item(name=name, category=cat, summary=summary, description=summary + ITEM_DESC_SUFFIX,
                  price=price, duration_min=dur, location=loc, emoji=emoji, active=True)
        items.append(it)
        db.add(it)
    db.commit()

    # --- slots: today-14 .. today+21 --------------------------------------
    today = dt.date.today()
    cap_by_name = {row[0]: row[-1] for row in ITEMS}
    slots: list[Slot] = []
    for it in items:
        cap = cap_by_name[it.name]
        for offset in range(-14, 22):
            day = today + dt.timedelta(days=offset)
            # 3-5 slots per day
            hours = random.sample(SLOT_HOURS, k=random.randint(3, 5))
            for h in sorted(hours):
                start = dt.datetime.combine(day, dt.time(hour=h))
                s = Slot(item_id=it.id, start_at=start, capacity=cap)
                slots.append(s)
                db.add(s)
    db.commit()

    price_by_item = {i.id: i.price for i in items}

    # --- bookings backdated over last 30 days ------------------------------
    # Status distribution: mostly paid. Only active (paid/pending) bookings
    # occupy a seat, so cancelled/refunded free the slot again.
    active_count: dict[int, int] = {}      # active bookings per slot
    taken_pairs: set[tuple[int, int]] = set()  # (member_id, slot_id) active pairs

    def pick_status() -> str:
        r = random.random()
        if r < 0.70:
            return "paid"
        if r < 0.80:
            return "pending"
        if r < 0.90:
            return "cancelled"
        return "refunded"

    code_n = 1000
    created_bookings = 0
    attempts = 0
    target = 210
    while created_bookings < target and attempts < target * 8:
        attempts += 1
        member = random.choice(members)
        slot = random.choice(slots)
        cap = slot.capacity
        ac = active_count.get(slot.id, 0)
        status = pick_status()
        is_active = status in ("paid", "pending")

        if is_active:
            if ac >= cap:
                continue  # slot full for active bookings
            if (member.id, slot.id) in taken_pairs:
                continue  # one active booking per member per slot
            seat_no = ac + 1
            active_count[slot.id] = ac + 1
            taken_pairs.add((member.id, slot.id))
        else:
            # cancelled/refunded rows are excluded from the partial unique index.
            seat_no = cap + attempts  # harmless, never conflicts with active seats

        created_at = dt.datetime.combine(
            today - dt.timedelta(days=random.randint(0, 29)),
            dt.time(hour=random.randint(8, 21), minute=random.choice([5, 17, 23, 41, 52])),
        )
        now = dt.datetime.now()
        if created_at > now:
            created_at = now - dt.timedelta(hours=random.randint(1, 20))

        code_n += 1
        booking = Booking(
            code=f"TP{code_n:06d}",
            user_id=member.id,
            item_id=slot.item_id,
            slot_id=slot.id,
            seat_no=seat_no,
            status=status,
            amount=price_by_item[slot.item_id],
            created_at=created_at,
            updated_at=created_at,
        )
        db.add(booking)
        db.flush()  # assign id

        if status in ("paid", "refunded"):
            db.add(Payment(
                booking_id=booking.id,
                idempotency_key=f"seed-{booking.code}",
                status="paid" if status == "paid" else "refunded",
                amount=booking.amount,
                method="test_card",
                approved_at=created_at + dt.timedelta(minutes=1),
                refunded_at=(created_at + dt.timedelta(days=1)) if status == "refunded" else None,
            ))

        created_bookings += 1

    db.commit()

    # --- summary -----------------------------------------------------------
    from sqlalchemy import func, select

    n_users = db.scalar(select(func.count(User.id)))
    n_items = db.scalar(select(func.count(Item.id)))
    n_slots = db.scalar(select(func.count(Slot.id)))
    n_book = db.scalar(select(func.count(Booking.id)))
    n_paid = db.scalar(select(func.count(Booking.id)).where(Booking.status == "paid"))
    n_pending = db.scalar(select(func.count(Booking.id)).where(Booking.status == "pending"))
    n_cancel = db.scalar(select(func.count(Booking.id)).where(Booking.status == "cancelled"))
    n_refund = db.scalar(select(func.count(Booking.id)).where(Booking.status == "refunded"))
    revenue = db.scalar(select(func.coalesce(func.sum(Booking.amount), 0)).where(Booking.status == "paid"))
    db.close()

    print("seed complete")
    print(f"  users            : {n_users}  (admin 1 + members {n_users - 1})")
    print(f"  items            : {n_items}")
    print(f"  slots            : {n_slots}")
    print(f"  bookings         : {n_book}")
    print(f"    paid           : {n_paid}")
    print(f"    pending        : {n_pending}")
    print(f"    cancelled      : {n_cancel}")
    print(f"    refunded       : {n_refund}")
    print(f"  realized revenue : {revenue:,} KRW")
    print("  admin login      : admin@example.com / admin1234")
    print("  member login     : haneul.kim@example.com / test1234")


if __name__ == "__main__":
    main()
