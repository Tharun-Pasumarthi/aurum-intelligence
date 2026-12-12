# Aurum Intelligence — API Contracts

Implemented in [router.py](file:///d:/aurum-intelligence/backend/app/api/v1/router.py) and [schemas.py](file:///d:/aurum-intelligence/backend/app/api/v1/schemas.py).
Interactive Swagger UI is served at `/docs` and OpenAPI JSON at `/openapi.json`.

## 1. Implemented Endpoints (`/api/v1`)

### `GET /api/v1/health`
Returns service liveness, environment metadata, and SQLAlchemy database readiness (`ok` or `degraded` if `DATABASE_URL` is unset or unreachable).

### `GET /api/v1/sources/status`
Inspects backend environment credential presence (`TWELVEDATA_API_KEY`, `ALPHAVANTAGE_API_KEY`, `KITE_API_KEY`, `KITE_ACCESS_TOKEN`, `FRED_API_KEY`, `NEWS_API_KEY`, `TELEGRAM_BOT_TOKEN`) and latest `source_fetch_logs`.
- Never exposes secret key values.
- Returns `"not_connected"` for unconfigured providers, `"configured"` when credentials/open access exist, `"connected"` after a successful fetch log, or `"error"` if the latest fetch failed.

### `GET /api/v1/market/overview`
- **Query params**: `metal` (`GOLD` | `SILVER`), `market` (`INTL` | `INDIA`)
- **Behavior**: Returns latest stored price per active asset and latest stored `USD_INR` rate. Returns `"not_connected"` with `latest_close: null` when providers are unconfigured and no rows exist (never fabricates prices).

### `GET /api/v1/market/prices`
- **Query params**: `symbol`, `metal`, `market`, `timeframe` (`1m`, `5m`, `15m`, `1h`, `1d`, `1w`, `1mo`), `limit` (`1..500`)
- **Behavior**: Returns latest stored `market_prices` preserving `original_currency`, `original_unit`, `Decimal` OHLC values, `usdinr_rate`, `normalized_inr_price`, and `source_code`.

### `GET /api/v1/market/history`
- **Query params**: `symbol` (required), `timeframe` (`1m`, `5m`, `15m`, `1h`, `1d`, `1w`, `1mo`), `start` (UTC ISO), `end` (UTC ISO), `limit` (`1..1000`)
- **Behavior**: Returns chronological (`ASC`) OHLCV candles for TradingView Lightweight Charts, `404` on unknown symbol, or `status: "not_connected"` with empty `candles: []` when unpopulated.

### `GET /api/v1/predictions/latest`
- **Query params**: `symbol`, `horizon` (`INTRADAY`, `1D`, `7D`, `30D`), `limit` (`1..100`)
- **Behavior**: Returns stored `predictions` joined with `prediction_results` (all mandatory audit fields), or `status: "not_available"` with `ml_engine_status: "not_implemented"` before ML models are enabled.

## 2. Planned Future Endpoints (Not Yet Implemented)
- `/api/v1/macro/*` — Economic indicator observations (FRED & RBI)
- `/api/v1/news/*` — Source-verified news & FinBERT sentiment aggregates
- `/api/v1/forecasts/run`, `/api/v1/audits/*`, `/api/v1/backtests/*` — ML forecasting, audit summary, and walk-forward evaluation
- `/api/v1/alerts/*` — User alert rules CRUD and Telegram Bot dispatch
