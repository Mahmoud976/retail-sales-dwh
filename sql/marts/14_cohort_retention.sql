-- Monthly acquisition cohorts and how much of each cohort buys again.
CREATE OR REPLACE TABLE marts.mart_cohort_retention AS
WITH first_purchase AS (
    SELECT customer_key, CAST(date_trunc('month', MIN(invoice_ts)) AS DATE) AS cohort_month
    FROM warehouse.fact_sales
    WHERE customer_key > 0 AND NOT is_return
    GROUP BY 1
),
activity AS (
    SELECT DISTINCT customer_key, CAST(date_trunc('month', invoice_ts) AS DATE) AS activity_month
    FROM warehouse.fact_sales
    WHERE customer_key > 0 AND NOT is_return
),
joined AS (
    SELECT fp.cohort_month, a.activity_month,
           date_diff('month', fp.cohort_month, a.activity_month) AS month_index,
           a.customer_key
    FROM activity a
    JOIN first_purchase fp USING (customer_key)
),
sized AS (
    SELECT cohort_month, COUNT(*) AS cohort_size
    FROM first_purchase GROUP BY 1
)
SELECT j.cohort_month,
       s.cohort_size,
       j.month_index,
       COUNT(DISTINCT j.customer_key) AS customers,
       ROUND(COUNT(DISTINCT j.customer_key) / s.cohort_size, 4) AS retention_rate
FROM joined j
JOIN sized s USING (cohort_month)
GROUP BY 1, 2, 3
ORDER BY 1, 3;
