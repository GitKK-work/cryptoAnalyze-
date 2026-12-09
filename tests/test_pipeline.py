"""Test the analysis pipeline wiring, including optional sentiment dimension."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from crypto_analyze.analysis.pipeline import analyze_candles
from crypto_analyze.normalizers.market import parse_ohlcv

FIXED = datetime(2030, 1, 1, tzinfo=UTC)


def _candles(fixtures_dir):
    rows = json.loads((fixtures_dir / "eth_ohlcv.json").read_text())
    return parse_ohlcv(rows, timeframe="1h", now=FIXED)


def test_pipeline_without_sentiment_marks_it_missing(fixtures_dir):
    ctx = analyze_candles(_candles(fixtures_dir), token={"symbol": "ETH"}, now=FIXED)
    assert "sentiment" in ctx.missing_data
    # technical present, 4 others missing -> completeness == technical weight (0.25)
    assert ctx.data_completeness == 0.25


def test_pipeline_with_sentiment_includes_dimension(fixtures_dir):
    ctx = analyze_candles(
        _candles(fixtures_dir), token={"symbol": "ETH"}, now=FIXED, fear_greed=75.0
    )
    assert "sentiment" not in ctx.missing_data
    # technical (0.25) + sentiment (0.15) available -> completeness 0.40
    assert abs(ctx.data_completeness - 0.40) < 1e-9
    # Evidence cites the Fear&Greed reading.
    assert any("Fear&Greed" in e.claim for e in ctx.evidence)
    # Score still bounded.
    assert 0 <= ctx.score.total <= 100
