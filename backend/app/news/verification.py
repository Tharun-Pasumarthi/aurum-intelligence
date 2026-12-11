"""Source trust, canonical deduplication, asset tagging & corroboration verification."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta

from app.db.models import DataSource

TAG_PATTERNS: dict[str, tuple[str, ...]] = {
    "GOLD": ("gold", "xau", "bullion", "sovereign gold"),
    "SILVER": ("silver", "xag", "industrial metal"),
    "MCX": ("mcx", "rupee", "inr", "india", "ibja", "customs duty"),
    "FED": ("fed", "fomc", "federal reserve", "powell", "rate cut", "rate hike"),
    "RBI": ("rbi", "reserve bank of india", "mpc", "repo rate"),
    "CPI": ("cpi", "inflation", "consumer price"),
    "PCE": ("pce", "personal consumption"),
    "YIELD": ("treasury", "yield", "bond", "10-year", "2-year"),
    "USDINR": ("usd/inr", "usdinr", "rupee", "dollar index", "dxy"),
}


def compute_canonical_hash(title: str, url: str) -> str:
    """Compute stable SHA-256 deduplication hash from normalized headline and URL."""
    norm_title = re.sub(r"\s+", " ", title.strip().lower())
    norm_url = url.strip().split("?", 1)[0].rstrip("/").lower()
    return hashlib.sha256(f"{norm_title}|{norm_url}".encode()).hexdigest()


def extract_tags(text: str) -> tuple[list[str], list[str]]:
    """Return `(matched_metals, macro_tags)` extracted deterministically from article text."""
    low = text.lower()
    metals: list[str] = []
    macro_tags: list[str] = []
    for tag, keywords in TAG_PATTERNS.items():
        if any(kw in low for kw in keywords):
            if tag in {"GOLD", "SILVER"}:
                metals.append(tag)
            else:
                macro_tags.append(tag)
    return metals, macro_tags


def verify_article_source(
    source: DataSource,
    corroboration_count: int,
) -> str:
    """Classify provenance into VERIFIED, CORROBORATED, UNVERIFIED, or FLAGGED."""
    if not source.is_verified or source.trust_tier >= 3:
        return "UNVERIFIED" if corroboration_count == 1 else "CORROBORATED"
    if source.trust_tier == 1:
        return "VERIFIED"
    if corroboration_count >= 2:
        return "CORROBORATED"
    return "VERIFIED"


def count_corroborating_sources(
    source_id: str,
    published_at: datetime,
    metals: list[str],
    macro_tags: list[str],
    recent_context: list[tuple[str, datetime, list[str], list[str]]],
    window_hours: int = 24,
) -> int:
    """Count distinct prior sources reporting matching metals/macro tags near published_at."""
    matched_sources: set[str] = {source_id}
    tag_set = set(metals) | set(macro_tags)
    if not tag_set:
        return 1

    half_window = timedelta(hours=window_hours)
    for other_src_id, other_pub, other_metals, other_tags in recent_context:
        if other_src_id == source_id:
            continue
        if abs((published_at - other_pub).total_seconds()) > half_window.total_seconds():
            continue
        if tag_set & (set(other_metals) | set(other_tags)):
            matched_sources.add(other_src_id)
    return len(matched_sources)
