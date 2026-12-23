"""Project paths and run settings.

Every path can be overridden with an environment variable so the pipeline can
run from CI, from a different working directory, or against a scratch database.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = Path(os.environ.get("RETAIL_DWH_DATA", REPO_ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
STAGING_DIR = DATA_DIR / "staging"
SAMPLE_DIR = DATA_DIR / "sample"
REPORTS_DIR = Path(os.environ.get("RETAIL_DWH_REPORTS", REPO_ROOT / "reports"))
SQL_DIR = REPO_ROOT / "sql"
SEEDS_DIR = REPO_ROOT / "seeds"
DB_PATH = Path(os.environ.get("RETAIL_DWH_DB", DATA_DIR / "retail_dwh.duckdb"))

RAW_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
RAW_ZIP = RAW_DIR / "online+retail+ii.zip"
RAW_XLSX = RAW_DIR / "online_retail_II.xlsx"
STAGING_PARQUET = STAGING_DIR / "online_retail_ii.parquet"
SAMPLE_CSV = SAMPLE_DIR / "online_retail_sample.csv.gz"

# Column names as they appear in the source workbook.
RAW_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "CustomerID",
    "Country",
]


def ensure_dirs() -> None:
    for path in (RAW_DIR, STAGING_DIR, SAMPLE_DIR, REPORTS_DIR):
        path.mkdir(parents=True, exist_ok=True)
