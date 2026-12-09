"""Resilient HTTP client: rate limiting, retry/backoff, timeout, TTL cache.

All collectors share this. The transport is injectable so tests never hit the network.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from crypto_analyze.observability.logging import get_logger

log = get_logger("clients.http")

# Status codes worth retrying: rate limit + transient server errors.
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass
class TokenBucket:
    """Simple token-bucket rate limiter. `clock`/`sleep` are injectable for tests."""

    rate_per_sec: float
    capacity: float
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    _tokens: float = field(init=False, default=0.0)
    _last: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        self._tokens = self.capacity
        self._last = self.clock()

    def acquire(self, amount: float = 1.0) -> None:
        if self.rate_per_sec <= 0:
            return
        while True:
            now = self.clock()
            elapsed = now - self._last
            self._last = now
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate_per_sec)
            if self._tokens >= amount:
                self._tokens -= amount
                return
            deficit = amount - self._tokens
            self.sleep(deficit / self.rate_per_sec)


@dataclass
class RetryPolicy:
    max_attempts: int = 3
    backoff_base: float = 0.5  # seconds; grows base * 2**(attempt-1)
    backoff_cap: float = 30.0
    jitter: float = 0.1  # fractional jitter, deterministic (no RNG)


class ResilientClient:
    """Wraps httpx with rate limiting, retry/backoff, timeout, and optional TTL cache."""

    def __init__(
        self,
        base_url: str = "",
        *,
        rate_limit_per_sec: float = 0.0,
        retry: RetryPolicy | None = None,
        timeout_connect: float = 5.0,
        timeout_read: float = 20.0,
        cache_ttl: float = 0.0,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
        proxy: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.retry = retry or RetryPolicy()
        self.cache_ttl = cache_ttl
        self._sleep = sleep
        self._clock = clock
        self._cache: dict[str, tuple[float, httpx.Response]] = {}
        self._bucket = (
            TokenBucket(rate_limit_per_sec, max(1.0, rate_limit_per_sec), clock=clock, sleep=sleep)
            if rate_limit_per_sec > 0
            else None
        )
        if client is not None:
            self._client = client
            self._owns_client = False
        else:
            timeout = httpx.Timeout(connect=timeout_connect, read=timeout_read, write=timeout_read, pool=timeout_read)
            # proxy routes all requests through an http(s)/socks5 proxy. A custom
            # transport (used in tests) takes precedence and ignores proxy.
            client_kwargs: dict = {"base_url": base_url, "timeout": timeout, "transport": transport}
            if proxy and transport is None:
                client_kwargs["proxy"] = proxy
            self._client = httpx.Client(**client_kwargs)
            self._owns_client = True

    def _backoff_delay(self, attempt: int) -> float:
        raw = self.retry.backoff_base * (2 ** (attempt - 1))
        raw = min(raw, self.retry.backoff_cap)
        # Deterministic jitter derived from attempt (no Math.random equivalent).
        return raw * (1.0 + self.retry.jitter * ((attempt % 3) / 3.0))

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        cache_key = f"{method}:{url}:{kwargs.get('params')}"
        if self.cache_ttl > 0 and method.upper() == "GET":
            cached = self._cache.get(cache_key)
            if cached and (self._clock() - cached[0]) < self.cache_ttl:
                return cached[1]

        last_exc: Exception | None = None
        last_resp: httpx.Response | None = None
        for attempt in range(1, self.retry.max_attempts + 1):
            if self._bucket:
                self._bucket.acquire()
            try:
                resp = self._client.request(method, url, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                log.warning("http_transport_error", url=url, attempt=attempt, error=str(exc))
                if attempt < self.retry.max_attempts:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                raise
            if resp.status_code in RETRYABLE_STATUS and attempt < self.retry.max_attempts:
                last_resp = resp
                log.warning("http_retryable_status", url=url, status=resp.status_code, attempt=attempt)
                self._sleep(self._backoff_delay(attempt))
                continue
            if self.cache_ttl > 0 and method.upper() == "GET" and resp.status_code < 400:
                self._cache[cache_key] = (self._clock(), resp)
            return resp

        if last_resp is not None:
            return last_resp
        assert last_exc is not None
        raise last_exc

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> ResilientClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
