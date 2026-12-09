"""Sentiment collector: Fear & Greed index from alternative.me (no API key).

This is a market-wide metric, so token_id is None. The collector is the one
external source we can verify against the live API in tests-free smoke checks.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.base import BaseCollector
from crypto_analyze.config import get_settings
from crypto_analyze.db.models import SentimentMetric

FNG_URL = "https://api.alternative.me/fng/"


def parse_fear_greed(payload: dict) -> list[dict]:
    """Parse an alternative.me /fng/ response into sentiment_metrics rows.

    Expected shape: {"data": [{"value": "8", "value_classification": "...",
    "timestamp": "1780876800"}, ...]}. timestamp is unix seconds (UTC).

    Market-wide metrics use token_id=0 (a sentinel) rather than NULL: SQL treats
    NULL != NULL, so a NULL token_id would defeat the UNIQUE dedup constraint and
    let re-fetched rows duplicate. 0 is reserved for "whole market".
    """
    rows: list[dict] = []
    for item in payload.get("data", []):
        ts = item.get("timestamp")
        value = item.get("value")
        if ts is None or value is None:
            continue
        observed_at = datetime.fromtimestamp(int(ts), tz=UTC)
        rows.append(
            {
                "token_id": 0,  # sentinel: market-wide (NULL would break dedup)
                "observed_at": observed_at,
                "metric": "fear_greed",
                "value": Decimal(str(value)),
                "source": "alternative.me",
                "confidence": Decimal("0.9"),
                "raw": item,
            }
        )
    return rows


class SentimentCollector(BaseCollector):
    data_type = "sentiment"
    source = "alternative.me"
    model = SentimentMetric
    # Dedup on the UNIQUE constraint, not the autoincrement id PK.
    conflict_cols = ["token_id", "metric", "observed_at", "source"]

    def __init__(self, client: ResilientClient | None = None) -> None:
        self.client = client or ResilientClient(
            rate_limit_per_sec=1.0,
            retry=RetryPolicy(max_attempts=3, backoff_base=1.0),
            cache_ttl=300.0,
            proxy=get_settings().proxy_for("sentiment"),
        )

    def fetch(self, *, limit: int = 30, **_: Any) -> dict:
        resp = self.client.get(FNG_URL, params={"limit": limit, "format": "json"})
        resp.raise_for_status()
        return resp.json()

    def normalize(self, raw: dict, **_: Any) -> list[dict]:
        return parse_fear_greed(raw)


def latest_fear_greed(payload: dict) -> float | None:
    """Convenience: the most recent F&G value (0-100) for scoring/snapshots."""
    rows = parse_fear_greed(payload)
    if not rows:
        return None
    newest = max(rows, key=lambda r: r["observed_at"])
    return float(newest["value"])
