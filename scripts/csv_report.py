#!/usr/bin/env python3
"""Aggregate a CSV market-quotes file into a Markdown report.

Input CSV schema (header required):
    industry,coin,price,quantity

- ``industry``: string; empty values are treated as the literal industry name "unknown".
- ``coin``: string, required.
- ``price``: decimal number.
- ``quantity``: decimal number; empty values are treated as 0.

Output: a Markdown report containing one section per industry (coin count,
total quantity, quantity-weighted average price, top-3 coins by quantity) and
one section per coin (industry, price, quantity, total quantity across all
rows).
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path
from typing import NamedTuple


class Row(NamedTuple):
    industry: str
    coin: str
    price: float
    quantity: float


def parse_quantity(raw: str | None) -> float:
    if raw is None or raw.strip() == "":
        return 0.0
    return float(raw)


def load_rows(path: Path) -> list[Row]:
    rows: list[Row] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        required = {"industry", "coin", "price", "quantity"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            missing = sorted(required - set(reader.fieldnames or []))
            raise ValueError(f"CSV must have columns {sorted(required)}; missing: {missing}")
        for i, rec in enumerate(reader, start=2):
            coin = (rec.get("coin") or "").strip()
            if not coin:
                raise ValueError(f"line {i}: coin is required")
            industry = (rec.get("industry") or "").strip() or "unknown"
            price = float(rec.get("price") or 0.0)
            quantity = parse_quantity(rec.get("quantity"))
            rows.append(Row(industry, coin, price, quantity))
    return rows


def build_report(rows: list[Row]) -> str:
    industries: dict[str, list[Row]] = {}
    coin_totals: dict[str, float] = {}
    coin_last_price: dict[str, float] = {}
    coin_industry: dict[str, str] = {}

    for row in rows:
        industries.setdefault(row.industry, []).append(row)
        coin_totals[row.coin] = coin_totals.get(row.coin, 0.0) + row.quantity
        coin_last_price[row.coin] = row.price
        coin_industry[row.coin] = row.industry

    lines = ["# CSV Market-Quotes Report", ""]

    lines.append("## Per-Industry Summary")
    lines.append("")
    lines.append("| industry | coin count | total quantity | weighted avg price | top-3 coins by quantity |")
    lines.append("|---|---:|---:|---:|---|")
    for ind in sorted(industries):
        rows_i = industries[ind]
        coin_count = len({r.coin for r in rows_i})
        total_q = sum(r.quantity for r in rows_i)
        qty_sum = total_q
        if qty_sum > 0:
            wavg = sum(r.price * r.quantity for r in rows_i) / qty_sum
        else:
            # fall back to simple mean when all quantities are zero
            wavg = (sum(r.price for r in rows_i) / len(rows_i)) if rows_i else 0.0
        qty_by_coin: Counter[str] = Counter()
        for r in rows_i:
            qty_by_coin[r.coin] += r.quantity
        top3 = " ".join(f"{c}({q:.2f})" for c, q in qty_by_coin.most_common(3))
        lines.append(f"| {ind} | {coin_count} | {total_q:.2f} | {wavg:.4f} | {top3} |")

    lines.append("")
    lines.append("## Per-Coin Summary")
    lines.append("")
    lines.append("| coin | industry | price | quantity | total quantity |")
    lines.append("|---|---|---:|---:|---:|")
    for coin in sorted(coin_totals):
        lines.append(
            f"| {coin} | {coin_industry[coin]} | {coin_last_price[coin]:.4f} | "
            f"{coin_totals[coin]:.2f} | {coin_totals[coin]:.2f} |"
        )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Aggregate CSV market quotes into a Markdown report.")
    parser.add_argument("--input", default="scripts/fixtures/sample_quotes.csv", help="path to input CSV")
    parser.add_argument("--output", default="reports/summary.md", help="path to output Markdown")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.is_file():
        raise SystemExit(f"input CSV not found: {input_path}")

    rows = load_rows(input_path)
    report = build_report(rows)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
