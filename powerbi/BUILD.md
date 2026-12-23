# Building the Power BI report

The warehouse stays in DuckDB; Power BI reads CSV exports of it. Everything
here is free: **Power BI Desktop** is a free download from Microsoft
(<https://www.microsoft.com/en-us/download/details.aspx?id=58494>) and the
desktop app needs no licence or account. It runs on Windows only. On a Mac,
either use a Windows VM or build the equivalent report in **Tableau Public**,
which is free and cross-platform.

## 1. Export the tables

```bash
make bi          # or: python3 powerbi/export_for_bi.py
```

This writes ten CSV files into `powerbi/data/`:

| File | Rows | Role in the model |
| --- | --- | --- |
| `fact_sales.csv` | 1,033,034 | fact table, one row per invoice line |
| `dim_date.csv` | 739 | date table |
| `dim_product.csv` | 5,873 | product dimension (SCD2) |
| `dim_customer.csv` | 5,943 | customer dimension |
| `dim_country.csv` | 44 | country and region |
| `mart_sales_monthly.csv` | 25 | month-level measures, ready to chart |
| `mart_country_monthly.csv` | 562 | month x country |
| `mart_product_performance.csv` | 5,062 | product ranking |
| `mart_customer_rfm.csv` | 5,853 | RFM scores and segments |
| `mart_cohort_retention.csv` | 325 | cohort x month index |

## 2. Load

`Get Data` → `Text/CSV` → pick each file → **Transform Data** is not needed,
but set:

- **File origin:** 65001: Unicode (UTF-8)
- **Delimiter:** comma
- **Data Type Detection:** Based on entire dataset

Then in Power Query, for each table:

1. Set `date_key` to **Whole Number**, `full_date` / `invoice_ts` /
   `valid_from` / `valid_to` / `first_order_date` / `last_order_date` to **Date**
   or **Date/Time**, `revenue` / `price` / `monetary` to **Decimal Number**.
2. `Close & Apply`.

Rename the queries to the file names (`fact_sales`, `dim_date`, ...) so the DAX
below works unchanged.

## 3. Model

Create these relationships (all single direction, from the dimension to the fact):

| From | To | Cardinality |
| --- | --- | --- |
| `dim_date[date_key]` | `fact_sales[date_key]` | one to many |
| `dim_product[product_key]` | `fact_sales[product_key]` | one to many |
| `dim_customer[customer_key]` | `fact_sales[customer_key]` | one to many |
| `dim_country[country_key]` | `fact_sales[country_key]` | one to many |

Then:

- **Mark `dim_date` as a date table** using `full_date` (Model view → right-click
  the table → *Mark as date table*). Time intelligence will not work without it.
- Sort `dim_date[month_name]` by `month_num`, and `dim_date[year_month]` by
  `year_num`.
- Hide every `*_key` column from report view, plus `line_id`.
- Keep the four `mart_*` tables as **standalone** tables (no relationships);
  they are pre-aggregated and filtered on their own fields.

## 4. Measures

Create the measures in `powerbi/dax/measures.dax`. Add them to a dedicated
`_Measures` table so they do not clutter the fact table.

## 5. Report pages

**Page 1 — Executive overview** (matches `docs/dashboard_preview.png`)

- Four **Card** visuals across the top: `Net Revenue`, `Gross Revenue`,
  `Average Order Value`, `Return Rate` (format as %).
- **Line and clustered column chart**: axis `dim_date[year_month]`,
  column `Net Revenue`, line `Gross Revenue`.
- **Bar chart**: `dim_country[region]` on the axis, `Gross Revenue` as the value,
  top 8 by revenue.
- **Slicer**: `dim_date[year_num]`.
- Title: "Online Retail II — Executive overview"; add a text box with the source
  and the period so nobody has to ask.

**Page 2 — Products**

- **Table**: `dim_product[StockCode]`, `dim_product[Description]`,
  `mart_product_performance[revenue]`, `units_sold`, `orders`, `revenue_rank`
  (sort by `revenue_rank`, top 20).
- **Scatter**: `units_sold` (x) against `revenue` (y), details `Description`,
  to show the high-volume / high-value products.
- **Card**: `Description_versions` count of products with more than one version,
  as a talking point about the SCD2 dimension.

**Page 3 — Customers**

- **Bar chart**: `mart_customer_rfm[segment]` by `Customers in Segment`, with
  `Segment Revenue` as a tooltip.
- **Line chart**: `mart_cohort_retention[cohort_month]` on the legend,
  `month_index` on the axis, `Retention Month 1`-style average retention as the value.
- **Card**: `Champions Share of Revenue`.

## 6. Save, screenshot, commit

- Save the report as `powerbi/retail_dwh_report.pbix` and commit it — a hiring
  manager can open it directly.
- Export page 1 as an image (File → Export → Export current page) and save it as
  `docs/dashboard_preview.png` if you want the real report in the README instead
  of the matplotlib preview.
- Optional: **Publish** to *My workspace* in the Power BI service (free account).
  Sharing a report with someone else needs a Pro licence, so for a portfolio the
  `.pbix` file plus a screenshot is enough.

## What to say about it in an interview

- The fact table is 1M rows at invoice-line grain, and every measure filters on
  `line_type` and `is_return` rather than relying on a pre-cleaned table.
- The product dimension is type 2, so "which name was current when this sold"
  is answerable — that is the difference between a table and a dimension.
- `mart_*` tables are pre-aggregated marts; the fact table is the source of truth,
  and a quality check proves the mart total equals the fact total.
