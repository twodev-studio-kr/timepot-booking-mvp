"""Pydantic schemas for the JSON API (drives the auto-generated docs)."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=72)
    name: str = Field(min_length=1, max_length=80)
    phone: str = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    is_admin: bool

    model_config = ConfigDict(from_attributes=True)


class ItemOut(BaseModel):
    id: int
    name: str
    category: str
    summary: str
    price: int
    duration_min: int
    location: str
    emoji: str
    active: bool

    model_config = ConfigDict(from_attributes=True)


class ItemCreate(BaseModel):
    name: str
    category: str = ""
    summary: str = ""
    description: str = ""
    price: int = Field(ge=0)
    duration_min: int = Field(default=60, ge=15)
    location: str = ""
    emoji: str = ""


class SlotOut(BaseModel):
    id: int
    item_id: int
    start_at: dt.datetime
    capacity: int
    seats_remaining: int

    model_config = ConfigDict(from_attributes=True)


class SlotCreate(BaseModel):
    item_id: int
    start_at: dt.datetime
    capacity: int = Field(default=1, ge=1)


class BookingCreate(BaseModel):
    slot_id: int


class BookingOut(BaseModel):
    id: int
    code: str
    item_id: int
    slot_id: int
    seat_no: int
    status: str
    amount: int
    created_at: dt.datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentConfirmIn(BaseModel):
    idempotency_key: str = Field(min_length=6, max_length=64)


class PaymentOut(BaseModel):
    id: int
    booking_id: int
    status: str
    amount: int
    method: str
    approved_at: dt.datetime | None = None
    refunded_at: dt.datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class RevenuePoint(BaseModel):
    date: str
    bookings: int
    revenue: int


class DashboardStats(BaseModel):
    today_bookings: int
    today_revenue: int
    total_bookings: int
    total_revenue: int
    active_members: int
    revenue_by_day: list[RevenuePoint]


class MessageOut(BaseModel):
    detail: str
