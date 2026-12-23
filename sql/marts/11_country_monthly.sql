-- Market performance by region and country.
CREATE OR REPLACE TABLE marts.mart_country_monthly AS
SELECT d.year_month,
       c.region,
       c.country,
       c.is_domestic,
       ROUND(SUM(CASE WHEN NOT f.is_return THEN f.revenue ELSE 0 END), 2) AS revenue,
       ROUND(ABS(SUM(CASE WHEN f.is_return THEN f.revenue ELSE 0 END)), 2) AS return_value,
       COUNT(DISTINCT CASE WHEN NOT f.is_return THEN f.invoice_no END)     AS orders,
       COUNT(DISTINCT CASE WHEN NOT f.is_return AND f.customer_key > 0 THEN f.customer_key END) AS active_customers
FROM warehouse.fact_sales f
JOIN warehouse.dim_date d USING (date_key)
JOIN warehouse.dim_country c USING (country_key)
WHERE f.line_type = 'product'
GROUP BY 1, 2, 3, 4
HAVING SUM(CASE WHEN NOT f.is_return THEN f.revenue ELSE 0 END) <> 0
ORDER BY d.year_month, revenue DESC;
