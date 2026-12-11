"""News ingestion, source verification, asset linking, and FinBERT sentiment service."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.redaction import redact_secrets, redact_text
from app.db.models import (
    Asset,
    DataSource,
    NewsArticle,
    NewsAssetLink,
    RawIngestionPayload,
    SourceFetchLog,
)
from app.news.sentiment import SentimentScorer
from app.news.verification import (
    compute_canonical_hash,
    count_corroborating_sources,
    extract_tags,
    verify_article_source,
)

logger = logging.getLogger(__name__)


def _hash_payload(payload: object) -> str:
    encoded = json.dumps(redact_secrets(payload), sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def fetch_newsapi_articles(
    api_key: str,
    client: httpx.AsyncClient | None = None,
    limit: int = 20,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Fetch financial bullion/macro headlines from NewsAPI (when NEWS_API_KEY is configured)."""
    url = "https://newsapi.org/v2/everything"
    params = {
        "q": (
            "(gold OR silver OR bullion OR MCX) "
            "AND (Fed OR RBI OR CPI OR inflation OR yield OR rupee)"
        ),
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": str(limit),
        "apiKey": api_key,
    }
    owns = client is None
    hc = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await hc.get(url, params=params)
        resp.raise_for_status()
        payload = resp.json()
    finally:
        if owns:
            await hc.aclose()

    raw_articles = payload.get("articles", [])
    entries: list[dict[str, object]] = []
    for item in raw_articles:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        link = str(item.get("url") or "").strip()
        if not title or not link:
            continue
        pub_raw = str(item.get("publishedAt") or "")
        try:
            pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00")).astimezone(UTC)
        except ValueError:
            pub_dt = datetime.now(UTC)
        entries.append(
            {
                "title": title,
                "url": link,
                "summary": str(item.get("description") or item.get("content") or "")[:1000],
                "published_at": pub_dt,
            }
        )
    return entries, payload


async def fetch_rss_entries(
    feed_url: str,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, object]]:
    """Fetch and parse verified RSS/Atom entries safely without fabricating headlines."""
    import feedparser  # noqa: PLC0415

    owns = client is None
    hc = client or httpx.AsyncClient(timeout=15.0, follow_redirects=True)
    try:
        resp = await hc.get(feed_url, headers={"User-Agent": "AurumIntelligenceBot/0.1"})
        resp.raise_for_status()
    finally:
        if owns:
            await hc.aclose()

    parsed = feedparser.parse(resp.text)
    entries: list[dict[str, object]] = []
    for entry in parsed.entries[:25]:
        pub_raw = entry.get("published") or entry.get("updated")
        published_at = datetime.now(UTC)
        if pub_raw:
            try:
                published_at = parsedate_to_datetime(str(pub_raw))
                if published_at.tzinfo is None:
                    published_at = published_at.replace(tzinfo=UTC)
            except Exception:
                published_at = datetime.now(UTC)
        title = str(entry.get("title", "")).strip()
        link = str(entry.get("link", "")).strip()
        if title and link:
            entries.append(
                {
                    "title": title,
                    "url": link,
                    "summary": str(entry.get("summary", "")).strip()[:1000],
                    "published_at": published_at.astimezone(UTC),
                }
            )
    return entries


