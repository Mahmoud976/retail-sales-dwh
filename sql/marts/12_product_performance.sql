-- Product performance aggregated across description versions.
CREATE OR REPLACE TABLE marts.mart_product_performance AS
WITH product_lines AS (
    SELECT f.product_key, f.revenue, f.quantity, f.invoice_no, f.is_return,
           p.StockCode, p.Description, p.is_current
    FROM warehouse.fact_sales f
    JOIN warehouse.dim_product p USING (product_key)
    WHERE f.line_type = 'product'
),
current_desc AS (
    SELECT StockCode, Description
    FROM warehouse.dim_product
    WHERE is_current AND product_key > 0
)
SELECT pl.StockCode,
       cd.Description,
       ROUND(SUM(CASE WHEN NOT pl.is_return THEN pl.revenue ELSE 0 END), 2) AS revenue,
       ROUND(ABS(SUM(CASE WHEN pl.is_return THEN pl.revenue ELSE 0 END)), 2) AS return_value,
       SUM(CASE WHEN NOT pl.is_return THEN pl.quantity ELSE 0 END)          AS units_sold,
       COUNT(DISTINCT CASE WHEN NOT pl.is_return THEN pl.invoice_no END)    AS orders,
       COUNT(DISTINCT pl.product_key)                                        AS description_versions,
       RANK() OVER (ORDER BY SUM(CASE WHEN NOT pl.is_return THEN pl.revenue ELSE 0 END) DESC) AS revenue_rank
FROM product_lines pl
LEFT JOIN current_desc cd USING (StockCode)
GROUP BY 1, 2
ORDER BY revenue DESC;
