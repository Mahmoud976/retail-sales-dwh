# Data dictionary

Everything the warehouse holds, and the rule behind every non-obvious column.
Source: UCI *Online Retail II* (two worksheets, 1,067,371 rows, Dec 2009 – Dec 2011).

## warehouse.fact_sales

Grain: **one invoice line**. Primary key `line_id`; the natural key is
`(invoice_no, line_no)`.

| Column | Type | Rule |
| --- | --- | --- |
| `line_id` | VARCHAR | MD5 of `invoice_no + stock_code + invoice_ts + quantity + price + line_no`, first 16 hex chars. Deterministic, so re-runs produce the same keys. |
| `invoice_no` | VARCHAR | Upper-cased. Invoices starting with `C` are cancellations. |
| `line_no` | INTEGER | Position of the line on its invoice (1-based). |
| `date_key` | INTEGER | `YYYYMMDD` into `warehouse.dim_date`. |
| `product_key` | INTEGER | Into `warehouse.dim_product`. `-1` for non-product lines. |
| `customer_key` | INTEGER | Into `warehouse.dim_customer`. `0` when the invoice has no customer id (guest checkout). |
| `country_key` | INTEGER | Into `warehouse.dim_country`. `0` when the country is not mapped. |
| `invoice_ts` | TIMESTAMP | Line timestamp from the source workbook (local UK time; the source carries no timezone). |
| `quantity` | INTEGER | Negative on returns and write-offs. |
| `price` | DOUBLE | Unit price in GBP. Can be 0 (free items) or negative (adjustments). |
| `revenue` | DOUBLE | `quantity x price`, rounded to 2 dp. The only money measure in the model. |
| `is_return` | BOOLEAN | `quantity < 0` OR the invoice is a cancellation. |
| `is_cancellation` | BOOLEAN | Invoice number starts with `C`. |
| `is_zero_price` | BOOLEAN | `price <= 0`. |
| `line_type` | VARCHAR | `product`, `postage`, `fee`, `adjustment`, `gift_voucher`, `sample`, `unknown`. See below. |

### How `line_type` is decided

1. If the stock code appears in `seeds/stock_code_types.csv` (`POST`, `DOT`, `C2`,
   `BANK CHARGES`, `AMAZONFEE`, `ADJUST`, `M`, `D`, `S`, `PADS`, `GIFT`, `DCGS*`, ...)
   it takes that type.
2. Otherwise a code matching `^\d{5}[A-Z]{0,3}$` is a `product`.
3. A product whose description is a warehouse note becomes `adjustment`: the
   description is 30 characters or fewer and contains a token from
   `seeds/description_rules.csv` (`damag`, `fault`, `wonky`, `broken`, `missing`,
   `found`, `dotcom`, `allocate`, `donated`, `?`, ...), or is a bare number.
   Without this rule "damages" ranks as the best-selling product.
4. Anything left over is `unknown` (8 lines in this dataset).

## warehouse.dim_product — slowly changing, type 2

| Column | Type | Rule |
| --- | --- | --- |
| `product_key` | INTEGER | Surrogate key. `-1` is the placeholder "non-product line" member. |
| `StockCode` | VARCHAR | Natural key from the source. |
| `Description` | VARCHAR | Product name for this version. Blank descriptions are filled from the same product's most common description; `UNKNOWN` when the product is never described. |
| `valid_from` | TIMESTAMP | Timestamp of the first line that used this description. |
| `valid_to` | TIMESTAMP | One second before the next version starts; `NULL` while current. |
| `is_current` | BOOLEAN | Exactly one current version per stock code, enforced by a quality check. |
| `version_count` | INTEGER | How many versions this stock code has (0 for the placeholder). |

5,062 products become 5,872 members; 719 products changed description at least once.

## warehouse.dim_customer — slowly changing, type 1

| Column | Type | Rule |
| --- | --- | --- |
| `customer_key` | INTEGER | Surrogate key. `0` = guest checkout (no customer id). |
| `CustomerID` | INTEGER | Source id; `-1` for the placeholder. |
| `first_order_date` / `last_order_date` | TIMESTAMP | First and last line for that customer. |
| `country` | VARCHAR | Country on the customer's most recent line. |
| `invoice_count` | INTEGER | Distinct invoices. |

## warehouse.dim_country

| Column | Type | Rule |
| --- | --- | --- |
| `country_key` | INTEGER | `0` = unknown. |
| `country` | VARCHAR | Country name as published in the source (43 values, including `EIRE`, `RSA`, `Unspecified`). |
| `region` | VARCHAR | Added from `seeds/country_regions.csv`: United Kingdom, Ireland, Europe, Middle East, Africa, Asia Pacific, Americas, Unknown. |
| `is_domestic` | BOOLEAN | True only for the United Kingdom. |

## warehouse.dim_date

| Column | Type | Rule |
| --- | --- | --- |
| `date_key` | INTEGER | `YYYYMMDD`. |
| `full_date` | DATE | Calendar date. |
| `year_num`, `quarter_num`, `month_num`, `month_name`, `year_month` | | Calendar attributes; `year_month` is `YYYY-MM`. |
| `day_of_month`, `day_of_week`, `day_name`, `week_of_year` | | ISO weekday (1 = Monday) and ISO week. |
| `is_weekend` | BOOLEAN | Saturday or Sunday. |

## marts

All marts are `CREATE OR REPLACE TABLE ... AS SELECT` in `sql/marts/`, rebuilt on every run.

| Mart | Grain | Key measures |
| --- | --- | --- |
| `mart_sales_monthly` | month | `gross_revenue`, `net_revenue`, `orders`, `active_customers`, `avg_order_value`, `return_value`, `return_orders`, `return_rate`, `is_partial_month` |
| `mart_country_monthly` | month x country | `revenue`, `return_value`, `orders`, `active_customers`, `region`, `is_domestic` |
| `mart_product_performance` | stock code | `revenue`, `return_value`, `units_sold`, `orders`, `description_versions`, `revenue_rank` |
| `mart_customer_rfm` | customer | `recency_days`, `frequency`, `monetary`, `r_score`, `f_score`, `m_score` (1-5), `rfm_score`, `segment` |
| `mart_cohort_retention` | cohort month x month index | `cohort_size`, `customers`, `retention_rate` |
| `mart_kpi_summary` | one row | `gross_revenue`, `net_revenue`, `orders`, `active_customers`, `units_sold`, `avg_order_value`, `return_rate`, `return_value`, first and last sale timestamp |

### Definitions used in the marts

- **Gross revenue** — sum of `revenue` where `line_type = 'product'` and `is_return = false`.
  Postage, fees and adjustments are excluded so revenue reflects goods sold.
- **Return value** — absolute sum of `revenue` on return lines (all line types).
- **Net revenue** — gross revenue minus return value.
- **Return rate** — return value divided by gross revenue.
- **Active customers** — distinct `customer_key > 0` with a non-return line in the period.
- **Average order value** — gross revenue divided by distinct invoices.
- **RFM scores** — `NTILE(5)` over the customer base: recency scored so 5 is most recent,
  frequency and monetary so 5 is highest. Segments: Champions, Loyal, New / promising,
  At risk, Lost, Needs attention.
- **Retention** — for each acquisition cohort (month of first purchase), the share of
  that cohort with at least one non-return line in month *n* after acquisition.
