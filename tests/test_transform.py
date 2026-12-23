"""Unit tests for the cleaning and modelling rules."""
from __future__ import annotations

import pandas as pd

from retail_dwh import transform


BASE = {
    "Invoice": "100001",
    "StockCode": "85123A",
    "Description": "WHITE HANGING HEART T-LIGHT HOLDER",
    "Quantity": "6",
    "InvoiceDate": "2011-01-10 10:00:00",
    "Price": "2.55",
    "CustomerID": "17850",
    "Country": "United Kingdom",
    "source_sheet": "Year 2010-2011",
}


def _raw(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_duplicate_lines_are_removed():
    lines, stats = transform.clean_lines(_raw([dict(BASE), dict(BASE)]))
    assert stats["rows_dropped_duplicate"] == 1
    assert len(lines) == 1


def test_revenue_is_quantity_times_price():
    lines, _ = transform.clean_lines(_raw([dict(BASE, Quantity="3", Price="4.25")]))
    assert lines.loc[0, "revenue"] == 12.75


def test_cancellation_invoice_is_flagged_as_return():
    lines, _ = transform.clean_lines(_raw([dict(BASE, Invoice="C100002", Quantity="-6")]))
    assert bool(lines.loc[0, "is_cancellation"]) is True
    assert bool(lines.loc[0, "is_return"]) is True


def test_postage_and_fees_are_not_products():
    rows = [
        dict(BASE, Invoice="100003", StockCode="POST", Price="18.00"),
        dict(BASE, Invoice="100003", StockCode="AMAZONFEE", Price="-15.00"),
        dict(BASE, Invoice="100003", StockCode="DCGS0076", Price="10.00"),
        dict(BASE, Invoice="100003", StockCode="85123A"),
    ]
    lines, _ = transform.clean_lines(_raw(rows))
    types = dict(zip(lines["StockCode"], lines["line_type"]))
    assert types["POST"] == "postage"
    assert types["AMAZONFEE"] == "fee"
    assert types["DCGS0076"] == "gift_voucher"
    assert types["85123A"] == "product"


def test_product_dimension_tracks_description_changes():
    rows = [
        dict(BASE, InvoiceDate="2010-01-05 09:00:00", Description="OLD NAME"),
        dict(BASE, Invoice="100002", InvoiceDate="2011-06-05 09:00:00", Description="NEW NAME"),
    ]
    lines, _ = transform.clean_lines(_raw(rows))
    dim = transform.build_dim_product(lines)
    versions = dim[dim["StockCode"] == "85123A"].sort_values("valid_from")
    assert len(versions) == 2
    assert versions["is_current"].tolist() == [False, True]
    assert versions.iloc[0]["valid_to"] < versions.iloc[1]["valid_from"]


def test_unknown_customer_gets_placeholder_member():
    lines, _ = transform.clean_lines(_raw([dict(BASE, CustomerID=None)]))
    dim_customer = transform.build_dim_customer(lines)
    dim_product = transform.build_dim_product(lines)
    dim_country = transform.build_dim_country(lines)
    fact = transform.build_fact(lines, dim_product, dim_customer, dim_country)
    assert fact.loc[0, "customer_key"] == transform.UNKNOWN_CUSTOMER_KEY


def test_line_numbers_are_unique_per_invoice():
    rows = [
        dict(BASE, StockCode="85123A"),
        dict(BASE, StockCode="22423"),
        dict(BASE, StockCode="22633"),
    ]
    lines, _ = transform.clean_lines(_raw(rows))
    assert lines["line_no"].tolist() == [1, 2, 3]
    assert not lines.duplicated(["Invoice", "line_no"]).any()


def test_dim_date_covers_every_day():
    dim = transform.build_dim_date(pd.Timestamp("2011-01-01"), pd.Timestamp("2011-01-31"))
    assert len(dim) == 31
    assert dim["date_key"].is_unique
    assert dim["is_weekend"].sum() == 10
