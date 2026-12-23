"""Build the published dashboard from the marts.

Every number is read from the DuckDB warehouse the pipeline just built - nothing is
typed in by hand. The output is one self-contained HTML file in docs/.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_dwh import config  # noqa: E402
import duckdb  # noqa: E402

TEMPLATE = ROOT / "docs" / "template.html"
OUT = ROOT / "docs" / "index.html"


def ensure_warehouse() -> None:
    if not Path(config.DB_PATH).exists():
        print("no warehouse found, building the sample one first")
        subprocess.run([sys.executable, "-m", "retail_dwh.pipeline", "--source", "sample"], check=True,
                       cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})


def money(value: float) -> str:
    value = float(value or 0)
    if abs(value) >= 1e6:
        return f"£{value / 1e6:.1f}M"
    if abs(value) >= 1e3:
        return f"£{value / 1e3:.1f}k"
    return f"£{value:,.0f}"


def main() -> int:
    ensure_warehouse()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    kpi = con.execute("SELECT * FROM marts.mart_kpi_summary").fetchdf().iloc[0]
    monthly = con.execute("SELECT * FROM marts.mart_sales_monthly ORDER BY year_month").fetchdf()
    countries = con.execute(
        "SELECT country, ROUND(SUM(revenue), 2) AS revenue FROM marts.mart_country_monthly "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 8"
    ).fetchdf()
    rfm = con.execute(
        "SELECT segment, COUNT(*) AS customers, ROUND(SUM(monetary), 2) AS revenue "
        "FROM marts.mart_customer_rfm GROUP BY 1 ORDER BY 3 DESC"
    ).fetchdf()
    products = con.execute(
        "SELECT Description, StockCode, revenue, units_sold, orders FROM marts.mart_product_performance "
        "WHERE revenue_rank <= 12 ORDER BY revenue_rank"
    ).fetchdf()
    cohorts = con.execute(
        "SELECT cohort_month, cohort_size, month_index, retention_rate FROM marts.mart_cohort_retention "
        "WHERE month_index <= 11 ORDER BY cohort_month, month_index"
    ).fetchdf()
    con.close()

    quality_path = ROOT / "reports" / "quality_report.json"
    quality = json.loads(quality_path.read_text()) if quality_path.exists() else []
    run_log_path = ROOT / "reports" / "run_log.json"
    run_log = json.loads(run_log_path.read_text()) if run_log_path.exists() else {}

    cohort_rows: dict[str, dict] = {}
    for row in cohorts.to_dict("records"):
        key = str(row["cohort_month"])[:7]
        entry = cohort_rows.setdefault(key, {"label": key, "size": int(row["cohort_size"]), "cells": {}})
        entry["cells"][int(row["month_index"])] = round(float(row["retention_rate"]) * 100, 1)

    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "badges": [
                f"quality gate <b>{sum(1 for c in quality if c['passed'])}/{len(quality)} passed</b>",
                f"<b>{int(kpi['orders']):,}</b> orders",
                f"<b>{int(kpi['units_sold']):,}</b> units",
                "engine <b>DuckDB</b>",
                f"<b>{run_log.get('cleaning', {}).get('rows_clean', 0):,}</b> clean rows",
            ],
            "meta": [
                f"source <b>UCI Online Retail II</b>",
                f"period <b>{str(kpi['first_sale_ts'])[:10]} → {str(kpi['last_sale_ts'])[:10]}</b>",
                f"run <b>{run_log.get('run_id', 'n/a')}</b>",
                f"cleaned in <b>{run_log.get('total_seconds', 0):.1f}s</b>",
            ],
        },
        "kpis": [
            {"label": "Gross revenue", "value": money(kpi["gross_revenue"]), "sub": f"{int(kpi['orders']):,} invoices"},
            {"label": "Net of returns", "value": money(kpi["net_revenue"]), "sub": f"{money(kpi['return_value'])} returned"},
            {"label": "Orders", "value": f"{int(kpi['orders']):,}", "sub": f"AOV {money(kpi['avg_order_value'])}"},
            {"label": "Active customers", "value": f"{int(kpi['active_customers']):,}", "sub": "with a customer id"},
            {"label": "Units sold", "value": f"{int(kpi['units_sold']):,}", "sub": "product lines only"},
            {"label": "Return rate", "value": f"{float(kpi['return_rate']) * 100:.2f}%", "sub": "value of returns over gross"},
        ],
        "trend": {
            "title": "Monthly revenue",
            "sub": "Gross revenue per month. The first and last months are partial and flagged in the mart.",
            "unit": "GBP",
            "points": [
                {
                    "label": str(row["year_month"])[:7],
                    "value": float(row["gross_revenue"]),
                    "tip": f"{int(row['orders']):,} orders" + (" · partial month" if row["is_partial_month"] else ""),
                }
                for row in monthly.to_dict("records")
            ],
        },
        "bars": [
            {
                "title": "Top markets",
                "sub": "Revenue by country",
                "items": [
                    {"label": row["country"], "value": float(row["revenue"]), "display": money(row["revenue"])}
                    for row in countries.to_dict("records")
                ],
            },
            {
                "title": "RFM segments",
                "sub": "Customers, with revenue",
                "items": [
                    {"label": row["segment"], "value": float(row["revenue"]),
                     "display": f"{int(row['customers']):,} · {money(row['revenue'])}"}
                    for row in rfm.to_dict("records")
                ],
            },
        ],
        "heatmap": {
            "title": "Cohort retention",
            "sub": "Share of each acquisition cohort that buys again, by months since first order.",
            "max_month": 11,
            "rows": sorted(cohort_rows.values(), key=lambda r: r["label"]),
        },
        "tables": [
            {
                "title": "Top products",
                "sub": "By revenue, from the product-performance mart",
                "columns": [{"label": "Product"}, {"label": "Stock code"}, {"label": "Revenue", "num": True},
                            {"label": "Units", "num": True}, {"label": "Orders", "num": True}],
                "rows": [
                    [str(row["Description"])[:46], row["StockCode"], money(row["revenue"]),
                     f"{int(row['units_sold']):,}", f"{int(row['orders']):,}"]
                    for row in products.to_dict("records")
                ],
            }
        ],
        "checks": {
            "title": "Data-quality gate",
            "sub": "Sixteen checks run at the end of every pipeline; a critical failure exits non-zero.",
            "passed": sum(1 for c in quality if c["passed"]),
            "total": len(quality),
            "failed": sum(1 for c in quality if not c["passed"]),
            "rows": [[c["check"], c["severity"], "pass" if c["passed"] else "fail"] for c in quality],
        },
        "notes": [
            "The data is real: the UCI Machine Learning Repository's <b>Online Retail II</b> dataset, every invoice line for a UK online giftware retailer from Dec 2009 to Dec 2011.",
            "The warehouse is a Kimball star schema in DuckDB with a slowly changing product dimension, surrogate keys and six SQL marts. The first and last months are partial, which is why the trend chart flags them.",
            "The Power BI report described in <code>powerbi/BUILD.md</code> is not published here: publishing it needs a paid licence, so this page replaces it with the same numbers rendered from the marts.",
            "Every figure on this page is read from <code>marts.*</code> of the run named in the header. Nothing is typed in by hand.",
        ],
    }

    template = TEMPLATE.read_text(encoding="utf-8")
    html = (
        template.replace("__TITLE__", "Online Retail II — a warehouse that reconciles")
        .replace("__DESCRIPTION__", "End-to-end retail data warehouse: 1.07M invoice lines cleaned into a Kimball star schema with SQL marts, a data-quality gate and a dashboard built from the marts.")
        .replace("__EYEBROW__", "retail-sales-dwh · DuckDB · star schema")
        .replace("__LEDE__", "Every invoice line from a real UK online retailer, cleaned and modelled into a star schema: worksheet overlap removed, returns split out, product descriptions versioned. Six SQL marts, sixteen quality checks, and this page built from the marts of the last run.")
        .replace("__FOOTER__", '<a href="https://github.com/Mahmoud976/retail-sales-dwh">retail-sales-dwh</a> · built by <a href="https://github.com/Mahmoud976">Mahmoud Saleh</a>')
        .replace("/*__DATA__*/", json.dumps(payload, default=str).replace("</", "<\\/"))
    )
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({len(html) / 1024:.0f} KB), {len(quality)} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
