"""Shared Jinja2 templates instance with helpers."""
from __future__ import annotations

import datetime as dt

from fastapi.templating import Jinja2Templates

from .config import BASE_DIR, BRAND_NAME, BRAND_NAME_EN, BRAND_TAGLINE

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

_WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


def won(value: int | None) -> str:
    if value is None:
        return "-"
    return f"{int(value):,}원"


def hhmm(value: dt.datetime) -> str:
    return value.strftime("%H:%M")


def ymd(value: dt.datetime) -> str:
    return value.strftime("%Y.%m.%d")


def kdate(value: dt.datetime) -> str:
    return f"{value.month}월 {value.day}일 ({_WEEKDAYS[value.weekday()]})"


def status_label(status: str) -> str:
    return {
        "pending": "결제 대기",
        "paid": "예약 확정",
        "cancelled": "취소됨",
        "refunded": "환불 완료",
    }.get(status, status)


templates.env.filters["won"] = won
templates.env.filters["hhmm"] = hhmm
templates.env.filters["ymd"] = ymd
templates.env.filters["kdate"] = kdate
templates.env.filters["status_label"] = status_label
templates.env.globals.update(
    BRAND_NAME=BRAND_NAME,
    BRAND_NAME_EN=BRAND_NAME_EN,
    BRAND_TAGLINE=BRAND_TAGLINE,
)
