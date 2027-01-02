# 타임팟 (TimePot) — 공간·클래스 시간대 예약 MVP

[![CI](https://github.com/twodev-studio-kr/timepot-booking-mvp/actions/workflows/ci.yml/badge.svg)](https://github.com/twodev-studio-kr/timepot-booking-mvp/actions/workflows/ci.yml)

스튜디오 대관과 소규모 클래스를 시간대 단위로 예약하는 웹 서비스의 MVP(아이디어를 검증하기 위한 초기 버전)입니다.
사용자 예약 흐름(둘러보기 → 시간대 선택 → 테스트 결제 → 예약 확정)과 관리자 화면
(대시보드·예약 관리·상품/시간대 관리·엑셀/CSV 내보내기)을 한 서비스에 담았습니다.

> 이런 초기 서비스 제작이 필요하면 → [크몽에서 의뢰하기](https://kmong.com/gig/1014389) (크몽 닉네임: 무엇이든긁어보삼)

## 화면 미리보기

실제로 실행한 앱을 캡처한 이미지입니다. (`docs/screenshots/`)

로그인부터 시간대 선택, 테스트 결제, 예약 확정, 내 예약 확인까지의 흐름입니다.

![예약 흐름](docs/screenshots/booking-flow.gif)

| 관리자 대시보드 | 사용자 홈 (카탈로그) |
| --- | --- |
| ![관리자 대시보드](docs/screenshots/03-admin-dashboard.png) | ![홈](docs/screenshots/01-home.png) |

| 상품 상세 · 시간대 선택 | API 문서 (Swagger UI) |
| --- | --- |
| ![상품 상세](docs/screenshots/02-item-detail.png) | ![API 문서](docs/screenshots/04-api-docs.png) |

> 이 저장소는 기술 역량을 보여 주기 위해 **직접 만든 데모 서비스**입니다. 실제 운영 서비스나
> 고객·트래픽·매출이 아니며, 브랜드명 "타임팟"은 가상의 이름입니다. 외부 결제사 연동은 없고,
> 결제는 앱에 내장된 **시뮬레이션(테스트) 결제 모듈**로 상태 흐름만 재현합니다. 샘플 회원·예약
> 데이터는 모두 `seed.py`가 임의로 생성한 가상의 값입니다.

## 기술 스택

- 백엔드: FastAPI, SQLAlchemy 2.x (SQLite 기본, PostgreSQL 선택), 세션 쿠키 인증, bcrypt 비밀번호 해시
- 프런트: 서버 렌더링 템플릿(Jinja2) + 바닐라 JS
- API 문서: FastAPI 자동 OpenAPI 문서 (`/docs`)
- 테스트: pytest (동시성·멱등성 테스트 포함)
- 내보내기: openpyxl (XLSX), 표준 라이브러리 csv

## 기능

### 사용자

- 회원가입·로그인·로그아웃 (세션 쿠키)
- 상품(공간·클래스) 목록과 상세 보기
- 날짜·시간대 선택 후 예약 생성 (잔여 좌석 표시)
- 테스트 결제로 예약 확정 (시뮬레이션)
- 내 예약 목록 조회, 예약 취소·환불
- 결제하지 않은 예약의 만료 처리 (아래 "결제 대기 예약 만료" 참고)

### 관리자 (백오피스)

- 대시보드: 오늘 예약·오늘 매출·누적 예약·가입 회원, 최근 14일 일별 매출 차트(인라인 SVG)
- 예약 관리: 검색(예약번호·예약자·상품), 상태 필터, 예약 취소
- 상품/시간대 관리: 상품 등록, 시간대 등록, 상품 노출 토글
- 예약 내역 CSV·XLSX 내보내기

## 아키텍처 개요

계층을 라우트 → 서비스 → 모델로 나눕니다. HTML 화면과 JSON API는 **같은 서비스 계층**을
호출하므로, 예약·결제 규칙은 한곳(`app/services/`)에만 존재합니다.

```
요청
 │
 ├─ app/routes/web.py     사용자 HTML 화면 (Jinja2)
 ├─ app/routes/admin.py   관리자 HTML 화면 + CSV/XLSX 내보내기
 └─ app/routes/api.py     JSON API ( /docs 에 노출 )
          │
          ▼
    app/services/         booking_service · payment_service · stats_service
          │                (예약 규칙, 결제 상태 머신, 집계 — 비즈니스 로직)
          ▼
    app/models.py         SQLAlchemy ORM (User / Item / Slot / Booking / Payment)
          │
          ▼
   SQLite / PostgreSQL    (DATABASE_URL 로 선택)
```

예약·결제 상태 흐름은 다음과 같습니다.

```mermaid
stateDiagram-v2
    [*] --> pending: 예약 생성
    pending --> paid: 결제 승인 (멱등)
    pending --> cancelled: 취소 / 만료
    paid --> refunded: 취소 / 환불
    cancelled --> [*]
    refunded --> [*]
```

`pending`·`paid` 만 좌석을 점유하는 "활성" 상태이고, `cancelled`·`refunded` 는 좌석을
다시 풀어 줍니다. 허용되지 않은 전이는 예외로 막습니다.

### 결제 대기 예약 만료

`booking_service.expire_pending_bookings()` 는 생성 후 15분(`app/config.py` 의 `PENDING_EXPIRE_MINUTES`)이
지난 `pending` 예약을 `cancelled` 로 바꿔 좌석을 풀어 줍니다. 만료된 예약은 결제할 수 없습니다. 앱이 이
함수를 스스로 호출하지는 않으므로, cron 같은 스케줄러에서 아래 명령을 주기적으로 실행해야 합니다.
명령은 만료한 예약 수를 출력합니다.

```bash
.venv/bin/python -c "from app.database import SessionLocal; from app.services.booking_service import expire_pending_bookings; print(expire_pending_bookings(SessionLocal()))"
```

## 이 프로젝트가 보여 주는 엔지니어링 문제

- **동시성 이중 예약 방지**: 시간대(`slots`)마다 정원(capacity)이 있고, 활성 예약은 1..capacity
  범위의 좌석 번호(`seat_no`)를 하나 차지합니다. `bookings` 테이블에 활성 행(`status in
  ('pending','paid')`)만 대상으로 하는 **부분 유니크 인덱스**(`slot_id`, `seat_no`)를 두어, 두
  요청이 동시에 같은 좌석을 잡으면 데이터베이스 차원에서 하나만 커밋되도록 강제합니다. 서비스 계층은
  가장 낮은 빈 좌석을 짧은 트랜잭션으로 잡고 `IntegrityError` 시 다음 좌석으로 재시도하며,
  모두 차면 `SlotFullError` 로 마감 처리합니다. 인덱스 조건은 SQLite와 PostgreSQL에 똑같이 적용됩니다.
- **멱등한 결제 확정**: 결제 확정은 멱등성 키로 식별합니다. 같은 키로 여러 번(네트워크 재시도
  등) 호출해도 결제는 한 번만 처리되고 상태가 두 번 바뀌지 않습니다.
- **예약·결제 상태 머신**: 전이는 `pending → paid → refunded` 와 `pending → cancelled` 만
  허용하고, 그 외 전이는 `InvalidTransition` 예외로 막습니다.
- **정원 검사와 좌석 반환**: 취소·환불된 예약은 인덱스에서 빠져 좌석이 다시 열립니다.
- **운영 데이터 내보내기**: 예약 내역을 CSV(BOM 포함, Excel 한글 호환)와 XLSX로 제공합니다.

위 동작은 테스트로 검증합니다. `tests/test_concurrency.py` 는 정원 1·정원 3 시간대에 각각 30개
스레드가 동시에 예약을 시도해 **정확히 정원만큼만 성공**함을, `tests/test_idempotency.py` 는 같은 멱등성
키의 반복·동시 결제가 **결제 1건만** 만든다는 것을 확인합니다.

## 빠른 시작

Python 3.11 이상이 필요합니다.

```bash
# 가상환경 + 의존성
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# (선택) 세션 시크릿 설정 — 없으면 개발용 기본값으로 동작
cp .env.example .env    # 그리고 TIMEPOT_SESSION_SECRET 값을 바꾸세요

# 샘플 데이터 생성 (관리자 1 + 회원 12, 상품 8, 시간대 1,173, 예약 210)
.venv/bin/python seed.py

# 개발 서버 실행
.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

- 사용자 화면: http://127.0.0.1:8000/
- 관리자 화면: http://127.0.0.1:8000/admin
- API 문서(Swagger): http://127.0.0.1:8000/docs

### 데이터베이스 선택

`DATABASE_URL` 환경변수로 데이터베이스를 고릅니다. 지정하지 않으면 로컬 SQLite 파일(`timepot.db`)을
사용합니다. `seed.py` 는 대상 데이터베이스의 앱 테이블을 **모두 지우고** 다시 만드므로 주의하세요.

```bash
export DATABASE_URL=postgresql://사용자:비밀번호@호스트:5432/DB이름
```

### 로컬 데모 로그인 계정

아래는 `seed.py` 가 만드는 **로컬 데모용** 계정입니다. 실제 자격 증명이 아니며 데모 환경에서만
의미가 있습니다.

| 구분 | 이메일 | 비밀번호 |
| --- | --- | --- |
| 관리자 | `admin@example.com` | `admin1234` |
| 회원(예시) | `haneul.kim@example.com` | `test1234` |

## Docker로 실행

```bash
docker build -t timepot-mvp .
docker run --rm -p 8000:8000 timepot-mvp
# http://127.0.0.1:8000/  (컨테이너가 시작 시 샘플 데이터를 생성합니다)
```

이미지는 slim Python 베이스에서 non-root 사용자로 uvicorn을 실행합니다. 이 방식은 SQLite를 사용합니다.

### 앱 + PostgreSQL (docker compose)

```bash
docker compose up -d --build
docker compose run --rm app python seed.py    # 최초 1회: 샘플 데이터 생성 (기존 데이터는 삭제됨)
# http://127.0.0.1:8000/

docker compose down       # 중지 (데이터는 볼륨에 유지)
docker compose down -v    # 중지 + 데이터 삭제
```

`compose.yaml` 의 DB 계정은 로컬 데모용 값이며, DB 포트는 호스트에 열지 않습니다.

## 테스트

```bash
.venv/bin/python -m pytest tests/ -v -s
```

- `test_concurrency.py` — 정원 1·3 시간대에 30스레드 동시 예약 → 정확히 정원만큼 성공
- `test_database.py` — DB 주소 처리, 부분 유니크 인덱스가 활성 예약의 중복만 막는지 확인
- `test_idempotency.py` — 같은 멱등성 키로 반복/동시 결제 → 결제 1건
- `test_booking.py` / `test_payment.py` / `test_api.py` — 예약 규칙·만료, 상태 머신, API 흐름

최근 실행 결과(로그: `docs/test-output.txt`): SQLite와 PostgreSQL 17에서 각각 **28개 전부 통과**,
동시성 테스트는 두 DB 모두 정원 1에서 `threads=30 success=1 rejected=29`, 정원 3에서
`threads=30 success=3 rejected=27`.

### PostgreSQL로 테스트

기본 실행은 SQLite만 사용합니다. `TEST_DATABASE_URL` 을 지정하면 같은 테스트 전체를 PostgreSQL에서
실행합니다. 테스트마다 임시 스키마를 만들고 지우므로 기존 테이블은 건드리지 않습니다.

```bash
docker run -d --rm --name timepot-test-db -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:17-alpine
TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:55432/postgres .venv/bin/python -m pytest tests/ -v -s
docker stop timepot-test-db
```

### 린트

```bash
.venv/bin/pip install ruff
.venv/bin/ruff check .
```

## API 문서

서버 실행 후 `/docs`(Swagger UI) 또는 `/redoc` 에서 확인할 수 있습니다. JSON 스키마는
`/openapi.json` 입니다. 인증(회원가입·로그인), 상품/시간대 조회, 예약 생성, 테스트 결제,
예약 취소/환불, 관리자 통계 엔드포인트를 제공합니다.

## 프로젝트 구조

```
timepot-booking-mvp/
├─ app/
│  ├─ main.py             # FastAPI 앱 구성 (미들웨어·라우터·정적파일)
│  ├─ config.py           # 설정 상수 (시크릿·DB 주소는 환경변수)
│  ├─ database.py         # SQLAlchemy 엔진/세션, SQLite PRAGMA
│  ├─ models.py           # ORM 모델 (User/Item/Slot/Booking/Payment)
│  ├─ schemas.py          # Pydantic 스키마 (API 문서용)
│  ├─ auth.py             # 비밀번호 해시·세션 인증 의존성
│  ├─ templating.py       # Jinja2 템플릿 + 필터
│  ├─ routes/             # web.py(사용자) · admin.py(관리자) · api.py(JSON API)
│  ├─ services/           # booking_service · payment_service · stats_service
│  ├─ templates/          # Jinja2 템플릿 (사용자/관리자)
│  └─ static/             # style.css, admin.css, app.js
├─ tests/                 # pytest (동시성·멱등성 포함)
├─ docs/
│  ├─ screenshots/        # 실행 화면 캡처
│  └─ test-output.txt     # pytest 실행 로그
├─ seed.py                # 샘플 데이터 생성
├─ requirements.txt
├─ Dockerfile
├─ compose.yaml           # 앱 + PostgreSQL
├─ pyproject.toml         # ruff 설정
└─ .github/workflows/     # CI (ruff + mypy + pytest, Python 3.11 / 3.12, SQLite / PostgreSQL)
```

## 한계와 범위

- **시뮬레이션 결제**: 실제 결제사(PG) 연동이 없습니다. 결제 승인은 앱 내장 테스트 모듈이
  상태 전이만 재현하며, 데모 모드에서는 항상 승인됩니다.
- **데이터베이스**: 기본값인 SQLite는 쓰기가 직렬화되므로 동시 쓰기가 많은 환경에는 PostgreSQL이
  맞습니다. 스키마는 시작 시 `create_all` 로 만들며, 마이그레이션 도구와 SQLite → PostgreSQL 데이터
  이전은 포함하지 않습니다. PostgreSQL은 SQLite와 달리 문자열 컬럼의 길이 제한을 실제로 적용합니다.
- **세션 쿠키 인증**: 서버 세션 기반입니다. 토큰(JWT)·외부 OAuth·권한 레벨 세분화는 범위 밖입니다.
- **데이터**: 모든 회원·예약·매출은 `seed.py` 가 만든 가상의 샘플입니다.

## 라이선스

[MIT](LICENSE) © 2026 twodev-studio-kr

---

맞춤 개발 문의: https://kmong.com/gig/1014389
