-- RFM segmentation, scored 1-5 per dimension (5 = best).
CREATE OR REPLACE TABLE marts.mart_customer_rfm AS
WITH snapshot AS (
    SELECT MAX(invoice_ts) AS as_of FROM warehouse.fact_sales
),
base AS (
    SELECT f.customer_key,
           MIN(f.invoice_ts)            AS first_order_ts,
           MAX(f.invoice_ts)            AS last_order_ts,
           COUNT(DISTINCT f.invoice_no) AS frequency,
           ROUND(SUM(f.revenue), 2)     AS monetary
    FROM warehouse.fact_sales f
    WHERE f.customer_key > 0 AND NOT f.is_return AND f.line_type = 'product'
    GROUP BY 1
),
raw_scores AS (
    SELECT b.*, c.CustomerID, c.country,
           date_diff('day', b.last_order_ts, (SELECT as_of FROM snapshot)) AS recency_days,
           NTILE(5) OVER (ORDER BY date_diff('day', b.last_order_ts, (SELECT as_of FROM snapshot)) ASC) AS recency_band,
           NTILE(5) OVER (ORDER BY b.frequency ASC)  AS f_score,
           NTILE(5) OVER (ORDER BY b.monetary ASC)   AS m_score
    FROM base b
    JOIN warehouse.dim_customer c USING (customer_key)
)
SELECT customer_key, CustomerID, country, first_order_ts, last_order_ts,
       recency_days, frequency, monetary,
       (6 - recency_band) AS r_score,
       f_score, m_score,
       ROUND(((6 - recency_band) + f_score + m_score) / 3.0, 2) AS rfm_score,
       CASE
           WHEN (6 - recency_band) >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
           WHEN (6 - recency_band) >= 4 AND f_score >= 3                   THEN 'Loyal'
           WHEN (6 - recency_band) >= 4 AND f_score <= 2                   THEN 'New / promising'
           WHEN (6 - recency_band) <= 2 AND f_score >= 3                   THEN 'At risk'
           WHEN (6 - recency_band) <= 2 AND f_score <= 2                   THEN 'Lost'
           ELSE 'Needs attention'
       END AS segment
FROM raw_scores
ORDER BY monetary DESC;
