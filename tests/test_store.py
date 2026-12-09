"""Tests for the storage layer: init, idempotent upsert, watermarks, audit."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select

from crypto_analyze.db.models import MarketCandle, Token
from crypto_analyze.db.store import (
    get_watermark,
    init_db,
    make_engine,
    make_session_factory,
    record_ingestion_run,
    set_watermark,
    upsert,
)


def _session(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    return make_session_factory(engine)()


def test_init_db_creates_tables(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    # create_all is idempotent; calling twice must not raise.
    init_db(engine)
    assert Token.__tablename__ in engine.dialect.get_table_names(engine.connect())


def test_upsert_token_idempotent(sqlite_url):
    session = _session(sqlite_url)
    row = {"token_id": 1, "symbol": "ETH", "chain": "ethereum", "name": "Ethereum"}
    upsert(session, Token, [row])
    upsert(session, Token, [{**row, "name": "Ethereum Updated"}])

    count = session.execute(select(func.count()).select_from(Token)).scalar_one()
    assert count == 1
    name = session.execute(select(Token.name).where(Token.token_id == 1)).scalar_one()
    assert name == "Ethereum Updated"  # conflict updated non-PK column


def test_upsert_candle_idempotent(sqlite_url):
    session = _session(sqlite_url)
    session.add(Token(token_id=1, symbol="ETH", chain="ethereum"))
    session.commit()

    candle = {
        "token_id": 1,
        "exchange": "binance",
        "timeframe": "1h",
        "open_time": datetime(2026, 1, 1, tzinfo=UTC),
        "open": 100,
        "high": 110,
        "low": 95,
        "close": 105,
        "volume": 1000,
        "source": "binance",
    }
    upsert(session, MarketCandle, [candle])
    upsert(session, MarketCandle, [candle])  # same PK again

    count = session.execute(select(func.count()).select_from(MarketCandle)).scalar_one()
    assert count == 1


def test_watermark_round_trip(sqlite_url):
    session = _session(sqlite_url)
    session.add(Token(token_id=1, symbol="ETH", chain="ethereum"))
    session.commit()

    assert get_watermark(session, 1, "candle", "binance", "1h") is None
    set_watermark(session, 1, "candle", "binance", "2026-01-01T00:00:00Z", "1h")
    assert get_watermark(session, 1, "candle", "binance", "1h") == "2026-01-01T00:00:00Z"

    # advancing the cursor updates in place (no duplicate watermark rows)
    set_watermark(session, 1, "candle", "binance", "2026-01-02T00:00:00Z", "1h")
    assert get_watermark(session, 1, "candle", "binance", "1h") == "2026-01-02T00:00:00Z"


def test_record_ingestion_run(sqlite_url):
    session = _session(sqlite_url)
    now = datetime.now(UTC)
    run_id = record_ingestion_run(
        session,
        data_type="candle",
        source="binance",
        started_at=now,
        finished_at=now,
        status="success",
        rows_written=42,
    )
    assert isinstance(run_id, int) and run_id > 0
