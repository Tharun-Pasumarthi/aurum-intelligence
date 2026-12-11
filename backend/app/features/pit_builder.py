"""Point-in-Time (leak-free) feature engineering shared across forecasting and backtesting."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, EconomicObservation, EconomicSeries, MarketPrice, NewsArticle

FEATURE_SCHEMA_VERSION = "v1.0"

MACRO_FEATURE_CODES = [
    "FED_FUNDS",
    "US_CPI_YOY",
    "US_PCE_YOY",
    "US_2Y_YIELD",
    "US_10Y_YIELD",
    "RBI_REPO_RATE",
    "IN_CPI_YOY",
    "USD_INR",
]

FEATURE_COLUMNS = [
    "ret_1",
    "ret_3",
    "ret_6",
    "ret_12",
    "vol_12",
    "ma_ratio_5_20",
    "rsi_14",
    "hl_range_pct",
    "india_premium_pct",
    "news_sent_24h_mean",
    "news_count_24h",
    "fed_funds",
    "us_cpi_yoy",
    "us_pce_yoy",
    "us_2y_yield",
    "us_10y_yield",
    "yield_curve_10y_2y",
    "rbi_repo_rate",
    "in_cpi_yoy",
    "usdinr_rate",
]

FEATURE_GROUPS = {
    "ret_1": "TECHNICAL",
    "ret_3": "TECHNICAL",
    "ret_6": "TECHNICAL",
    "ret_12": "TECHNICAL",
    "vol_12": "TECHNICAL",
    "ma_ratio_5_20": "TECHNICAL",
    "rsi_14": "TECHNICAL",
    "hl_range_pct": "TECHNICAL",
    "india_premium_pct": "PARITY",
    "news_sent_24h_mean": "SENTIMENT",
    "news_count_24h": "SENTIMENT",
    "fed_funds": "MACRO",
    "us_cpi_yoy": "MACRO",
    "us_pce_yoy": "MACRO",
    "us_2y_yield": "MACRO",
    "us_10y_yield": "MACRO",
    "yield_curve_10y_2y": "MACRO",
    "rbi_repo_rate": "MACRO",
    "in_cpi_yoy": "MACRO",
    "usdinr_rate": "MACRO",
}


def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0).rolling(period, min_periods=1).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period, min_periods=1).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def build_pit_feature_frame(
    candles_df: pd.DataFrame,
    macro_df: pd.DataFrame,
    news_df: pd.DataFrame,
    norm_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build strictly causal point-in-time features aligned to candle timestamps."""
    if candles_df.empty:
        return pd.DataFrame(columns=["timestamp", "close", *FEATURE_COLUMNS])

    df = candles_df.sort_values("timestamp").reset_index(drop=True).copy()
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)

    df["ret_1"] = close.pct_change(1).fillna(0.0)
    df["ret_3"] = close.pct_change(3).fillna(0.0)
    df["ret_6"] = close.pct_change(6).fillna(0.0)
    df["ret_12"] = close.pct_change(12).fillna(0.0)
    df["vol_12"] = df["ret_1"].rolling(12, min_periods=2).std().fillna(0.0)

    ma5 = close.rolling(5, min_periods=1).mean()
    ma20 = close.rolling(20, min_periods=1).mean()
    df["ma_ratio_5_20"] = ((ma5 / ma20.replace(0.0, np.nan)) - 1.0).fillna(0.0)
    df["rsi_14"] = _compute_rsi(close, 14)
    df["hl_range_pct"] = ((high - low) / close.replace(0.0, np.nan)).fillna(0.0)

    if not norm_df.empty:
        norm_sorted = norm_df[["timestamp", "premium_discount_pct"]].sort_values("timestamp")
        merged_norm = pd.merge_asof(
            df[["timestamp"]], norm_sorted, on="timestamp", direction="backward"
        )
        df["india_premium_pct"] = merged_norm["premium_discount_pct"].astype(float).fillna(0.0)
    else:
        df["india_premium_pct"] = 0.0

    for code in MACRO_FEATURE_CODES:
        col_name = "usdinr_rate" if code == "USD_INR" else code.lower()
        sub = (
            macro_df[macro_df["series_code"] == code][["released_at", "value"]]
            .sort_values("released_at")
            .rename(columns={"released_at": "timestamp", "value": col_name})
            if not macro_df.empty
            else pd.DataFrame(columns=["timestamp", col_name])
        )
        if not sub.empty:
            merged_m = pd.merge_asof(df[["timestamp"]], sub, on="timestamp", direction="backward")
            df[col_name] = merged_m[col_name].astype(float).ffill().fillna(0.0)
        else:
            df[col_name] = 0.0

    df["yield_curve_10y_2y"] = df["us_10y_yield"] - df["us_2y_yield"]

    sent_means: list[float] = []
    sent_counts: list[float] = []
    if not news_df.empty:
        valid_news = news_df[
            news_df["verification_status"].isin(["VERIFIED", "CORROBORATED"])
        ].sort_values("published_at")
        pub_times = valid_news["published_at"].tolist()
        scores = valid_news["sentiment_score"].astype(float).tolist()
        for ts in df["timestamp"]:
            window_start = ts - timedelta(hours=24)
            window_scores = [
                s for p_ts, s in zip(pub_times, scores, strict=True) if window_start < p_ts <= ts
            ]
            sent_counts.append(float(len(window_scores)))
            sent_means.append(
                float(sum(window_scores) / len(window_scores)) if window_scores else 0.0
            )
    else:
        sent_means = [0.0] * len(df)
        sent_counts = [0.0] * len(df)

    df["news_sent_24h_mean"] = sent_means
    df["news_count_24h"] = sent_counts

    return df[["timestamp", "close", *FEATURE_COLUMNS]]


