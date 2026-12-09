"""Tests for proxy configuration and HTTP client proxy wiring."""

from __future__ import annotations

import httpx

from crypto_analyze.clients.http import ResilientClient
from crypto_analyze.config import Settings


def test_proxy_for_respects_toggles():
    s = Settings(
        proxy_url="http://127.0.0.1:7890",
        proxy_for_market=True,
        proxy_for_news=True,
        proxy_for_onchain=False,
        proxy_for_sentiment=False,
    )
    assert s.proxy_for("market") == "http://127.0.0.1:7890"
    assert s.proxy_for("news") == "http://127.0.0.1:7890"
    assert s.proxy_for("onchain") is None
    assert s.proxy_for("sentiment") is None
    assert s.proxy_for("unknown") is None


def test_proxy_for_none_when_no_url():
    s = Settings(proxy_url=None, proxy_for_market=True)
    # No proxy_url => every source goes direct regardless of toggles.
    assert s.proxy_for("market") is None
    assert s.proxy_for("news") is None


def test_client_accepts_proxy_without_error():
    # Constructing with a proxy URL must not raise (httpx 0.28 `proxy=` param).
    client = ResilientClient(base_url="http://example", proxy="http://127.0.0.1:7890")
    assert client._client is not None
    client.close()


def test_injected_transport_overrides_proxy():
    # A custom transport (tests) takes precedence; proxy is ignored, no network setup.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    client = ResilientClient(
        base_url="http://example",
        proxy="http://127.0.0.1:7890",
        transport=httpx.MockTransport(handler),
    )
    resp = client.get("/x")
    assert resp.json() == {"ok": True}
    client.close()
