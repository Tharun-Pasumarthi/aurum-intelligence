# Aurum Intelligence — System Architecture

## 1. Overview
Aurum Intelligence is an AI-powered Gold and Silver Market Intelligence Platform supporting **International (`XAUUSD`, `XAGUSD`)** and **Indian (`MCX_GOLD`, `MCX_SILVER`)** markets.

The system is architected as a **Modular Monolith** to avoid unnecessary microservice complexity while keeping clear domain boundaries.

## 2. Technology Stack
- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS, TradingView Lightweight Charts (`lightweight-charts`)
- **Backend**: Python 3.12, FastAPI, Pydantic Settings (v2), Uvicorn
- **Database & ORM**: PostgreSQL 16 (local Docker dev) / Supabase PostgreSQL (prod), SQLAlchemy 2.0 (async), Alembic
- **Data & Adapters**: `httpx`, `Decimal`-precision currency/unit normalization
- **Planned ML & NLP Stack** *(not yet implemented in active runtime)*: Pandas, NumPy, Scikit-learn, XGBoost, FinBERT (`ProsusAI/finbert`), Telegram Bot API
- **Containerization**: Docker Desktop (`docker-compose.yml`)

## 3. Runtime & Container Topology

```mermaid
flowchart LR
    UI["React + Vite + Tailwind<br/>TradingView Lightweight Charts<br/>(:5173)"] -->|HTTP JSON /api/v1| API["FastAPI Backend<br/>Modular Monolith<br/>(:8000)"]
    API -->|SQLAlchemy 2.0 Async| DB[("PostgreSQL 16 / Supabase")]
    API -->|Market & FX Adapters| EXT["Alpha Vantage, Frankfurter<br/>(Authorized IBJA/MCX interfaces)"]
```

- **`frontend`** (`frontend/`): 10-page dark financial intelligence UI communicating exclusively with documented `/api/v1` endpoints.
- **`api`** (`backend/app/`): Serves REST endpoints, OpenAPI/Swagger (`/docs`), structured JSON request logging (`X-Request-ID`), and CORS for `http://localhost:5173`.
- **`db`**: Local PostgreSQL 16 container for isolated development/testing; production connects to Supabase PostgreSQL strictly via `DATABASE_URL` and `DATABASE_SYNC_URL` environment variables.

## 4. Backend Module Responsibilities (`backend/app/`)
- **`core/`**:
  - `config.py`: Pydantic `Settings` loading database and provider credentials strictly from environment variables.
  - `logging.py`: Single-line structured JSON formatter with `request_id`, `method`, `path`, `status_code`, and `duration_ms`.
- **`db/`**:
  - `models.py`: 16 SQLAlchemy 2.0 models with `UTCDatetime`, `Numeric`/`Decimal`, `CheckConstraint`, `UniqueConstraint`, foreign keys, and indexes.
  - `session.py`: Async engine/session factory with `supabase_pooler_mode` (`statement_cache_size=0`) and safe `check_database_health()`.
  - `seed.py`: Idempotent reference seeding (`assets`, `data_sources`, `economic_events`).
- **`market_data/`**:
  - `adapters/base.py`: Abstract interfaces (`BullionMarketAdapter`, `FXRateAdapter`, `IBJAAdapter`, `MCXAdapter`) with fail-closed `UnconfiguredIBJAAdapter` and `UnconfiguredMCXAdapter`.
  - `adapters/alphavantage.py`: `AlphaVantageBullionAdapter` (`GOLD_SILVER_SPOT`, `GOLD_SILVER_HISTORY`).
  - `adapters/frankfurter.py`: `FrankfurterFXAdapter` (`/v1/latest`, `/v1/{start}..{end}`).
  - `normalization.py`: Gold (`USD/TROY_OZ` -> `INR/10G`) and Silver (`USD/TROY_OZ` -> `INR/1KG`) normalization using `31.1034768 g/troy oz`, plus staleness detection.
  - `collector.py`: `MarketDataCollector` orchestrating deduplicated persistence, provenance logging, and `SourceFetchLog` recording.
- **`services/` & `api/v1/`**:
  - `sources.py`, `markets.py`, `predictions.py`, `router.py`, `schemas.py` exposing read-only REST endpoints that honestly report `not_connected` / `not_available` when providers or ML models are not configured.
