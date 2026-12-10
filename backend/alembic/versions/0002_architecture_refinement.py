"""Additive architecture refinement migration (Frankfurter v2, PIT, provenance, audit, RLS).

Revision ID: 0002_architecture_refinement
Revises: 0001_initial_schema
Create Date: 2026-12-09
"""

import json
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_architecture_refinement"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

PUBLIC_READ_TABLES = (
    "assets",
    "economic_series",
    "economic_event_occurrences",
    "economic_observations",
    "market_prices",
    "market_indicators",
    "news_articles",
    "news_asset_links",
)

BACKEND_ONLY_TABLES = (
    "data_sources",
    "notification_channels",
    "source_fetch_logs",
    "raw_ingestion_payloads",
    "ml_models",
    "predictions",
    "prediction_results",
)

USER_OWNED_TABLES = (
    "users",
    "user_alert_rules",
    "telegram_subscriptions",
    "alert_deliveries",
)


def upgrade() -> None:
    bind = op.get_bind()
    is_offline_sql = op.get_context().as_sql

    # 1. Data sources capabilities & separate notification channels
    op.add_column(
        "data_sources",
        sa.Column("supported_timeframes", json_type, nullable=False, server_default="[]"),
    )

    op.create_table(
        "notification_channels",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("channel_type", sa.String(24), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "channel_type IN ('TELEGRAM', 'EMAIL', 'WEBHOOK')",
            name="ck_notification_channels_type",
        ),
    )

    # 2. Raw ingestion payloads provenance table (default HASH_AND_SUMMARY)
    op.create_table(
        "raw_ingestion_payloads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "fetch_log_id",
            sa.BigInteger(),
            sa.ForeignKey("source_fetch_logs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("request_type", sa.String(64), nullable=False),
        sa.Column("request_params", json_type, nullable=False),
        sa.Column(
            "retrieved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column(
            "storage_policy", sa.String(24), nullable=False, server_default="HASH_AND_SUMMARY"
        ),
        sa.Column("payload_summary", json_type, nullable=False, server_default="{}"),
        sa.Column("raw_payload", json_type, nullable=True),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "storage_policy IN ('FULL_APPROVED', 'HASH_AND_SUMMARY', 'METADATA_ONLY')",
            name="ck_raw_payloads_policy",
        ),
    )
    op.create_index(
        "ix_raw_payloads_source_retrieved",
        "raw_ingestion_payloads",
        ["source_id", "retrieved_at"],
    )
    op.create_index("ix_raw_payloads_hash", "raw_ingestion_payloads", ["payload_hash"])

    # 3. Market prices FX alignment, quality flags & raw provenance FK
    with op.batch_alter_table("market_prices") as batch_op:
        batch_op.add_column(sa.Column("raw_payload_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("fx_observation_date", sa.Date(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "normalization_basis", sa.String(32), nullable=False, server_default="NONE"
            )
        )
        batch_op.add_column(
            sa.Column("data_quality_flags", json_type, nullable=False, server_default="{}")
        )
        batch_op.create_foreign_key(
            "fk_mp_raw_payload",
            "raw_ingestion_payloads",
            ["raw_payload_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "ck_mp_norm_basis",
            "normalization_basis IN "
            "('NONE', 'SPOT_INR_PARITY', 'LANDED_INR_PARITY', 'EXCHANGE_ACTUAL')",
        )

    # 4. Recurring economic events: rename & preserve existing scheduled occurrences
    op.rename_table("economic_events", "economic_series")
    with op.batch_alter_table("economic_series") as batch_op:
        batch_op.alter_column("event_code", new_column_name="series_code")

    op.create_table(
        "economic_event_occurrences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "series_id",
            sa.Uuid(),
            sa.ForeignKey("economic_series.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("occurrence_code", sa.String(80), nullable=False, unique=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("impact_level", sa.String(16), nullable=False, server_default="HIGH"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="SCHEDULED"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("impact_level IN ('LOW', 'MEDIUM', 'HIGH')", name="ck_econ_occ_impact"),
        sa.CheckConstraint(
            "status IN ('SCHEDULED', 'RELEASED', 'REVISED')", name="ck_econ_occ_status"
        ),
    )
    op.create_index(
        "ix_econ_occ_series_sched", "economic_event_occurrences", ["series_id", "scheduled_at"]
    )

    op.drop_index("ix_econ_obs_event_released", table_name="economic_observations")
    with op.batch_alter_table("economic_observations") as batch_op:
        batch_op.drop_constraint("uq_econ_obs_event_date_rev", type_="unique")
        batch_op.alter_column("event_id", new_column_name="series_id")
        batch_op.add_column(sa.Column("occurrence_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("raw_payload_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("vintage_date", sa.Date(), nullable=True))
        batch_op.create_foreign_key(
            "fk_econ_obs_occurrence",
            "economic_event_occurrences",
            ["occurrence_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_econ_obs_raw_payload",
            "raw_ingestion_payloads",
            ["raw_payload_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("economic_observations") as batch_op:
        batch_op.create_unique_constraint(
            "uq_econ_obs_series_date_rev",
            ["series_id", "observation_date", "revision_no"],
        )
    op.create_index(
        "ix_econ_obs_event_released", "economic_observations", ["series_id", "released_at"]
    )
    op.create_index(
        "ix_econ_obs_pit",
        "economic_observations",
        ["series_id", "observation_date", "released_at", "revision_no"],
    )

    # Preserve existing economic_events scheduled_at / impact_level into occurrences before drop
    if not is_offline_sql:
        rows = bind.execute(
            sa.text(
                "SELECT id, series_code, title, impact_level, scheduled_at FROM economic_series"
            )
        ).fetchall()
        for series_id, series_code, title, impact_level, scheduled_at in rows:
            if scheduled_at is not None:
                occ_id = uuid.uuid4()
                occ_code = f"{series_code}:migrated"
                bind.execute(
                    sa.text(
                        "INSERT INTO economic_event_occurrences "
                        "(id, series_id, occurrence_code, title, impact_level, scheduled_at, status) "
                        "VALUES (:id, :sid, :code, :title, :impact, :sched, 'SCHEDULED')"
                    ),
                    {
                        "id": occ_id.hex if bind.dialect.name == "sqlite" else occ_id,
                        "sid": series_id,
                        "code": occ_code,
                        "title": title,
                        "impact": impact_level or "HIGH",
                        "sched": scheduled_at,
                    },
                )
                bind.execute(
                    sa.text(
                        "UPDATE economic_observations SET occurrence_id = :oid "
                        "WHERE series_id = :sid AND occurrence_id IS NULL"
                    ),
                    {
                        "oid": occ_id.hex if bind.dialect.name == "sqlite" else occ_id,
                        "sid": series_id,
                    },
                )

    with op.batch_alter_table("economic_series") as batch_op:
        batch_op.drop_constraint("ck_econ_events_impact", type_="check")
        batch_op.drop_column("impact_level")
        batch_op.drop_column("scheduled_at")

    # 5. News raw payload link
    with op.batch_alter_table("news_articles") as batch_op:
        batch_op.add_column(sa.Column("raw_payload_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_news_raw_payload",
            "raw_ingestion_payloads",
            ["raw_payload_id"],
            ["id"],
            ondelete="SET NULL",
        )

    # 6. Prediction snapshot deduplication (preserve any unmerged scalar features first)
    if not is_offline_sql:
        feat_rows = bind.execute(
            sa.text(
                "SELECT prediction_id, feature_name, feature_value FROM prediction_features"
            )
        ).fetchall()
        if feat_rows:
            grouped: dict[object, dict[str, float]] = {}
            for pid, fname, fval in feat_rows:
                grouped.setdefault(pid, {})[fname] = float(fval)
            for pid, extras in grouped.items():
                snap_row = bind.execute(
                    sa.text("SELECT feature_snapshot FROM predictions WHERE id = :pid"),
                    {"pid": pid},
                ).fetchone()
                if snap_row is not None:
                    current = (
                        json.loads(snap_row[0])
                        if isinstance(snap_row[0], str)
                        else dict(snap_row[0] or {})
                    )
                    for k, v in extras.items():
                        current.setdefault(k, v)
                    bind.execute(
                        sa.text(
                            "UPDATE predictions SET feature_snapshot = :snap WHERE id = :pid"
                        ),
                        {"snap": json.dumps(current), "pid": pid},
                    )

    op.drop_index("ix_pred_feat_pred_group", table_name="prediction_features")
    op.drop_table("prediction_features")

    op.add_column(
        "predictions",
        sa.Column(
            "feature_schema_version", sa.String(32), nullable=False, server_default="v1.0"
        ),
    )
    op.add_column(
        "predictions", sa.Column("feature_snapshot_hash", sa.String(64), nullable=True)
    )

    # 7. Nullable PredictionResult fields + consistency check constraint
    with op.batch_alter_table("prediction_results") as batch_op:
        batch_op.drop_constraint("ck_pred_results_actual_pos", type_="check")
        batch_op.drop_constraint("ck_pred_results_abs_err_nonneg", type_="check")
        batch_op.alter_column(
            "prediction_error",
            new_column_name="signed_error",
            existing_type=sa.Numeric(18, 6),
            existing_nullable=False,
            nullable=True,
        )
        batch_op.alter_column(
            "abs_error",
            new_column_name="absolute_error",
            existing_type=sa.Numeric(18, 6),
            existing_nullable=False,
            nullable=True,
        )
        batch_op.alter_column(
            "pct_error",
            new_column_name="percentage_error",
            existing_type=sa.Numeric(12, 6),
            existing_nullable=False,
            nullable=True,
        )
        batch_op.alter_column(
            "actual_price",
            existing_type=sa.Numeric(18, 6),
            existing_nullable=False,
            nullable=True,
        )
        batch_op.alter_column(
            "direction_correct", existing_type=sa.Boolean(), existing_nullable=False, nullable=True
        )
        batch_op.alter_column("within_bounds", existing_type=sa.Boolean(), nullable=True)
        batch_op.alter_column(
            "resolved_at", existing_type=sa.DateTime(timezone=True), nullable=True
        )
        batch_op.add_column(
            sa.Column("actual_price_timestamp", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("resolution_source_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "resolution_status", sa.String(24), nullable=False, server_default="PENDING"
            )
        )
        batch_op.create_foreign_key(
            "fk_pred_results_source",
            "data_sources",
            ["resolution_source_id"],
            ["id"],
            ondelete="SET NULL",
        )

    if not is_offline_sql:
        bind.execute(
            sa.text(
                "UPDATE prediction_results "
                "SET actual_price_timestamp = COALESCE(actual_price_timestamp, resolved_at), "
                "resolution_status = 'RESOLVED', "
                "resolution_source_id = COALESCE("
                "  resolution_source_id, "
                "  ("
                "    SELECT mp.source_id "
                "    FROM predictions p "
                "    JOIN market_prices mp ON mp.asset_id = p.asset_id "
                "    WHERE p.id = prediction_results.prediction_id "
                "    ORDER BY mp.price_timestamp DESC "
                "    LIMIT 1"
                "  ), "
                "  ("
                "    SELECT ds.id "
                "    FROM data_sources ds "
                "    ORDER BY CASE WHEN ds.source_category = 'MARKET' THEN 0 ELSE 1 END, "
                "             ds.trust_tier ASC "
                "    LIMIT 1"
                "  )"
                ") "
                "WHERE actual_price IS NOT NULL"
            )
        )

    with op.batch_alter_table("prediction_results") as batch_op:
        batch_op.create_check_constraint(
            "ck_pred_results_actual_pos", "actual_price IS NULL OR actual_price > 0"
        )
        batch_op.create_check_constraint(
            "ck_pred_results_abs_err_nonneg", "absolute_error IS NULL OR absolute_error >= 0"
        )
        batch_op.create_check_constraint(
            "ck_pred_results_status",
            "resolution_status IN "
            "('PENDING', 'RESOLVED', 'EXPIRED_NO_DATA', 'AMBIGUOUS_SOURCE', 'VOID')",
        )
        batch_op.create_check_constraint(
            "ck_pred_results_consistency",
            "("
            "resolution_status = 'RESOLVED' "
            "AND actual_price IS NOT NULL AND actual_price > 0 "
            "AND actual_price_timestamp IS NOT NULL "
            "AND resolution_source_id IS NOT NULL "
            "AND resolved_at IS NOT NULL "
            "AND signed_error IS NOT NULL "
            "AND absolute_error IS NOT NULL "
            "AND percentage_error IS NOT NULL "
            "AND direction_correct IS NOT NULL "
            "AND within_bounds IS NOT NULL"
            ") OR ("
            "resolution_status IN ('PENDING', 'EXPIRED_NO_DATA', 'AMBIGUOUS_SOURCE', 'VOID') "
            "AND actual_price IS NULL "
            "AND signed_error IS NULL "
            "AND absolute_error IS NULL"
            ")",
        )

    # 8. Alert deliveries & Supabase Auth user linkage
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("supabase_user_id", sa.Uuid(), nullable=True))
        batch_op.create_unique_constraint("uq_users_supabase_uid", ["supabase_user_id"])

    op.create_table(
        "alert_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rule_id",
            sa.Uuid(),
            sa.ForeignKey("user_alert_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "channel_id",
            sa.Uuid(),
            sa.ForeignKey("notification_channels.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "subscription_id",
            sa.Uuid(),
            sa.ForeignKey("telegram_subscriptions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("message_preview", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('SENT', 'FAILED', 'SKIPPED')", name="ck_alert_deliv_status"),
    )

    # 9. PostgreSQL-only prediction immutability trigger & 4-tier Supabase RLS
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_prediction_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'predictions records are immutable after creation';
            END;
            $$ LANGUAGE plpgsql;

            CREATE TRIGGER trg_predictions_immutable
            BEFORE UPDATE OR DELETE ON predictions
            FOR EACH ROW EXECUTE FUNCTION prevent_prediction_mutation();
            """
        )

        for tbl in (*PUBLIC_READ_TABLES, *BACKEND_ONLY_TABLES, *USER_OWNED_TABLES):
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")

        for tbl in PUBLIC_READ_TABLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
                       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                        CREATE POLICY {tbl}_public_read ON {tbl}
                            FOR SELECT TO anon, authenticated USING (true);
                    END IF;
                END $$;
                """
            )

        for tbl in BACKEND_ONLY_TABLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
                       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                        CREATE POLICY {tbl}_backend_only ON {tbl}
                            FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);
                    END IF;
                END $$;
                """
            )

        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_proc p
                    JOIN pg_namespace n ON p.pronamespace = n.oid
                    WHERE n.nspname = 'auth' AND p.proname = 'uid'
                ) THEN
                    CREATE POLICY users_self_select ON users
                        FOR SELECT TO authenticated
                        USING (supabase_user_id = auth.uid());

                    CREATE POLICY alert_rules_owner_all ON user_alert_rules
                        FOR ALL TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM users u
                                WHERE u.id = user_alert_rules.user_id
                                AND u.supabase_user_id = auth.uid()
                            )
                        )
                        WITH CHECK (
                            EXISTS (
                                SELECT 1 FROM users u
                                WHERE u.id = user_alert_rules.user_id
                                AND u.supabase_user_id = auth.uid()
                            )
                        );

                    CREATE POLICY tg_sub_owner_all ON telegram_subscriptions
                        FOR ALL TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM users u
                                WHERE u.id = telegram_subscriptions.user_id
                                AND u.supabase_user_id = auth.uid()
                            )
                        )
                        WITH CHECK (
                            EXISTS (
                                SELECT 1 FROM users u
                                WHERE u.id = telegram_subscriptions.user_id
                                AND u.supabase_user_id = auth.uid()
                            )
                        );

                    CREATE POLICY alert_deliveries_owner_select ON alert_deliveries
                        FOR SELECT TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM user_alert_rules r
                                JOIN users u ON u.id = r.user_id
                                WHERE r.id = alert_deliveries.rule_id
                                AND u.supabase_user_id = auth.uid()
                            )
                            OR EXISTS (
                                SELECT 1 FROM telegram_subscriptions s
                                JOIN users u ON u.id = s.user_id
                                WHERE s.id = alert_deliveries.subscription_id
                                AND u.supabase_user_id = auth.uid()
                            )
                        );
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_offline_sql = op.get_context().as_sql

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            DROP TRIGGER IF EXISTS trg_predictions_immutable ON predictions;
            DROP FUNCTION IF EXISTS prevent_prediction_mutation();
            """
        )
        op.execute(
            """
            DO $$
            BEGIN
                DROP POLICY IF EXISTS alert_deliveries_owner_select ON alert_deliveries;
                DROP POLICY IF EXISTS tg_sub_owner_all ON telegram_subscriptions;
                DROP POLICY IF EXISTS alert_rules_owner_all ON user_alert_rules;
                DROP POLICY IF EXISTS users_self_select ON users;
            END $$;
            """
        )
        for tbl in PUBLIC_READ_TABLES:
            op.execute(f"DROP POLICY IF EXISTS {tbl}_public_read ON {tbl};")
        for tbl in BACKEND_ONLY_TABLES:
            op.execute(f"DROP POLICY IF EXISTS {tbl}_backend_only ON {tbl};")
        for tbl in (*PUBLIC_READ_TABLES, *BACKEND_ONLY_TABLES, *USER_OWNED_TABLES):
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("alert_deliveries")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("uq_users_supabase_uid", type_="unique")
        batch_op.drop_column("supabase_user_id")

    with op.batch_alter_table("prediction_results") as batch_op:
        batch_op.drop_constraint("ck_pred_results_consistency", type_="check")
        batch_op.drop_constraint("ck_pred_results_status", type_="check")
        batch_op.drop_constraint("ck_pred_results_abs_err_nonneg", type_="check")
        batch_op.drop_constraint("ck_pred_results_actual_pos", type_="check")
        batch_op.drop_constraint("fk_pred_results_source", type_="foreignkey")
        batch_op.drop_column("resolution_status")
        batch_op.drop_column("resolution_source_id")
        batch_op.drop_column("actual_price_timestamp")
        batch_op.alter_column("percentage_error", new_column_name="pct_error")
        batch_op.alter_column("absolute_error", new_column_name="abs_error")
        batch_op.alter_column("signed_error", new_column_name="prediction_error")
        batch_op.create_check_constraint("ck_pred_results_actual_pos", "actual_price > 0")
        batch_op.create_check_constraint("ck_pred_results_abs_err_nonneg", "abs_error >= 0")

    op.drop_column("predictions", "feature_snapshot_hash")
    op.drop_column("predictions", "feature_schema_version")

    op.create_table(
        "prediction_features",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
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

    if not is_offline_sql:
        preds = bind.execute(
            sa.text("SELECT id, prediction_created_at, feature_snapshot FROM predictions")
        ).fetchall()
        for pid, created_at, snap in preds:
            parsed = json.loads(snap) if isinstance(snap, str) else dict(snap or {})
            for fname, fval in parsed.items():
                if isinstance(fval, (int, float)) and not fname.startswith("_"):
                    bind.execute(
                        sa.text(
                            "INSERT INTO prediction_features "
                            "(prediction_id, feature_name, feature_value, feature_group, as_of_timestamp) "
                            "VALUES (:pid, :fname, :fval, 'TECHNICAL', :ts)"
                        ),
                        {"pid": pid, "fname": fname, "fval": fval, "ts": created_at},
                    )

    with op.batch_alter_table("news_articles") as batch_op:
        batch_op.drop_constraint("fk_news_raw_payload", type_="foreignkey")
        batch_op.drop_column("raw_payload_id")

    with op.batch_alter_table("economic_series") as batch_op:
        batch_op.add_column(sa.Column("scheduled_at", sa.DateTime(timezone=True)))
        batch_op.add_column(
            sa.Column("impact_level", sa.String(16), nullable=False, server_default="HIGH")
        )
        batch_op.create_check_constraint(
            "ck_econ_events_impact", "impact_level IN ('LOW', 'MEDIUM', 'HIGH')"
        )

    if not is_offline_sql:
        occ_rows = bind.execute(
            sa.text(
                "SELECT series_id, impact_level, scheduled_at FROM economic_event_occurrences "
                "ORDER BY created_at DESC"
            )
        ).fetchall()
        seen_series: set[object] = set()
        for sid, impact, sched in occ_rows:
            if sid in seen_series:
                continue
            seen_series.add(sid)
            bind.execute(
                sa.text(
                    "UPDATE economic_series SET impact_level = :imp, scheduled_at = :sched "
                    "WHERE id = :sid"
                ),
                {"imp": impact, "sched": sched, "sid": sid},
            )

    op.drop_index("ix_econ_obs_pit", table_name="economic_observations")
    op.drop_index("ix_econ_obs_event_released", table_name="economic_observations")
    with op.batch_alter_table("economic_observations") as batch_op:
        batch_op.drop_constraint("uq_econ_obs_series_date_rev", type_="unique")
        batch_op.drop_constraint("fk_econ_obs_raw_payload", type_="foreignkey")
        batch_op.drop_constraint("fk_econ_obs_occurrence", type_="foreignkey")
        batch_op.drop_column("vintage_date")
        batch_op.drop_column("raw_payload_id")
        batch_op.drop_column("occurrence_id")
        batch_op.alter_column("series_id", new_column_name="event_id")
    with op.batch_alter_table("economic_observations") as batch_op:
        batch_op.create_unique_constraint(
            "uq_econ_obs_event_date_rev",
            ["event_id", "observation_date", "revision_no"],
        )
    op.create_index(
        "ix_econ_obs_event_released", "economic_observations", ["event_id", "released_at"]
    )

    op.drop_index("ix_econ_occ_series_sched", table_name="economic_event_occurrences")
    op.drop_table("economic_event_occurrences")

    with op.batch_alter_table("economic_series") as batch_op:
        batch_op.alter_column("series_code", new_column_name="event_code")
    op.rename_table("economic_series", "economic_events")

    with op.batch_alter_table("market_prices") as batch_op:
        batch_op.drop_constraint("ck_mp_norm_basis", type_="check")
        batch_op.drop_constraint("fk_mp_raw_payload", type_="foreignkey")
        batch_op.drop_column("data_quality_flags")
        batch_op.drop_column("normalization_basis")
        batch_op.drop_column("fx_observation_date")
        batch_op.drop_column("raw_payload_id")

    op.drop_index("ix_raw_payloads_hash", table_name="raw_ingestion_payloads")
    op.drop_index("ix_raw_payloads_source_retrieved", table_name="raw_ingestion_payloads")
    op.drop_table("raw_ingestion_payloads")

    op.drop_table("notification_channels")
    op.drop_column("data_sources", "supported_timeframes")
