"""Application settings.

All non-secret knobs live here as plain constants (no .env needed to run the
demo). Only the session signing key is read from the environment, falling back
to a fixed development key so the app boots out of the box.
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

# Database
DB_PATH = ROOT_DIR / "timepot.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Session cookie signing key (secret -> env only; dev fallback for local demo).
SESSION_SECRET = os.environ.get("TIMEPOT_SESSION_SECRET", "dev-only-timepot-session-key-change-me")

# Simulated payment module settings (this app has NO real payment provider).
PAYMENT_APPROVAL_RATE = 1.0  # test module always approves in demo mode
CURRENCY = "원"
