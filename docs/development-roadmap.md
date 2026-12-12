# Aurum Intelligence — Development Roadmap

## Completed Foundations
- **Phase 1 — Architecture & Planning**: Modular monolith design, ER diagram, API contract, and dependency/risk analysis ([architecture_document.md](file:///C:/Users/tharu/.gemini/antigravity/brain/a1b51fe9-08f5-461b-a11c-2f6b2dba8722/architecture_document.md), [implementation_plan.md](file:///C:/Users/tharu/.gemini/antigravity/brain/a1b51fe9-08f5-461b-a11c-2f6b2dba8722/implementation_plan.md)).
- **Phase 2 — PostgreSQL Database Foundation**: 16-table SQLAlchemy 2.0 schema ([models.py](file:///d:/aurum-intelligence/backend/app/db/models.py)) and reversible Alembic migration ([0001_initial_schema.py](file:///d:/aurum-intelligence/backend/alembic/versions/0001_initial_schema.py)) with offline PostgreSQL SQL plan ([sql_migration_plan.md](file:///C:/Users/tharu/.gemini/antigravity/brain/a1b51fe9-08f5-461b-a11c-2f6b2dba8722/sql_migration_plan.md)).
- **Phase 3 — Initial FastAPI Backend**: Environment-only settings, structured JSON logging, CORS for `localhost:5173`, Swagger docs, and 6 read-only `/api/v1` endpoints ([router.py](file:///d:/aurum-intelligence/backend/app/api/v1/router.py)).
- **Phase 4 — Market Data Collection Framework**: Alpha Vantage bullion adapter, Frankfurter USD/INR adapter, INR/10g & INR/1kg normalization, IBJA/MCX interfaces, deduplication, staleness detection, and raw provenance tracking ([collector.py](file:///d:/aurum-intelligence/backend/app/market_data/collector.py)).
- **Phase 5 — Frontend Web Dashboard**: 10-page React + Vite + TypeScript + Tailwind CSS dashboard with TradingView Lightweight Charts ([App.tsx](file:///d:/aurum-intelligence/frontend/src/App.tsx)).

## Remaining Delivery Phases
- **Phase 6 — Database Migration & Live Ingestion Runner**:
  - Approve and execute `alembic upgrade head` against local Postgres / Supabase.
  - Wire a scheduled worker/CLI runner calling `MarketDataCollector` for Frankfurter USD/INR and Alpha Vantage Gold/Silver.
  - Optionally integrate authorized Indian MCX (`Kite`) or IBJA adapters and effective-dated customs/AIDC/GST landed parity.
- **Phase 7 — Economic Intelligence & Verified News + FinBERT**:
  - Implement FRED (`FED_FUNDS`, `US_CPI_YOY`, `US_PCE_YOY`, `US_2Y_YIELD`, `US_10Y_YIELD`) and RBI (`RBI_REPO_RATE`, `IN_CPI_YOY`) ingestion with `released_at` timestamps.
  - Implement news collection, trust-tier domain verification, corroboration, and `ProsusAI/finbert` sentiment scoring.
  - Expose `/api/v1/macro/*` and `/api/v1/news/*` endpoints.
- **Phase 8 — Point-in-Time Features, Multi-Horizon ML Forecasting, Audit & Backtesting**:
  - Build leak-free Point-in-Time feature assembler (`released_at <= as_of`, `published_at <= as_of`).
  - Train/run `INTRADAY`, `1D`, `7D`, and `30D` Scikit-learn/XGBoost forecasters with calibrated bounds.
  - Persist `predictions` & `prediction_features`, automate `prediction_results` resolution (`actual_price`, `prediction_error`), and add purged walk-forward backtesting.
- **Phase 9 — Alert Rules & Telegram Bot Dispatch**:
  - Evaluate `user_alert_rules` and send notifications via `telegram_subscriptions` using `TELEGRAM_BOT_TOKEN`.
