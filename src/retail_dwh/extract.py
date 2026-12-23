"""Extract: get the source workbook and land it as typed staging data.

Source: UCI Machine Learning Repository, "Online Retail II" (a real UK online
retailer, 01 Dec 2009 - 09 Dec 2011). Two worksheets, one per financial year.
"""
from __future__ import annotations

import csv
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from . import config
from .logging_utils import get_logger

log = get_logger("retail_dwh.extract")


def download_raw(force: bool = False) -> Path:
    """Download the source zip and unzip the workbook. Idempotent."""
    config.ensure_dirs()
    if config.RAW_XLSX.exists() and not force:
        log.info("raw workbook already present: %s", config.RAW_XLSX.name)
        return config.RAW_XLSX

    if not config.RAW_ZIP.exists() or force:
        log.info("downloading %s", config.RAW_URL)
        urllib.request.urlretrieve(config.RAW_URL, config.RAW_ZIP)
        log.info("downloaded %.1f MB", config.RAW_ZIP.stat().st_size / 1e6)

    with zipfile.ZipFile(config.RAW_ZIP) as zf:
        zf.extractall(config.RAW_DIR)
    log.info("unzipped workbook: %s", config.RAW_XLSX.name)
    return config.RAW_XLSX


def _sheet_to_frame(xlsx: Path, sheet: str) -> pd.DataFrame:
    """Stream one worksheet to CSV, then read it with pandas.

    openpyxl's read-only mode keeps memory flat on a 1M-row workbook, which is
    much faster than letting pandas parse the whole file in one go.
    """
    import openpyxl

    tmp_csv = config.STAGING_DIR / f"_{sheet.replace(' ', '_')}.csv"
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb[sheet]
    with tmp_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        for row in ws.iter_rows(values_only=True):
            writer.writerow(row)
    wb.close()

    frame = pd.read_csv(tmp_csv, header=0, names=config.RAW_COLUMNS, dtype=str)
    frame["source_sheet"] = sheet
    tmp_csv.unlink(missing_ok=True)
    log.info("sheet %-16s -> %s rows", sheet, f"{len(frame):,}")
    return frame


def extract(source: str = "full", force: bool = False) -> pd.DataFrame:
    """Return raw rows with a `source_sheet` column.

    source="full"   download the 1.07M-row workbook (cached as parquet)
    source="sample" use the committed 30k-row sample (CI and tests)
    """
    config.ensure_dirs()

    if source == "sample":
        if not config.SAMPLE_CSV.exists():
            raise FileNotFoundError(f"sample file missing: {config.SAMPLE_CSV}")
        frame = pd.read_csv(config.SAMPLE_CSV, dtype=str)
        log.info("loaded sample: %s rows", f"{len(frame):,}")
        return frame

    if source != "full":
        raise ValueError(f"unknown source: {source!r}")

    if config.STAGING_PARQUET.exists() and not force:
        log.info("staging cache hit: %s", config.STAGING_PARQUET.name)
        return pd.read_parquet(config.STAGING_PARQUET)

    xlsx = download_raw(force=force)
    import openpyxl

    sheets = openpyxl.load_workbook(xlsx, read_only=True).sheetnames
    frames = [_sheet_to_frame(xlsx, s) for s in sheets]
    frame = pd.concat(frames, ignore_index=True)
    frame.to_parquet(config.STAGING_PARQUET, index=False)
    log.info("staged %s raw rows -> %s", f"{len(frame):,}", config.STAGING_PARQUET.name)
    return frame
