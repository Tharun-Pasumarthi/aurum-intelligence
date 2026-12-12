"""Reversible Alembic 0001 <-> 0002 migration safety tests on an isolated DB copy."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.core.config import get_settings


def test_alembic_0001_to_0002_preserves_data_and_downgrades_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "migration_safety.db"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_SYNC_URL", sync_url)
    get_settings.cache_clear()

    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(alembic_ini))

    try:
        # 1. Start at 0001_initial_schema
        command.upgrade(cfg, "0001_initial_schema")

        engine = sa.create_engine(sync_url)
        src_id = uuid.uuid4()
        asset_id = uuid.uuid4()
        event_id = uuid.uuid4()
        model_id = uuid.uuid4()
        pred_id = uuid.uuid4()
        res_id = uuid.uuid4()
        user_id = uuid.uuid4()
        ts = datetime(2026, 12, 8, 13, 30, tzinfo=UTC)
        target_ts = ts + timedelta(days=1)

        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO data_sources "
                    "(id, code, name, source_category, domain, trust_tier, "
                    "is_verified, is_enabled, metadata_json) "
                    "VALUES (:id, 'fred', 'FRED', 'MACRO', 'stlouisfed.org', 1, 1, 1, '{}')"
                ),
                {"id": src_id.hex},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO assets "
                    "(id, symbol, name, metal, market, exchange, currency, unit) "
                    "VALUES (:id, 'XAUUSD', 'Spot Gold', 'GOLD', 'INTL', 'SPOT', 'USD', 'TROY_OZ')"
                ),
                {"id": asset_id.hex},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO economic_events "
                    "(id, source_id, event_code, title, region, category, frequency, unit, "
                    "impact_level, scheduled_at) "
                    "VALUES (:id, :sid, 'US_CPI_YOY', 'US CPI YoY', 'US', 'INFLATION', "
                    "'MONTHLY', 'PCT', 'HIGH', :sched)"
                ),
                {"id": event_id.hex, "sid": src_id.hex, "sched": ts},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO economic_observations "
                    "(id, event_id, observation_date, released_at, value, unit, revision_no) "
                    "VALUES (1, :eid, :odate, :rel, 2.75, 'PCT', 0)"
                ),
                {"eid": event_id.hex, "odate": date(2026, 11, 30), "rel": ts.isoformat()},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO ml_models "
                    "(id, asset_id, model_version, horizon, algorithm, hyperparams, "
                    "feature_schema_version, train_start, train_end, metrics_summary, "
                    "artifact_path) "
                    "VALUES (:id, :aid, 'xgb_test_v1', '1D', 'xgboost', '{}', 'v1.0', "
                    ":tstart, :tend, '{}', '/tmp/m.joblib')"
                ),
                {
                    "id": model_id.hex,
                    "aid": asset_id.hex,
                    "tstart": ts - timedelta(days=30),
                    "tend": ts,
                },
            )
            conn.execute(
                sa.text(
                    "INSERT INTO predictions "
                    "(id, asset_id, model_id, model_version, horizon, prediction_created_at, "
                    "market_price_at_creation, price_currency, price_unit, target_at, "
                    "predicted_price, lower_bound, upper_bound, confidence_level, "
                    "feature_snapshot, status) "
                    "VALUES (:id, :aid, :mid, 'xgb_test_v1', '1D', :pcat, 2650.0, 'USD', "
                    "'TROY_OZ', :tat, 2660.0, 2630.0, 2690.0, 0.80, :snap, 'RESOLVED')"
                ),
                {
                    "id": pred_id.hex,
                    "aid": asset_id.hex,
                    "mid": model_id.hex,
                    "pcat": ts,
                    "tat": target_ts,
                    "snap": json.dumps({"ret_1": 0.002}),
                },
            )
            conn.execute(
                sa.text(
                    "INSERT INTO prediction_features "
                    "(id, prediction_id, feature_name, feature_value, "
                    "feature_group, as_of_timestamp) "
                    "VALUES (1, :pid, 'rsi_14', 58.25, 'TECHNICAL', :ts)"
                ),
                {"pid": pred_id.hex, "ts": ts.isoformat()},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO prediction_results "
                    "(id, prediction_id, actual_price, prediction_error, abs_error, pct_error, "
                    "direction_correct, within_bounds, resolved_at) "
                    "VALUES (:id, :pid, 2662.5, 2.5, 2.5, 0.093897, 1, 1, :r_at)"
                ),
                {"id": res_id.hex, "pid": pred_id.hex, "r_at": target_ts},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, full_name, role) "
                    "VALUES (:id, 'user@aurum.local', 'Test User', 'ANALYST')"
                ),
                {"id": user_id.hex},
            )

        # 2. Upgrade 0001 -> 0002 (head)
        command.upgrade(cfg, "head")

        with engine.connect() as conn:
            insp = sa.inspect(conn)
            tables = set(insp.get_table_names())
            assert "economic_series" in tables
            assert "economic_event_occurrences" in tables
            assert "economic_events" not in tables
            assert "prediction_features" not in tables
            assert "raw_ingestion_payloads" in tables

            series_row = conn.execute(
                sa.text("SELECT series_code FROM economic_series WHERE id = :id"),
                {"id": event_id.hex},
            ).fetchone()
            assert series_row is not None and series_row[0] == "US_CPI_YOY"

            occ_row = conn.execute(
                sa.text(
                    "SELECT id, impact_level, scheduled_at FROM economic_event_occurrences "
                    "WHERE series_id = :sid"
                ),
                {"sid": event_id.hex},
            ).fetchone()
            assert occ_row is not None
            assert occ_row[1] == "HIGH"
            assert occ_row[2] is not None

            obs_row = conn.execute(
                sa.text("SELECT occurrence_id FROM economic_observations WHERE series_id = :sid"),
                {"sid": event_id.hex},
            ).fetchone()
            assert obs_row is not None and obs_row[0] == occ_row[0]

            pred_row = conn.execute(
                sa.text("SELECT feature_snapshot FROM predictions WHERE id = :id"),
                {"id": pred_id.hex},
            ).fetchone()
            assert pred_row is not None
            merged_snap = json.loads(pred_row[0]) if isinstance(pred_row[0], str) else pred_row[0]
            assert merged_snap["ret_1"] == pytest.approx(0.002)
            assert merged_snap["rsi_14"] == pytest.approx(58.25)

            res_row = conn.execute(
                sa.text(
                    "SELECT signed_error, actual_price_timestamp, resolution_status "
                    "FROM prediction_results WHERE prediction_id = :pid"
                ),
                {"pid": pred_id.hex},
            ).fetchone()
            assert res_row is not None
            assert float(res_row[0]) == pytest.approx(2.5)
            assert res_row[1] is not None
            assert res_row[2] == "RESOLVED"

            pred_indexes = {idx["name"] for idx in insp.get_indexes("predictions")}
            assert "ix_predictions_model_id" in pred_indexes

        # 3. Downgrade 0002 -> 0001 and verify restoration
        command.downgrade(cfg, "0001_initial_schema")

        with engine.connect() as conn:
            insp = sa.inspect(conn)
            tables_down = set(insp.get_table_names())
            assert "economic_events" in tables_down
            assert "prediction_features" in tables_down
            assert "economic_series" not in tables_down
            assert "raw_ingestion_payloads" not in tables_down

            restored_evt = conn.execute(
                sa.text(
                    "SELECT event_code, impact_level, scheduled_at FROM economic_events "
                    "WHERE id = :id"
                ),
                {"id": event_id.hex},
            ).fetchone()
            assert restored_evt is not None
            assert restored_evt[0] == "US_CPI_YOY"
            assert restored_evt[1] == "HIGH"
            assert restored_evt[2] is not None

            restored_feats = conn.execute(
                sa.text(
                    "SELECT feature_name, feature_value FROM prediction_features "
                    "WHERE prediction_id = :pid ORDER BY feature_name"
                ),
                {"pid": pred_id.hex},
            ).fetchall()
            feat_names = {r[0] for r in restored_feats}
            assert {"ret_1", "rsi_14"}.issubset(feat_names)

        engine.dispose()
    finally:
        get_settings.cache_clear()
