"""Tests for normalization helpers (方案 §7.1, §7.2)."""

from __future__ import annotations

import pytest

from crypto_analyze.analysis.normalize import (
    apply_direction,
    clamp01,
    percentile,
    piecewise_linear,
    renormalize_weights,
    weighted_aggregate,
    zscore,
)
from crypto_analyze.contracts import DimensionScore


def test_clamp01():
    assert clamp01(-1) == 0.0
    assert clamp01(2) == 1.0
    assert clamp01(0.4) == 0.4


def test_zscore_mid_is_half():
    series = [10, 20, 30, 40, 50]
    # The mean (30) should map to 0.5.
    assert zscore(30, series) == pytest.approx(0.5, abs=1e-9)
    assert zscore(50, series) > 0.5
    assert zscore(10, series) < 0.5


def test_zscore_degenerate():
    assert zscore(5, [5, 5, 5]) == 0.5  # zero stddev
    assert zscore(5, [5]) == 0.5  # too few points


def test_percentile():
    series = [1, 2, 3, 4, 5]
    assert percentile(3, series) == pytest.approx(0.6)  # 3 of 5 <= 3
    assert percentile(0, series) == pytest.approx(0.0)
    assert percentile(10, series) == pytest.approx(1.0)


def test_piecewise_linear_interpolates():
    bp = [(0.0, 0.0), (50.0, 0.5), (100.0, 1.0)]
    assert piecewise_linear(25, bp) == pytest.approx(0.25)
    assert piecewise_linear(75, bp) == pytest.approx(0.75)
    # clamps outside range
    assert piecewise_linear(-10, bp) == 0.0
    assert piecewise_linear(200, bp) == 1.0


def test_apply_direction_inverts():
    assert apply_direction(0.8, "negative") == pytest.approx(0.2)
    assert apply_direction(0.8, "positive") == pytest.approx(0.8)


def test_weighted_aggregate():
    signals = {"a": 1.0, "b": 0.0}
    weights = {"a": 3.0, "b": 1.0}
    # (3*1 + 1*0) / 4 = 0.75
    assert weighted_aggregate(signals, weights) == pytest.approx(0.75)


def test_renormalize_weights_drops_unavailable():
    dims = [
        DimensionScore(name="technical", score_0_100=80, weight=0.25, available=True),
        DimensionScore(name="funding", score_0_100=60, weight=0.25, available=True),
        DimensionScore(name="onchain", score_0_100=0, weight=0.20, available=False),
        DimensionScore(name="sentiment", score_0_100=50, weight=0.15, available=True),
        DimensionScore(name="risk", score_0_100=70, weight=0.15, available=True),
    ]
    out = renormalize_weights(dims)
    # Available base weights: 0.25+0.25+0.15+0.15 = 0.80, rescaled to 1.0.
    avail_sum = sum(d.weight for d in out if d.available)
    assert avail_sum == pytest.approx(1.0, abs=1e-9)
    # Unavailable dim gets zero weight.
    onchain = next(d for d in out if d.name == "onchain")
    assert onchain.weight == 0.0
    # Technical's 0.25 / 0.80 = 0.3125.
    technical = next(d for d in out if d.name == "technical")
    assert technical.weight == pytest.approx(0.3125, abs=1e-9)


def test_renormalize_all_unavailable_unchanged():
    dims = [DimensionScore(name="x", score_0_100=0, weight=0.5, available=False)]
    out = renormalize_weights(dims)
    assert out == dims
