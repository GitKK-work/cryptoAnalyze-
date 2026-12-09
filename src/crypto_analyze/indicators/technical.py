"""Technical indicators in pure pandas/numpy (no pandas-ta / TA-Lib).

Conventions:
- RSI uses Wilder's smoothing (the classic 14-period definition).
- EMA uses pandas ewm(span=n, adjust=False) — standard recursive EMA.
- MACD = EMA(fast) - EMA(slow), signal = EMA(macd, signal_period).
- ATR uses Wilder's smoothing of True Range.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from crypto_analyze.contracts import Candle, TechnicalSummary


def sma(series: pd.Series, n: int) -> pd.Series:
    return series.rolling(window=n, min_periods=n).mean()


def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False).mean()


def rsi(series: pd.Series, n: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    # Wilder's smoothing == EMA with alpha = 1/n.
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss
    out = 100.0 - (100.0 / (1.0 + rs))
    # When avg_loss == 0 the RSI is 100 by definition.
    out = out.where(avg_loss != 0, 100.0)
    return out


def macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def bollinger(
    series: pd.Series, n: int = 20, num_std: float = 2.0
) -> tuple[pd.Series, pd.Series, pd.Series]:
    mid = sma(series, n)
    std = series.rolling(window=n, min_periods=n).std(ddof=0)
    upper = mid + num_std * std
    lower = mid - num_std * std
    return upper, mid, lower


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _candles_to_frame(candles: list[Candle]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open_time": [c.open_time for c in candles],
            "open": [float(c.open) for c in candles],
            "high": [float(c.high) for c in candles],
            "low": [float(c.low) for c in candles],
            "close": [float(c.close) for c in candles],
            "volume": [float(c.volume) for c in candles],
        }
    )


def _last(series: pd.Series) -> float | None:
    val = series.iloc[-1] if len(series) else np.nan
    return None if pd.isna(val) else float(val)


def compute_indicators(candles: list[Candle]) -> dict:
    """Compute the latest value of each indicator (matches technical_indicators cols)."""
    if not candles:
        raise ValueError("no candles")
    df = _candles_to_frame(candles)
    close = df["close"]
    macd_line, signal_line, _hist = macd(close)
    bb_u, bb_m, bb_l = bollinger(close)
    return {
        "ma_20": _last(sma(close, 20)),
        "ma_60": _last(sma(close, 60)),
        "ema_20": _last(ema(close, 20)),
        "rsi_14": _last(rsi(close, 14)),
        "macd": _last(macd_line),
        "macd_signal": _last(signal_line),
        "bb_upper": _last(bb_u),
        "bb_middle": _last(bb_m),
        "bb_lower": _last(bb_l),
        "atr_14": _last(atr(df["high"], df["low"], close, 14)),
        "calculated_at": candles[-1].open_time,
    }


def _swing_levels(df: pd.DataFrame, lookback: int = 20) -> tuple[list[float], list[float]]:
    window = df.tail(lookback)
    if window.empty:
        return [], []
    support = round(float(window["low"].min()), 4)
    resistance = round(float(window["high"].max()), 4)
    return [support], [resistance]


def summarize(candles: list[Candle], *, now: datetime | None = None) -> TechnicalSummary:
    """Produce a human/LLM-facing technical summary."""
    df = _candles_to_frame(candles)
    close = df["close"]

    ma_fast = _last(sma(close, 20))
    ma_slow = _last(sma(close, 60))
    rsi_val = _last(rsi(close, 14))
    macd_line, signal_line, _ = macd(close)
    macd_v, sig_v = _last(macd_line), _last(signal_line)

    if ma_fast is not None and ma_slow is not None:
        trend = "bullish" if ma_fast > ma_slow else "bearish" if ma_fast < ma_slow else "neutral"
    elif ma_fast is not None:
        # Not enough data for slow MA: fall back to price-vs-fast-MA.
        last_close = float(close.iloc[-1])
        trend = "bullish" if last_close > ma_fast else "bearish" if last_close < ma_fast else "neutral"
    else:
        trend = "neutral"

    if macd_v is not None and sig_v is not None:
        macd_signal = "bull" if macd_v > sig_v else "bear" if macd_v < sig_v else "neutral"
    else:
        macd_signal = "neutral"

    support, resistance = _swing_levels(df)
    as_of = now or candles[-1].open_time
    return TechnicalSummary(
        trend=trend,
        rsi_14=rsi_val,
        macd_signal=macd_signal,
        support_levels=support,
        resistance_levels=resistance,
        as_of=as_of if as_of.tzinfo else as_of.replace(tzinfo=UTC),
    )
