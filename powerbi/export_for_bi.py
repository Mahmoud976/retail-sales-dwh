"""Export the warehouse and marts as CSV files that Power BI / Tableau can load.

Power BI cannot open a DuckDB file directly, so this writes one flat CSV per
table into powerbi/data/. Point Power BI's "Get Data > Folder" at that folder.

    python3 powerbi/export_for_bi.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from retail_dwh import config  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "data"

TABLES = {
    "warehouse.dim_date": "dim_date",
    "warehouse.dim_product": "dim_product",
    "warehouse.dim_customer": "dim_customer",
    "warehouse.dim_country": "dim_country",
    "marts.mart_sales_monthly": "mart_sales_monthly",
    "marts.mart_country_monthly": "mart_country_monthly",
    "marts.mart_product_performance": "mart_product_performance",
    "marts.mart_customer_rfm": "mart_customer_rfm",
    "marts.mart_cohort_retention": "mart_cohort_retention",
    "marts.mart_kpi_summary": "mart_kpi_summary",
}


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else config.DB_PATH
    if not db_path.exists():
        print(f"warehouse not found: {db_path}\nRun `make run` first.")
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    for table, filename in TABLES.items():
        target = OUT_DIR / f"{filename}.csv"
        con.execute(
            f"COPY (SELECT * FROM {table}) TO '{target}' (HEADER, DELIMITER ',')"
        )
        rows = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{filename:<28} {rows:>10,} rows -> {target.relative_to(ROOT)}")
    con.close()
    print(f"\nDone. Load {OUT_DIR.relative_to(ROOT)} in Power BI (Get Data > Folder).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
