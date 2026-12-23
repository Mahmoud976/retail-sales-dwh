-- Monthly sales, returns and customer activity. Feeds the trend page of the report.
CREATE OR REPLACE TABLE marts.mart_sales_monthly AS
WITH lines AS (
    SELECT d.year_month, d.year_num, d.month_num, d.month_name,
           f.revenue, f.quantity, f.invoice_no, f.customer_key, f.is_return, f.line_type
    FROM warehouse.fact_sales f
    JOIN warehouse.dim_date d USING (date_key)
),
sales AS (
    SELECT year_month, year_num, month_num, month_name,
           ROUND(SUM(revenue), 2)                                   AS gross_revenue,
           SUM(quantity)                                            AS units_sold,
           COUNT(DISTINCT invoice_no)                               AS orders,
           COUNT(DISTINCT CASE WHEN customer_key > 0 THEN customer_key END) AS active_customers,
           ROUND(SUM(revenue) / NULLIF(COUNT(DISTINCT invoice_no), 0), 2)   AS avg_order_value
    FROM lines
    WHERE NOT is_return AND line_type = 'product'
    GROUP BY 1, 2, 3, 4
),
returns AS (
    SELECT year_month,
           ROUND(ABS(SUM(revenue)), 2)  AS return_value,
           COUNT(DISTINCT invoice_no)   AS return_orders
    FROM lines
    WHERE is_return
    GROUP BY 1
)
SELECT s.year_month, s.year_num, s.month_num, s.month_name,
       s.year_month = (SELECT MIN(year_month) FROM sales)
         OR s.year_month = (SELECT MAX(year_month) FROM sales) AS is_partial_month,
       s.gross_revenue, s.units_sold, s.orders, s.active_customers, s.avg_order_value,
       COALESCE(r.return_value, 0)  AS return_value,
       COALESCE(r.return_orders, 0) AS return_orders,
       ROUND(s.gross_revenue - COALESCE(r.return_value, 0), 2) AS net_revenue,
       ROUND(COALESCE(r.return_value, 0) / NULLIF(s.gross_revenue, 0), 4) AS return_rate
FROM sales s
LEFT JOIN returns r USING (year_month)
ORDER BY s.year_month;
