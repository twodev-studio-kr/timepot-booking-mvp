"""FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import BASE_DIR, BRAND_NAME, SESSION_SECRET
from .database import Base, engine
from .routes import admin, api, web

# Create tables on startup (demo convenience; seed.py populates data).
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=f"{BRAND_NAME} 예약 API",
    description=(
        "스튜디오·클래스 시간대 예약 서비스의 내부 API입니다. "
        "회원가입·로그인, 상품/시간대 조회, 예약 생성, 테스트 결제(시뮬레이션), "
        "예약 취소/환불, 관리자 통계를 제공합니다."
    ),
    version="1.0.0",
)

app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, same_site="lax")

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# HTML page routes serve the UI; the OpenAPI docs focus on the JSON API, so
# the page routes are kept out of the schema for a clean API reference.
app.include_router(web.router, include_in_schema=False)
app.include_router(admin.router, include_in_schema=False)
app.include_router(api.router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}
