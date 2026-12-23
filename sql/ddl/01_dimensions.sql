-- Dimensional model (Kimball star schema), DuckDB dialect.
CREATE SCHEMA IF NOT EXISTS warehouse;

CREATE OR REPLACE TABLE warehouse.dim_date (
    date_key      INTEGER PRIMARY KEY,
    full_date     DATE      NOT NULL,
    year_num      INTEGER   NOT NULL,
    quarter_num   VARCHAR   NOT NULL,
    month_num     INTEGER   NOT NULL,
    month_name    VARCHAR   NOT NULL,
    year_month    VARCHAR   NOT NULL,
    day_of_month  INTEGER   NOT NULL,
    day_of_week   INTEGER   NOT NULL,
    day_name      VARCHAR   NOT NULL,
    week_of_year  INTEGER   NOT NULL,
    is_weekend    BOOLEAN   NOT NULL
);

CREATE OR REPLACE TABLE warehouse.dim_product (
    product_key   INTEGER PRIMARY KEY,
    StockCode     VARCHAR NOT NULL,
    Description   VARCHAR,
    valid_from    TIMESTAMP,
    valid_to      TIMESTAMP,
    is_current    BOOLEAN NOT NULL,
    version_count INTEGER NOT NULL
);

CREATE OR REPLACE TABLE warehouse.dim_customer (
    customer_key     INTEGER PRIMARY KEY,
    CustomerID       INTEGER NOT NULL,
    first_order_date TIMESTAMP,
    last_order_date  TIMESTAMP,
    country          VARCHAR,
    invoice_count    INTEGER NOT NULL
);

CREATE OR REPLACE TABLE warehouse.dim_country (
    country_key INTEGER PRIMARY KEY,
    country     VARCHAR NOT NULL,
    region      VARCHAR NOT NULL,
    is_domestic BOOLEAN NOT NULL
);
