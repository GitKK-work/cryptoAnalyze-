"""Tests for the resilient HTTP client: retry, backoff, rate limiting."""

from __future__ import annotations

import httpx
import pytest

from crypto_analyze.clients.http import ResilientClient, RetryPolicy, TokenBucket


def test_retry_on_429_then_success(fake_clock):
    """A 429 followed by a 200 should succeed transparently."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, text="slow down")
        return httpx.Response(200, json={"ok": True})

    client = ResilientClient(
        base_url="http://test",
        retry=RetryPolicy(max_attempts=3, backoff_base=0.1),
        transport=httpx.MockTransport(handler),
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    resp = client.get("/data")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert calls["n"] == 2


def test_gives_up_after_max_attempts_on_persistent_5xx(fake_clock):
    """Persistent 503 should exhaust retries and return the last 503 response."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, text="unavailable")

    client = ResilientClient(
        base_url="http://test",
        retry=RetryPolicy(max_attempts=3, backoff_base=0.1),
        transport=httpx.MockTransport(handler),
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    resp = client.get("/data")
    assert resp.status_code == 503
    assert calls["n"] == 3


def test_timeout_is_retried_then_raised(fake_clock):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ReadTimeout("too slow", request=request)

    client = ResilientClient(
        base_url="http://test",
        retry=RetryPolicy(max_attempts=2, backoff_base=0.1),
        transport=httpx.MockTransport(handler),
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    with pytest.raises(httpx.ReadTimeout):
        client.get("/data")
    assert calls["n"] == 2


def test_token_bucket_throttles(fake_clock):
    """Bucket starts full; once drained, acquire advances the clock via sleep."""
    bucket = TokenBucket(
        rate_per_sec=2.0, capacity=2.0, clock=fake_clock, sleep=fake_clock.sleep
    )
    start = fake_clock.t
    bucket.acquire()
    bucket.acquire()
    assert fake_clock.t == start  # two tokens available immediately
    bucket.acquire()  # third must wait ~0.5s
    assert fake_clock.t > start


def test_get_cache_hit(fake_clock):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json={"n": calls["n"]})

    client = ResilientClient(
        base_url="http://test",
        cache_ttl=100.0,
        transport=httpx.MockTransport(handler),
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    r1 = client.get("/x")
    r2 = client.get("/x")
    assert r1.json() == r2.json()
    assert calls["n"] == 1  # second served from cache
