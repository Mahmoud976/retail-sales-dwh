"""Transform: clean the raw lines and build a Kimball star schema.

Modelling decisions (each one is argued in docs/data_dictionary.md):

* Grain of the fact table: one row per invoice line, after removing rows that
  are duplicated across the two source worksheets.
* Product is a slowly changing dimension (type 2) because the retailer rewrites
  product descriptions over time; the fact row points at the version that was
  current when the sale happened.
* Customer is type 1: a customer's country is corrected in place, history is
  not worth a new version for this analysis.
* Non-product stock codes (postage, fees, adjustments, vouchers, samples) stay
  in the fact table so revenue reconciles, but they point at a placeholder
  product member and are excluded from product-level reporting.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd

from . import config
from .logging_utils import get_logger

log = get_logger("retail_dwh.transform")

PRODUCT_CODE = re.compile(r"^\d{5}[A-Z]{0,3}$")
UNKNOWN_PRODUCT_KEY = -1
UNKNOWN_CUSTOMER_KEY = 0
UNKNOWN_COUNTRY_KEY = 0

NATURAL_KEY = ["Invoice", "StockCode", "Quantity", "InvoiceDate", "Price"]


# --------------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------------- #
def load_stock_code_types() -> dict[str, str]:
    seed = pd.read_csv(config.SEEDS_DIR / "stock_code_types.csv", dtype=str)
    return {
        row.pattern.rstrip("*").upper(): row.line_type
        for row in seed.itertuples(index=False)
        if not row.pattern.endswith("*")
    }


def load_description_rules() -> list[str]:
    """Short descriptions that are notes from the warehouse, not product names."""
    seed = pd.read_csv(config.SEEDS_DIR / "description_rules.csv", dtype=str)
    return [token.strip().lower() for token in seed["token"] if token.strip()]


def is_note_description(description: object, tokens: list[str], max_length: int = 30) -> bool:
    """True when a description is a warehouse note such as "damages" or "missing"."""
    text = str(description).strip().lower()
    if not text or text in {"nan", "none", "unknown"} or len(text) > max_length:
        return False
    if text.isdigit():          # a bare number is a stock count, not a name
        return True
    return any(token in text for token in tokens)


def load_country_regions() -> pd.DataFrame:
    seed = pd.read_csv(config.SEEDS_DIR / "country_regions.csv", dtype=str)
    seed["is_domestic"] = seed["is_domestic"].str.lower().eq("true")
    return seed


def classify_line_type(stock_code: str, mapping: dict[str, str]) -> str:
    """Map a stock code to a line type: product, postage, fee, ..."""
    code = str(stock_code).strip().upper()
    if code in mapping:
        return mapping[code]
    if code.startswith("DCGS") or code.startswith("GIFT_"):
        return "gift_voucher"
    if PRODUCT_CODE.match(code):
        return "product"
    return "unknown"


# --------------------------------------------------------------------------- #
# Cleaning
# --------------------------------------------------------------------------- #
def clean_lines(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Type, normalise, de-duplicate and flag the raw invoice lines."""
    stats: dict[str, int] = {}
    df = raw.copy()
    stats["rows_extracted"] = len(df)

    df["Invoice"] = df["Invoice"].astype(str).str.strip().str.upper()
    df["StockCode"] = df["StockCode"].astype(str).str.strip().str.upper()
    df["Country"] = df["Country"].astype(str).str.strip()
    df["Description"] = (
        df["Description"]
        .astype("string")
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
        .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
    )
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], errors="coerce")
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce")
    df["CustomerID"] = pd.to_numeric(df["CustomerID"], errors="coerce").astype("Int64")

    bad_dates = int(df["InvoiceDate"].isna().sum())
    bad_qty = int(df["Quantity"].isna().sum())
    stats["rows_dropped_bad_type"] = bad_dates + bad_qty
    df = df.dropna(subset=["InvoiceDate", "Quantity"])
    df = df[df["Invoice"].ne("") & df["StockCode"].ne("NAN")]

    # The two worksheets overlap on 1-9 Dec 2010: the same invoice lines appear
    # in both files. Left in, they double-count nine days of December revenue.
    before = len(df)
    df = df.drop_duplicates(subset=NATURAL_KEY, keep="first")
    stats["rows_dropped_duplicate"] = before - len(df)

    df["Quantity"] = df["Quantity"].astype("int64")
    df["Price"] = df["Price"].astype("float64")
    df["revenue"] = (df["Quantity"] * df["Price"]).round(2)

    mapping = load_stock_code_types()
    df["line_type"] = [classify_line_type(c, mapping) for c in df["StockCode"]]

    # Some real product codes carry a warehouse note instead of a product name
    # ("damages", "missing", "dotcom multiples"). Left in, they dominate the
    # product ranking, so they are reclassified as adjustments.
    note_tokens = load_description_rules()
    notes = [
        is_note_description(description, note_tokens)
        for description in df["Description"].fillna("")
    ]
    df.loc[notes, "line_type"] = "adjustment"

    df["is_cancellation"] = df["Invoice"].str.startswith("C")
    df["is_return"] = df["Quantity"].lt(0) | df["is_cancellation"]
    df["is_zero_price"] = df["Price"].le(0)
    df["has_customer"] = df["CustomerID"].notna()

    df = df.sort_values(["InvoiceDate", "Invoice", "StockCode"], kind="stable")
    df = df.reset_index(drop=True)
    # Position of the line on its invoice; (Invoice, line_no) is the row key.
    df["line_no"] = df.groupby("Invoice", sort=False).cumcount() + 1

    stats["rows_clean"] = len(df)
    stats["return_lines"] = int(df["is_return"].sum())
    stats["cancellation_lines"] = int(df["is_cancellation"].sum())
    stats["non_product_lines"] = int(df["line_type"].ne("product").sum())
    stats["missing_customer_lines"] = int(df["CustomerID"].isna().sum())
    stats["zero_or_negative_price_lines"] = int(df["is_zero_price"].sum())
    log.info(
        "clean: %s rows (%s duplicates removed), %s return lines",
        f"{stats['rows_clean']:,}",
        f"{stats['rows_dropped_duplicate']:,}",
        f"{stats['return_lines']:,}",
    )
    return df, stats


