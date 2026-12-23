"""Business rules the marts must satisfy."""
from __future__ import annotations


def test_kpi_summary_is_one_row(con):
    assert con.execute("SELECT COUNT(*) FROM marts.mart_kpi_summary").fetchone()[0] == 1


def test_net_revenue_equals_gross_minus_returns(con):
    gross, returns, net = con.execute(
        "SELECT gross_revenue, return_value, net_revenue FROM marts.mart_kpi_summary"
    ).fetchone()
    assert abs((gross - returns) - net) < 0.05


def test_monthly_mart_reconciles_with_fact(con):
    mart_total = con.execute("SELECT SUM(gross_revenue) FROM marts.mart_sales_monthly").fetchone()[0]
    fact_total = con.execute(
        """SELECT SUM(revenue) FROM warehouse.fact_sales
           WHERE NOT is_return AND line_type = 'product'"""
    ).fetchone()[0]
    assert abs(mart_total - fact_total) < 1.0


def test_rfm_scores_and_segments_are_sane(con):
    bad_scores = con.execute(
        """SELECT COUNT(*) FROM marts.mart_customer_rfm
           WHERE r_score NOT BETWEEN 1 AND 5 OR f_score NOT BETWEEN 1 AND 5
              OR m_score NOT BETWEEN 1 AND 5"""
    ).fetchone()[0]
    assert bad_scores == 0
    segments = {r[0] for r in con.execute("SELECT DISTINCT segment FROM marts.mart_customer_rfm").fetchall()}
    assert segments <= {
        "Champions", "Loyal", "New / promising", "At risk", "Lost", "Needs attention"
    }


def test_cohort_retention_first_month_is_one(con):
    bad = con.execute(
        """SELECT COUNT(*) FROM marts.mart_cohort_retention
           WHERE month_index = 0 AND retention_rate <> 1"""
    ).fetchone()[0]
    assert bad == 0


def test_product_performance_has_positive_revenue(con):
    negative = con.execute(
        "SELECT COUNT(*) FROM marts.mart_product_performance WHERE revenue < 0"
    ).fetchone()[0]
    assert negative == 0
