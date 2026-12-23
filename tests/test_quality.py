"""The quality gate must pass on the committed sample."""
from __future__ import annotations

from retail_dwh import quality


def test_all_critical_checks_pass(con):
    results = quality.run_checks(con, quality.checks_for("sample"))
    failed = [r.name for r in results if not r.passed and r.severity == "critical"]
    assert failed == []


def test_check_count_is_stable(con):
    results = quality.run_checks(con, quality.checks_for("sample"))
    assert len(results) == len(quality.CHECKS)


def test_fact_row_count_is_substantial(con):
    fact_rows = con.execute("SELECT COUNT(*) FROM warehouse.fact_sales").fetchone()[0]
    assert fact_rows > 10_000
