"""Signal normalization and dimension weight renormalization (方案 §7.1, §7.2)."""

from __future__ import annotations

import statistics
from collections.abc import Sequence

from crypto_analyze.contracts import DimensionScore


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def zscore(value: float, series: Sequence[float]) -> float:
    """Map a value to [0,1] via its z-score within `series`, squashed.

    Uses a logistic-ish linear squash: z in [-3,3] -> [0,1], clamped.
    """
    vals = [float(v) for v in series]
    if len(vals) < 2:
        return 0.5
    mean = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0:
        return 0.5
    z = (value - mean) / sd
    return clamp01((z + 3.0) / 6.0)


def percentile(value: float, series: Sequence[float]) -> float:
    """Fraction of `series` values <= `value`, in [0,1]."""
    vals = sorted(float(v) for v in series)
    if not vals:
        return 0.5
    count = sum(1 for v in vals if v <= value)
    return clamp01(count / len(vals))


def piecewise_linear(value: float, breakpoints: list[tuple[float, float]]) -> float:
    """Interpolate `value` across (input, output) breakpoints sorted by input.

    Output is clamped to [0,1]. Outside the range, clamps to nearest endpoint.
    """
    if not breakpoints:
        return 0.5
    pts = sorted(breakpoints, key=lambda p: p[0])
    if value <= pts[0][0]:
        return clamp01(pts[0][1])
    if value >= pts[-1][0]:
        return clamp01(pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x0 <= value <= x1:
            if x1 == x0:
                return clamp01(y1)
            frac = (value - x0) / (x1 - x0)
            return clamp01(y0 + frac * (y1 - y0))
    return clamp01(pts[-1][1])


def apply_direction(score: float, direction: str) -> float:
    """`negative` direction inverts a [0,1] signal (low raw value = bullish)."""
    if direction == "negative":
        return clamp01(1.0 - score)
    return clamp01(score)


def weighted_aggregate(signals: dict[str, float], weights: dict[str, float]) -> float:
    """Weighted mean of [0,1] signals -> [0,1]. Missing weights default to equal."""
    if not signals:
        return 0.0
    total_w = 0.0
    acc = 0.0
    for key, val in signals.items():
        w = weights.get(key, 1.0)
        acc += w * clamp01(val)
        total_w += w
    return clamp01(acc / total_w) if total_w > 0 else 0.0


def renormalize_weights(dims: list[DimensionScore]) -> list[DimensionScore]:
    """Drop unavailable dimensions and rescale remaining weights to sum 1.0 (§7.2).

    Returns new DimensionScore objects with adjusted weights. If every dimension
    is unavailable, returns them unchanged (caller should treat as no data).
    """
    available = [d for d in dims if d.available]
    total = sum(d.weight for d in available)
    if not available or total <= 0:
        return dims
    return [
        d.model_copy(update={"weight": d.weight / total}) if d.available
        else d.model_copy(update={"weight": 0.0})
        for d in dims
    ]
