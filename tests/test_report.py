"""Tests for report context assembly and rendering."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from crypto_analyze.analysis.report_context import build_report_context
from crypto_analyze.contracts import (
    DimensionScore,
    Evidence,
    MarketSnapshot,
    OnchainSummary,
    ScoreResult,
    TechnicalSummary,
)
from crypto_analyze.reports.html import render_html
from crypto_analyze.reports.markdown import render_markdown

FIXED_NOW = datetime(2026, 6, 9, 0, 0, 0, tzinfo=UTC)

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


def _full_context(missing_onchain: bool = False):
    dims = [
        DimensionScore(name="technical", score_0_100=80, weight=0.25, available=True),
        DimensionScore(name="funding", score_0_100=60, weight=0.25, available=True),
        DimensionScore(name="onchain", score_0_100=0, weight=0.20, available=not missing_onchain),
        DimensionScore(name="sentiment", score_0_100=55, weight=0.15, available=True),
        DimensionScore(name="risk", score_0_100=70, weight=0.15, available=True),
    ]
    score = ScoreResult(
        total=68.5,
        sub_scores={d.name: d.score_0_100 for d in dims},
        risk_level="moderate-strong",
        data_completeness=0.80 if missing_onchain else 1.0,
        dimensions=dims,
    )
    onchain = OnchainSummary(
        exchange_netflow=-1200.0,
        active_addresses_change=0.05,
        as_of=FIXED_NOW,
        source="etherscan",
        available=not missing_onchain,
    )
    return build_report_context(
        token={"symbol": "ETH", "name": "Ethereum", "chain": "ethereum"},
        now=FIXED_NOW,
        market_snapshot=MarketSnapshot(
            price=Decimal("3240"),
            change_24h=4.2,
            volume_24h=Decimal("50000"),
            volatility=0.012,
            as_of=FIXED_NOW,
            source="binance",
        ),
        technical_summary=TechnicalSummary(
            trend="bullish", rsi_14=58.0, macd_signal="bull",
            support_levels=[3100.0], resistance_levels=[3300.0], as_of=FIXED_NOW,
        ),
        onchain_summary=onchain,
        score=score,
        news_events=[{"title": "ETF inflows hit record", "source": "CoinDesk"}],
        risk_flags=["近期有代币解锁"],
        evidence=[Evidence(claim="现价 3240", source="binance", as_of=FIXED_NOW)],
        triggers=["突破 3300 阻力确认上行"],
        invalidations=["跌破 3100 支撑则看跌"],
        conclusion="资金面与技术面共振偏强。",
    )


def test_all_ten_sections_present():
    md = render_markdown(_full_context())
    for header in SECTION_HEADERS:
        assert header in md, f"missing section: {header}"


def test_score_and_risk_rendered():
    md = render_markdown(_full_context())
    assert "68.5" in md
    assert "moderate-strong" in md


def test_evidence_rendered():
    md = render_markdown(_full_context())
    assert "现价 3240" in md
    assert "binance" in md


def test_triggers_and_invalidations():
    md = render_markdown(_full_context())
    assert "突破 3300 阻力确认上行" in md
    assert "跌破 3100 支撑则看跌" in md


def test_missing_data_note_appears():
    ctx = _full_context(missing_onchain=True)
    assert "onchain" in ctx.missing_data
    md = render_markdown(ctx)
    assert "数据缺失" in md
    assert "onchain" in md


def test_no_missing_note_when_complete():
    ctx = _full_context(missing_onchain=False)
    assert ctx.missing_data == []
    md = render_markdown(ctx)
    assert "⚠️ **数据缺失**" not in md


def test_generated_at_is_fixed():
    md = render_markdown(_full_context())
    assert "2026-06-09T00:00:00+00:00" in md


def test_html_render_has_structure():
    html_out = render_html(_full_context())
    assert "<!DOCTYPE html>" in html_out
    assert "<h1>" in html_out
    assert "ETH" in html_out
    # missing-data variant surfaces a blockquote
    html_missing = render_html(_full_context(missing_onchain=True))
    assert "<blockquote>" in html_missing


def test_low_completeness_warning():
    # Build a context whose score completeness is very low.
    dims = [
        DimensionScore(name="technical", score_0_100=80, weight=0.25, available=True),
        DimensionScore(name="funding", score_0_100=0, weight=0.25, available=False),
        DimensionScore(name="onchain", score_0_100=0, weight=0.20, available=False),
        DimensionScore(name="sentiment", score_0_100=0, weight=0.15, available=False),
        DimensionScore(name="risk", score_0_100=0, weight=0.15, available=False),
    ]
    score = ScoreResult(total=80, risk_level="strong", data_completeness=0.25, dimensions=dims)
    ctx = build_report_context(
        token={"symbol": "FOO"}, now=FIXED_NOW, score=score,
    )
    md = render_markdown(ctx)
    assert "数据完整度不足" in md
