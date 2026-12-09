"""Tests for the free RSS news collector and parser. Network-free via fixture + respx."""

from __future__ import annotations

import httpx
import respx

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.news import DEFAULT_RSS_FEEDS, RSSNewsCollector
from crypto_analyze.db.models import NewsItem
from crypto_analyze.db.store import init_db, make_engine, make_session_factory
from crypto_analyze.normalizers.news import filter_by_keywords, parse_rss


def _rss(fixtures_dir):
    return (fixtures_dir / "coindesk_rss.xml").read_bytes()


def test_parse_rss_shapes(fixtures_dir):
    rows = parse_rss(_rss(fixtures_dir), source="CoinDesk", token_id=1)
    assert len(rows) >= 1
    r = rows[0]
    assert r["title"]
    assert r["url"].startswith("http")
    assert r["url_canonical"]
    assert r["content_hash"]
    assert r["source"] == "CoinDesk"
    # pubDate (RFC 822) parsed into an aware datetime.
    assert r["published_at"] is None or r["published_at"].tzinfo is not None


def test_parse_rss_malformed_returns_empty():
    assert parse_rss(b"not xml at all", source="X") == []


def test_filter_by_keywords():
    rows = [
        {"title": "Ethereum ETF approved", "summary": "big"},
        {"title": "Bitcoin halving", "summary": "btc news"},
        {"title": "Generic market update", "summary": None},
    ]
    eth = filter_by_keywords(rows, ["ETH", "ethereum"])
    assert len(eth) == 1
    assert "Ethereum" in eth[0]["title"]
    # empty keywords -> passthrough
    assert filter_by_keywords(rows, []) == rows


def _session(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    return make_session_factory(engine)()


@respx.mock
def test_rss_collector_fetch_and_idempotent(fixtures_dir, sqlite_url):
    xml = _rss(fixtures_dir).decode("utf-8")
    for url in DEFAULT_RSS_FEEDS.values():
        respx.get(url).mock(return_value=httpx.Response(200, text=xml))

    session = _session(sqlite_url)
    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = RSSNewsCollector(token_id=1, keywords=[], client=client)  # no filter

    n1 = collector.run(session, token_id=1)
    assert n1 > 0
    collector.run(session, token_id=1)  # re-fetch identical -> dedup on url_canonical

    from sqlalchemy import func, select

    count = session.execute(select(func.count()).select_from(NewsItem)).scalar_one()
    assert count == n1  # no duplicates created


@respx.mock
def test_rss_collector_survives_one_dead_feed(fixtures_dir, sqlite_url):
    xml = _rss(fixtures_dir).decode("utf-8")
    feeds = list(DEFAULT_RSS_FEEDS.values())
    respx.get(feeds[0]).mock(return_value=httpx.Response(200, text=xml))
    respx.get(feeds[1]).mock(return_value=httpx.Response(503))  # one feed down

    session = _session(sqlite_url)
    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = RSSNewsCollector(token_id=1, keywords=[], client=client)
    n = collector.run(session, token_id=1)
    assert n > 0  # still ingests from the healthy feed
