-- Grain: one row per invoice line (invoice + stock code + timestamp + price + line number).
CREATE OR REPLACE TABLE warehouse.fact_sales (
    line_id         VARCHAR PRIMARY KEY,
    invoice_no      VARCHAR NOT NULL,
    line_no         INTEGER NOT NULL,
    date_key        INTEGER NOT NULL,
    product_key     INTEGER NOT NULL,
    customer_key    INTEGER NOT NULL,
    country_key     INTEGER NOT NULL,
    invoice_ts      TIMESTAMP NOT NULL,
    quantity        INTEGER NOT NULL,
    price           DOUBLE  NOT NULL,
    revenue         DOUBLE  NOT NULL,
    is_return       BOOLEAN NOT NULL,
    is_cancellation BOOLEAN NOT NULL,
    is_zero_price   BOOLEAN NOT NULL,
    line_type       VARCHAR NOT NULL
);
