"""Tests for news normalization (URL canon + content dedup) and collector."""

from __future__ import annotations

import httpx
import pytest
import respx

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.news import CRYPTOPANIC_URL, NewsCollector
from crypto_analyze.collectors.onchain import MissingApiKey
from crypto_analyze.db.models import NewsItem
from crypto_analyze.db.store import init_db, make_engine, make_session_factory
from crypto_analyze.normalizers.news import (
    canonicalize_url,
    content_hash,
    dedupe_by_content,
    parse_cryptopanic,
)


def test_canonicalize_strips_tracking_and_www():
    a = canonicalize_url("https://www.CoinDesk.com/article/x/?utm_source=tw&id=5")
    b = canonicalize_url("https://coindesk.com/article/x?id=5&fbclid=abc")
    assert a == b  # tracking params + www + case + trailing slash normalized away
    assert "utm_source" not in a
    assert "fbclid" not in b


def test_content_hash_ignores_whitespace_case():
    assert content_hash("Big  News", "Body") == content_hash("big news", "body")
    assert content_hash("A", "B") != content_hash("C", "D")


def test_parse_dedupes_same_canonical_url():
    payload = {
        "results": [
            {"title": "T1", "url": "https://x.com/a?utm_source=tw", "source": {"title": "X"},
             "published_at": "2026-06-01T00:00:00Z"},
            {"title": "T1 dup", "url": "https://www.x.com/a/", "source": {"title": "X"},
             "published_at": "2026-06-01T00:00:00Z"},  # same canonical URL
        ]
    }
    rows = parse_cryptopanic(payload, token_id=1)
    assert len(rows) == 1  # collapsed by url_canonical


def test_dedupe_by_content_collapses_reposts():
    rows = [
        {"url_canonical": "https://a.com/x", "content_hash": "H", "title": "t"},
        {"url_canonical": "https://b.com/y", "content_hash": "H", "title": "t"},  # repost
        {"url_canonical": "https://c.com/z", "content_hash": "K", "title": "u"},
    ]
    out = dedupe_by_content(rows)
    assert len(out) == 2


CRYPTOPANIC_RESP = {
    "results": [
        {"title": "ETF approved", "url": "https://coindesk.com/etf?utm_campaign=x",
         "source": {"title": "CoinDesk"}, "published_at": "2026-06-08T12:00:00Z",
         "description": "Big news"},
        {"title": "Price rallies", "url": "https://theblock.co/price",
         "source": {"title": "TheBlock"}, "published_at": "2026-06-08T13:00:00Z"},
    ]
}


def _session(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    return make_session_factory(engine)()


@respx.mock
def test_collector_fetch_and_idempotent(sqlite_url):
    respx.get(CRYPTOPANIC_URL).mock(return_value=httpx.Response(200, json=CRYPTOPANIC_RESP))
    session = _session(sqlite_url)

    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = NewsCollector(token_id=1, currencies="ETH", api_key="TESTKEY", client=client)
    n1 = collector.run(session, token_id=1)
    assert n1 == 2
    collector.run(session, token_id=1)  # re-fetch identical -> dedup on url_canonical

    from sqlalchemy import func, select

    count = session.execute(select(func.count()).select_from(NewsItem)).scalar_one()
    assert count == 2


def test_missing_key_degrades(sqlite_url):
    session = _session(sqlite_url)
    collector = NewsCollector(token_id=1, api_key="")
    with pytest.raises(MissingApiKey):
        collector.run(session, token_id=1)

    from sqlalchemy import select

    from crypto_analyze.db.models import IngestionRun

    status = session.execute(
        select(IngestionRun.status).where(IngestionRun.data_type == "news")
    ).scalar_one()
    assert status == "failed"
