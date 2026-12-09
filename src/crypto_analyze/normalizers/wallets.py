"""Normalize Etherscan tokentx (ERC-20 transfers) into wallet_transactions rows."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

# A small, extensible set of known exchange deposit/hot wallets (lowercased).
# Real deployments load this from a labeled-address source; kept tiny here.
KNOWN_EXCHANGES: dict[str, str] = {
    "0x28c6c06298d514db089934071355e5743bf21d60": "binance",
    "0x21a31ee1afc51d94c2efccaa2092ad1028285549": "binance",
    "0xdfd5293d8e347dfe59e90efd55b2956a1343963d": "binance",
}


def classify_direction(wallet: str, from_addr: str, to_addr: str) -> str:
    w = wallet.lower()
    if to_addr.lower() == w:
        return "in"
    if from_addr.lower() == w:
        return "out"
    return "unknown"


def classify_tx_type(direction: str, counterparty: str) -> str:
    """Map (direction, counterparty) to a coarse behavior label.

    in from exchange  -> withdraw (exchange_outflow, often accumulation)
    out to exchange   -> deposit  (exchange_inflow, often distribution/sell)
    otherwise         -> receive / send (plain transfer).
    """
    cp = counterparty.lower()
    is_exchange = cp in KNOWN_EXCHANGES
    if direction == "in":
        return "exchange_withdraw" if is_exchange else "receive"
    if direction == "out":
        return "exchange_deposit" if is_exchange else "send"
    return "unknown"


def parse_tokentx(
    payload: dict,
    *,
    wallet_address: str,
    chain: str,
    token_id: int | None,
    decimals_override: int | None = None,
) -> list[dict]:
    """Etherscan `account&action=tokentx` -> wallet_transactions rows.

    Each result has hash, from, to, value, tokenDecimal, timeStamp, contractAddress.
    A single tx can carry multiple transfers; Etherscan returns each as a row but
    does not always provide a log index, so we derive one per (hash) occurrence.
    """
    if str(payload.get("status")) != "1":
        return []

    rows: list[dict] = []
    seen_hash_counts: dict[str, int] = {}
    for item in payload.get("result", []):
        tx_hash = item.get("hash")
        if not tx_hash:
            continue
        log_index = seen_hash_counts.get(tx_hash, 0)
        seen_hash_counts[tx_hash] = log_index + 1

        from_addr = item.get("from", "")
        to_addr = item.get("to", "")
        direction = classify_direction(wallet_address, from_addr, to_addr)
        counterparty = from_addr if direction == "in" else to_addr
        tx_type = classify_tx_type(direction, counterparty)

        decimals = decimals_override
        if decimals is None and item.get("tokenDecimal") is not None:
            decimals = int(item["tokenDecimal"])
        raw_value = item.get("value", "0")
        amount = Decimal(str(raw_value))
        if decimals:
            amount = amount / (Decimal(10) ** decimals)

        block_time = datetime.fromtimestamp(int(item.get("timeStamp", 0)), tz=UTC)

        rows.append(
            {
                "chain": chain,
                "tx_hash": tx_hash,
                "wallet_address": wallet_address.lower(),
                "log_index": log_index,
                "token_id": token_id,
                "block_time": block_time,
                "tx_type": tx_type,
                "amount": amount,
                "amount_usd": None,  # priced later when a price source is wired
                "counterparty": counterparty.lower() if counterparty else None,
                "direction": direction,
                "source": "etherscan",
                "raw": item,
            }
        )
    return rows