async def ingest_and_score_news(
    session: AsyncSession,
    settings: Settings,
    newsapi_client: httpx.AsyncClient | None = None,
) -> dict[str, object]:
    """Ingest configured NEWS sources, verify provenance, link assets, and score sentiment."""
    sources = list(
        await session.scalars(
            select(DataSource).where(
                DataSource.source_category == "NEWS",
                DataSource.is_enabled.is_(True),
            )
        )
    )
    if not sources:
        return {"status": "not_connected", "fetched": 0, "saved": 0, "error": "No NEWS sources."}

    assets = list(await session.scalars(select(Asset).where(Asset.is_active.is_(True))))
    recent_cutoff = datetime.now(UTC) - timedelta(hours=72)
    recent_rows = list(
        await session.scalars(select(NewsArticle).where(NewsArticle.published_at >= recent_cutoff))
    )
    recent_links = (
        list(
            await session.scalars(
                select(NewsAssetLink).where(
                    NewsAssetLink.article_id.in_([r.id for r in recent_rows])
                )
            )
        )
        if recent_rows
        else []
    )

    asset_metal_by_id = {a.id: a.metal for a in assets}
    metals_by_article: dict[object, list[str]] = {}
    for link in recent_links:
        m = asset_metal_by_id.get(link.asset_id)
        if m:
            metals_by_article.setdefault(link.article_id, []).append(m)

    recent_context = [
        (
            str(r.source_id),
            r.published_at,
            metals_by_article.get(r.id, []),
            list(r.macro_tags),
        )
        for r in recent_rows
    ]
    seen_hashes = {r.canonical_hash for r in recent_rows}

    scorer = SentimentScorer(
        model_name=settings.finbert_model_name,
        local_only=settings.finbert_local_only,
    )
    started_at = datetime.now(UTC)
    total_fetched = 0
    total_saved = 0
    last_error: str | None = None

    for src in sources:
        if src.code == "news_api" and not settings.news_api_key.strip():
            continue

        raw_payload_obj: object = {}
        try:
            if src.code == "news_api":
                entries, raw_payload_obj = await fetch_newsapi_articles(
                    settings.news_api_key.strip(), client=newsapi_client
                )
            elif src.base_url and (src.base_url.endswith(".xml") or "rss" in src.base_url):
                entries = await fetch_rss_entries(src.base_url, client=newsapi_client)
                raw_payload_obj = {"feed_url": src.base_url, "entry_count": len(entries)}
            else:
                continue
        except Exception as exc:
            last_error = redact_text(str(exc))
            session.add(
                SourceFetchLog(
                    source_id=src.id,
                    job_name=f"news_sync:{src.code}",
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    status="FAILED",
                    records_fetched=0,
                    records_saved=0,
                    http_status=getattr(getattr(exc, "response", None), "status_code", None),
                    error_message=last_error,
                )
            )
            await session.commit()
            continue

        total_fetched += len(entries)
        now_utc = datetime.now(UTC)
        log = SourceFetchLog(
            source_id=src.id,
            job_name=f"news_sync:{src.code}",
            started_at=started_at,
            finished_at=now_utc,
            status="SUCCESS",
            records_fetched=len(entries),
            records_saved=0,
            http_status=200,
        )
        session.add(log)
        await session.flush()

        raw_rec = RawIngestionPayload(
            source_id=src.id,
            fetch_log_id=log.id,
            request_type="NEWS_FEED",
            request_params=redact_secrets({"source": src.code}),
            retrieved_at=now_utc,
            payload_hash=_hash_payload(raw_payload_obj),
            response_status=200,
            storage_policy="HASH_AND_SUMMARY",
            payload_summary={"source": src.code, "record_count": len(entries)},
            raw_payload=None,
        )
        session.add(raw_rec)
        await session.flush()

        saved_src = 0
        for entry in entries:
            title = str(entry["title"])
            url = str(entry["url"])
            c_hash = compute_canonical_hash(title, url)
            if c_hash in seen_hashes:
                continue
            seen_hashes.add(c_hash)

            summary = str(entry.get("summary") or "")
            published_at = entry["published_at"]
            combined_text = f"{title}. {summary}"
            metals, macro_tags = extract_tags(combined_text)
            if not metals and not macro_tags:
                continue

            corroboration = count_corroborating_sources(
                str(src.id),
                published_at,  # type: ignore[arg-type]
                metals,
                macro_tags,
                recent_context,
            )
            ver_status = verify_article_source(src, corroboration)
            sent = scorer.score(combined_text)

            article = NewsArticle(
                source_id=src.id,
                raw_payload_id=raw_rec.id,
                title=title,
                url=url,
                canonical_hash=c_hash,
                published_at=published_at,
                fetched_at=now_utc,
                raw_summary=summary,
                verification_status=ver_status,
                corroboration_count=corroboration,
                macro_tags=macro_tags,
                finbert_label=sent.label,
                finbert_pos=sent.pos,
                finbert_neg=sent.neg,
                finbert_neu=sent.neu,
                sentiment_score=sent.score,
                sentiment_model_version=sent.model_version,
            )
            session.add(article)
            await session.flush()

            linked_metals = set(metals) or ({"GOLD", "SILVER"} if macro_tags else set())
            for asset in assets:
                if asset.metal in linked_metals:
                    session.add(
                        NewsAssetLink(
                            article_id=article.id,
                            asset_id=asset.id,
                            relevance_score=Decimal(
                                "1.0000" if asset.metal in metals else "0.6000"
                            ),
                            matched_keywords=metals or macro_tags,
                        )
                    )

            recent_context.append(
                (str(src.id), published_at, list(linked_metals), macro_tags)  # type: ignore[arg-type]
            )
            saved_src += 1
            total_saved += 1

        log.records_saved = saved_src
        await session.commit()

    return {
        "status": "ok" if total_saved > 0 or settings.news_api_key.strip() else "not_connected",
        "fetched": total_fetched,
        "saved": total_saved,
        "error": last_error,
    }


