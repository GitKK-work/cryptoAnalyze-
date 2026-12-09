"""Normalize Etherscan-style responses into onchain_flows rows."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal


def parse_token_supply(payload: dict, *, token_id: int, chain: str, observed_at: datetime,
                       decimals: int | None) -> list[dict]:
    """Etherscan `stats&action=tokensupply` -> a total_supply onchain metric.

    Response shape: {"status":"1","message":"OK","result":"<raw integer string>"}.
    """
    if str(payload.get("status")) != "1":
        return []
    raw_supply = payload.get("result")
    if raw_supply is None:
        return []
    value = Decimal(str(raw_supply))
    if decimals:
        value = value / (Decimal(10) ** decimals)
    return [
        {
            "token_id": token_id,
            "chain": chain,
            "observed_at": observed_at,
            "metric": "total_supply",
            "value": value,
            "unit": "token",
            "source": "etherscan",
            "confidence": Decimal("0.95"),
            "raw": payload,
        }
    ]


def parse_address_balance(
    payload: dict, *, token_id: int, chain: str, observed_at: datetime,
    metric: str, decimals: int | None, source: str = "etherscan",
) -> list[dict]:
    """Etherscan `account&action=tokenbalance` -> a balance metric (e.g. exchange holdings)."""
    if str(payload.get("status")) != "1":
        return []
    raw_bal = payload.get("result")
    if raw_bal is None:
        return []
    value = Decimal(str(raw_bal))
    if decimals:
        value = value / (Decimal(10) ** decimals)
    return [
        {
            "token_id": token_id,
            "chain": chain,
            "observed_at": observed_at,
            "metric": metric,
            "value": value,
            "unit": "token",
            "source": source,
            "confidence": Decimal("0.9"),
            "raw": payload,
        }
    ]


def now_utc() -> datetime:
    return datetime.now(UTC)
