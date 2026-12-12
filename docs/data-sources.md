# Aurum Intelligence — Data Sources & Normalization

## 1. Configured & Supported Adapters

| Source Code | Category | Implementation | Auth / Env Vars | Capabilities & Notes |
| :--- | :--- | :--- | :--- | :--- |
| `alphavantage` | `MARKET` | [alphavantage.py](file:///d:/aurum-intelligence/backend/app/market_data/adapters/alphavantage.py) | `ALPHAVANTAGE_API_KEY` | `GOLD_SILVER_SPOT` & `GOLD_SILVER_HISTORY` (`daily`, `weekly`, `monthly`) in `USD`/`TROY_OZ`. Rate limits (`HTTP 429` / `"Note"` / `"Information"`) raise `ProviderRateLimitError`. |
| `frankfurter` | `FX` | [frankfurter.py](file:///d:/aurum-intelligence/backend/app/market_data/adapters/frankfurter.py) | None (Open ECB API) | `https://api.frankfurter.dev/v1/latest` & `/v1/{start}..{end}` for `USD`/`INR` ECB daily reference rates. |
| `ibja` | `MARKET` | [base.py](file:///d:/aurum-intelligence/backend/app/market_data/adapters/base.py) (`IBJAAdapter`) | Authorized feed required | Abstract interface (`UnconfiguredIBJAAdapter` fails closed with `ProviderNotConfiguredError`). |
| `kite_mcx` | `MARKET` | [base.py](file:///d:/aurum-intelligence/backend/app/market_data/adapters/base.py) (`MCXAdapter`) | `KITE_API_KEY`, `KITE_ACCESS_TOKEN` | Abstract interface (`UnconfiguredMCXAdapter` fails closed). MCX real-time coverage requires an authorized broker/exchange feed. |
| `twelvedata` | `MARKET` | Status check only | `TWELVEDATA_API_KEY` | Registered in `data_sources`; adapter pending if needed alongside Alpha Vantage. |
| `fred` | `MACRO` | Status check only | `FRED_API_KEY` | Planned for US FED Funds, CPI, PCE, 2Y & 10Y Treasury yields. |
| `rbi` | `MACRO` | Status check only | Official RBI dataset adapter | Planned for RBI Repo Rate & India CPI; requires structured RBI parser with explicit `released_at`. |
| `news_api` | `NEWS` | Status check only | `NEWS_API_KEY` | Planned for financial news + FinBERT sentiment + source verification. |
| `telegram` | `ALERTS` | Status check only | `TELEGRAM_BOT_TOKEN` | Planned for Telegram Bot API alert delivery. |

## 2. Normalization & Provenance Rules
Implemented in [normalization.py](file:///d:/aurum-intelligence/backend/app/market_data/normalization.py) and [collector.py](file:///d:/aurum-intelligence/backend/app/market_data/collector.py):
- **Conversion constant**: `1 troy oz = 31.1034768 grams`.
- **Gold normalization**: `USD / TROY_OZ` -> `INR / 10G` via `(usd_oz / 31.1034768) * 10 * usdinr_rate`.
- **Silver normalization**: `USD / TROY_OZ` -> `INR / 1KG` via `(usd_oz / 31.1034768) * 1000 * usdinr_rate`.
- **Original values preserved**: `market_prices.original_currency` and `original_unit` always retain the native provider quote (`USD`/`TROY_OZ`), while `normalized_inr_price` and `usdinr_rate` record the aligned INR conversion.
- **Deduplication & Provenance**: Deduplicates on `(asset_id, source_id, timeframe, price_timestamp)` and `(event_id, observation_date, revision_no)`; stores raw payload provenance in `market_indicators.metadata_json` and `data_sources.metadata_json`, and job telemetry in `source_fetch_logs`.
- **No fabricated values**: Missing/holiday entries (e.g. `"."`) are skipped, and unconfigured sources fail closed with `ProviderNotConfiguredError`.