async def list_news_intelligence(
    session: AsyncSession | None,
    settings: Settings,
    metal: str | None = None,
    verification_status: str | None = None,
    limit: int = 30,
) -> dict[str, object]:
    """Query verified/scored financial news articles preserving provenance & FinBERT scores."""
    if session is None:
        return {
            "status": "not_connected",
            "message": "Database is not connected.",
            "news_provider_configured": bool(settings.news_api_key.strip()),
            "count": 0,
            "articles": [],
        }

    stmt = (
        select(NewsArticle, DataSource.code, DataSource.name)
        .join(DataSource, NewsArticle.source_id == DataSource.id)
        .order_by(NewsArticle.published_at.desc())
        .limit(limit)
    )
    if verification_status:
        stmt = stmt.where(NewsArticle.verification_status == verification_status.upper())

    rows = (await session.execute(stmt)).all()
    if not rows:
        has_key = bool(settings.news_api_key.strip())
        return {
            "status": "no_data" if has_key else "not_connected",
            "message": (
                "News provider is configured; run news sync to ingest verified headlines."
                if has_key
                else "No news provider API key configured (NEWS_API_KEY) and no stored articles."
            ),
            "news_provider_configured": has_key,
            "count": 0,
            "articles": [],
        }

    article_ids = [art.id for art, _, _ in rows]
    link_rows = (
        await session.execute(
            select(NewsAssetLink.article_id, Asset.symbol, Asset.metal)
            .join(Asset, NewsAssetLink.asset_id == Asset.id)
            .where(NewsAssetLink.article_id.in_(article_ids))
        )
    ).all()
    symbols_by_article: dict[object, list[str]] = {}
    metals_by_article: dict[object, set[str]] = {}
    for aid, sym, met in link_rows:
        symbols_by_article.setdefault(aid, []).append(sym)
        metals_by_article.setdefault(aid, set()).add(met)

    articles: list[dict[str, object]] = []
    for art, src_code, src_name in rows:
        art_metals = metals_by_article.get(art.id, set())
        if metal and metal.upper() not in art_metals:
            continue
        articles.append(
            {
                "id": art.id,
                "source_code": src_code,
                "source_name": src_name,
                "title": art.title,
                "url": art.url,
                "published_at": art.published_at,
                "fetched_at": art.fetched_at,
                "raw_summary": art.raw_summary,
                "verification_status": art.verification_status,
                "corroboration_count": art.corroboration_count,
                "macro_tags": list(art.macro_tags or []),
                "linked_symbols": sorted(symbols_by_article.get(art.id, [])),
                "finbert_label": art.finbert_label,
                "finbert_pos": art.finbert_pos,
                "finbert_neg": art.finbert_neg,
                "finbert_neu": art.finbert_neu,
                "sentiment_score": art.sentiment_score,
                "sentiment_model_version": art.sentiment_model_version,
            }
        )

    return {
        "status": "ok",
        "message": f"Loaded {len(articles)} verified news articles.",
        "news_provider_configured": bool(settings.news_api_key.strip()),
        "count": len(articles),
        "articles": articles,
    }
