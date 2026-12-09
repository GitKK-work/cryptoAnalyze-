"""Onchain collector: Etherscan-family APIs (requires an API key).

Without a key the collector degrades: fetch() raises a clear, catchable error
that BaseCollector records as a failed run (status=failed) rather than crashing
the whole pipeline. Supplied data is deduped on the onchain_flows UNIQUE key.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.base import BaseCollector
from crypto_analyze.config import get_settings
from crypto_analyze.db.models import OnchainFlow
from crypto_analyze.normalizers.onchain import now_utc, parse_token_supply

# Etherscan v2 multichain endpoint; chainid selects the network.
ETHERSCAN_URL = "https://api.etherscan.io/v2/api"
_CHAIN_IDS = {"ethereum": 1, "bsc": 56, "arbitrum": 42161, "polygon": 137, "base": 8453}


class MissingApiKey(RuntimeError):
    """Raised when an onchain source needs a key that isn't configured."""


class OnchainCollector(BaseCollector):
    data_type = "onchain"
    source = "etherscan"
    model = OnchainFlow
    conflict_cols = ["token_id", "chain", "metric", "observed_at", "source"]

    def __init__(
        self,
        *,
        token_id: int,
        contract_address: str,
        chain: str = "ethereum",
        decimals: int | None = 18,
        api_key: str | None = None,
        client: ResilientClient | None = None,
    ) -> None:
        self.token_id = token_id
        self.contract_address = contract_address
        self.chain = chain
        self.decimals = decimals
        self.api_key = api_key if api_key is not None else get_settings().etherscan_api_key
        self.client = client or ResilientClient(
            rate_limit_per_sec=4.0,  # Etherscan free tier ~5 req/s
            retry=RetryPolicy(max_attempts=3, backoff_base=1.0),
            cache_ttl=300.0,
            proxy=get_settings().proxy_for("onchain"),
        )

    def _chain_id(self) -> int:
        if self.chain not in _CHAIN_IDS:
            raise ValueError(f"unsupported chain for etherscan: {self.chain}")
        return _CHAIN_IDS[self.chain]

    def fetch(self, **_: Any) -> dict:
        if not self.api_key:
            raise MissingApiKey(
                "ETHERSCAN_API_KEY not configured; set it in .env to enable onchain collection."
            )
        params = {
            "chainid": self._chain_id(),
            "module": "stats",
            "action": "tokensupply",
            "contractaddress": self.contract_address,
            "apikey": self.api_key,
        }
        resp = self.client.get(ETHERSCAN_URL, params=params)
        resp.raise_for_status()
        return resp.json()

    def normalize(self, raw: dict, *, observed_at: datetime | None = None, **_: Any) -> list[dict]:
        return parse_token_supply(
            raw,
            token_id=self.token_id,
            chain=self.chain,
            observed_at=observed_at or now_utc(),
            decimals=self.decimals,
        )
