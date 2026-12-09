"""Market collector: fetch OHLCV via an injected exchange client, build snapshots."""

from __future__ import annotations

import statistics
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from crypto_analyze.collectors.base import BaseCollector
from crypto_analyze.contracts import Candle, MarketSnapshot
from crypto_analyze.db.models import MarketCandle
from crypto_analyze.normalizers.market import candles_to_rows, parse_ohlcv


class ExchangeClient(Protocol):
    """Minimal ccxt-like interface. Injected so tests never hit the network."""

    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int) -> list[list]: ...


class MarketCollector(BaseCollector):
    data_type = "candle"
    model = MarketCandle

    def __init__(
        self,
        exchange: ExchangeClient,
        *,
        token_id: int,
        symbol: str,
        exchange_name: str = "binance",
    ) -> None:
        self.exchange = exchange
        self.source = exchange_name
        self.token_id = token_id
        self.symbol = symbol
        self.exchange_name = exchange_name

    def fetch(self, *, timeframe: str = "1h", limit: int = 200, **_: Any) -> list[list]:
        return self.exchange.fetch_ohlcv(self.symbol, timeframe, limit)

    def normalize(
        self, raw: list[list], *, timeframe: str = "1h", now: datetime | None = None, **_: Any
    ) -> list[dict]:
        candles = parse_ohlcv(raw, timeframe=timeframe, now=now)
        return candles_to_rows(
            candles,
            token_id=self.token_id,
            exchange=self.exchange_name,
            timeframe=timeframe,
            source=self.source,
        )


def build_market_snapshot(
    candles: list[Candle],
    *,
    source: str = "unknown",
    now: datetime | None = None,
) -> MarketSnapshot:
    """Derive a point-in-time snapshot from a candle series.

    - price: last close
    - change_24h: pct change vs the close ~24h ago (best-effort by candle count)
    - volume_24h: sum of volume over the trailing window
    - volatility: stddev of per-candle log-ish returns (close-to-close pct)
    """
    if not candles:
        raise ValueError("cannot build snapshot from empty candles")

    closes = [float(c.close) for c in candles]
    price = candles[-1].close
    as_of = now or candles[-1].open_time

    # Returns for volatility.
    returns = [
        (closes[i] - closes[i - 1]) / closes[i - 1]
        for i in range(1, len(closes))
        if closes[i - 1] != 0
    ]
    volatility = statistics.pstdev(returns) if len(returns) >= 2 else 0.0

    # 24h change & volume: approximate by candle count when timeframe unknown here.
    # Use all available if fewer than a day's worth.
    ref_idx = max(0, len(closes) - 25)  # ~24 hourly candles back + current
    change_24h = (
        (closes[-1] - closes[ref_idx]) / closes[ref_idx] * 100.0
        if closes[ref_idx] != 0
        else 0.0
    )
    vol_window = candles[ref_idx:]
    volume_24h = sum((c.volume for c in vol_window), Decimal(0))

    return MarketSnapshot(
        price=price,
        change_24h=round(change_24h, 4),
        volume_24h=volume_24h,
        volatility=round(volatility, 6),
        as_of=as_of if as_of.tzinfo else as_of.replace(tzinfo=UTC),
        source=source,
    )
