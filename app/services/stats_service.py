"""Aggregate statistics for the admin dashboard and API."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Booking, User

# Statuses that count as realized revenue.
PAID_STATUSES = ("paid",)


def _day(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%d")


def revenue_by_day(db: Session, days: int = 30) -> list[dict]:
    """Return a list of {date, bookings, revenue} for the last `days` days."""
    today = dt.date.today()
    start = today - dt.timedelta(days=days - 1)
    rows = db.execute(
        select(Booking.created_at, Booking.amount, Booking.status).where(
            Booking.created_at >= dt.datetime.combine(start, dt.time.min)
        )
    ).all()

    buckets: dict[str, dict] = {}
    for i in range(days):
        d = start + dt.timedelta(days=i)
        buckets[d.strftime("%Y-%m-%d")] = {"date": d.strftime("%Y-%m-%d"), "bookings": 0, "revenue": 0}

    for created_at, amount, status in rows:
        key = _day(created_at)
        if key not in buckets:
            continue
        buckets[key]["bookings"] += 1
        if status in PAID_STATUSES:
            buckets[key]["revenue"] += int(amount)
    return list(buckets.values())


def dashboard_stats(db: Session, days: int = 30) -> dict:
    today = dt.date.today()
    start = dt.datetime.combine(today, dt.time.min)
    end = start + dt.timedelta(days=1)

    today_bookings = db.scalar(
        select(func.count(Booking.id)).where(Booking.created_at >= start, Booking.created_at < end)
    ) or 0
    today_revenue = db.scalar(
        select(func.coalesce(func.sum(Booking.amount), 0)).where(
            Booking.created_at >= start, Booking.created_at < end, Booking.status.in_(PAID_STATUSES)
        )
    ) or 0
    total_bookings = db.scalar(select(func.count(Booking.id))) or 0
    total_revenue = db.scalar(
        select(func.coalesce(func.sum(Booking.amount), 0)).where(Booking.status.in_(PAID_STATUSES))
    ) or 0
    active_members = db.scalar(select(func.count(User.id)).where(User.is_admin == False)) or 0  # noqa: E712

    return {
        "today_bookings": int(today_bookings),
        "today_revenue": int(today_revenue),
        "total_bookings": int(total_bookings),
        "total_revenue": int(total_revenue),
        "active_members": int(active_members),
        "revenue_by_day": revenue_by_day(db, days),
    }
