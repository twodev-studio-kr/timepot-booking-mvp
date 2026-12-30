"""JSON API. Mirrors the app's core operations and powers the /docs page.

Every endpoint is a real operation backed by the same service layer the web UI
uses. Auth is the same session cookie; the API returns JSON and proper status
codes.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    hash_password,
    login_session,
    logout_session,
    require_admin,
    require_user,
    verify_password,
)
from ..database import get_db
from ..models import Booking, Item, Slot, User
from ..schemas import (
    BookingCreate,
    BookingOut,
    DashboardStats,
    ItemCreate,
    ItemOut,
    LoginIn,
    MessageOut,
    PaymentConfirmIn,
    PaymentOut,
    SignupIn,
    SlotCreate,
    SlotOut,
    UserOut,
)
from ..services import booking_service, payment_service, stats_service

router = APIRouter(prefix="/api")


# --- auth ------------------------------------------------------------------
@router.post("/auth/signup", response_model=UserOut, tags=["인증"], summary="회원가입")
def api_signup(payload: SignupIn, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 가입된 이메일입니다")
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        name=payload.name,
        phone=payload.phone,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    login_session(request, user)
    return user


@router.post("/auth/login", response_model=UserOut, tags=["인증"], summary="로그인")
def api_login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "이메일 또는 비밀번호가 올바르지 않습니다")
    login_session(request, user)
    return user


@router.post("/auth/logout", response_model=MessageOut, tags=["인증"], summary="로그아웃")
def api_logout(request: Request):
    logout_session(request)
    return {"detail": "로그아웃되었습니다"}


@router.get("/auth/me", response_model=UserOut, tags=["인증"], summary="내 정보")
def api_me(user: User = Depends(require_user)):
    return user


# --- items & slots ---------------------------------------------------------
@router.get("/items", response_model=list[ItemOut], tags=["상품"], summary="예약 가능 상품 목록")
def api_items(db: Session = Depends(get_db)):
    return db.scalars(select(Item).where(Item.active == True).order_by(Item.id)).all()  # noqa: E712


@router.get("/items/{item_id}", response_model=ItemOut, tags=["상품"], summary="상품 상세")
def api_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "상품을 찾을 수 없습니다")
    return item


@router.post("/items", response_model=ItemOut, tags=["상품"], summary="상품 등록 (관리자)")
def api_item_create(payload: ItemCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    item = Item(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def _slot_out(db: Session, slot: Slot) -> dict:
    return {
        "id": slot.id,
        "item_id": slot.item_id,
        "start_at": slot.start_at,
        "capacity": slot.capacity,
        "seats_remaining": booking_service.seats_remaining(db, slot),
    }


@router.get("/items/{item_id}/slots", response_model=list[SlotOut], tags=["상품"], summary="상품 시간대 목록")
def api_item_slots(item_id: int, db: Session = Depends(get_db)):
    slots = db.scalars(select(Slot).where(Slot.item_id == item_id).order_by(Slot.start_at)).all()
    return [_slot_out(db, s) for s in slots]


@router.post("/slots", response_model=SlotOut, tags=["상품"], summary="시간대 등록 (관리자)")
def api_slot_create(payload: SlotCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    slot = Slot(**payload.model_dump())
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return _slot_out(db, slot)


# --- bookings --------------------------------------------------------------
@router.post("/bookings", response_model=BookingOut, tags=["예약"], summary="예약 생성 (결제 대기)")
def api_booking_create(payload: BookingCreate, db: Session = Depends(get_db), user: User = Depends(require_user)):
    try:
        booking = booking_service.create_booking(db, user.id, payload.slot_id)
    except booking_service.SlotFullError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except booking_service.AlreadyBookedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except booking_service.BookingError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return booking


@router.get("/bookings", response_model=list[BookingOut], tags=["예약"], summary="내 예약 목록")
def api_my_bookings(db: Session = Depends(get_db), user: User = Depends(require_user)):
    return db.scalars(
        select(Booking).where(Booking.user_id == user.id).order_by(Booking.created_at.desc())
    ).all()


@router.get("/bookings/{code}", response_model=BookingOut, tags=["예약"], summary="예약 상세")
def api_booking(code: str, db: Session = Depends(get_db), user: User = Depends(require_user)):
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or (booking.user_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "예약을 찾을 수 없습니다")
    return booking


@router.post("/bookings/{code}/cancel", response_model=BookingOut, tags=["예약"], summary="예약 취소/환불")
def api_booking_cancel(code: str, db: Session = Depends(get_db), user: User = Depends(require_user)):
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or (booking.user_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "예약을 찾을 수 없습니다")
    return booking_service.cancel_booking(db, booking)


# --- payments (simulated) --------------------------------------------------
@router.post("/bookings/{code}/pay", response_model=PaymentOut, tags=["결제(시뮬레이션)"],
             summary="테스트 결제 승인 (멱등)")
def api_pay(code: str, payload: PaymentConfirmIn, db: Session = Depends(get_db), user: User = Depends(require_user)):
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or booking.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "예약을 찾을 수 없습니다")
    if booking.status in ("cancelled", "refunded"):
        raise HTTPException(status.HTTP_409_CONFLICT, "취소된 예약은 결제할 수 없습니다")
    try:
        payment = payment_service.confirm_payment(db, booking, payload.idempotency_key)
    except payment_service.PaymentDeclined as exc:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc)) from exc
    except payment_service.InvalidTransition as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return payment


@router.get("/bookings/{code}/payment", response_model=PaymentOut, tags=["결제(시뮬레이션)"], summary="결제 상태 조회")
def api_payment(code: str, db: Session = Depends(get_db), user: User = Depends(require_user)):
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking is None or (booking.user_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "예약을 찾을 수 없습니다")
    if booking.payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "결제 정보가 없습니다")
    return booking.payment


# --- admin -----------------------------------------------------------------
@router.get("/admin/stats", response_model=DashboardStats, tags=["관리자"], summary="대시보드 통계")
def api_admin_stats(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return stats_service.dashboard_stats(db)


@router.get("/admin/bookings", response_model=list[BookingOut], tags=["관리자"], summary="전체 예약 목록")
def api_admin_bookings(
    q: str | None = None,
    status_filter: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    stmt = select(Booking).order_by(Booking.created_at.desc())
    if status_filter:
        stmt = stmt.where(Booking.status == status_filter)
    rows = db.scalars(stmt).all()
    if q:
        ql = q.lower()
        rows = [
            b for b in rows
            if ql in b.code.lower() or ql in b.user.name.lower() or ql in b.item.name.lower()
        ]
    return rows
