# Aurum Intelligence — Database Design (16-Table PostgreSQL Foundation)

Defined in [models.py](file:///d:/aurum-intelligence/backend/app/db/models.py) and [0001_initial_schema.py](file:///d:/aurum-intelligence/backend/alembic/versions/0001_initial_schema.py). Full offline PostgreSQL DDL is available in [sql_migration_plan.md](file:///C:/Users/tharu/.gemini/antigravity/brain/a1b51fe9-08f5-461b-a11c-2f6b2dba8722/sql_migration_plan.md).

## 1. Design Principles
- **Financial Precision**: All prices, bounds, rates, errors, and volumes use PostgreSQL `NUMERIC` (`Decimal` in Python).
- **UTC Timestamps**: All temporal columns use `TIMESTAMP WITH TIME ZONE` (`UTCDatetime` `TypeDecorator`), rejecting naive datetimes on write and normalizing to UTC.
- **Currency & Unit Preservation**: `assets` and `market_prices` store `original_currency` (3-letter ISO code) and `original_unit` (`TROY_OZ`, `10G`, `1KG`) alongside optional normalized INR figures.
- **Mandatory Prediction Audit Fields**: `prediction_created_at`, `market_price_at_creation`, `target_at`, `predicted_price`, `lower_bound`, `upper_bound`, `model_version`, `feature_snapshot` (on `predictions`), plus `actual_price` and `prediction_error` (on `prediction_results`).
- **Environment-Only Credentials**: `DATABASE_URL` and `DATABASE_SYNC_URL` are read strictly from environment variables.

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    ASSETS ||--o{ MARKET_PRICES : "has prices"
    DATA_SOURCES ||--o{ MARKET_PRICES : "supplies"
    DATA_SOURCES ||--o{ ECONOMIC_EVENTS : "publishes"
    DATA_SOURCES ||--o{ NEWS_ARTICLES : "publishes"
    DATA_SOURCES ||--o{ SOURCE_FETCH_LOGS : "logged in"

    ECONOMIC_EVENTS ||--o{ ECONOMIC_OBSERVATIONS : "records"

    NEWS_ARTICLES ||--o{ NEWS_ASSET_LINKS : "links"
    ASSETS ||--o{ NEWS_ASSET_LINKS : "tagged in"

    ASSETS ||--o{ MARKET_INDICATORS : "computes"
    ASSETS ||--o{ ML_MODELS : "trains"
    ASSETS ||--o{ PREDICTIONS : "audited for"
    ML_MODELS ||--o{ PREDICTIONS : "generates"

    PREDICTIONS ||--o{ PREDICTION_FEATURES : "snapshots"
    PREDICTIONS ||--o| PREDICTION_RESULTS : "resolves to"

    USERS ||--o{ USER_ALERT_RULES : "owns"
    ASSETS ||--o{ USER_ALERT_RULES : "monitors"
    USERS ||--o{ TELEGRAM_SUBSCRIPTIONS : "subscribes"
```

## 3. Core Tables Summary

| Table | Primary Key | Key Constraints & Indexes |
| :--- | :--- | :--- |
| `assets` | `UUID` | `UNIQUE(symbol)`, `CHECK(metal IN ('GOLD','SILVER'))`, `CHECK(market IN ('INTL','INDIA'))` |
| `data_sources` | `UUID` | `UNIQUE(code)`, `CHECK(source_category IN ('MARKET','MACRO','NEWS','FX'))`, `CHECK(trust_tier BETWEEN 1 AND 3)` |
| `market_prices` | `BIGSERIAL` | `UNIQUE(asset_id, source_id, timeframe, price_timestamp)`, `IX(asset_id, timeframe, price_timestamp)`, `CHECK(high_price >= low_price)` |
| `economic_events` | `UUID` | `UNIQUE(event_code)`, `FK(source_id -> data_sources)` |
| `economic_observations` | `BIGSERIAL` | `UNIQUE(event_id, observation_date, revision_no)`, `IX(event_id, released_at)` |
| `news_articles` | `UUID` | `UNIQUE(canonical_hash)`, `IX(published_at, verification_status)`, FinBERT `[0,1]` checks |
| `news_asset_links` | `BIGSERIAL` | `UNIQUE(article_id, asset_id)`, `CHECK(relevance_score BETWEEN 0 AND 1)` |
| `market_indicators` | `BIGSERIAL` | `UNIQUE(asset_id, timeframe, indicator_timestamp, indicator_name)`, `IX(asset_id, indicator_name, indicator_timestamp)` |
| `ml_models` | `UUID` | `UNIQUE(model_version)`, `IX(asset_id, horizon, is_active)`, `CHECK(train_end >= train_start)` |
| `predictions` | `UUID` | `IX(status, target_at)`, `IX(asset_id, horizon, prediction_created_at)`, `CHECK(lower_bound <= predicted_price <= upper_bound)`, `CHECK(target_at > prediction_created_at)` |
| `prediction_features` | `BIGSERIAL` | `UNIQUE(prediction_id, feature_name)`, `IX(prediction_id, feature_group)` |
| `prediction_results` | `UUID` | `UNIQUE(prediction_id)`, `CHECK(actual_price > 0)`, `CHECK(abs_error >= 0)` |
| `source_fetch_logs` | `BIGSERIAL` | `IX(job_name, started_at)`, `CHECK(status IN ('RUNNING','SUCCESS','FAILED'))` |
| `users` | `UUID` | `UNIQUE(email)`, `CHECK(role IN ('ADMIN','ANALYST','VIEWER'))` |
| `user_alert_rules` | `UUID` | `CHECK(cooldown_minutes > 0)`, `FK(user_id -> users)` |
| `telegram_subscriptions` | `UUID` | `UNIQUE(user_id, chat_id)`, `IX(chat_id, is_active)` |
