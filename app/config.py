"""Application settings.

All non-secret knobs live here as plain constants (no .env needed to run the
demo). Only the session signing key and the database URL are read from the
environment, falling back to a fixed development key and a local SQLite file so
the app boots out of the box.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent

# Brand
BRAND_NAME = "타임팟"
BRAND_NAME_EN = "TimePot"
BRAND_TAGLINE = "공간·클래스 시간대 예약"


def normalize_database_url(url: str) -> str:
    """Point plain PostgreSQL URLs at the installed driver (psycopg 3)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


# Database: SQLite file by default, PostgreSQL when DATABASE_URL says so.
DB_PATH = ROOT_DIR / "timepot.db"
DATABASE_URL = normalize_database_url(os.environ.get("DATABASE_URL") or f"sqlite:///{DB_PATH}")

# Session cookie signing key (secret -> env only; dev fallback for local demo).
SESSION_SECRET = os.environ.get("TIMEPOT_SESSION_SECRET", "dev-only-timepot-session-key-change-me")

# Unpaid (pending) bookings older than this release their seat.
PENDING_EXPIRE_MINUTES = 15

# Simulated payment module settings (this app has NO real payment provider).
PAYMENT_APPROVAL_RATE = 1.0  # test module always approves in demo mode
CURRENCY = "원"
