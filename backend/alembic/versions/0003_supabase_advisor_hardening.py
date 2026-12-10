"""Supabase security/performance advisor hardening (search_path, initPlan RLS, FK indexes).

Revision ID: 0003_supabase_advisor_hardening
Revises: 0002_architecture_refinement
Create Date: 2026-12-09
"""

from alembic import op

revision = "0003_supabase_advisor_hardening"
down_revision = "0002_architecture_refinement"
branch_labels = None
depends_on = None

FK_COVERING_INDEXES = (
    ("ix_alert_deliv_channel_id", "alert_deliveries", ["channel_id"]),
    ("ix_alert_deliv_rule_id", "alert_deliveries", ["rule_id"]),
    ("ix_alert_deliv_subscription_id", "alert_deliveries", ["subscription_id"]),
    ("ix_econ_obs_occurrence_id", "economic_observations", ["occurrence_id"]),
    ("ix_econ_obs_raw_payload_id", "economic_observations", ["raw_payload_id"]),
    ("ix_econ_series_source_id", "economic_series", ["source_id"]),
    ("ix_mp_raw_payload_id", "market_prices", ["raw_payload_id"]),
    ("ix_mp_source_id", "market_prices", ["source_id"]),
    ("ix_news_raw_payload_id", "news_articles", ["raw_payload_id"]),
    ("ix_news_source_id", "news_articles", ["source_id"]),
    ("ix_news_asset_links_asset_id", "news_asset_links", ["asset_id"]),
    ("ix_pred_results_source_id", "prediction_results", ["resolution_source_id"]),
    ("ix_predictions_model_id", "predictions", ["model_id"]),
    ("ix_raw_payloads_fetch_log_id", "raw_ingestion_payloads", ["fetch_log_id"]),
    ("ix_fetch_logs_source_id", "source_fetch_logs", ["source_id"]),
    ("ix_user_alert_rules_asset_id", "user_alert_rules", ["asset_id"]),
    ("ix_user_alert_rules_user_id", "user_alert_rules", ["user_id"]),
)


def upgrade() -> None:
    bind = op.get_bind()

    for idx_name, table_name, cols in FK_COVERING_INDEXES:
        op.create_index(idx_name, table_name, cols)

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            ALTER FUNCTION public.prevent_prediction_mutation() SET search_path = '';
            REVOKE ALL ON FUNCTION public.prevent_prediction_mutation() FROM PUBLIC;
            """
        )

        op.execute(
            """
            DO $$
            BEGIN
                IF to_regclass('public.alembic_version') IS NOT NULL
                   AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
                   AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY;
                    DROP POLICY IF EXISTS alembic_version_backend_only ON public.alembic_version;
                    CREATE POLICY alembic_version_backend_only ON public.alembic_version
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
                    DROP POLICY IF EXISTS users_self_select ON public.users;
                    CREATE POLICY users_self_select ON public.users
                        FOR SELECT TO authenticated
                        USING (supabase_user_id = (select auth.uid()));

                    DROP POLICY IF EXISTS alert_rules_owner_all ON public.user_alert_rules;
                    CREATE POLICY alert_rules_owner_all ON public.user_alert_rules
                        FOR ALL TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM public.users u
                                WHERE u.id = user_alert_rules.user_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                        )
                        WITH CHECK (
                            EXISTS (
                                SELECT 1 FROM public.users u
                                WHERE u.id = user_alert_rules.user_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                        );

                    DROP POLICY IF EXISTS tg_sub_owner_all ON public.telegram_subscriptions;
                    CREATE POLICY tg_sub_owner_all ON public.telegram_subscriptions
                        FOR ALL TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM public.users u
                                WHERE u.id = telegram_subscriptions.user_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                        )
                        WITH CHECK (
                            EXISTS (
                                SELECT 1 FROM public.users u
                                WHERE u.id = telegram_subscriptions.user_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                        );

                    DROP POLICY IF EXISTS alert_deliveries_owner_select ON public.alert_deliveries;
                    CREATE POLICY alert_deliveries_owner_select ON public.alert_deliveries
                        FOR SELECT TO authenticated
                        USING (
                            EXISTS (
                                SELECT 1 FROM public.user_alert_rules r
                                JOIN public.users u ON u.id = r.user_id
                                WHERE r.id = alert_deliveries.rule_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                            OR EXISTS (
                                SELECT 1 FROM public.telegram_subscriptions s
                                JOIN public.users u ON u.id = s.user_id
                                WHERE s.id = alert_deliveries.subscription_id
                                AND u.supabase_user_id = (select auth.uid())
                            )
                        );
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                IF to_regclass('public.alembic_version') IS NOT NULL THEN
                    DROP POLICY IF EXISTS alembic_version_backend_only ON public.alembic_version;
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
                    DROP POLICY IF EXISTS users_self_select ON public.users;
                    CREATE POLICY users_self_select ON public.users
                        FOR SELECT TO authenticated
                        USING (supabase_user_id = auth.uid());

                    DROP POLICY IF EXISTS alert_rules_owner_all ON public.user_alert_rules;
                    CREATE POLICY alert_rules_owner_all ON public.user_alert_rules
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

                    DROP POLICY IF EXISTS tg_sub_owner_all ON public.telegram_subscriptions;
                    CREATE POLICY tg_sub_owner_all ON public.telegram_subscriptions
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

                    DROP POLICY IF EXISTS alert_deliveries_owner_select ON public.alert_deliveries;
                    CREATE POLICY alert_deliveries_owner_select ON public.alert_deliveries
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

    for idx_name, table_name, _cols in reversed(FK_COVERING_INDEXES):
        op.drop_index(idx_name, table_name=table_name)
