"""End-to-end API tests through the FastAPI app (TestClient)."""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.database import get_db
from app.main import app
from app.models import Item, Slot, User
from app.services import booking_service


@pytest.fixture()
def client(Session, db):
    # Seed a slot (capacity 1) and an admin.
    item = Item(name="API 스튜디오", category="스튜디오", price=25000, location="서울")
    admin = User(email="admin@example.com", password_hash=hash_password("admin123"), name="관리자", is_admin=True)
    db.add_all([item, admin])
    db.commit()
    slot = Slot(item_id=item.id, start_at=dt.datetime.now() + dt.timedelta(days=1), capacity=1)
    db.add(slot)
    db.commit()
    slot_id = slot.id

    def _override():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    c = TestClient(app)
    c.slot_id = slot_id
    yield c
    app.dependency_overrides.clear()


def test_signup_login_and_book(client):
    r = client.post("/api/auth/signup", json={"email": "a@a.com", "password": "pw123456", "name": "가입자"})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "a@a.com"

    r = client.post("/api/bookings", json={"slot_id": client.slot_id})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    assert r.json()["status"] == "pending"

    # Pay (idempotent): same key twice -> still paid, one payment.
    r1 = client.post(f"/api/bookings/{code}/pay", json={"idempotency_key": "apikey-001"})
    r2 = client.post(f"/api/bookings/{code}/pay", json={"idempotency_key": "apikey-001"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["status"] == "paid" and r2.json()["status"] == "paid"
    assert r1.json()["id"] == r2.json()["id"]


def test_second_member_gets_conflict_on_full_slot(client):
    client.post("/api/auth/signup", json={"email": "first@a.com", "password": "pw123456", "name": "첫째"})
    r = client.post("/api/bookings", json={"slot_id": client.slot_id})
    assert r.status_code == 200
    client.post("/api/auth/logout")

    client.post("/api/auth/signup", json={"email": "second@a.com", "password": "pw123456", "name": "둘째"})
    r = client.post("/api/bookings", json={"slot_id": client.slot_id})
    assert r.status_code == 409, r.text  # slot full


def test_requires_login(client):
    r = client.post("/api/bookings", json={"slot_id": client.slot_id})
    assert r.status_code == 401


def test_expired_booking_cannot_be_paid_on_web(client, db):
    client.post("/api/auth/signup", json={"email": "late@a.com", "password": "pw123456", "name": "지각"})
    code = client.post("/api/bookings", json={"slot_id": client.slot_id}).json()["code"]
    later = dt.datetime.now() + dt.timedelta(days=1)
    assert booking_service.expire_pending_bookings(db, now=later) == 1

    for r in (
        client.get(f"/pay/{code}", follow_redirects=False),
        client.post(f"/pay/{code}", follow_redirects=False),
    ):
        assert r.status_code == 303
        assert r.headers["location"] == "/my"
    assert client.get(f"/api/bookings/{code}").json()["status"] == "cancelled"
