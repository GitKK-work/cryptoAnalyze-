"""Tests for the onchain (Etherscan) collector. Network-free via respx."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
import respx

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.onchain import (
    ETHERSCAN_URL,
    MissingApiKey,
    OnchainCollector,
)
from crypto_analyze.db.models import OnchainFlow, Token
from crypto_analyze.db.store import init_db, make_engine, make_session_factory
from crypto_analyze.normalizers.onchain import parse_token_supply

FIXED = datetime(2026, 6, 9, tzinfo=UTC)
SUPPLY_OK = {"status": "1", "message": "OK", "result": "120500000000000000000000000"}


def test_parse_token_supply_applies_decimals():
    rows = parse_token_supply(
        SUPPLY_OK, token_id=1, chain="ethereum", observed_at=FIXED, decimals=18
    )
    assert len(rows) == 1
    # 120.5M tokens after dividing by 10^18.
    assert rows[0]["value"] == Decimal("120500000")
    assert rows[0]["metric"] == "total_supply"
    assert rows[0]["source"] == "etherscan"


def test_parse_token_supply_error_status():
    bad = {"status": "0", "message": "NOTOK", "result": "Invalid API Key"}
    assert parse_token_supply(bad, token_id=1, chain="ethereum", observed_at=FIXED, decimals=18) == []


def _session(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    session = make_session_factory(engine)()
    session.add(Token(token_id=1, symbol="ETH", chain="ethereum", decimals=18))
    session.commit()
    return session


@respx.mock
def test_collector_fetch_and_idempotent(sqlite_url):
    respx.get(ETHERSCAN_URL).mock(return_value=httpx.Response(200, json=SUPPLY_OK))
    session = _session(sqlite_url)

    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = OnchainCollector(
        token_id=1, contract_address="0xabc", chain="ethereum", decimals=18,
        api_key="TESTKEY", client=client,
    )
    n1 = collector.run(session, token_id=1, observed_at=FIXED)
    assert n1 == 1
    collector.run(session, token_id=1, observed_at=FIXED)  # same observed_at -> dedup

    from sqlalchemy import func, select

    count = session.execute(select(func.count()).select_from(OnchainFlow)).scalar_one()
    assert count == 1


def test_missing_key_degrades_to_failed_run(sqlite_url):
    """No API key: run records a failed ingestion_run and re-raises MissingApiKey."""
    session = _session(sqlite_url)
    collector = OnchainCollector(
        token_id=1, contract_address="0xabc", chain="ethereum", api_key="",
    )
    with pytest.raises(MissingApiKey):
        collector.run(session, token_id=1, observed_at=FIXED)

    from sqlalchemy import select

    from crypto_analyze.db.models import IngestionRun

    status = session.execute(
        select(IngestionRun.status).where(IngestionRun.data_type == "onchain")
    ).scalar_one()
    assert status == "failed"


def test_unsupported_chain_raises(sqlite_url):
    _session(sqlite_url)
    collector = OnchainCollector(
        token_id=1, contract_address="0xabc", chain="dogechain", api_key="K",
    )
    with pytest.raises(ValueError):
        collector.fetch()
