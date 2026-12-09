"""Tests for the sentiment (Fear & Greed) collector. Network-free via fixture + respx."""

from __future__ import annotations

import json

import httpx
import respx

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.sentiment import (
    FNG_URL,
    SentimentCollector,
    latest_fear_greed,
    parse_fear_greed,
)
from crypto_analyze.db.models import SentimentMetric
from crypto_analyze.db.store import init_db, make_engine, make_session_factory


def _payload(fixtures_dir):
    return json.loads((fixtures_dir / "fear_greed.json").read_text())


def test_parse_fear_greed_shapes(fixtures_dir):
    rows = parse_fear_greed(_payload(fixtures_dir))
    assert len(rows) == 10
    r = rows[0]
    assert r["metric"] == "fear_greed"
    assert r["source"] == "alternative.me"
    assert r["token_id"] == 0  # market-wide sentinel (not NULL, to keep dedup working)
    assert 0 <= float(r["value"]) <= 100
    assert r["observed_at"].tzinfo is not None


def test_parse_skips_malformed():
    payload = {"data": [{"value": "50"}, {"timestamp": "1780876800"}, {}]}
    # Missing timestamp or value -> skipped.
    assert parse_fear_greed(payload) == []


def test_latest_fear_greed(fixtures_dir):
    val = latest_fear_greed(_payload(fixtures_dir))
    assert isinstance(val, float)
    assert 0 <= val <= 100


@respx.mock
def test_collector_fetch_and_upsert(fixtures_dir, sqlite_url):
    payload = _payload(fixtures_dir)
    respx.get(FNG_URL).mock(return_value=httpx.Response(200, json=payload))

    engine = make_engine(sqlite_url)
    init_db(engine)
    session = make_session_factory(engine)()

    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = SentimentCollector(client=client)

    n1 = collector.run(session, limit=10)
    assert n1 == 10
    # Re-running with identical data must NOT create duplicate rows (idempotent).
    collector.run(session, limit=10)

    from sqlalchemy import func, select

    count = session.execute(select(func.count()).select_from(SentimentMetric)).scalar_one()
    assert count == 10


@respx.mock
def test_collector_retries_then_succeeds(fixtures_dir, sqlite_url, fake_clock):
    payload = _payload(fixtures_dir)
    route = respx.get(FNG_URL)
    route.side_effect = [
        httpx.Response(429),
        httpx.Response(200, json=payload),
    ]

    engine = make_engine(sqlite_url)
    init_db(engine)
    session = make_session_factory(engine)()

    client = ResilientClient(
        retry=RetryPolicy(max_attempts=3, backoff_base=0.1),
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    collector = SentimentCollector(client=client)
    n = collector.run(session, limit=10)
    assert n == 10
