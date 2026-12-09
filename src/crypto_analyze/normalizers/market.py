"""Normalize raw OHLCV into canonical Candle objects."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from crypto_analyze.contracts import Candle

# Timeframe string -> duration. Extend as needed.
_TIMEFRAME_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


def timeframe_to_timedelta(timeframe: str) -> timedelta:
    if timeframe not in _TIMEFRAME_SECONDS:
        raise ValueError(f"unknown timeframe: {timeframe}")
    return timedelta(seconds=_TIMEFRAME_SECONDS[timeframe])


def parse_ohlcv(
    rows: list[list],
    *,
    timeframe: str = "1h",
    now: datetime | None = None,
) -> list[Candle]:
    """Convert ccxt-style OHLCV rows [ts_ms, open, high, low, close, volume] to Candles.

    A candle is marked is_closed=False when its close time (open_time + timeframe)
    is still in the future relative to `now` — i.e. the period is still forming.
    `now` is injected so behavior is deterministic in tests.
    """
    if now is None:
        now = datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)

    tf = timeframe_to_timedelta(timeframe)
    candles: list[Candle] = []
    for row in rows:
        ts_ms, o, h, low_, c, v = row[0], row[1], row[2], row[3], row[4], row[5]
        open_time = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
        close_time = open_time + tf
        candles.append(
            Candle(
                open_time=open_time,
                open=Decimal(str(o)),
                high=Decimal(str(h)),
                low=Decimal(str(low_)),
                close=Decimal(str(c)),
                volume=Decimal(str(v)),
                is_closed=close_time <= now,
            )
        )
    return candles


def candles_to_rows(
    candles: list[Candle],
    *,
    token_id: int,
    exchange: str,
    timeframe: str,
    source: str,
) -> list[dict]:
    """Turn Candles into DB row dicts for market_candles upsert."""
    return [
        {
            "token_id": token_id,
            "exchange": exchange,
            "timeframe": timeframe,
            "open_time": c.open_time,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
            "is_closed": c.is_closed,
            "source": source,
        }
        for c in candles
    ]
