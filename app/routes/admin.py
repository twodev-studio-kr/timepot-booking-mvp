"""Admin (back office) HTML routes + CSV/Excel export."""
from __future__ import annotations

import csv
import datetime as dt
import io

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import Booking, Item, Slot, User
from ..services import booking_service, stats_service
from ..templating import status_label, templates

router = APIRouter(prefix="/admin")


def _guard(request: Request, db: Session) -> User | None:
    user = current_user(request, db)
    if user is None or not user.is_admin:
        return None
    return user


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login?next=/admin")
    stats = stats_service.dashboard_stats(db, days=30)

    # Today's bookings detail.
    today = dt.date.today()
    start = dt.datetime.combine(today, dt.time.min)
    end = start + dt.timedelta(days=1)
    today_rows = db.scalars(
        select(Booking)
        .where(Booking.created_at >= start, Booking.created_at < end)
        .order_by(Booking.created_at.desc())
    ).all()

    # Build an SVG bar chart (last 14 days) for reliable rendering.
    series = stats["revenue_by_day"][-14:]
    chart = _revenue_chart_svg(series)

    return templates.TemplateResponse(
        request,
        "admin/dashboard.html",
        {
            "request": request,
            "user": admin,
            "stats": stats,
            "today_rows": today_rows,
            "chart": chart,
        },
    )


@router.get("/bookings", response_class=HTMLResponse)
def admin_bookings(
    request: Request,
    db: Session = Depends(get_db),
    q: str = "",
    status: str = "",
):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login?next=/admin/bookings")

    stmt = select(Booking).order_by(Booking.created_at.desc())
    if status:
        stmt = stmt.where(Booking.status == status)
    rows = db.scalars(stmt).all()
    if q:
        ql = q.lower()
        rows = [
            b for b in rows
            if ql in b.code.lower() or ql in b.user.name.lower() or ql in b.item.name.lower()
        ]
    return templates.TemplateResponse(
        request,
        "admin/bookings.html",
        {"request": request, "user": admin, "rows": rows, "q": q, "status": status},
    )


@router.post("/bookings/{code}/cancel")
def admin_cancel(code: str, request: Request, db: Session = Depends(get_db)):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login")
    booking = db.scalar(select(Booking).where(Booking.code == code))
    if booking:
        booking_service.cancel_booking(db, booking)
    return _redirect(request.headers.get("referer", "/admin/bookings"))


@router.get("/items", response_class=HTMLResponse)
def admin_items(request: Request, db: Session = Depends(get_db)):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login?next=/admin/items")
    items = db.scalars(select(Item).order_by(Item.id)).all()
    rows = []
    for item in items:
        slots = db.scalars(select(Slot).where(Slot.item_id == item.id)).all()
        upcoming = sum(1 for s in slots if s.start_at >= dt.datetime.now())
        rows.append({"item": item, "slot_count": len(slots), "upcoming": upcoming})
    return templates.TemplateResponse(
        request, "admin/items.html", {"request": request, "user": admin, "rows": rows}
    )


@router.post("/items")
def admin_item_create(
    request: Request,
    name: str = Form(...),
    category: str = Form(""),
    summary: str = Form(""),
    description: str = Form(""),
    price: int = Form(...),
    duration_min: int = Form(60),
    location: str = Form(""),
    emoji: str = Form("📍"),
    db: Session = Depends(get_db),
):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login")
    item = Item(
        name=name, category=category, summary=summary, description=description,
        price=price, duration_min=duration_min, location=location, emoji=emoji,
    )
    db.add(item)
    db.commit()
    return _redirect("/admin/items")


@router.post("/items/{item_id}/slots")
def admin_slot_create(
    item_id: int,
    request: Request,
    date: str = Form(...),
    time: str = Form(...),
    capacity: int = Form(1),
    db: Session = Depends(get_db),
):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login")
    start_at = dt.datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
    exists = db.scalar(select(Slot).where(Slot.item_id == item_id, Slot.start_at == start_at))
    if not exists:
        db.add(Slot(item_id=item_id, start_at=start_at, capacity=capacity))
        db.commit()
    return _redirect("/admin/items")


@router.post("/items/{item_id}/toggle")
def admin_item_toggle(item_id: int, request: Request, db: Session = Depends(get_db)):
    admin = _guard(request, db)
    if admin is None:
        return _redirect("/login")
    item = db.get(Item, item_id)
    if item:
        item.active = not item.active
        db.commit()
    return _redirect("/admin/items")


# --- exports ---------------------------------------------------------------
def _export_rows(db: Session) -> list[list]:
    bookings = db.scalars(select(Booking).order_by(Booking.created_at)).all()
    rows: list[list] = [["예약번호", "예약자", "상품", "시간대", "좌석", "상태", "금액", "예약일시"]]
    for b in bookings:
        rows.append([
            b.code,
            b.user.name,
            b.item.name,
            b.slot.start_at.strftime("%Y-%m-%d %H:%M"),
            b.seat_no,
            status_label(b.status),
            b.amount,
            b.created_at.strftime("%Y-%m-%d %H:%M"),
        ])
    return rows


@router.get("/export.csv")
def export_csv(request: Request, db: Session = Depends(get_db)):
    if _guard(request, db) is None:
        return _redirect("/login")
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM so Excel reads Korean correctly
    writer = csv.writer(buf)
    writer.writerows(_export_rows(db))
    buf.seek(0)
    today = dt.date.today().strftime("%Y%m%d")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="bookings_{today}.csv"'},
    )


@router.get("/export.xlsx")
def export_xlsx(request: Request, db: Session = Depends(get_db)):
    if _guard(request, db) is None:
        return _redirect("/login")
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "예약내역"
    rows = _export_rows(db)
    for r in rows:
        ws.append(r)
    header_fill = PatternFill("solid", fgColor="0E2238")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
    widths = [14, 10, 22, 18, 6, 12, 12, 18]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    today = dt.date.today().strftime("%Y%m%d")
    return StreamingResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="bookings_{today}.xlsx"'},
    )


# --- svg chart -------------------------------------------------------------
def _revenue_chart_svg(series: list[dict]) -> str:
    """Render a simple, clean bar chart as inline SVG (no JS/CDN needed)."""
    w, h = 720, 240
    pad_l, pad_b, pad_t = 48, 28, 16
    plot_w = w - pad_l - 16
    plot_h = h - pad_b - pad_t
    max_rev = max((d["revenue"] for d in series), default=0) or 1
    n = len(series) or 1
    gap = 8
    bar_w = (plot_w - gap * (n - 1)) / n
    bars = []
    labels = []
    for i, d in enumerate(series):
        x = pad_l + i * (bar_w + gap)
        bh = (d["revenue"] / max_rev) * plot_h
        y = pad_t + (plot_h - bh)
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="#14b8a6"/>'
        )
        day = d["date"][8:10]
        labels.append(
            f'<text x="{x + bar_w/2:.1f}" y="{h - 8}" text-anchor="middle" '
            f'font-size="11" fill="#94a3b8">{day}</text>'
        )
    # y gridlines (0, half, max)
    grid = []
    for frac in (0, 0.5, 1.0):
        gy = pad_t + plot_h - frac * plot_h
        val = int(max_rev * frac)
        grid.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w-16}" y2="{gy:.1f}" stroke="#e2e8f0"/>')
        grid.append(
            f'<text x="{pad_l-8}" y="{gy+4:.1f}" text-anchor="end" font-size="10" '
            f'fill="#94a3b8">{val//10000}만</text>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'xmlns="http://www.w3.org/2000/svg">'
        + "".join(grid) + "".join(bars) + "".join(labels) + "</svg>"
    )
