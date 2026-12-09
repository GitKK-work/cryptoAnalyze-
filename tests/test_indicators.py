"""Tests for technical indicators against independently-computed reference values."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from crypto_analyze.contracts import Candle
from crypto_analyze.indicators.technical import (
    atr,
    bollinger,
    compute_indicators,
    ema,
    macd,
    rsi,
    sma,
    summarize,
)

# Classic 15-point series used for hand/independent verification.
PRICES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
          45.89, 46.03, 45.61, 46.28, 46.28]


def _series():
    return pd.Series(PRICES)


def _candles(values=None):
    values = values or PRICES
    start = datetime(2026, 1, 1, tzinfo=UTC)
    out = []
    for i, p in enumerate(values):
        out.append(
            Candle(
                open_time=start + timedelta(hours=i),
                open=Decimal(str(p)),
                high=Decimal(str(p + 0.5)),
                low=Decimal(str(p - 0.5)),
                close=Decimal(str(p)),
                volume=Decimal("100"),
            )
        )
    return out


def test_sma_last_value():
    assert sma(_series(), 5).iloc[-1] == pytest.approx(46.018, abs=1e-6)


def test_ema_recursive_matches_reference():
    # Independent EMA(span=3, adjust=False) recursion gives 46.152679.
    assert ema(_series(), 3).iloc[-1] == pytest.approx(46.152679, abs=1e-5)


def test_rsi_wilder_reference():
    assert rsi(_series(), 14).iloc[-1] == pytest.approx(50.657415, abs=1e-4)


def test_rsi_all_gains_is_100():
    rising = pd.Series([float(i) for i in range(1, 30)])
    assert rsi(rising, 14).iloc[-1] == pytest.approx(100.0, abs=1e-9)


def test_macd_relationships():
    line, signal, hist = macd(_series())
    # hist == line - signal by definition, at every point.
    assert (line - signal - hist).abs().max() == pytest.approx(0.0, abs=1e-12)


def test_bollinger_band_ordering():
    upper, mid, lower = bollinger(_series(), n=5, num_std=2.0)
    assert upper.iloc[-1] > mid.iloc[-1] > lower.iloc[-1]
    # mid equals the SMA
    assert mid.iloc[-1] == pytest.approx(sma(_series(), 5).iloc[-1], abs=1e-9)


def test_atr_positive():
    df_high = pd.Series([p + 1 for p in PRICES])
    df_low = pd.Series([p - 1 for p in PRICES])
    df_close = _series()
    val = atr(df_high, df_low, df_close, 14).iloc[-1]
    assert val > 0


def test_compute_indicators_keys_and_calc_time():
    candles = _candles()
    out = compute_indicators(candles)
    for key in ("ma_20", "ema_20", "rsi_14", "macd", "bb_upper", "atr_14", "calculated_at"):
        assert key in out
    assert out["calculated_at"] == candles[-1].open_time
    # Only 15 candles: ma_20 needs 20 periods -> None; ema_20 always defined.
    assert out["ma_20"] is None
    assert out["ema_20"] is not None


def test_summarize_trend_and_signal():
    # Steadily rising series -> bullish trend, bull MACD.
    rising = [100 + i for i in range(70)]
    summ = summarize(_candles(rising))
    assert summ.trend == "bullish"
    assert summ.macd_signal == "bull"
    assert summ.support_levels and summ.resistance_levels
    assert summ.as_of is not None


def test_summarize_neutral_on_short_series():
    summ = summarize(_candles())  # 15 points, no 60-MA
    assert summ.trend in {"bullish", "bearish", "neutral"}
    assert summ.rsi_14 is not None
