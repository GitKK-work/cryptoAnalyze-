"""Assemble the LLM/human report context (方案 §6.5)."""

from __future__ import annotations

from datetime import UTC, datetime

from crypto_analyze.contracts import (
    Evidence,
    MarketSnapshot,
    OnchainSummary,
    ReportContext,
    ScoreResult,
    TechnicalSummary,
)

# Dimensions the report expects; any not backed by data lands in missing_data.
_EXPECTED_DIMENSIONS = ("technical", "funding", "onchain", "sentiment", "risk")


def build_report_context(
    *,
    token: dict,
    now: datetime,
    market_snapshot: MarketSnapshot | None = None,
    technical_summary: TechnicalSummary | None = None,
    onchain_summary: OnchainSummary | None = None,
    score: ScoreResult | None = None,
    wallet_events: list[dict] | None = None,
    news_events: list[dict] | None = None,
    risk_flags: list[str] | None = None,
    evidence: list[Evidence] | None = None,
    triggers: list[str] | None = None,
    invalidations: list[str] | None = None,
    conclusion: str = "",
) -> ReportContext:
    """Build a ReportContext. `now` is injected (never datetime.now at import).

    missing_data is derived from the score's dimension availability when present,
    so a downed data source is explicitly surfaced rather than silently zero-filled.
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)

    missing_data: list[str] = []
    if score is not None and score.dimensions:
        missing_data = [d.name for d in score.dimensions if not d.available]
    else:
        # No score yet: mark every expected dimension that lacks a summary.
        if onchain_summary is None or not onchain_summary.available:
            missing_data.append("onchain")

    data_completeness = score.data_completeness if score is not None else (
        1.0 - len(missing_data) / len(_EXPECTED_DIMENSIONS)
    )

    return ReportContext(
        token=token,
        generated_at=now,
        data_completeness=round(data_completeness, 4),
        market_snapshot=market_snapshot,
        technical_summary=technical_summary,
        onchain_summary=onchain_summary,
        score=score,
        wallet_events=wallet_events or [],
        news_events=news_events or [],
        risk_flags=risk_flags or [],
        missing_data=missing_data,
        evidence=evidence or [],
        triggers=triggers or [],
        invalidations=invalidations or [],
        conclusion=conclusion,
    )
