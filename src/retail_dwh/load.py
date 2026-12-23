"""Load: create the warehouse schema and bulk-load the star schema into DuckDB.

DuckDB is used as the serving engine because it is a single file, needs no
server, and runs the marts in plain SQL - the same SQL a cloud warehouse would
run on Snowflake or BigQuery.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from . import config
from .logging_utils import get_logger

log = get_logger("retail_dwh.load")

DIM_ORDER = ["dim_date", "dim_product", "dim_customer", "dim_country"]


def connect(db_path: Path | str | None = None, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    config.ensure_dirs()
    path = Path(db_path or config.DB_PATH)
    con = duckdb.connect(str(path), read_only=read_only)
    if not read_only:
        con.execute("CREATE SCHEMA IF NOT EXISTS warehouse")
        con.execute("CREATE SCHEMA IF NOT EXISTS marts")
    return con


def run_sql_folder(con: duckdb.DuckDBPyConnection, folder: Path) -> list[str]:
    executed = []
    for path in sorted(Path(folder).glob("*.sql")):
        con.execute(path.read_text(encoding="utf-8"))
        executed.append(path.name)
        log.info("ran %s", path.name)
    return executed


def build_schema(con: duckdb.DuckDBPyConnection) -> None:
    run_sql_folder(con, config.SQL_DIR / "ddl")


def _to_native(frame: pd.DataFrame) -> pd.DataFrame:
    """DuckDB reads numpy dtypes most reliably; convert pandas extension dtypes."""
    out = frame.copy()
    for column in out.columns:
        dtype = str(out[column].dtype)
        if dtype == "boolean":
            out[column] = out[column].astype("bool")
        elif dtype == "string":
            out[column] = out[column].astype("object").where(out[column].notna(), None)
        elif dtype in {"Int64", "Int32"}:
            out[column] = out[column].astype("float64").where(out[column].notna(), None)
    return out


def load_table(con: duckdb.DuckDBPyConnection, table: str, frame: pd.DataFrame) -> int:
    columns = ", ".join(frame.columns)
    con.register("_incoming", _to_native(frame))
    con.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM _incoming")
    con.unregister("_incoming")
    count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    log.info("loaded %-14s %s rows", table.split(".")[-1], f"{count:,}")
    return count


def load_warehouse(
    con: duckdb.DuckDBPyConnection,
    dims: dict[str, pd.DataFrame],
    fact: pd.DataFrame,
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in DIM_ORDER:
        counts[name] = load_table(con, f"warehouse.{name}", dims[name])
    counts["fact_sales"] = load_table(con, "warehouse.fact_sales", fact)
    return counts


def build_marts(con: duckdb.DuckDBPyConnection) -> list[str]:
    return run_sql_folder(con, config.SQL_DIR / "marts")


def table_row_counts(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    tables = con.execute(
        """
        SELECT table_schema || '.' || table_name
        FROM information_schema.tables
        WHERE table_schema IN ('warehouse', 'marts')
        ORDER BY 1
        """
    ).fetchall()
    return {name: con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for (name,) in tables}