# --------------------------------------------------------------------------- #
# Dimensions
# --------------------------------------------------------------------------- #
def build_dim_date(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    days = pd.date_range(start.normalize(), end.normalize(), freq="D")
    dim = pd.DataFrame({"full_date": days})
    dim["date_key"] = dim["full_date"].dt.strftime("%Y%m%d").astype("int64")
    dim["year_num"] = dim["full_date"].dt.year
    dim["quarter_num"] = "Q" + dim["full_date"].dt.quarter.astype(str)
    dim["month_num"] = dim["full_date"].dt.month
    dim["month_name"] = dim["full_date"].dt.strftime("%B")
    dim["year_month"] = dim["full_date"].dt.strftime("%Y-%m")
    dim["day_of_month"] = dim["full_date"].dt.day
    dim["day_of_week"] = dim["full_date"].dt.isocalendar().day.astype(int)
    dim["day_name"] = dim["full_date"].dt.strftime("%A")
    dim["week_of_year"] = dim["full_date"].dt.isocalendar().week.astype(int)
    dim["is_weekend"] = dim["day_of_week"].isin([6, 7])
    return dim[
        [
            "date_key",
            "full_date",
            "year_num",
            "quarter_num",
            "month_num",
            "month_name",
            "year_month",
            "day_of_month",
            "day_of_week",
            "day_name",
            "week_of_year",
            "is_weekend",
        ]
    ]


def build_dim_product(lines: pd.DataFrame) -> pd.DataFrame:
    """Type 2 product dimension: one row per description version of a product."""
    products = lines[lines["line_type"].eq("product")].copy()
    # A product with one blank description is still the same product: borrow the
    # description it uses elsewhere instead of creating a second "UNKNOWN" version.
    known = products.dropna(subset=["Description"]).groupby("StockCode")["Description"]
    mode = known.agg(lambda values: values.mode().iat[0] if not values.mode().empty else None)
    products["Description"] = products["Description"].fillna(products["StockCode"].map(mode)).fillna("UNKNOWN")

    versions = (
        products.groupby(["StockCode", "Description"], as_index=False)["InvoiceDate"]
        .min()
        .rename(columns={"InvoiceDate": "valid_from"})
        .sort_values(["StockCode", "valid_from"], kind="stable")
        .reset_index(drop=True)
    )
    versions["valid_to"] = versions.groupby("StockCode")["valid_from"].shift(-1) - pd.Timedelta(seconds=1)
    versions["is_current"] = versions["valid_to"].isna()
    versions["product_key"] = range(1, len(versions) + 1)
    versions["version_count"] = versions.groupby("StockCode")["product_key"].transform("size")

    placeholder = pd.DataFrame(
        [
            {
                "product_key": UNKNOWN_PRODUCT_KEY,
                "StockCode": "NON-PRODUCT",
                "Description": "Non-product line (postage, fees, adjustments, vouchers)",
                "valid_from": pd.Timestamp("1900-01-01"),
                "valid_to": pd.NaT,
                "is_current": True,
                "version_count": 0,
            }
        ]
    )
    dim = pd.concat([placeholder, versions], ignore_index=True)
    log.info(
        "dim_product: %s members for %s products (%s products changed description)",
        f"{len(dim):,}",
        f"{dim['StockCode'].nunique() - 1:,}",
        f"{(versions.groupby('StockCode').size() > 1).sum():,}",
    )
    return dim[
        ["product_key", "StockCode", "Description", "valid_from", "valid_to", "is_current", "version_count"]
    ]


def build_dim_customer(lines: pd.DataFrame) -> pd.DataFrame:
    known = lines[lines["CustomerID"].notna()].copy()
    known["CustomerID"] = known["CustomerID"].astype("int64")
    agg = (
        known.groupby("CustomerID")
        .agg(
            first_order_date=("InvoiceDate", "min"),
            last_order_date=("InvoiceDate", "max"),
            country=("Country", "last"),
            invoice_count=("Invoice", "nunique"),
        )
        .reset_index()
        .sort_values("CustomerID")
        .reset_index(drop=True)
    )
    agg["customer_key"] = range(1, len(agg) + 1)

    placeholder = pd.DataFrame(
        [
            {
                "customer_key": UNKNOWN_CUSTOMER_KEY,
                "CustomerID": -1,
                "first_order_date": pd.NaT,
                "last_order_date": pd.NaT,
                "country": "Unknown",
                "invoice_count": 0,
            }
        ]
    )
    dim = pd.concat([placeholder, agg], ignore_index=True)
    log.info("dim_customer: %s members", f"{len(dim):,}")
    return dim[
        ["customer_key", "CustomerID", "first_order_date", "last_order_date", "country", "invoice_count"]
    ]


def build_dim_country(lines: pd.DataFrame) -> pd.DataFrame:
    regions = load_country_regions()
    countries = pd.DataFrame({"country": sorted(lines["Country"].unique())})
    dim = countries.merge(regions, on="country", how="left")
    dim["region"] = dim["region"].fillna("Unknown")
    dim["is_domestic"] = dim["is_domestic"].fillna(False)
    dim = dim.sort_values("country").reset_index(drop=True)
    dim["country_key"] = range(1, len(dim) + 1)

    placeholder = pd.DataFrame(
        [{"country_key": UNKNOWN_COUNTRY_KEY, "country": "Unknown", "region": "Unknown", "is_domestic": False}]
    )
    dim = pd.concat([placeholder, dim], ignore_index=True)
    return dim[["country_key", "country", "region", "is_domestic"]]


# --------------------------------------------------------------------------- #
# Fact
# --------------------------------------------------------------------------- #
def _hash_line_key(frame: pd.DataFrame) -> pd.Series:
    payload = (
        frame["Invoice"].astype(str)
        + "|"
        + frame["StockCode"].astype(str)
        + "|"
        + frame["InvoiceDate"].astype(str)
        + "|"
        + frame["Quantity"].astype(str)
        + "|"
        + frame["Price"].astype(str)
        + "|"
        + frame["line_no"].astype(str)
    )
    return payload.map(lambda s: hashlib.md5(s.encode()).hexdigest()[:16])


def build_fact(lines: pd.DataFrame, dim_product: pd.DataFrame, dim_customer: pd.DataFrame, dim_country: pd.DataFrame) -> pd.DataFrame:
    """Resolve surrogate keys and produce the invoice-line fact table."""
    fact = lines.copy()
    fact["date_key"] = fact["InvoiceDate"].dt.strftime("%Y%m%d").astype("int64")

    # Product: point each line at the version current on the sale date.
    product_lines = fact["line_type"].eq("product")
    lookup = dim_product[dim_product["product_key"] > 0][
        ["product_key", "StockCode", "valid_from", "valid_to"]
    ]
    lines_to_map = fact.loc[product_lines, ["StockCode", "InvoiceDate"]].reset_index()
    merged = lines_to_map.merge(lookup, on="StockCode", how="left")
    in_range = merged[
        (merged["InvoiceDate"] >= merged["valid_from"])
        & (merged["valid_to"].isna() | (merged["InvoiceDate"] <= merged["valid_to"]))
    ].drop_duplicates("index")

    fact["product_key"] = UNKNOWN_PRODUCT_KEY
    fact.loc[in_range["index"], "product_key"] = in_range["product_key"].to_numpy()
    fact["product_key"] = fact["product_key"].astype("int64")

    cust_map = dim_customer.set_index("CustomerID")["customer_key"]
    fact["customer_key"] = (
        fact["CustomerID"].fillna(-1).astype("int64").map(cust_map).fillna(UNKNOWN_CUSTOMER_KEY).astype("int64")
    )

    country_map = dim_country.set_index("country")["country_key"]
    fact["country_key"] = fact["Country"].map(country_map).fillna(UNKNOWN_COUNTRY_KEY).astype("int64")

    fact["line_id"] = _hash_line_key(fact)

    fact = fact.rename(
        columns={
            "Invoice": "invoice_no",
            "StockCode": "stock_code",
            "InvoiceDate": "invoice_ts",
            "Quantity": "quantity",
            "Price": "price",
        }
    )
    columns = [
        "line_id",
        "invoice_no",
        "line_no",
        "date_key",
        "product_key",
        "customer_key",
        "country_key",
        "invoice_ts",
        "quantity",
        "price",
        "revenue",
        "is_return",
        "is_cancellation",
        "is_zero_price",
        "line_type",
    ]
    fact = fact[columns].reset_index(drop=True)
    log.info("fact_sales: %s rows", f"{len(fact):,}")
    return fact
