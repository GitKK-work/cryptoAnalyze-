"""Wallet collector: Etherscan ERC-20 transfer history (requires an API key).

Watermark-driven: tracks the last-seen block per (wallet, chain) so re-runs only
pull new transfers. Rows dedup on the wallet_transactions composite PK.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from crypto_analyze.clients.http import ResilientClient, RetryPolicy
from crypto_analyze.collectors.base import BaseCollector
from crypto_analyze.collectors.onchain import _CHAIN_IDS, ETHERSCAN_URL, MissingApiKey
from crypto_analyze.config import get_settings
from crypto_analyze.db.models import WalletTransaction
from crypto_analyze.db.store import get_watermark, set_watermark
from crypto_analyze.normalizers.wallets import parse_tokentx


class WalletCollector(BaseCollector):
    data_type = "wallet_tx"
    source = "etherscan"
    model = WalletTransaction

    def __init__(
        self,
        *,
        wallet_address: str,
        chain: str = "ethereum",
        token_id: int | None = None,
        contract_address: str | None = None,
        api_key: str | None = None,
        client: ResilientClient | None = None,
    ) -> None:
        self.wallet_address = wallet_address.lower()
        self.chain = chain
        self.token_id = token_id
        self.contract_address = contract_address
        self.api_key = api_key if api_key is not None else get_settings().etherscan_api_key
        self.client = client or ResilientClient(
            rate_limit_per_sec=4.0,
            retry=RetryPolicy(max_attempts=3, backoff_base=1.0),
            proxy=get_settings().proxy_for("onchain"),
        )
        self._start_block = 0

    def _chain_id(self) -> int:
        if self.chain not in _CHAIN_IDS:
            raise ValueError(f"unsupported chain for etherscan: {self.chain}")
        return _CHAIN_IDS[self.chain]

    def fetch(self, *, start_block: int = 0, **_: Any) -> dict:
        if not self.api_key:
            raise MissingApiKey(
                "ETHERSCAN_API_KEY not configured; set it in .env to enable wallet collection."
            )
        params = {
            "chainid": self._chain_id(),
            "module": "account",
            "action": "tokentx",
            "address": self.wallet_address,
            "startblock": start_block,
            "endblock": 99999999,
            "sort": "asc",
            "apikey": self.api_key,
        }
        if self.contract_address:
            params["contractaddress"] = self.contract_address
        resp = self.client.get(ETHERSCAN_URL, params=params)
        resp.raise_for_status()
        return resp.json()

    def normalize(self, raw: dict, **_: Any) -> list[dict]:
        return parse_tokentx(
            raw,
            wallet_address=self.wallet_address,
            chain=self.chain,
            token_id=self.token_id,
        )

    def run(self, session: Session, *, token_id: int | None = None, **kwargs: Any) -> int:
        """Incremental run: resume from the stored block watermark, then advance it."""
        scope = self.wallet_address
        cursor = get_watermark(session, token_id or 0, self.data_type, self.source, scope)
        start_block = int(cursor) + 1 if cursor else 0
        written = super().run(session, token_id=token_id, start_block=start_block, **kwargs)

        # Advance the watermark to the max block we just ingested.
        rows = session.query(WalletTransaction).filter(
            WalletTransaction.chain == self.chain,
            WalletTransaction.wallet_address == self.wallet_address,
        ).all()
        max_block = max(
            (int(r.raw.get("blockNumber", 0)) for r in rows if r.raw), default=None
        )
        if max_block is not None:
            set_watermark(session, token_id or 0, self.data_type, self.source, str(max_block), scope)
        return written
