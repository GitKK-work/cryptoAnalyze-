"""Tests for market normalization and snapshot building. No network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

from crypto_analyze.collectors.market import MarketCollector, build_market_snapshot
from crypto_analyze.normalizers.market import candles_to_rows, parse_ohlcv


def _load(fixtures_dir):
    return json.loads((fixtures_dir / "eth_ohlcv.json").read_text())


def test_parse_ohlcv_shapes(fixtures_dir):
    rows = _load(fixtures_dir)
    # `now` far in the future => every candle closed.
    candles = parse_ohlcv(rows, timeframe="1h", now=datetime(2030, 1, 1, tzinfo=UTC))
    assert len(candles) == len(rows)
    first = candles[0]
    assert first.open == Decimal("3000")
    assert first.close == Decimal("3010")
    assert first.open_time == datetime(2026, 1, 1, tzinfo=UTC)
    assert all(c.is_closed for c in candles)


def test_is_closed_logic(fixtures_dir):
    rows = _load(fixtures_dir)
    # Set `now` to exactly the open of the last candle: its period (open+1h) is
    # still forming => last candle not closed, all earlier ones closed.
    last_open = datetime.fromtimestamp(rows[-1][0] / 1000, tz=UTC)
    candles = parse_ohlcv(rows, timeframe="1h", now=last_open)
    assert candles[-1].is_closed is False
    assert candles[-2].is_closed is True


def test_snapshot_math(fixtures_dir):
    rows = _load(fixtures_dir)
    candles = parse_ohlcv(rows, timeframe="1h", now=datetime(2030, 1, 1, tzinfo=UTC))
    snap = build_market_snapshot(candles, source="binance")
    assert snap.price == Decimal("3240")  # last close
    assert snap.source == "binance"
    assert snap.volatility >= 0.0
    assert isinstance(snap.change_24h, float)
    # volume_24h is a positive sum over the trailing window
    assert snap.volume_24h > 0


def test_snapshot_empty_raises():
    import pytest

    with pytest.raises(ValueError):
        build_market_snapshot([], source="x")


def test_collector_uses_injected_exchange(fixtures_dir):
    rows = _load(fixtures_dir)

    class FakeExchange:
        def __init__(self, data):
            self.data = data
            self.calls = []

        def fetch_ohlcv(self, symbol, timeframe, limit):
            self.calls.append((symbol, timeframe, limit))
            return self.data

    fake = FakeExchange(rows)
    collector = MarketCollector(fake, token_id=1, symbol="ETH/USDT", exchange_name="binance")
    raw = collector.fetch(timeframe="1h", limit=30)
    out_rows = collector.normalize(
        raw, timeframe="1h", now=datetime(2030, 1, 1, tzinfo=UTC)
    )
    assert len(out_rows) == len(rows)
    assert out_rows[0]["token_id"] == 1
    assert out_rows[0]["exchange"] == "binance"
    assert fake.calls == [("ETH/USDT", "1h", 30)]


def test_candles_to_rows_roundtrip(fixtures_dir):
    rows = _load(fixtures_dir)
    candles = parse_ohlcv(rows, timeframe="1h", now=datetime(2030, 1, 1, tzinfo=UTC))
    db_rows = candles_to_rows(
        candles, token_id=7, exchange="okx", timeframe="1h", source="okx"
    )
    assert db_rows[0]["token_id"] == 7
    assert db_rows[0]["source"] == "okx"
    assert "open_time" in db_rows[0]
