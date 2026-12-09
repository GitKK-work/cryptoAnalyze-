"""Shared pydantic data shapes used across modules.

These are THE contracts. Collectors, indicators, scoring, and report modules
all import from here rather than inventing their own shapes.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------- #
# Market
# --------------------------------------------------------------------------- #


class Candle(BaseModel):
    """A single OHLCV candle. Times are timezone-aware UTC."""

    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    is_closed: bool = True


class MarketSnapshot(BaseModel):
    price: Decimal
    change_24h: float
    volume_24h: Decimal
    volatility: float
    as_of: datetime
    source: str


# --------------------------------------------------------------------------- #
# Technical
# --------------------------------------------------------------------------- #


class TechnicalSummary(BaseModel):
    trend: str = "neutral"  # bullish | bearish | neutral
    rsi_14: float | None = None
    macd_signal: str = "neutral"  # bull | bear | neutral
    support_levels: list[float] = Field(default_factory=list)
    resistance_levels: list[float] = Field(default_factory=list)
    as_of: datetime | None = None


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #


class DimensionScore(BaseModel):
    name: str
    score_0_100: float
    weight: float
    available: bool = True
    signals: dict[str, float] = Field(default_factory=dict)


class ScoreResult(BaseModel):
    total: float
    sub_scores: dict[str, float] = Field(default_factory=dict)
    risk_level: str = "medium"
    data_completeness: float = 1.0
    liquidity_penalty: float = 1.0
    dimensions: list[DimensionScore] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #


class Evidence(BaseModel):
    claim: str
    source: str
    as_of: datetime | None = None


class OnchainSummary(BaseModel):
    exchange_netflow: float | None = None
    active_addresses_change: float | None = None
    whale_activity: list[dict] = Field(default_factory=list)
    as_of: datetime | None = None
    source: str | None = None
    available: bool = False


class ReportContext(BaseModel):
    token: dict
    generated_at: datetime
    data_completeness: float = 1.0
    market_snapshot: MarketSnapshot | None = None
    technical_summary: TechnicalSummary | None = None
    onchain_summary: OnchainSummary | None = None
    wallet_events: list[dict] = Field(default_factory=list)
    news_events: list[dict] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    score: ScoreResult | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)
    invalidations: list[str] = Field(default_factory=list)
    conclusion: str = ""
