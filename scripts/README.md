# scripts/ — CSV aggregation utilities

## `csv_report.py`

Aggregate a CSV market-quotes file into a Markdown report. Python 3, stdlib only.

### Input format

A CSV file with header `industry,coin,price,quantity`:

| column     | required | empty tolerated as | type        |
|------------|----------|--------------------|-------------|
| `industry` | yes      | `"unknown"`        | string      |
| `coin`     | yes      | (row rejected)     | string      |
| `price`    | yes      | `0`               | decimal     |
| `quantity` | yes      | `0`               | decimal     |

A BOM at the start of the file (UTF-8) is accepted.

### Usage

```bash
python scripts/csv_report.py --input scripts/fixtures/sample_quotes.csv --output reports/summary.md
```

- `--input`: path to input CSV (default: `scripts/fixtures/sample_quotes.csv`)
- `--output`: path to Markdown report (default: `reports/summary.md`)

The report contains:
- **Per-Industry Summary**: one row per industry with coin count, total quantity, quantity-weighted average price, and the top-3 coins by total quantity.
- **Per-Coin Summary**: one row per coin with its industry, last-seen price, and total quantity summed across all rows for that coin.

### Sample fixture

`scripts/fixtures/sample_quotes.csv` has 9 rows spanning 4 industries (DeFi, NFT, CeFi, Stable).

### Tests

```bash
pytest tests/test_csv_report.py -v
```

Tests are isolated: they run the script as a subprocess in `tmp_path` and assert on the generated Markdown. No network or external data.
