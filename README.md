# Aurum Intelligence

AI-powered Gold and Silver Market Intelligence Platform supporting International (`XAUUSD`, `XAGUSD`) and Indian (`MCX_GOLD`, `MCX_SILVER`) markets.

## Architecture Overview

- **Backend (`backend/`)**: Modular monolith in Python FastAPI + SQLAlchemy 2.0 + Alembic. Runs as `api` (HTTP REST) and `worker` (APScheduler ingestion, FinBERT NLP, XGBoost forecasting, audit resolution, Telegram alerts) from the same container image.
- **Database**: PostgreSQL 16 (local Docker dev) / Supabase PostgreSQL (staging/production via `DATABASE_URL` & `DATABASE_SYNC_URL`).
- **Frontend (`frontend/`)**: React + Vite + TypeScript + Tailwind CSS + TradingView Lightweight Charts.

## Quick Start (Docker Desktop)

1. Copy `.env.example` to `.env` and fill in any API keys you have (`TWELVEDATA_API_KEY`, `FRED_API_KEY`, `TELEGRAM_BOT_TOKEN`, etc.). By default, local development uses deterministic `fixture` adapters so you can test the full pipeline offline.
2. Start all services:
   ```bash
   docker compose up --build
   ```
3. Open:
   - Dashboard: `http://localhost:5173`
   - FastAPI Docs: `http://localhost:8000/docs`

## Local Verification (Without Docker)

### Backend Tests
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pytest -v
```

### Frontend Typecheck & Production Build
```bash
cd frontend
npm install
npm run build
```

## Supabase PostgreSQL Migration Notes

- Never connect local development or automated tests to a production database.
- Set `SUPABASE_POOLER_MODE=true` when pointing `DATABASE_URL` at Supabase's PgBouncer transaction pooler (`statement_cache_size=0`), and use a direct/session URL for `DATABASE_SYNC_URL` when running `alembic upgrade head`.
