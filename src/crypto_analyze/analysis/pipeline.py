"""End-to-end analysis pipeline: candles -> indicators -> score -> report context.

Shared by the CLI and the e2e test so both exercise the same wiring.
Non-market dimensions are marked unavailable in the MVP slice, exercising the
weight-renormalization and missing-data paths (方案 §7.2).
"""

from __future__ import annotations

from datetime import UTC, datetime

from crypto_analyze.analysis.report_context import build_report_context
from crypto_analyze.analysis.scoring import score as score_fn
from crypto_analyze.collectors.market import build_market_snapshot
from crypto_analyze.contracts import (
    Candle,
    Evidence,
    OnchainSummary,
    ReportContext,
)
from crypto_analyze.indicators.technical import summarize


def _technical_signals(summary) -> dict:
    """Map a TechnicalSummary into normalized [0,1] signals for scoring."""
    trend_map = {"bullish": 1.0, "neutral": 0.5, "bearish": 0.0}
    macd_map = {"bull": 1.0, "neutral": 0.5, "bear": 0.0}
    rsi = summary.rsi_14 if summary.rsi_14 is not None else 50.0
    # RSI piecewise: 30->bearish(0.2), 50->0.5, 70->overbought caps at 0.8.
    rsi_sig = max(0.0, min(1.0, rsi / 100.0))
    return {
        "trend": trend_map.get(summary.trend, 0.5),
        "rsi": rsi_sig,
        "macd": macd_map.get(summary.macd_signal, 0.5),
        "volatility": 0.5,  # neutral placeholder in MVP
    }


def analyze_candles(
    candles: list[Candle],
    *,
    token: dict,
    now: datetime | None = None,
    source: str = "binance",
    fear_greed: float | None = None,
) -> ReportContext:
    """Run the MVP vertical slice and return a ready-to-render ReportContext.

    `fear_greed` (0-100): when provided (e.g. from the sentiment collector), the
    sentiment dimension becomes available and contributes to the score; otherwise
    it is marked missing and weights renormalize over the remaining dimensions.
    """
    if now is None:
        now = datetime.now(UTC)

    snapshot = build_market_snapshot(candles, source=source, now=now)
    tech = summarize(candles, now=now)

    signals = {"technical": _technical_signals(tech)}
    availability = {
        "technical": True,
        "funding": False,
        "onchain": False,
        "sentiment": False,
        "risk": False,
    }
    evidence = [
        Evidence(claim=f"现价 {snapshot.price}", source=source, as_of=snapshot.as_of),
        Evidence(claim=f"趋势 {tech.trend}", source="technical", as_of=now),
    ]

    if fear_greed is not None:
        # Fear&Greed 0-100 maps directly to a [0,1] sentiment signal.
        fg_sig = max(0.0, min(1.0, fear_greed / 100.0))
        signals["sentiment"] = {"fear_greed": fg_sig, "social_volume": 0.5, "news_bias": 0.5}
        availability["sentiment"] = True
        evidence.append(
            Evidence(claim=f"Fear&Greed {fear_greed:.0f}", source="alternative.me", as_of=now)
        )

    result = score_fn(signals, availability=availability)

    onchain = OnchainSummary(available=False)

    available_dims = [k for k, v in availability.items() if v]
    conclusion = (
        f"基于{ '、'.join(available_dims) }维度，{token.get('symbol','?')} 当前趋势为 {tech.trend}，"
        f"综合评分 {result.total:.1f}（数据完整度 {result.data_completeness:.0%}，缺失维度已降权）。"
    )
    triggers = [f"突破阻力 {tech.resistance_levels[0]} 强化上行" ] if tech.resistance_levels else []
    invalidations = [f"跌破支撑 {tech.support_levels[0]} 判断失效"] if tech.support_levels else []

    return build_report_context(
        token=token,
        now=now,
        market_snapshot=snapshot,
        technical_summary=tech,
        onchain_summary=onchain,
        score=result,
        evidence=evidence,
        triggers=triggers,
        invalidations=invalidations,
        conclusion=conclusion,
    )
