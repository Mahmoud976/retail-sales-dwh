"""Pipeline entry point: extract -> clean -> model -> load -> marts -> quality.

Run it with:
    PYTHONPATH=src python -m retail_dwh.pipeline --source full
    PYTHONPATH=src python -m retail_dwh.pipeline --source sample
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import config, extract, load, quality, transform
from .logging_utils import get_logger

log = get_logger("retail_dwh.pipeline")


class Timer:
    """Collects per-stage timings so every run reports where the time went."""

    def __init__(self) -> None:
        self.stages: dict[str, float] = {}
        self._start: dict[str, float] = {}

    def start(self, name: str) -> None:
        self._start[name] = time.perf_counter()

    def stop(self, name: str) -> None:
        self.stages[name] = round(time.perf_counter() - self._start[name], 2)


def run(source: str = "full", db_path: str | Path | None = None, force: bool = False) -> dict:
    timer = Timer()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log.info("run %s | source=%s", run_id, source)

    timer.start("extract")
    raw = extract.extract(source=source, force=force)
    timer.stop("extract")

    timer.start("transform")
    lines, stats = transform.clean_lines(raw)
    dims = {
        "dim_date": transform.build_dim_date(lines["InvoiceDate"].min(), lines["InvoiceDate"].max()),
        "dim_product": transform.build_dim_product(lines),
        "dim_customer": transform.build_dim_customer(lines),
        "dim_country": transform.build_dim_country(lines),
    }
    fact = transform.build_fact(lines, dims["dim_product"], dims["dim_customer"], dims["dim_country"])
    timer.stop("transform")

    timer.start("load")
    con = load.connect(db_path)
    load.build_schema(con)
    counts = load.load_warehouse(con, dims, fact)
    timer.stop("load")

    timer.start("marts")
    mart_files = load.build_marts(con)
    timer.stop("marts")

    timer.start("quality")
    results = quality.run_checks(con, quality.checks_for(source))
    timer.stop("quality")

    kpi = con.execute("SELECT * FROM marts.mart_kpi_summary").fetchdf().iloc[0].to_dict()
    top_markets = con.execute(
        """
        SELECT country, ROUND(SUM(revenue), 2) AS revenue
        FROM marts.mart_country_monthly
        GROUP BY 1 ORDER BY revenue DESC LIMIT 5
        """
    ).fetchdf().to_dict("records")
    segments = con.execute(
        """
        SELECT segment, COUNT(*) AS customers, ROUND(SUM(monetary), 2) AS revenue
        FROM marts.mart_customer_rfm GROUP BY 1 ORDER BY revenue DESC
        """
    ).fetchdf().to_dict("records")
    row_counts = load.table_row_counts(con)
    con.close()

    report = {
        "run_id": run_id,
        "source": source,
        "database": str(db_path or config.DB_PATH),
        "stage_seconds": timer.stages,
        "total_seconds": round(sum(timer.stages.values()), 2),
        "cleaning": stats,
        "row_counts": counts,
        "mart_files": mart_files,
        "kpis": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in kpi.items()},
        "top_markets": top_markets,
        "customer_segments": segments,
        "quality": [r.as_dict() for r in results],
        "quality_passed": sum(r.passed for r in results),
        "quality_total": len(results),
        "critical_failures": [r.name for r in results if not r.passed and r.severity == "critical"],
    }

    config.ensure_dirs()
    (config.REPORTS_DIR / "run_log.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (config.REPORTS_DIR / "quality_report.json").write_text(
        json.dumps([r.as_dict() for r in results], indent=2), encoding="utf-8"
    )
    (config.REPORTS_DIR / "table_row_counts.json").write_text(
        json.dumps(row_counts, indent=2), encoding="utf-8"
    )

    print_summary(report)
    return report


def print_summary(report: dict) -> None:
    kpi = report["kpis"]
    width = 66
    print("\n" + "=" * width)
    print(f" RETAIL DWH RUN {report['run_id']}  ({report['source']} source)")
    print("=" * width)
    print(f" fact rows            {report['row_counts']['fact_sales']:>12,}")
    print(f" duplicates removed   {report['cleaning']['rows_dropped_duplicate']:>12,}")
    print(f" gross revenue        {kpi['gross_revenue']:>12,.0f}")
    print(f" net revenue          {kpi['net_revenue']:>12,.0f}")
    print(f" orders               {int(kpi['orders']):>12,}")
    print(f" active customers     {int(kpi['active_customers']):>12,}")
    print(f" return rate          {kpi['return_rate'] * 100:>11.2f}%")
    print(f" period               {str(kpi['first_sale_ts'])[:10]} -> {str(kpi['last_sale_ts'])[:10]}")
    print("-" * width)
    print(f" quality checks       {report['quality_passed']}/{report['quality_total']} passed")
    for stage, seconds in report["stage_seconds"].items():
        print(f"   {stage:<18} {seconds:>8.2f}s")
    print(f" total runtime        {report['total_seconds']:>8.2f}s")
    print("=" * width + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the retail data warehouse pipeline")
    parser.add_argument("--source", choices=["full", "sample"], default="full")
    parser.add_argument("--db", default=None, help="path to the DuckDB warehouse file")
    parser.add_argument("--force", action="store_true", help="re-download and re-stage the raw data")
    args = parser.parse_args(argv)

    report = run(source=args.source, db_path=args.db, force=args.force)
    if report["critical_failures"]:
        log.error("critical quality failures: %s", ", ".join(report["critical_failures"]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
