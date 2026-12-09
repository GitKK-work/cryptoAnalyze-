"""Offline end-to-end test: fixture -> indicators -> score -> report. No network."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from crypto_analyze.analysis.pipeline import analyze_candles
from crypto_analyze.db.store import init_db, make_engine, make_session_factory
from crypto_analyze.normalizers.market import parse_ohlcv
from crypto_analyze.reports.markdown import render_markdown

FIXED_NOW = datetime(2030, 1, 1, tzinfo=UTC)

SECTION_HEADERS = [
    "## 1. 结论摘要",
    "## 2. 价格与成交量",
    "## 3. 技术指标",
    "## 4. 链上资金流",
    "## 5. 钱包追踪",
    "## 6. 新闻与叙事",
    "## 7. 风险提示",
    "## 8. 触发条件",
    "## 9. 失效条件",
    "## 10. 数据来源",
]


def test_end_to_end_offline(fixtures_dir, sqlite_url):
    # DB is exercised to prove init works on a throwaway sqlite file.
    engine = make_engine(sqlite_url)
    init_db(engine)
    make_session_factory(engine)()

    rows = json.loads((fixtures_dir / "eth_ohlcv.json").read_text())
    candles = parse_ohlcv(rows, timeframe="1h", now=FIXED_NOW)
    assert candles, "fixture produced no candles"

    ctx = analyze_candles(candles, token={"symbol": "ETH", "chain": "ethereum"}, now=FIXED_NOW)

    # Score present and sane.
    assert ctx.score is not None
    assert 0 <= ctx.score.total <= 100

    # Non-market dimensions were unavailable -> appear in missing_data, completeness < 1.
    for dim in ("funding", "onchain", "sentiment", "risk"):
        assert dim in ctx.missing_data
    assert ctx.data_completeness < 1.0

    md = render_markdown(ctx)

    # All 10 sections present.
    for header in SECTION_HEADERS:
        assert header in md, f"missing section {header}"

    # Score rendered and data-missing notice present.
    assert f"{ctx.score.total:.1f}" in md
    assert "数据缺失" in md
    # Deterministic timestamp from injected `now`.
    assert "2030-01-01T00:00:00+00:00" in md
