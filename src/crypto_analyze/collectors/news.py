"""News collectors.

- RSSNewsCollector: free, **no API key**. Pulls standard RSS feeds (CoinDesk,
  CoinTelegraph, ...), filters by token keywords, dedups on canonical URL +
  content hash. This is the default news source.
- NewsCollector: CryptoPanic posts API (requires a paid auth token). Kept as an
  optional alternative; degrades cleanly when the key is absent.
"""

from __future__ import annotations

from typing import Any

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.base import BaseCollector
from crypto_analyze.collectors.onchain import MissingApiKey
from crypto_analyze.config import get_settings
from crypto_analyze.db.models import NewsItem
from crypto_analyze.normalizers.news import (
    dedupe_by_content,
    filter_by_keywords,
    parse_cryptopanic,
    parse_rss,
)

CRYPTOPANIC_URL = "https://cryptopanic.com/api/v1/posts/"

# Free, keyless RSS feeds verified reachable from CN networks (label -> url).
DEFAULT_RSS_FEEDS: dict[str, str] = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "CoinTelegraph": "https://cointelegraph.com/rss",
}


class RSSNewsCollector(BaseCollector):
    """Free RSS news collector (no API key). Default news source."""

    data_type = "news"
    source = "rss"
    model = NewsItem
    conflict_cols = ["url_canonical"]

    def __init__(
        self,
        *,
        token_id: int | None = None,
        keywords: list[str] | None = None,
        feeds: dict[str, str] | None = None,
        client: ResilientClient | None = None,
    ) -> None:
        self.token_id = token_id
        self.keywords = keywords or []
        self.feeds = feeds or DEFAULT_RSS_FEEDS
        self.client = client or ResilientClient(
            rate_limit_per_sec=2.0,
            retry=RetryPolicy(max_attempts=3, backoff_base=1.0),
            cache_ttl=300.0,
            proxy=get_settings().proxy_for("news"),
        )

    def fetch(self, **_: Any) -> list[tuple[str, str]]:
        """Return list of (source_label, raw_xml). Feeds that fail are skipped."""
        out: list[tuple[str, str]] = []
        for label, url in self.feeds.items():
            try:
                resp = self.client.get(url, follow_redirects=True)
                resp.raise_for_status()
                out.append((label, resp.text))
            except Exception:  # noqa: BLE001 - one feed down shouldn't kill the rest
                continue
        if not out:
            raise RuntimeError("all RSS feeds unreachable")
        return out

    def normalize(self, raw: list[tuple[str, str]], **_: Any) -> list[dict]:
        rows: list[dict] = []
        for label, xml in raw:
            rows.extend(parse_rss(xml, source=label, token_id=self.token_id))
        rows = filter_by_keywords(rows, self.keywords)
        return dedupe_by_content(rows)


class NewsCollector(BaseCollector):
    """CryptoPanic news collector (paid API token). Optional alternative to RSS."""

    data_type = "news"
    source = "cryptopanic"
    model = NewsItem
    conflict_cols = ["url_canonical"]

    def __init__(
        self,
        *,
        token_id: int | None = None,
        currencies: str | None = None,  # e.g. "ETH,BTC"
        api_key: str | None = None,
        client: ResilientClient | None = None,
    ) -> None:
        self.token_id = token_id
        self.currencies = currencies
        self.api_key = api_key if api_key is not None else get_settings().cryptopanic_api_key
        self.client = client or ResilientClient(
            rate_limit_per_sec=1.0,
            retry=RetryPolicy(max_attempts=3, backoff_base=1.0),
            cache_ttl=300.0,
            proxy=get_settings().proxy_for("news"),
        )

    def fetch(self, **_: Any) -> dict:
        if not self.api_key:
            raise MissingApiKey(
                "CRYPTOPANIC_API_KEY not configured; set it in .env to enable news collection. "
                "Tip: 'fetch news' uses free RSS by default — no key needed."
            )
        params: dict[str, Any] = {"auth_token": self.api_key, "public": "true"}
        if self.currencies:
            params["currencies"] = self.currencies
        resp = self.client.get(CRYPTOPANIC_URL, params=params)
        resp.raise_for_status()
        return resp.json()

    def normalize(self, raw: dict, **_: Any) -> list[dict]:
        rows = parse_cryptopanic(raw, token_id=self.token_id)
        return dedupe_by_content(rows)
