"""FinBERT financial sentiment scorer with transparent fallback when weights are absent."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

logger = logging.getLogger(__name__)

_POSITIVE_TERMS = frozenset(
    {
        "rally",
        "gain",
        "gains",
        "surge",
        "haven",
        "bullish",
        "cut",
        "easing",
        "demand",
        "strong",
        "record",
        "support",
        "climb",
    }
)
_NEGATIVE_TERMS = frozenset(
    {
        "drop",
        "fall",
        "decline",
        "bearish",
        "hawkish",
        "hike",
        "slump",
        "selloff",
        "pressure",
        "weak",
        "tightening",
        "outflow",
        "plunge",
    }
)


@dataclass(frozen=True, slots=True)
class SentimentResult:
    """Normalized sentiment probabilities and signed score in [-1, 1]."""

    label: str
    pos: Decimal
    neg: Decimal
    neu: Decimal
    score: Decimal
    model_version: str


def _q6(val: float) -> Decimal:
    return Decimal(str(round(val, 6))).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


class SentimentScorer:
    """Lazy-loading ProsusAI/finbert scorer that degrades transparently if offline/uncached."""

    def __init__(self, model_name: str = "ProsusAI/finbert", local_only: bool = True) -> None:
        self.model_name = model_name
        self.local_only = local_only
        self._pipeline = None
        self._load_attempted = False

    def _ensure_pipeline(self) -> None:
        if self._load_attempted:
            return
        self._load_attempted = True
        try:
            from transformers import pipeline  # noqa: PLC0415

            self._pipeline = pipeline(
                "text-classification",
                model=self.model_name,
                tokenizer=self.model_name,
                top_k=None,
                model_kwargs={"local_files_only": self.local_only},
            )
        except Exception as exc:
            logger.info("FinBERT weights unavailable locally (%s); using lexicon fallback.", exc)
            self._pipeline = None

    def score(self, text: str) -> SentimentResult:
        """Score text with FinBERT when loaded, or deterministic financial-lexicon scorer."""
        self._ensure_pipeline()
        clean_text = text.strip()[:1200]
        if not clean_text:
            return SentimentResult(
                label="NEUTRAL",
                pos=_q6(0.0),
                neg=_q6(0.0),
                neu=_q6(1.0),
                score=_q6(0.0),
                model_version="lexicon_fallback_no_finbert_v1",
            )

        if self._pipeline is not None:
            try:
                raw_scores = self._pipeline(clean_text)
                items = (
                    raw_scores[0] if raw_scores and isinstance(raw_scores[0], list) else raw_scores
                )
                probs = {str(it["label"]).lower(): float(it["score"]) for it in items}
                pos = probs.get("positive", 0.0)
                neg = probs.get("negative", 0.0)
                neu = probs.get("neutral", max(0.0, 1.0 - pos - neg))
                label = (
                    "POSITIVE"
                    if pos >= max(neg, neu)
                    else ("NEGATIVE" if neg >= neu else "NEUTRAL")
                )
                return SentimentResult(
                    label=label,
                    pos=_q6(pos),
                    neg=_q6(neg),
                    neu=_q6(neu),
                    score=_q6(pos - neg),
                    model_version=self.model_name,
                )
            except Exception as exc:
                logger.warning("FinBERT inference failed cleanly: %s", exc)

        words = {w.strip(".,:;!?()[]{}\"'").lower() for w in clean_text.split()}
        pos_hits = len(words & _POSITIVE_TERMS)
        neg_hits = len(words & _NEGATIVE_TERMS)
        total = pos_hits + neg_hits
        if total == 0:
            pos, neg, neu = 0.1, 0.1, 0.8
            label = "NEUTRAL"
        else:
            pos = round(0.15 + 0.7 * (pos_hits / total), 6)
            neg = round(0.15 + 0.7 * (neg_hits / total), 6)
            neu = round(max(0.0, 1.0 - pos - neg), 6)
            label = "POSITIVE" if pos > neg else ("NEGATIVE" if neg > pos else "NEUTRAL")
        return SentimentResult(
            label=label,
            pos=_q6(pos),
            neg=_q6(neg),
            neu=_q6(neu),
            score=_q6(pos - neg),
            model_version="lexicon_fallback_no_finbert_v1",
        )
