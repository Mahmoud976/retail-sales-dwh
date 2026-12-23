"""Render a static PNG preview of the dashboard from the marts.

The interactive dashboard is the Power BI report (see powerbi/BUILD.md). This
script exists so the numbers can be seen, and reviewed, without opening Power BI:

    python3 scripts/make_preview.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from retail_dwh import config  # noqa: E402

NAVY = "#1f3a5f"
TEAL = "#2e8b8b"
ORANGE = "#e07b39"
GREY = "#8d97a6"
LIGHT = "#f4f6f9"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#d5dbe3",
    "axes.labelcolor": "#4a5568",
    "text.color": "#2d3748",
    "xtick.color": "#4a5568",
    "ytick.color": "#4a5568",
})


def gbp(value: float, decimals: int = 1) -> str:
    if abs(value) >= 1_000_000:
        return f"£{value / 1_000_000:.{decimals}f}M"
    if abs(value) >= 1_000:
        return f"£{value / 1_000:.0f}k"
    return f"£{value:,.0f}"


def kpi_card(ax, label: str, value: str, note: str, colour: str) -> None:
    ax.set_axis_off()
    ax.add_patch(FancyBboxPatch((0.02, 0.06), 0.96, 0.88, boxstyle="round,pad=0.02,rounding_size=0.06",
                                linewidth=0, facecolor="white", transform=ax.transAxes))
    ax.add_patch(FancyBboxPatch((0.02, 0.06), 0.035, 0.88, boxstyle="square,pad=0",
                                linewidth=0, facecolor=colour, transform=ax.transAxes))
    ax.text(0.10, 0.74, label.upper(), fontsize=9, color=GREY, transform=ax.transAxes, weight="bold", va="center")
    ax.text(0.10, 0.46, value, fontsize=21, color=NAVY, transform=ax.transAxes, weight="bold", va="center")
    ax.text(0.10, 0.17, note, fontsize=8.5, color=GREY, transform=ax.transAxes, va="center")


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else config.DB_PATH
    if not db_path.exists():
        print(f"warehouse not found: {db_path}\nRun `make run` first.")
        return 1
    con = duckdb.connect(str(db_path), read_only=True)
    kpi = con.execute("SELECT * FROM marts.mart_kpi_summary").fetchdf().iloc[0]
    monthly = con.execute(
        "SELECT year_month, gross_revenue, net_revenue, return_rate, is_partial_month "
        "FROM marts.mart_sales_monthly ORDER BY year_month"
    ).fetchdf()
    products = con.execute(
        "SELECT Description, revenue FROM marts.mart_product_performance ORDER BY revenue DESC LIMIT 10"
    ).fetchdf()
    segments = con.execute(
        "SELECT segment, COUNT(*) AS customers, SUM(monetary) AS revenue "
        "FROM marts.mart_customer_rfm GROUP BY 1 ORDER BY revenue DESC"
    ).fetchdf()
    market = con.execute(
        "SELECT country, SUM(revenue) AS revenue FROM marts.mart_country_monthly "
        "GROUP BY 1 ORDER BY revenue DESC"
    ).fetchdf()
    uk_share = market.loc[market["country"] == "United Kingdom", "revenue"].sum() / market["revenue"].sum()
    countries = market[market["country"] != "United Kingdom"].head(8)

    fig = plt.figure(figsize=(16, 11), facecolor=LIGHT)
    grid = fig.add_gridspec(3, 4, height_ratios=[0.32, 1.0, 1.0], hspace=0.52, wspace=0.30,
                            left=0.165, right=0.975, top=0.855, bottom=0.05)

    fig.text(0.045, 0.952, "Online Retail II  ·  Executive Overview", fontsize=20, weight="bold", color=NAVY)
    fig.text(0.045, 0.918,
             f"{str(kpi['first_sale_ts'])[:10]} to {str(kpi['last_sale_ts'])[:10]}   ·   "
             f"{int(kpi['orders']):,} orders   ·   {int(kpi['active_customers']):,} identified customers   ·   "
             "source: UCI Machine Learning Repository",
             fontsize=10.5, color=GREY)

    cards = [
        ("Net revenue", gbp(kpi["net_revenue"], 2), f"after {gbp(kpi['return_value'], 2)} of returns", NAVY),
        ("Gross revenue", gbp(kpi["gross_revenue"], 2), f"{int(kpi['units_sold']):,} units sold", TEAL),
        ("Average order value", gbp(kpi["avg_order_value"], 0), "product lines only", ORANGE),
        ("Return rate", f"{kpi['return_rate'] * 100:.1f}%", "value of returns / gross", "#c0504d"),
    ]
    for index, (label, value, note, colour) in enumerate(cards):
        kpi_card(fig.add_subplot(grid[0, index]), label, value, note, colour)

    ax1 = fig.add_subplot(grid[1, :3])
    x = range(len(monthly))
    bars = ax1.bar(x, monthly["net_revenue"], color=TEAL, width=0.72, label="Net revenue")
    for index, partial in enumerate(monthly["is_partial_month"]):
        if partial:
            bars[index].set_color("#a9c7c7")
            bars[index].set_hatch("///")
    ax1.plot(x, monthly["gross_revenue"], color=ORANGE, marker="o", markersize=3.5, linewidth=1.6,
             label="Gross revenue")
    ax1.set_title("Monthly revenue (hatched = partial month at the edge of the dataset)",
                  fontsize=11.5, color=NAVY, loc="left", pad=10, weight="bold")
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(monthly["year_month"], rotation=90, fontsize=7.5)
    ax1.set_ylabel("GBP")
    ax1.yaxis.set_major_formatter(lambda v, _: gbp(v, 1))
    ax1.grid(axis="y", color="#e3e8ef", linewidth=0.8)
    ax1.set_axisbelow(True)
    for spine in ("top", "right"):
        ax1.spines[spine].set_visible(False)
    ax1.legend(frameon=False, fontsize=9, loc="upper left")

    ax2 = fig.add_subplot(grid[1, 3])
    seg = segments.sort_values("revenue")
    ax2.barh(seg["segment"], seg["customers"], color=NAVY, height=0.65)
    ax2.set_title("Customers by RFM segment", fontsize=11.5, color=NAVY, loc="left", pad=10, weight="bold")
    ax2.set_xlabel("customers")
    ax2.set_xlim(0, max(seg["customers"]) * 1.62)
    ax2.grid(axis="x", color="#e3e8ef", linewidth=0.8)
    ax2.set_axisbelow(True)
    for spine in ("top", "right"):
        ax2.spines[spine].set_visible(False)
    for y, (customers, revenue) in enumerate(zip(seg["customers"], seg["revenue"])):
        ax2.text(customers + max(seg["customers"]) * 0.02, y, f"{customers:,}  ({gbp(revenue, 1)})",
                 va="center", fontsize=8.5, color="#4a5568")

    ax3 = fig.add_subplot(grid[2, :2])
    top = products.sort_values("revenue")
    labels = [(d[:26] + "...") if len(d) > 26 else d for d in top["Description"]]
    ax3.barh(labels, top["revenue"], color=ORANGE, height=0.66)
    ax3.set_title("Top 10 products by revenue", fontsize=11.5, color=NAVY, loc="left", pad=10, weight="bold")
    ax3.xaxis.set_major_formatter(lambda v, _: gbp(v, 0))
    ax3.grid(axis="x", color="#e3e8ef", linewidth=0.8)
    ax3.set_axisbelow(True)
    ax3.tick_params(axis="y", labelsize=8.5)
    for spine in ("top", "right"):
        ax3.spines[spine].set_visible(False)

    ax4 = fig.add_subplot(grid[2, 2:])
    country = countries.sort_values("revenue")
    ax4.barh(country["country"], country["revenue"], color=NAVY, height=0.66)
    ax4.set_title(f"Top 8 international markets  -  UK = {uk_share * 100:.0f}% of revenue (excluded)",
                  fontsize=11.5, color=NAVY, loc="left", pad=10, weight="bold")
    ax4.xaxis.set_major_formatter(lambda v, _: gbp(v, 0))
    ax4.grid(axis="x", color="#e3e8ef", linewidth=0.8)
    ax4.set_axisbelow(True)
    ax4.tick_params(axis="y", labelsize=9)
    for spine in ("top", "right"):
        ax4.spines[spine].set_visible(False)

    out = ROOT / "docs" / "dashboard_preview.png"
    fig.savefig(out, dpi=130, facecolor=LIGHT)
    print(f"wrote {out.relative_to(ROOT)}")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
