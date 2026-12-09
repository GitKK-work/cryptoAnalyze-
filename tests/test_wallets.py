"""Tests for wallet collector & tokentx normalization. Network-free via respx."""

from __future__ import annotations

from decimal import Decimal

import httpx
import respx

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.onchain import ETHERSCAN_URL
from crypto_analyze.collectors.wallets import WalletCollector
from crypto_analyze.db.models import Token, TrackedWallet, WalletTransaction
from crypto_analyze.db.store import init_db, make_engine, make_session_factory
from crypto_analyze.normalizers.wallets import (
    classify_direction,
    classify_tx_type,
    parse_tokentx,
)

WALLET = "0x1111111111111111111111111111111111111111"
BINANCE = "0x28c6c06298d514db089934071355e5743bf21d60"

TOKENTX = {
    "status": "1",
    "message": "OK",
    "result": [
        {  # incoming from a random address -> receive
            "hash": "0xaaa", "from": "0x9999999999999999999999999999999999999999",
            "to": WALLET, "value": "1000000000000000000", "tokenDecimal": "18",
            "timeStamp": "1767225600", "blockNumber": "100",
        },
        {  # outgoing to Binance -> exchange_deposit
            "hash": "0xbbb", "from": WALLET, "to": BINANCE,
            "value": "500000000000000000", "tokenDecimal": "18",
            "timeStamp": "1767229200", "blockNumber": "105",
        },
        {  # second transfer in the SAME tx hash -> log_index must differ
            "hash": "0xbbb", "from": WALLET, "to": "0x8888888888888888888888888888888888888888",
            "value": "250000000000000000", "tokenDecimal": "18",
            "timeStamp": "1767229200", "blockNumber": "105",
        },
    ],
}


def test_classify_direction():
    assert classify_direction(WALLET, "0xother", WALLET) == "in"
    assert classify_direction(WALLET, WALLET, "0xother") == "out"
    assert classify_direction(WALLET, "0xa", "0xb") == "unknown"


def test_classify_tx_type_exchange():
    assert classify_tx_type("out", BINANCE) == "exchange_deposit"
    assert classify_tx_type("in", BINANCE) == "exchange_withdraw"
    assert classify_tx_type("out", "0xrandom") == "send"
    assert classify_tx_type("in", "0xrandom") == "receive"


def test_parse_tokentx_decimals_and_logindex():
    rows = parse_tokentx(TOKENTX, wallet_address=WALLET, chain="ethereum", token_id=1)
    assert len(rows) == 3
    # decimals applied: 1e18 raw -> 1.0
    assert rows[0]["amount"] == Decimal("1")
    assert rows[0]["tx_type"] == "receive"
    # exchange deposit detected
    assert rows[1]["tx_type"] == "exchange_deposit"
    assert rows[1]["direction"] == "out"
    # same hash -> distinct log_index 0 and 1
    same_hash = [r for r in rows if r["tx_hash"] == "0xbbb"]
    assert sorted(r["log_index"] for r in same_hash) == [0, 1]


def test_parse_tokentx_error_status():
    assert parse_tokentx({"status": "0", "result": "rate limited"},
                         wallet_address=WALLET, chain="ethereum", token_id=1) == []


def _session(sqlite_url):
    engine = make_engine(sqlite_url)
    init_db(engine)
    session = make_session_factory(engine)()
    session.add(Token(token_id=1, symbol="ETH", chain="ethereum", decimals=18))
    session.add(TrackedWallet(chain="ethereum", wallet_address=WALLET, label="test"))
    session.commit()
    return session


@respx.mock
def test_collector_idempotent_and_watermark(sqlite_url):
    respx.get(ETHERSCAN_URL).mock(return_value=httpx.Response(200, json=TOKENTX))
    session = _session(sqlite_url)

    client = ResilientClient(retry=RetryPolicy(max_attempts=1))
    collector = WalletCollector(
        wallet_address=WALLET, chain="ethereum", token_id=1, api_key="TESTKEY", client=client
    )
    n1 = collector.run(session, token_id=1)
    assert n1 == 3
    collector.run(session, token_id=1)  # re-run, same data -> dedup on PK

    from sqlalchemy import func, select

    count = session.execute(select(func.count()).select_from(WalletTransaction)).scalar_one()
    assert count == 3

    # Watermark advanced to the max block seen (105).
    from crypto_analyze.db.store import get_watermark

    wm = get_watermark(session, 1, "wallet_tx", "etherscan", WALLET)
    assert wm == "105"
