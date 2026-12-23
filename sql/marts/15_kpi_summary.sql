-- Headline numbers for the report cards at the top of the dashboard.
CREATE OR REPLACE TABLE marts.mart_kpi_summary AS
WITH sales AS (
    SELECT ROUND(SUM(revenue), 2) AS gross_revenue,
           COUNT(DISTINCT invoice_no) AS orders,
           COUNT(DISTINCT CASE WHEN customer_key > 0 THEN customer_key END) AS active_customers,
           SUM(quantity) AS units_sold,
           MIN(invoice_ts) AS first_sale_ts,
           MAX(invoice_ts) AS last_sale_ts
    FROM warehouse.fact_sales
    WHERE NOT is_return AND line_type = 'product'
),
returns AS (
    SELECT ROUND(ABS(SUM(revenue)), 2) AS return_value
    FROM warehouse.fact_sales
    WHERE is_return
)
SELECT s.gross_revenue,
       s.orders,
       s.active_customers,
       s.units_sold,
       s.first_sale_ts,
       s.last_sale_ts,
       r.return_value,
       ROUND(s.gross_revenue - r.return_value, 2) AS net_revenue,
       ROUND(s.gross_revenue / NULLIF(s.orders, 0), 2) AS avg_order_value,
       ROUND(r.return_value / NULLIF(s.gross_revenue, 0), 4) AS return_rate
FROM sales s CROSS JOIN returns r;
