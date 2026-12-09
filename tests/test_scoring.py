"""Tests for the scoring engine (方案 §7.2 renormalization, §7.3 liquidity penalty)."""

from __future__ import annotations

import pytest

from crypto_analyze.analysis.scoring import load_scoring_config, score


def test_full_data_happy_path():
    # All dimensions present; pick mid-range signals.
    signals = {
        "technical": {"trend": 0.8, "rsi": 0.6, "macd": 0.7, "volatility": 0.5},
        "funding": {"exchange_netflow": 0.6, "volume_change": 0.5, "large_transfer_bias": 0.5},
        "onchain": {"active_addresses_change": 0.5, "tx_count_change": 0.5, "holder_concentration": 0.5},
        "sentiment": {"fear_greed": 0.6, "social_volume": 0.5, "news_bias": 0.5},
        "risk": {"unlock_pressure": 0.5, "contract_risk": 0.5, "regulatory_risk": 0.5, "liquidity_risk": 0.5},
    }
    result = score(signals)
    assert 0 <= result.total <= 100
    assert result.data_completeness == pytest.approx(1.0, abs=1e-9)
    assert result.liquidity_penalty == 1.0
    assert set(result.sub_scores) == {"technical", "funding", "onchain", "sentiment", "risk"}
    assert result.risk_level in {"strong", "moderate-strong", "neutral", "weak", "high-risk"}


def test_missing_dimension_renormalizes_and_stays_in_range():
    # Onchain unavailable -> excluded; total still 0-100, completeness drops to 0.80.
    signals = {
        "technical": {"trend": 1.0, "rsi": 1.0, "macd": 1.0, "volatility": 1.0},
        "funding": {"exchange_netflow": 1.0, "volume_change": 1.0, "large_transfer_bias": 1.0},
        "sentiment": {"fear_greed": 1.0, "social_volume": 1.0, "news_bias": 1.0},
        "risk": {"unlock_pressure": 1.0, "contract_risk": 1.0, "regulatory_risk": 1.0, "liquidity_risk": 1.0},
    }
    availability = {"onchain": False}
    result = score(signals, availability=availability)
    assert 0 <= result.total <= 100
    # all available signals are 1.0 -> each dim is 100 -> renormalized total = 100
    assert result.total == pytest.approx(100.0, abs=1e-6)
    assert result.data_completeness == pytest.approx(0.80, abs=1e-9)
    onchain = next(d for d in result.dimensions if d.name == "onchain")
    assert onchain.available is False
    assert onchain.weight == 0.0


def test_renormalization_changes_total_vs_zero_fill():
    # With onchain missing but signals otherwise 0.5 everywhere, total should equal 50
    # (renormalized), NOT be dragged down by treating onchain as 0.
    signals = {
        "technical": {"trend": 0.5, "rsi": 0.5, "macd": 0.5, "volatility": 0.5},
        "funding": {"exchange_netflow": 0.5, "volume_change": 0.5, "large_transfer_bias": 0.5},
        "sentiment": {"fear_greed": 0.5, "social_volume": 0.5, "news_bias": 0.5},
        "risk": {"unlock_pressure": 0.5, "contract_risk": 0.5, "regulatory_risk": 0.5, "liquidity_risk": 0.5},
    }
    result = score(signals, availability={"onchain": False})
    assert result.total == pytest.approx(50.0, abs=1e-6)


def test_liquidity_penalty_applied():
    signals = {
        "technical": {"trend": 1.0, "rsi": 1.0, "macd": 1.0, "volatility": 1.0},
        "funding": {"exchange_netflow": 1.0, "volume_change": 1.0, "large_transfer_bias": 1.0},
        "onchain": {"active_addresses_change": 1.0, "tx_count_change": 1.0, "holder_concentration": 1.0},
        "sentiment": {"fear_greed": 1.0, "social_volume": 1.0, "news_bias": 1.0},
        "risk": {"unlock_pressure": 1.0, "contract_risk": 1.0, "regulatory_risk": 1.0, "liquidity_risk": 1.0},
    }
    full = score(signals, liquidity_score=1.0)
    penalized = score(signals, liquidity_score=0.1)  # below threshold 0.3
    assert full.total == pytest.approx(100.0, abs=1e-6)
    assert penalized.liquidity_penalty == pytest.approx(0.8)
    assert penalized.total == pytest.approx(80.0, abs=1e-6)


def test_config_loads():
    cfg = load_scoring_config()
    assert "dimensions" in cfg
    assert set(cfg["dimensions"]) == {"technical", "funding", "onchain", "sentiment", "risk"}
    base_total = sum(d["weight"] for d in cfg["dimensions"].values())
    assert base_total == pytest.approx(1.0, abs=1e-9)
