"""User-facing HTML routes (server-rendered Jinja2)."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, hash_password, login_session, logout_session, verify_password
from ..database import get_db
from ..models import Booking, Item, Slot, User
from ..services import booking_service, payment_service
from ..templating import templates

router = APIRouter()


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def _ctx(request: Request, db: Session, **extra) -> dict:
    base = {"request": request, "user": current_user(request, db)}
    base.update(extra)
    return base


# --- home / catalog --------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    items = db.scalars(select(Item).where(Item.active == True).order_by(Item.id)).all()  # noqa: E712
    return templates.TemplateResponse(request, "home.html", _ctx(request, db, items=items))


@router.get("/items/{item_id}", response_class=HTMLResponse)
def item_detail(item_id: int, request: Request, db: Session = Depends(get_db), date: str | None = None):
    item = db.get(Item, item_id)
    if item is None:
        return _redirect("/")
    slots = db.scalars(
        select(Slot).where(Slot.item_id == item_id).order_by(Slot.start_at)
    ).all()

    # Group slots by day for the date/time picker.
    days: dict[str, list] = {}
    for slot in slots:
        if slot.start_at < dt.datetime.now():
            continue
        key = slot.start_at.strftime("%Y-%m-%d")
        remaining = booking_service.seats_remaining(db, slot)
        days.setdefault(key, []).append({"slot": slot, "remaining": remaining})

    day_keys = list(days.keys())
    selected = date if date in days else (day_keys[0] if day_keys else None)
    return templates.TemplateResponse(
        request,
        "item_detail.html",
        _ctx(request, db, item=item, days=days, day_keys=day_keys, selected=selected),
    )


# --- auth ------------------------------------------------------------------
@router.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "signup.html", _ctx(request, db, error=None))


@router.post("/signup", response_class=HTMLResponse)
def signup(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    name: str = Form(...),
    phone: str = Form(""),
    db: Session = Depends(get_db),
):
    if db.scalar(select(User).where(User.email == email)):
        return templates.TemplateResponse(
            request, "signup.html", _ctx(request, db, error="이미 가입된 이메일입니다"), status_code=400
        )
    user = User(email=email, password_hash=hash_password(password), name=name, phone=phone)
    db.add(user)
    db.commit()
    db.refresh(user)
    login_session(request, user)
    return _redirect("/")


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db), next: str = "/"):
    return templates.TemplateResponse(request, "login.html", _ctx(request, db, error=None, next=next))


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
    db: Session = Depends(get_db),
):
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request,
            "login.html",
            _ctx(request, db, error="이메일 또는 비밀번호가 올바르지 않습니다", next=next),
            status_code=401,
        )
    login_session(request, user)
    return _redirect("/admin" if user.is_admin else (next or "/"))


@router.get("/logout")
def logout(request: Request):
    logout_session(request)
    return _redirect("/")


# --- booking + payment -----------------------------------------------------
@router.post("/book")
def book(request: Request, slot_id: int = Form(...), db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login?next=/items")
    try:
        booking = booking_service.create_booking(db, user.id, slot_id)
    except booking_service.AlreadyBookedError:
        return _redirect("/my?msg=already")
    except booking_service.SlotFullError:
        slot = db.get(Slot, slot_id)
        return _redirect(f"/items/{slot.item_id}?err=full" if slot else "/?err=full")
    except booking_service.BookingError:
        return _redirect("/?err=1")
    return _redirect(f"/pay/{booking.code}")


@router.get("/pay/{code}", response_class=HTMLResponse)
def pay_page(code: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login")
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or booking.user_id != user.id:
        return _redirect("/my")
    if booking.status == "cancelled":
        return _redirect("/my")
    if booking.status in ("paid", "refunded"):
        return _redirect(f"/booking/{code}")
    return templates.TemplateResponse(request, "pay.html", _ctx(request, db, booking=booking))


@router.post("/pay/{code}")
def pay(code: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login")
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or booking.user_id != user.id:
        return _redirect("/my")
    # Deterministic idempotency key per booking: re-submitting never double-charges.
    try:
        payment_service.confirm_payment(db, booking, idempotency_key=f"web-{booking.code}")
    except payment_service.InvalidTransition:
        return _redirect("/my")  # e.g. expired while the pay page was open
    return _redirect(f"/booking/{code}")


@router.get("/booking/{code}", response_class=HTMLResponse)
def booking_done(code: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login")
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or (booking.user_id != user.id and not user.is_admin):
        return _redirect("/my")
    return templates.TemplateResponse(request, "booking_done.html", _ctx(request, db, booking=booking))


# --- my bookings -----------------------------------------------------------
@router.get("/my", response_class=HTMLResponse)
def my_bookings(request: Request, db: Session = Depends(get_db), msg: str | None = None):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login?next=/my")
    bookings = db.scalars(
        select(Booking).where(Booking.user_id == user.id).order_by(Booking.created_at.desc())
    ).all()
    return templates.TemplateResponse(request, "my_bookings.html", _ctx(request, db, bookings=bookings, msg=msg))


@router.post("/my/cancel/{code}")
def my_cancel(code: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None:
        return _redirect("/login")
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking and booking.user_id == user.id:
        booking_service.cancel_booking(db, booking)
    return _redirect("/my?msg=cancelled")
