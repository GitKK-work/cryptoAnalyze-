"""SQLAlchemy 2.0 ORM models for all tables in 方案.md §6.

Cross-dialect: DateTime(timezone=True) for UTC timestamps, Numeric for money,
JSON (-> JSONB on PostgreSQL), no PG-only column types. Creates on SQLite.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# SQLite auto-increments only INTEGER PRIMARY KEY, not BIGINT. This variant keeps
# BIGINT on PostgreSQL while giving SQLite an autoincrementing INTEGER PK.
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def _utc_now_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Token(Base):
    __tablename__ = "tokens"

    token_id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str | None] = mapped_column(String)
    chain: Mapped[str | None] = mapped_column(String)
    contract_address: Mapped[str | None] = mapped_column(String)
    decimals: Mapped[int | None] = mapped_column(Integer)
    coingecko_id: Mapped[str | None] = mapped_column(String)
    cmc_id: Mapped[str | None] = mapped_column(String)
    website: Mapped[str | None] = mapped_column(String)
    whitepaper_url: Mapped[str | None] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _utc_now_col()
    updated_at: Mapped[datetime] = _utc_now_col()

    __table_args__ = (
        UniqueConstraint("chain", "contract_address", name="uq_token_chain_contract"),
        UniqueConstraint("symbol", "chain", name="uq_token_symbol_chain"),
    )


class MarketCandle(Base):
    __tablename__ = "market_candles"

    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.token_id"), primary_key=True)
    exchange: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric)
    high: Mapped[Decimal | None] = mapped_column(Numeric)
    low: Mapped[Decimal | None] = mapped_column(Numeric)
    close: Mapped[Decimal | None] = mapped_column(Numeric)
    volume: Mapped[Decimal | None] = mapped_column(Numeric)
    quote_volume: Mapped[Decimal | None] = mapped_column(Numeric)
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    fetched_at: Mapped[datetime] = _utc_now_col()
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        Index("idx_candles_lookup", "token_id", "timeframe", "open_time"),
    )


class TechnicalIndicator(Base):
    __tablename__ = "technical_indicators"

    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.token_id"), primary_key=True)
    exchange: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    ma_20: Mapped[Decimal | None] = mapped_column(Numeric)
    ma_60: Mapped[Decimal | None] = mapped_column(Numeric)
    ema_20: Mapped[Decimal | None] = mapped_column(Numeric)
    rsi_14: Mapped[Decimal | None] = mapped_column(Numeric)
    macd: Mapped[Decimal | None] = mapped_column(Numeric)
    macd_signal: Mapped[Decimal | None] = mapped_column(Numeric)
    bb_upper: Mapped[Decimal | None] = mapped_column(Numeric)
    bb_middle: Mapped[Decimal | None] = mapped_column(Numeric)
    bb_lower: Mapped[Decimal | None] = mapped_column(Numeric)
    atr_14: Mapped[Decimal | None] = mapped_column(Numeric)
    raw: Mapped[dict | None] = mapped_column(JSON)


class OnchainFlow(Base):
    __tablename__ = "onchain_flows"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    chain: Mapped[str] = mapped_column(String, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    unit: Mapped[str | None] = mapped_column(String)
    source: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric, default=0.8)
    fetched_at: Mapped[datetime] = _utc_now_col()
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        UniqueConstraint(
            "token_id", "chain", "metric", "observed_at", "source", name="uq_onchain_flow"
        ),
        Index("idx_flows_lookup", "token_id", "metric", "observed_at"),
    )


class TrackedWallet(Base):
    __tablename__ = "tracked_wallets"

    chain: Mapped[str] = mapped_column(String, primary_key=True)
    wallet_address: Mapped[str] = mapped_column(String, primary_key=True)
    label: Mapped[str | None] = mapped_column(String)
    label_source: Mapped[str | None] = mapped_column(String)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric, default=0.5)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = _utc_now_col()
    updated_at: Mapped[datetime] = _utc_now_col()


class WalletTransaction(Base):
    __tablename__ = "wallet_transactions"

    chain: Mapped[str] = mapped_column(String, primary_key=True)
    tx_hash: Mapped[str] = mapped_column(String, primary_key=True)
    wallet_address: Mapped[str] = mapped_column(String, primary_key=True)
    log_index: Mapped[int] = mapped_column(Integer, primary_key=True, default=0)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    block_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tx_type: Mapped[str | None] = mapped_column(String)
    amount: Mapped[Decimal | None] = mapped_column(Numeric)
    amount_usd: Mapped[Decimal | None] = mapped_column(Numeric)
    counterparty: Mapped[str | None] = mapped_column(String)
    direction: Mapped[str | None] = mapped_column(String)
    source: Mapped[str | None] = mapped_column(String)
    fetched_at: Mapped[datetime] = _utc_now_col()
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        ForeignKeyConstraint(
            ["chain", "wallet_address"],
            ["tracked_wallets.chain", "tracked_wallets.wallet_address"],
            name="fk_wallet_tx_wallet",
        ),
        Index("idx_wallet_tx_lookup", "chain", "wallet_address", "block_time"),
    )


class NewsItem(Base):
    __tablename__ = "news_items"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, nullable=False)
    url_canonical: Mapped[str] = mapped_column(String, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String)
    source: Mapped[str] = mapped_column(String, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = _utc_now_col()
    summary: Mapped[str | None] = mapped_column(String)
    sentiment: Mapped[Decimal | None] = mapped_column(Numeric)
    importance: Mapped[Decimal | None] = mapped_column(Numeric)
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        UniqueConstraint("url_canonical", name="uq_news_url_canonical"),
        Index("idx_news_lookup", "token_id", "published_at"),
    )


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    report_type: Mapped[str] = mapped_column(String, nullable=False)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    score: Mapped[Decimal | None] = mapped_column(Numeric)
    sub_scores: Mapped[dict | None] = mapped_column(JSON)
    risk_level: Mapped[str | None] = mapped_column(String)
    data_completeness: Mapped[Decimal | None] = mapped_column(Numeric)
    conclusion: Mapped[str | None] = mapped_column(String)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    report_markdown: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = _utc_now_col()


class SentimentMetric(Base):
    __tablename__ = "sentiment_metrics"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric, default=0.7)
    fetched_at: Mapped[datetime] = _utc_now_col()
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        UniqueConstraint("token_id", "metric", "observed_at", "source", name="uq_sentiment"),
    )


class HolderDistribution(Base):
    __tablename__ = "holder_distributions"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.token_id"))
    chain: Mapped[str] = mapped_column(String, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    holder_count: Mapped[int | None] = mapped_column(BigInteger)
    top10_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    top50_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    gini: Mapped[Decimal | None] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(String, nullable=False)
    fetched_at: Mapped[datetime] = _utc_now_col()
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        UniqueConstraint("token_id", "chain", "observed_at", "source", name="uq_holder_dist"),
    )


class IngestionWatermark(Base):
    __tablename__ = "ingestion_watermarks"

    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.token_id"), primary_key=True)
    data_type: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    scope: Mapped[str] = mapped_column(String, primary_key=True, default="")
    last_cursor: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = _utc_now_col()


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    data_type: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)
    token_id: Mapped[int | None] = mapped_column(BigInteger)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, nullable=False)
    rows_written: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String)
    meta: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (
        Index("idx_runs_recent", "data_type", "source", "started_at"),
    )