async def load_pit_feature_frame(
    session: AsyncSession,
    asset: Asset,
    timeframe: str,
    as_of: datetime | None = None,
    limit: int = 500,
) -> pd.DataFrame:
    """Load DB inputs up to as_of and build the point-in-time feature matrix."""
    price_stmt = select(MarketPrice).where(
        MarketPrice.asset_id == asset.id,
        MarketPrice.timeframe == timeframe,
    )
    if as_of is not None:
        price_stmt = price_stmt.where(MarketPrice.price_timestamp <= as_of)
    price_rows = list(
        await session.scalars(price_stmt.order_by(MarketPrice.price_timestamp.desc()).limit(limit))
    )
    price_rows.reverse()

    candles_df = pd.DataFrame(
        [
            {
                "timestamp": pd.Timestamp(c.price_timestamp).tz_convert("UTC")
                if c.price_timestamp.tzinfo
                else pd.Timestamp(c.price_timestamp, tz="UTC"),
                "open": float(c.open_price),
                "high": float(c.high_price),
                "low": float(c.low_price),
                "close": float(c.close_price),
            }
            for c in price_rows
        ]
    )

    macro_stmt = select(
        EconomicSeries.series_code, EconomicObservation.released_at, EconomicObservation.value
    ).join(EconomicSeries, EconomicObservation.series_id == EconomicSeries.id)
    if as_of is not None:
        macro_stmt = macro_stmt.where(EconomicObservation.released_at <= as_of)
    macro_rows = (await session.execute(macro_stmt)).all()
    macro_df = pd.DataFrame(
        [
            {
                "series_code": r.series_code,
                "released_at": pd.Timestamp(r.released_at).tz_convert("UTC")
                if r.released_at.tzinfo
                else pd.Timestamp(r.released_at, tz="UTC"),
                "value": float(r.value),
            }
            for r in macro_rows
        ]
    )

    news_stmt = select(NewsArticle)
    if as_of is not None:
        news_stmt = news_stmt.where(NewsArticle.published_at <= as_of)
    news_rows = list(await session.scalars(news_stmt))
    news_df = pd.DataFrame(
        [
            {
                "published_at": pd.Timestamp(n.published_at).tz_convert("UTC")
                if n.published_at.tzinfo
                else pd.Timestamp(n.published_at, tz="UTC"),
                "sentiment_score": float(n.sentiment_score or 0.0),
                "verification_status": n.verification_status,
            }
            for n in news_rows
        ]
    )

    norm_df = pd.DataFrame(
        [
            {
                "timestamp": pd.Timestamp(p.price_timestamp).tz_convert("UTC")
                if p.price_timestamp.tzinfo
                else pd.Timestamp(p.price_timestamp, tz="UTC"),
                "premium_discount_pct": float(p.premium_discount_pct or 0.0),
            }
            for p in price_rows
            if p.premium_discount_pct is not None
        ]
    )

    return build_pit_feature_frame(candles_df, macro_df, news_df, norm_df)
