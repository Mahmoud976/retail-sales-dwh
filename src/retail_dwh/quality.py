"""Data quality: a small, explicit test suite that runs after every load.

Each check reports the number of violations it found and passes when that
number is inside the expected range. Critical failures stop the pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import duckdb

from .logging_utils import get_logger

log = get_logger("retail_dwh.quality")


@dataclass(frozen=True)
class Check:
    name: str
    sql: str
    expectation: str
    severity: str = "critical"
    min_value: int | None = None
    max_value: int | None = None
    detail: str = ""

    def evaluate(self, con: duckdb.DuckDBPyConnection) -> "CheckResult":
        raw = con.execute(self.sql).fetchone()[0]
        value = int(raw or 0)
        if self.expectation == "zero":
            passed = value == 0
        elif self.expectation == "min":
            passed = value >= (self.min_value or 0)
        elif self.expectation == "range":
            passed = (self.min_value or 0) <= value <= (self.max_value or 0)
        else:
            raise ValueError(f"unknown expectation: {self.expectation}")
        return CheckResult(self.name, self.severity, self.expectation, value, passed, self.detail)


@dataclass
class CheckResult:
    name: str
    severity: str
    expectation: str
    observed: int
    passed: bool
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "check": self.name,
            "severity": self.severity,
            "expectation": self.expectation,
            "observed": self.observed,
            "passed": self.passed,
            "detail": self.detail,
        }


CHECKS: list[Check] = [
    Check(
        name="fact_has_rows",
        sql="SELECT COUNT(*) FROM warehouse.fact_sales",
        expectation="min",
        min_value=1,
        detail="the fact table loaded something",
    ),
    Check(
        name="no_duplicate_line_ids",
        sql="SELECT COUNT(*) - COUNT(DISTINCT line_id) FROM warehouse.fact_sales",
        expectation="zero",
        detail="surrogate line key is unique",
    ),
    Check(
        name="no_duplicate_invoice_lines",
        sql="""SELECT COUNT(*) FROM (
                   SELECT invoice_no, line_no
                   FROM warehouse.fact_sales
                   GROUP BY ALL HAVING COUNT(*) > 1)""",
        expectation="zero",
        detail="the Dec-2010 worksheet overlap was removed; (invoice, line) is unique",
    ),
    Check(
        name="fact_date_keys_valid",
        sql="""SELECT COUNT(*) FROM warehouse.fact_sales f
               ANTI JOIN warehouse.dim_date d ON f.date_key = d.date_key""",
        expectation="zero",
        detail="every fact row resolves to a calendar day",
    ),
    Check(
        name="fact_product_keys_valid",
        sql="""SELECT COUNT(*) FROM warehouse.fact_sales f
               ANTI JOIN warehouse.dim_product p ON f.product_key = p.product_key""",
        expectation="zero",
    ),
    Check(
        name="fact_customer_keys_valid",
        sql="""SELECT COUNT(*) FROM warehouse.fact_sales f
               ANTI JOIN warehouse.dim_customer c ON f.customer_key = c.customer_key""",
        expectation="zero",
    ),
    Check(
        name="fact_country_keys_valid",
        sql="""SELECT COUNT(*) FROM warehouse.fact_sales f
               ANTI JOIN warehouse.dim_country c ON f.country_key = c.country_key""",
        expectation="zero",
    ),
    Check(
        name="revenue_equals_qty_times_price",
        sql="""SELECT COUNT(*) FROM warehouse.fact_sales
               WHERE ABS(revenue - quantity * price) > 0.011""",
        expectation="zero",
        detail="stored measure matches the arithmetic",
    ),
    Check(
        name="product_scd2_no_overlapping_versions",
        sql="""SELECT COUNT(*) FROM warehouse.dim_product a
               JOIN warehouse.dim_product b
                 ON a.StockCode = b.StockCode AND a.product_key < b.product_key
               WHERE a.valid_from <= COALESCE(b.valid_to, TIMESTAMP '2999-12-31')
                 AND b.valid_from <= COALESCE(a.valid_to, TIMESTAMP '2999-12-31')""",
        expectation="zero",
        detail="version windows never overlap",
    ),
    Check(
        name="product_one_current_version",
        sql="""SELECT COUNT(*) FROM (
                   SELECT StockCode FROM warehouse.dim_product
                   WHERE is_current GROUP BY StockCode HAVING COUNT(*) <> 1)""",
        expectation="zero",
    ),
    Check(
        name="unknown_customer_share_pct",
        sql="""SELECT CAST(ROUND(100.0 * SUM(CASE WHEN customer_key = 0 THEN 1 ELSE 0 END)
                                    / COUNT(*)) AS INTEGER) FROM warehouse.fact_sales""",
        expectation="range",
        min_value=0,
        max_value=30,
        severity="warning",
        detail="guest checkout share stays under 30% of lines",
    ),
    Check(
        name="months_covered",
        sql="SELECT COUNT(DISTINCT year_month) FROM marts.mart_sales_monthly",
        expectation="min",
        min_value=20,
        detail="both financial years are present",
    ),
    Check(
        name="sales_mart_reconciles_to_fact",
        sql="""SELECT CAST(ROUND(ABS(
                   (SELECT COALESCE(SUM(gross_revenue), 0) FROM marts.mart_sales_monthly)
                 - (SELECT COALESCE(SUM(revenue), 0) FROM warehouse.fact_sales
                    WHERE NOT is_return AND line_type = 'product'))) AS INTEGER)""",
        expectation="range",
        min_value=0,
        max_value=5,
        detail="monthly mart adds up to the fact table (rounding only)",
    ),
    Check(
        name="rfm_scores_in_range",
        sql="""SELECT COUNT(*) FROM marts.mart_customer_rfm
               WHERE r_score NOT BETWEEN 1 AND 5 OR f_score NOT BETWEEN 1 AND 5
                  OR m_score NOT BETWEEN 1 AND 5""",
        expectation="zero",
    ),
    Check(
        name="cohort_retention_in_range",
        sql="""SELECT COUNT(*) FROM marts.mart_cohort_retention
               WHERE retention_rate < 0 OR retention_rate > 1""",
        expectation="zero",
    ),
    Check(
        name="marts_are_populated",
        sql="""SELECT SUM(empty) FROM (
                   SELECT COUNT(*) = 0 AS empty FROM marts.mart_sales_monthly
                   UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_product_performance
                   UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_customer_rfm
                   UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_cohort_retention
                   UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_country_monthly)""",
        expectation="zero",
        detail="no empty mart slipped through",
    ),
]


def checks_for(source: str) -> list[Check]:
    """The committed sample is four months of one December, so relax two bounds."""
    if source != "sample":
        return CHECKS
    relax = {
        "months_covered": {"min_value": 3},
        "unknown_customer_share_pct": {"max_value": 40},
    }
    return [replace(check, **relax[check.name]) if check.name in relax else check for check in CHECKS]


def run_checks(con: duckdb.DuckDBPyConnection, checks: list[Check] | None = None) -> list[CheckResult]:
    results = [check.evaluate(con) for check in (checks or CHECKS)]
    failed = [r for r in results if not r.passed]
    log.info("quality: %s/%s checks passed", len(results) - len(failed), len(results))
    for result in failed:
        log.warning("FAILED [%s] %s (observed=%s)", result.severity, result.name, result.observed)
    return results


def has_critical_failure(results: list[CheckResult]) -> bool:
    return any(not r.passed and r.severity == "critical" for r in results)
