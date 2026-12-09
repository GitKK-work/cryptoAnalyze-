"""Weighted, explainable scoring engine (方案 §7).

Input model: callers pass each dimension's signals already normalized to [0,1]
(via analysis.normalize) along with an `available` flag. This module aggregates
signals -> dimension scores (0-100), renormalizes weights over available
dimensions (§7.2), applies a liquidity penalty (§7.3), and derives a risk level.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from crypto_analyze.analysis.normalize import renormalize_weights, weighted_aggregate
from crypto_analyze.config import get_settings
from crypto_analyze.contracts import DimensionScore, ScoreResult

_DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config" / "scoring.yaml"


def load_scoring_config(path: str | Path | None = None) -> dict:
    cfg_path = Path(path) if path else _DEFAULT_CONFIG
    if not cfg_path.exists():
        # Fall back to the configured config dir.
        cfg_path = get_settings().config_dir / "scoring.yaml"
    with open(cfg_path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _risk_level(total: float, bands: list[dict]) -> str:
    for band in sorted(bands, key=lambda b: b["min"], reverse=True):
        if total >= band["min"]:
            return band["level"]
    return "high-risk"


def score(
    dimension_signals: dict[str, dict[str, float]],
    *,
    availability: dict[str, bool] | None = None,
    liquidity_score: float | None = None,
    config: dict | None = None,
) -> ScoreResult:
    """Compute a 0-100 total score with per-dimension breakdown.

    dimension_signals: {dim_name: {signal_name: value_in_0_1}}. Signals are assumed
        already normalized and direction-adjusted by the caller.
    availability: {dim_name: bool}. Missing or False => dimension excluded (§7.2).
    liquidity_score: 0-1; below config threshold triggers the penalty (§7.3).
    """
    cfg = config or load_scoring_config()
    dim_cfg = cfg["dimensions"]
    availability = availability or {}

    # Build raw dimension scores (0-100) for every configured dimension.
    dims: list[DimensionScore] = []
    for name, spec in dim_cfg.items():
        base_weight = float(spec["weight"])
        sig_weights = {k: float(v.get("weight", 1.0)) for k, v in spec["signals"].items()}
        provided = dimension_signals.get(name, {})
        is_available = availability.get(name, bool(provided))

        if is_available and provided:
            agg = weighted_aggregate(provided, sig_weights)  # 0-1
            dim_score = agg * 100.0
        else:
            is_available = False
            dim_score = 0.0

        dims.append(
            DimensionScore(
                name=name,
                score_0_100=round(dim_score, 4),
                weight=base_weight,
                available=is_available,
                signals=provided,
            )
        )

    # data_completeness = sum of base weights of available dims (before renorm).
    data_completeness = round(sum(d.weight for d in dims if d.available), 4)

    # Renormalize weights over available dimensions, then weighted-sum.
    renormed = renormalize_weights(dims)
    total = sum(d.score_0_100 * d.weight for d in renormed if d.available)

    # Liquidity penalty (§7.3).
    liq = cfg.get("liquidity", {})
    penalty = 1.0
    if liquidity_score is not None and liquidity_score < float(liq.get("threshold", 0.0)):
        penalty = float(liq.get("factor", 1.0))
        total *= penalty

    total = round(max(0.0, min(100.0, total)), 4)
    risk_level = _risk_level(total, cfg.get("risk_bands", []))

    return ScoreResult(
        total=total,
        sub_scores={d.name: d.score_0_100 for d in dims},
        risk_level=risk_level,
        data_completeness=data_completeness,
        liquidity_penalty=penalty,
        dimensions=renormed,
    )
