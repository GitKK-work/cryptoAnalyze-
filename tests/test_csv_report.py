"""Tests for scripts/csv_report.py using the sample fixture CSV."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURE_CSV = SCRIPTS_DIR / "fixtures" / "sample_quotes.csv"
SCRIPT = SCRIPTS_DIR / "csv_report.py"


def run_report(input_csv: Path, output_md: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_csv), "--output", str(output_md)],
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture
def sample_report(tmp_path: Path) -> str:
    out = tmp_path / "summary.md"
    proc = run_report(FIXTURE_CSV, out)
    assert proc.returncode == 0, f"script failed: {proc.stderr}"
    assert out.is_file(), f"output not created: {out}"
    return out.read_text(encoding="utf-8")


def test_sections_present(sample_report: str) -> None:
    assert "# CSV Market-Quotes Report" in sample_report
    assert "## Per-Industry Summary" in sample_report
    assert "## Per-Coin Summary" in sample_report


def test_industry_names_present(sample_report: str) -> None:
    for ind in ("DeFi", "NFT", "Stable"):
        assert f"| {ind} |" in sample_report, f"industry row missing: {ind}"


def test_coin_count_per_industry(sample_report: str) -> None:
    # DeFi: ETH, USDC, AAVE => 3 distinct coins
    assert "| DeFi | 3 |" in sample_report


def test_weighted_avg_deFi(sample_report: str) -> None:
    # DeFi weighted avg:
    # ETH: 3200.50 * 150 = 480075.00
    # USDC: 1.00 * 100000 = 100000.00
    # AAVE: 95.20 * 800 = 76160.00
    # total qty = 100950; weighted sum = 656235.00
    # avg = 656235.00 / 100950 = 6.50099...
    # the line is formatted to 4 decimal places
    import re

    m = re.search(r"\| DeFi \| \d+ \| [\d.]+ \| ([\d.]+) \|", sample_report)
    assert m, "DeFi row not found"
    wavg = float(m.group(1))
    expected = 656235.0 / 100950
    assert abs(wavg - expected) < 1e-3, f"wavg {wavg} vs expected {expected}"


def test_top3_coins_deFi(sample_report: str) -> None:
    # USDC qty 100000 > AAVE 800 > ETH 150
    m_line = [ln for ln in sample_report.splitlines() if ln.startswith("| DeFi |")][0]
    assert "USDC(100000.00)" in m_line
    assert "AAVE(800.00)" in m_line
    assert "ETH(150.00)" in m_line


def test_per_coin_total_quantities(sample_report: str) -> None:
    # USDC appears in DeFi (100000) and Stable (20000) => total 120000
    import re

    m = re.search(r"\| USDC \| [^|]+ \| [\d.]+ \| [\d.]+ \| (\d+)\.(\d+) \|", sample_report)
    assert m, "USDC row not found"
    total_q = float(f"{m.group(1)}.{m.group(2)}")
    assert total_q == pytest.approx(120000.0)


def test_nft_industry_total_quantity(sample_report: str) -> None:
    # NFT: PUDGY 5000 + MEEW 320 + 0XM2 12000 = 17320
    import re

    m = re.search(r"\| NFT \| \d+ \| (\d+\.\d+) \|", sample_report)
    assert m, "NFT row not found"
    total_q = float(m.group(1))
    assert total_q == pytest.approx(17320.0)


def test_script_creates_output(tmp_path: Path) -> None:
    out = tmp_path / "out.md"
    proc = run_report(FIXTURE_CSV, out)
    assert proc.returncode == 0
    assert out.is_file()
    assert "wrote" in proc.stdout


def test_script_fails_on_missing_input(tmp_path: Path) -> None:
    out = tmp_path / "out.md"
    proc = run_report(tmp_path / "does_not_exist.csv", out)
    assert proc.returncode != 0
    assert "not found" in proc.stderr or "not found" in proc.stdout


def test_missing_quantity_treated_as_zero(tmp_path: Path) -> None:
    csv_path = tmp_path / "quotes.csv"
    csv_path.write_text(
        "industry,coin,price,quantity\n"
        "X,BTC,50000.00,\n"
        "X,ETH,3000.00,10\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.md"
    proc = run_report(csv_path, out)
    assert proc.returncode == 0, proc.stderr
    report = out.read_text(encoding="utf-8")
    # X industry has 2 coins
    assert "| X | 2 |" in report
    # total quantity = 10 (empty treated as 0)
    assert "10.00" in report
