"""Aurum Intelligence PostgreSQL foundation schema (16 core tables).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-09
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("symbol", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("metal", sa.String(16), nullable=False),
        sa.Column("market", sa.String(16), nullable=False),
        sa.Column("exchange", sa.String(32), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("purity", sa.String(16), nullable=False, server_default="999"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("metal IN ('GOLD', 'SILVER')", name="ck_assets_metal"),
        sa.CheckConstraint("market IN ('INTL', 'INDIA')", name="ck_assets_market"),
        sa.CheckConstraint("length(currency) = 3", name="ck_assets_currency_len"),
    )

    op.create_table(
        "data_sources",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("source_category", sa.String(24), nullable=False),
        sa.Column("domain", sa.String(128), nullable=True),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("trust_tier", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_category IN ('MARKET', 'MACRO', 'NEWS', 'FX')",
            name="ck_data_sources_category",
        ),
        sa.CheckConstraint("trust_tier BETWEEN 1 AND 3", name="ck_data_sources_trust_tier"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(128), nullable=False),
        sa.Column("role", sa.String(24), nullable=False, server_default="VIEWER"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("role IN ('ADMIN', 'ANALYST', 'VIEWER')", name="ck_users_role"),
    )

    op.create_table(
        "market_prices",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("timeframe", sa.String(16), nullable=False),
        sa.Column("price_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("high_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("low_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("close_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("volume", sa.Numeric(20, 4), nullable=True),
        sa.Column("open_interest", sa.Numeric(20, 4), nullable=True),
        sa.Column("original_currency", sa.String(8), nullable=False),
        sa.Column("original_unit", sa.String(16), nullable=False),
        sa.Column("usdinr_rate", sa.Numeric(18, 6), nullable=True),
        sa.Column("normalized_inr_price", sa.Numeric(18, 4), nullable=True),
        sa.Column("landed_parity_inr", sa.Numeric(18, 4), nullable=True),
        sa.Column("premium_discount_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column(
            "ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "asset_id", "source_id", "timeframe", "price_timestamp", name="uq_mp_asset_src_tf_ts"
        ),
        sa.CheckConstraint(
            "open_price > 0 AND high_price > 0 AND low_price > 0 AND close_price > 0",
            name="ck_mp_positive_ohlc",
        ),
        sa.CheckConstraint("high_price >= low_price", name="ck_mp_high_ge_low"),
        sa.CheckConstraint("length(original_currency) = 3", name="ck_mp_currency_len"),
    )
    op.create_index(
        "ix_mp_asset_tf_ts", "market_prices", ["asset_id", "timeframe", "price_timestamp"]
    )

    op.create_table(
        "economic_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_code", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("region", sa.String(16), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("frequency", sa.String(16), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("currency", sa.String(8), nullable=True),
        sa.Column("impact_level", sa.String(16), nullable=False, server_default="HIGH"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "impact_level IN ('LOW', 'MEDIUM', 'HIGH')", name="ck_econ_events_impact"
        ),
    )

    op.create_table(
        "economic_observations",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "event_id",
            sa.Uuid(),
            sa.ForeignKey("economic_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("observation_date", sa.Date(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(18, 6), nullable=False),
        sa.Column("previous_value", sa.Numeric(18, 6), nullable=True),
        sa.Column("forecast_value", sa.Numeric(18, 6), nullable=True),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("revision_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "event_id", "observation_date", "revision_no", name="uq_econ_obs_event_date_rev"
        ),
        sa.CheckConstraint("revision_no >= 0", name="ck_econ_obs_rev_nonneg"),
    )
    op.create_index(
        "ix_econ_obs_event_released", "economic_observations", ["event_id", "released_at"]
    )

    op.create_table(
        "news_articles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("canonical_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("raw_summary", sa.Text(), nullable=True),
        sa.Column(
            "verification_status", sa.String(24), nullable=False, server_default="UNVERIFIED"
        ),
        sa.Column("corroboration_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("macro_tags", json_type, nullable=False),
        sa.Column("finbert_label", sa.String(16), nullable=True),
        sa.Column("finbert_pos", sa.Numeric(8, 6), nullable=True),
        sa.Column("finbert_neg", sa.Numeric(8, 6), nullable=True),
        sa.Column("finbert_neu", sa.Numeric(8, 6), nullable=True),
        sa.Column("sentiment_score", sa.Numeric(8, 6), nullable=True),
        sa.Column("sentiment_model_version", sa.String(64), nullable=True),
        sa.CheckConstraint(
            "verification_status IN ('VERIFIED', 'CORROBORATED', 'UNVERIFIED', 'FLAGGED')",
            name="ck_news_verification_status",
        ),
        sa.CheckConstraint("corroboration_count >= 0", name="ck_news_corroboration_nonneg"),
        sa.CheckConstraint(
            "(finbert_pos IS NULL OR (finbert_pos >= 0 AND finbert_pos <= 1)) "
            "AND (finbert_neg IS NULL OR (finbert_neg >= 0 AND finbert_neg <= 1)) "
            "AND (finbert_neu IS NULL OR (finbert_neu >= 0 AND finbert_neu <= 1))",
            name="ck_news_finbert_probs",
        ),
    )
    op.create_index("ix_news_pub_status", "news_articles", ["published_at", "verification_status"])

    op.create_table(
        "news_asset_links",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "article_id",
            sa.Uuid(),
            sa.ForeignKey("news_articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("relevance_score", sa.Numeric(5, 4), nullable=False, server_default="1.0000"),
        sa.Column("matched_keywords", json_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("article_id", "asset_id", name="uq_news_asset_link"),
        sa.CheckConstraint(
            "relevance_score >= 0 AND relevance_score <= 1", name="ck_news_asset_relevance"
        ),
    )

    op.create_table(
        "market_indicators",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("timeframe", sa.String(16), nullable=False),
        sa.Column("indicator_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("indicator_name", sa.String(64), nullable=False),
        sa.Column("indicator_value", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(8), nullable=True),
        sa.Column("unit", sa.String(32), nullable=True),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "asset_id",
            "timeframe",
            "indicator_timestamp",
            "indicator_name",
            name="uq_mkt_ind_asset_tf_ts_name",
        ),
    )
    op.create_index(
        "ix_mkt_ind_asset_name_ts",
        "market_indicators",
        ["asset_id", "indicator_name", "indicator_timestamp"],
    )

    op.create_table(
        "ml_models",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("model_version", sa.String(64), nullable=False, unique=True),
        sa.Column("horizon", sa.String(16), nullable=False),
        sa.Column("algorithm", sa.String(64), nullable=False),
        sa.Column("hyperparams", json_type, nullable=False),
        sa.Column("feature_schema_version", sa.String(32), nullable=False),
        sa.Column("train_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("train_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metrics_summary", json_type, nullable=False),
        sa.Column("artifact_path", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "horizon IN ('INTRADAY', '1D', '7D', '30D')", name="ck_ml_models_horizon"
        ),
        sa.CheckConstraint("train_end >= train_start", name="ck_ml_models_train_window"),
    )
    op.create_index(
        "ix_ml_models_asset_horizon_active", "ml_models", ["asset_id", "horizon", "is_active"]
    )

    op.create_table(
        "predictions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "model_id",
            sa.Uuid(),
            sa.ForeignKey("ml_models.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("horizon", sa.String(16), nullable=False),
        sa.Column(
            "prediction_created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("market_price_at_creation", sa.Numeric(18, 6), nullable=False),
        sa.Column("price_currency", sa.String(8), nullable=False),
        sa.Column("price_unit", sa.String(16), nullable=False),
        sa.Column("target_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("predicted_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("lower_bound", sa.Numeric(18, 6), nullable=False),
        sa.Column("upper_bound", sa.Numeric(18, 6), nullable=False),
        sa.Column("confidence_level", sa.Numeric(5, 4), nullable=False, server_default="0.9000"),
        sa.Column("feature_snapshot", json_type, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.CheckConstraint("horizon IN ('INTRADAY', '1D', '7D', '30D')", name="ck_pred_horizon"),
        sa.CheckConstraint(
            "market_price_at_creation > 0 AND predicted_price > 0 AND lower_bound > 0",
            name="ck_pred_positive_prices",
        ),
        sa.CheckConstraint(
            "lower_bound <= predicted_price AND predicted_price <= upper_bound",
            name="ck_pred_bounds_order",
        ),
        sa.CheckConstraint("target_at > prediction_created_at", name="ck_pred_target_future"),
        sa.CheckConstraint(
            "confidence_level > 0 AND confidence_level <= 1", name="ck_pred_confidence"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RESOLVED', 'EXPIRED', 'VOID')", name="ck_pred_status"
        ),
    )
    op.create_index("ix_predictions_status_target", "predictions", ["status", "target_at"])
    op.create_index(
        "ix_predictions_asset_horizon_created",
        "predictions",
        ["asset_id", "horizon", "prediction_created_at"],
    )

    op.create_table(
        "prediction_features",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "prediction_id",
            sa.Uuid(),
            sa.ForeignKey("predictions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("feature_name", sa.String(64), nullable=False),
        sa.Column("feature_value", sa.Numeric(18, 6), nullable=False),
        sa.Column("feature_group", sa.String(32), nullable=False),
        sa.Column("as_of_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("prediction_id", "feature_name", name="uq_pred_feat_name"),
    )
    op.create_index(
        "ix_pred_feat_pred_group", "prediction_features", ["prediction_id", "feature_group"]
    )

    op.create_table(
        "prediction_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "prediction_id",
            sa.Uuid(),
            sa.ForeignKey("predictions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("actual_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("prediction_error", sa.Numeric(18, 6), nullable=False),
        sa.Column("abs_error", sa.Numeric(18, 6), nullable=False),
        sa.Column("pct_error", sa.Numeric(12, 6), nullable=False),
        sa.Column("direction_correct", sa.Boolean(), nullable=False),
        sa.Column("within_bounds", sa.Boolean(), nullable=False),
        sa.Column(
            "resolved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint("actual_price > 0", name="ck_pred_results_actual_pos"),
        sa.CheckConstraint("abs_error >= 0", name="ck_pred_results_abs_err_nonneg"),
    )

    op.create_table(
        "source_fetch_logs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("data_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("job_name", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("records_fetched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_saved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'SUCCESS', 'FAILED')", name="ck_fetch_logs_status"
        ),
        sa.CheckConstraint(
            "records_fetched >= 0 AND records_saved >= 0", name="ck_fetch_logs_counts"
        ),
    )
    op.create_index("ix_fetch_logs_job_started", "source_fetch_logs", ["job_name", "started_at"])

    op.create_table(
        "user_alert_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("rule_type", sa.String(32), nullable=False),
        sa.Column("condition_config", json_type, nullable=False),
        sa.Column("cooldown_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("cooldown_minutes > 0", name="ck_alert_rules_cooldown"),
        sa.CheckConstraint(
            "rule_type IN ('PRICE_THRESHOLD', 'SPREAD_THRESHOLD', 'FORECAST_MOVE', 'MACRO_RELEASE')",
            name="ck_alert_rules_type",
        ),
    )

    op.create_table(
        "telegram_subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chat_id", sa.String(64), nullable=False),
        sa.Column("username", sa.String(64), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "subscribed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "chat_id", name="uq_tg_sub_user_chat"),
    )
    op.create_index(
        "ix_tg_sub_chat_active", "telegram_subscriptions", ["chat_id", "is_active"]
    )


def downgrade() -> None:
    op.drop_index("ix_tg_sub_chat_active", table_name="telegram_subscriptions")
    op.drop_table("telegram_subscriptions")
    op.drop_table("user_alert_rules")
    op.drop_index("ix_fetch_logs_job_started", table_name="source_fetch_logs")
    op.drop_table("source_fetch_logs")
    op.drop_table("prediction_results")
    op.drop_index("ix_pred_feat_pred_group", table_name="prediction_features")
    op.drop_table("prediction_features")
    op.drop_index("ix_predictions_asset_horizon_created", table_name="predictions")
    op.drop_index("ix_predictions_status_target", table_name="predictions")
    op.drop_table("predictions")
    op.drop_index("ix_ml_models_asset_horizon_active", table_name="ml_models")
    op.drop_table("ml_models")
    op.drop_index("ix_mkt_ind_asset_name_ts", table_name="market_indicators")
    op.drop_table("market_indicators")
    op.drop_table("news_asset_links")
    op.drop_index("ix_news_pub_status", table_name="news_articles")
    op.drop_table("news_articles")
    op.drop_index("ix_econ_obs_event_released", table_name="economic_observations")
    op.drop_table("economic_observations")
    op.drop_table("economic_events")
    op.drop_index("ix_mp_asset_tf_ts", table_name="market_prices")
    op.drop_table("market_prices")
    op.drop_table("users")
    op.drop_table("data_sources")
    op.drop_table("assets")
