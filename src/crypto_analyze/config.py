"""Application configuration via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Loaded from environment / .env. Defaults run on SQLite with no external keys."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database: SQLite by default (runs anywhere), PostgreSQL in production.
    database_url: str = Field(default="sqlite:///./crypto_analyze.db")

    # Optional API keys for paid/keyed sources. Absent keys => source degraded.
    coingecko_api_key: str | None = None
    etherscan_api_key: str | None = None
    cryptopanic_api_key: str | None = None

    # Proxy. Set proxy_url to route blocked sources (exchanges, some news feeds)
    # through a proxy. Supports http(s):// and socks5:// (socks needs httpx[socks]).
    # Per-source toggles let you proxy only what's blocked and leave reachable
    # sources (e.g. alternative.me) direct, avoiding needless proxy hops.
    proxy_url: str | None = None
    proxy_for_market: bool = True   # exchanges/CoinGecko are commonly geo-blocked
    proxy_for_news: bool = True     # some RSS/news feeds are blocked
    proxy_for_onchain: bool = False  # Etherscan usually reachable; opt-in
    proxy_for_sentiment: bool = False  # alternative.me reachable; opt-in

    # Data paths.
    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    raw_dir: Path = Field(default=PROJECT_ROOT / "data" / "raw")
    export_dir: Path = Field(default=PROJECT_ROOT / "data" / "exports")
    config_dir: Path = Field(default=PROJECT_ROOT / "config")

    # Logging.
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=True)

    def proxy_for(self, data_type: str) -> str | None:
        """Return the proxy URL to use for a data type, or None to go direct.

        data_type: 'market' | 'news' | 'onchain' | 'sentiment'. Unknown types
        default to no proxy.
        """
        if not self.proxy_url:
            return None
        enabled = {
            "market": self.proxy_for_market,
            "news": self.proxy_for_news,
            "onchain": self.proxy_for_onchain,
            "sentiment": self.proxy_for_sentiment,
        }.get(data_type, False)
        return self.proxy_url if enabled else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
