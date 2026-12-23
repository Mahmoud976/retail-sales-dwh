# Online Retail II — end-to-end data warehouse

[![CI](https://github.com/Mahmoud976/retail-sales-dwh/actions/workflows/ci.yml/badge.svg)](https://github.com/Mahmoud976/retail-sales-dwh/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-16a34a)](LICENSE)
[![Live dashboard](https://img.shields.io/badge/live%20dashboard-open-4f46e5)](https://raw.githack.com/Mahmoud976/retail-sales-dwh/main/docs/index.html)

### ▶ [Open the live dashboard](https://raw.githack.com/Mahmoud976/retail-sales-dwh/main/docs/index.html)

1.07M messy invoice lines turned into a Kimball star schema in DuckDB: a slowly changing product dimension, six SQL marts, sixteen quality checks, and a dashboard built from the marts.

[![Dashboard](docs/screenshot-desktop.png)](https://raw.githack.com/Mahmoud976/retail-sales-dwh/main/docs/index.html)

<p align="center"><img src="docs/screenshot-phone.png" width="300" alt="The dashboard on a phone"></p>

<sub>The dashboard is the committed build in <code>docs/</code>, served as HTML by raw.githack (it shows a notice page first; one click opens the dashboard). The workflow in <code>.github/workflows/pages.yml</code> publishes the same file to GitHub Pages if Pages is switched on for the repository.</sub>

## Architecture

![Architecture](docs/architecture.svg)

## What this proves

- **Real, dirty data.** The UCI Online Retail II dataset: 1,067,371 rows that double-count nine days across two worksheets, hide returns inside sales, and carry postage and manual adjustments as if they were products. Every cleaning rule is in `src/retail_dwh/transform.py` and covered by a test.
- **A model with a documented grain.** `dim_date`, `dim_product` (type 2), `dim_customer`, `dim_country` and `fact_sales` at invoice-line grain, with surrogate keys and six marts on top.
- **A gate, not a hope.** Sixteen checks run at the end of every pipeline and a critical failure exits non-zero: row parity, invoice-line uniqueness, foreign keys, and the revenue arithmetic.
- **Numbers that reconcile.** 17 tests, a quality report written per run, and a dashboard that renders that report rather than a screenshot of a report.

## What I would say in an interview

- Why nine days of revenue were counted twice, and how I found it: the two worksheets overlap on 1-9 Dec 2010, so the dedupe on (invoice, stock code, quantity, timestamp, price) has to run before anything else.
- The product dimension is type 2 because 2,787 products get renamed mid-history; a fact row joins the version that was current on the invoice date, not today's name.
- DuckDB because the whole warehouse is one file: CI builds it in under a minute, and the SQL would run unchanged on Snowflake or BigQuery.
- What I would do next: incremental loading with a watermark, because re-reading a fixed workbook is fine once and wrong for a live source.

## The project

A retail sales warehouse built the way a data team builds one: a Python
pipeline that lands and cleans a real, messy transactional dataset, models it
as a Kimball star schema, serves it from SQL marts, and drives a Power BI
report. Every run ends with an automated data-quality gate that fails the
pipeline when the numbers stop adding up.

![Dashboard preview](docs/dashboard_preview.png)

*Static preview rendered from the marts by `scripts/make_preview.py`. The
interactive report is built in Power BI — see [powerbi/BUILD.md](powerbi/BUILD.md).*

## The problem

The source is the UCI Machine Learning Repository's **Online Retail II**
dataset: every invoice line for a real UK online giftware retailer from
**1 Dec 2009 to 9 Dec 2011**, delivered as two Excel worksheets of 1.07M rows.

Raw, it cannot answer a business question:

- the two worksheets overlap on 1–9 Dec 2010, so nine days of revenue are counted twice;
- 22.8% of lines have no customer id, and 4,382 have no product description;
- returns arrive as negative quantities on invoices prefixed `C`, mixed into the same rows as sales;
- product codes carry postage, fees, gift vouchers, manual adjustments and warehouse notes
  (`damages`, `missing`, `dotcom multiples`) that look like products but are not;
- 2,787 products have their description rewritten at some point, so a product's name
  depends on the date you ask about;
- the last month is only nine days long, which makes a naive trend chart lie.

This project turns that into a modelled warehouse with a documented grain,
surrogate keys, a slowly changing product dimension and a test suite that
proves the numbers reconcile.

## Architecture

![Architecture](docs/architecture.png)

| Layer | What happens | Where |
| --- | --- | --- |
| Extract | stream both worksheets to CSV, cache as Parquet | `src/retail_dwh/extract.py` |
| Clean | normalise types, drop the worksheet overlap, classify line types, flag returns | `src/retail_dwh/transform.py` |
| Model | `dim_date`, `dim_product` (SCD2), `dim_customer`, `dim_country`, `fact_sales` | `src/retail_dwh/transform.py` |
| Load | DDL + bulk load into DuckDB | `src/retail_dwh/load.py`, `sql/ddl/` |
| Marts | six SQL marts for reporting | `sql/marts/` |
| Quality | 16 checks; a critical failure exits non-zero | `src/retail_dwh/quality.py` |
| Serve | CSV export → Power BI semantic model | `powerbi/export_for_bi.py`, `powerbi/BUILD.md` |

**Stack:** Python 3.10+, pandas, DuckDB, SQL, pytest, GitHub Actions, Power BI.
No server, no paid licence, no cloud account: the warehouse is one DuckDB file.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

make run        # download 45 MB, build the warehouse (~15 s after the first download)
make test       # 17 tests, including the quality gate
make bi         # export the marts as CSV for Power BI
make demo       # rebuild docs/index.html from the marts
```

The static dashboard image in `docs/` is regenerated with
`pip install matplotlib && python3 scripts/make_preview.py`; everything else
runs on the pinned requirements alone.

On Windows without `make`, run the same steps directly in PowerShell or cmd:

```bat
set PYTHONPATH=src
python -m retail_dwh.pipeline --source full
python -m pytest
```

Or one command that checks the environment, runs the pipeline and the tests:

```bash
./scripts/run_pipeline.sh full
```

`make sample` runs the whole pipeline against the committed 80k-row sample
(`data/sample/`) — that is what CI runs, and it takes about two seconds.

Console output of a full run:

```
 fact rows               1,033,034
 duplicates removed         34,337
 gross revenue          19,632,049
 net revenue            18,169,999
 orders                     41,184
 active customers            5,853
 return rate                 7.45%
 period               2009-12-01 -> 2011-12-09
 quality checks       16/16 passed
 total runtime              14.33s
```

## Results

| Metric | Value |
| --- | --- |
| Invoice lines modelled | 1,033,034 (from 1,067,371 raw rows) |
| Gross revenue | £19.63M over 25 months |
| Net revenue (after returns) | £18.17M |
| Orders | 41,184 |
| Identified customers | 5,853 |
| Average order value | £477 |
| Return rate | 7.45% of gross revenue |
| Top product | Regency Cakestand 3 Tier — £331k, 26.5k units |
| Top market | United Kingdom — 86% of revenue; EIRE and Netherlands lead the rest |
| Best customers | 1,283 "Champions" = 22% of identified customers, 68% of their revenue |

Two facts worth knowing before reading any chart: December 2009 and December
2011 are partial months (the dataset starts and ends mid-December), so the
monthly mart flags them with `is_partial_month` and the preview hatches them.

## What the cleaning actually caught

Every item below is a decision in the code, not a footnote:

| Finding | Size | Handling |
| --- | --- | --- |
| Both worksheets contain 1–9 Dec 2010 | 34,337 duplicated lines | de-duplicated on the natural key; a quality check fails if any reappear |
| Guest checkout lines have no customer id | 235,151 lines (22.8%) | member `customer_key = 0` in `dim_customer`, kept in the fact table so revenue reconciles |
| Returns and cancellations | 22,497 lines, £1.46M | `is_return` / `is_cancellation` flags; excluded from sales, reported as a separate measure |
| Non-product stock codes | 7,585 lines | classified into `postage`, `fee`, `adjustment`, `gift_voucher`, `sample` from a seed file, and pointed at product member `-1` |
| Warehouse notes used as descriptions | 4,718 lines | reclassified as adjustments, so "damages" no longer tops the product chart |
| Product descriptions rewritten over time | 719 products, 810 extra versions | slowly changing dimension type 2 with `valid_from` / `valid_to` / `is_current` |
| Blank description on an otherwise known product | 4,382 raw rows | filled from that product's own most common description instead of creating an "UNKNOWN" version (338 products have no description anywhere and keep `UNKNOWN`) |
| One bulk order dominates a single product | 80,995 units on one invoice | kept (it is a real order) and called out here so nobody reads it as a trend |

## The dimensional model

Grain of `fact_sales`: **one row per invoice line** — unique on
`(invoice_no, line_no)`, with `line_id` as a deterministic hash of the natural key.

```
dim_date (date_key) ──┐
dim_product (product_key, SCD2) ──┤
dim_customer (customer_key, 0 = guest) ──┼── fact_sales (1,033,034 rows)
dim_country (country_key, 0 = unknown) ──┘        measures: quantity, price, revenue
                                                  flags: is_return, is_cancellation, is_zero_price
```

- `dim_product` is **type 2** because descriptions change; the fact row points at the
  version that was current when the line was sold.
- `dim_customer` is **type 1**: a corrected country is not worth a new version here.
- Placeholder members (`-1`, `0`) exist so every fact row joins, with no nulls in keys.
- Full column-by-column documentation: [docs/data_dictionary.md](docs/data_dictionary.md).

Six marts sit on top, all plain SQL in `sql/marts/`:
`mart_sales_monthly`, `mart_country_monthly`, `mart_product_performance`,
`mart_customer_rfm` (RFM 1–5 scoring and six segments), `mart_cohort_retention`
(monthly acquisition cohorts) and `mart_kpi_summary`.

## Data quality gate

`src/retail_dwh/quality.py` runs 16 checks after every load: unique line keys,
no duplicate invoice lines, no orphan foreign keys, `revenue = quantity × price`,
non-overlapping SCD2 windows, one current version per product, guest-checkout
share under 30%, 20+ months present, the monthly mart reconciling to the fact
table, RFM scores in range, retention rates between 0 and 1, and no empty mart.
A critical failure exits the pipeline with status 1 and writes
`reports/quality_report.json`. The same gate runs in CI.

## Repository layout

```
src/retail_dwh/     pipeline modules (extract, transform, load, quality, pipeline)
sql/ddl/            star-schema DDL
sql/marts/          reporting marts
seeds/              data-driven rules: country → region, stock-code types, description notes
tests/              17 pytest tests (transform rules, quality gate, mart invariants)
powerbi/            CSV export, DAX measures, step-by-step report build
scripts/            run_pipeline.sh, make_preview.py
docs/               architecture diagram, dashboard preview, data dictionary
data/sample/        80k-row sample committed so CI and tests need no download
reports/            run log, quality report, row counts (generated)
```

## Tests and CI

```bash
make test          # or: python3 -m pytest
```

`.github/workflows/ci.yml` runs the pipeline against the sample on Python 3.10,
3.11 and 3.12, then the test suite, and uploads the quality report as an
artifact. Nothing in CI touches the network.

## Limitations and what I would do next

- **DuckDB, not a cloud warehouse.** The SQL is deliberately portable (window
  functions, `date_trunc`, `date_diff`); porting the marts to Snowflake or
  BigQuery is a `dbt` project away, and `dbt` is the natural next step.
- **Batch only.** The source is a two-file extract; a real retailer streams
  invoices, which is where Kafka + a lakehouse table format would come in.
- **No cost or margin data**, so "profit" is deliberately absent from every chart.
- **No orchestration layer yet.** `scripts/run_pipeline.sh` is the entry point a
  scheduler would call; Airflow is the obvious upgrade.

## Data source and licence

UCI Machine Learning Repository, *Online Retail II* (ID 502), donated by Daqing
Chen. Public dataset, cited here as the source; no customer-identifying
information beyond the anonymised `CustomerID` the dataset already publishes.

## Honest limits

- **The data is real and old.** UCI Online Retail II covers Dec 2009 – Dec 2011 for one UK
  giftware retailer. The last month is nine days long, which is why the trend chart flags
  partial months instead of pretending the drop is a business event.
- **Incremental loading does not apply here.** The source is a fixed historical workbook:
  re-reading it is cheaper and safer than a watermark, so ingestion is a full load and the
  pipeline is idempotent instead. The lakehouse repo
  ([mizan-lakehouse](https://github.com/Mahmoud976/mizan-lakehouse)) is where incremental
  extraction, CDC and orchestration live.
- **DuckDB, not a warehouse.** The star schema and the SQL are portable; the engine is a
  single file so the whole thing runs in CI in under a minute.
- **The dashboard is a static build.** It is regenerated by `make demo` after each run, not
  served from a database. Interactivity is client-side over the marts.
