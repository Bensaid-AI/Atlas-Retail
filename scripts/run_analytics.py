"""Run the Atlas Retail BI analytics engine (Student 4) on the active DuckDB warehouse.

Usage:
    python scripts/run_analytics.py
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from retail_bi.analytics import (
    AnalyticsEngine,
    FilterCriteria,
    rollup_data,
)

REPORTS_DIR = Path("reports")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    print("=" * 72)
    print("ATLAS RETAIL BI — STUDENT 4 ANALYTICS ENGINE")
    print("=" * 72)

    engine = AnalyticsEngine.from_warehouse()
    df = engine.data
    print(f"\nLoaded {len(df):,} completed sales lines from active DuckDB warehouse.\n")

    # 1. Snapshot KPIs (Global)
    kpis = engine.kpis()
    print("=== 1. GLOBAL KPIs (MAD) ===")
    print(f"  Net Revenue          : {kpis['net_revenue']:,.2f} MAD")
    print(f"  COGS                 : {kpis['cogs']:,.2f} MAD")
    print(f"  Gross Profit         : {kpis['gross_profit']:,.2f} MAD")
    print(f"  Gross Margin         : {kpis['gross_margin']:.2f}%")
    print(f"  Distinct Orders      : {kpis['order_count']:,}")
    print(f"  Average Order Value  : {kpis['average_order_value']:,.2f} MAD")
    print(f"  Units Sold           : {kpis['units_sold']:,}")
    print(f"  Active Customers     : {kpis['active_customers']:,}")
    print(f"  Repeat Purchase Rate : {kpis['repeat_purchase_rate']:.2f}%")

    # 2. Example Global Filter
    sample_criteria = FilterCriteria(
        start_date="2026-01-01",
        end_date="2026-12-31",
        store_city="Casablanca",
        category="Electronics",
    )
    filtered_kpis = engine.kpis(sample_criteria)
    print("\n=== 2. FILTERED KPIs (Casablanca | Electronics | 2026) ===")
    print(f"  Net Revenue          : {filtered_kpis['net_revenue']:,.2f} MAD")
    print(f"  Distinct Orders      : {filtered_kpis['order_count']:,}")
    print(f"  Gross Margin         : {filtered_kpis['gross_margin']:.2f}%")

    # 3. OLAP Operations
    print("\n=== 3. OLAP PIVOT MATRIX (store_city x category, MAD) ===")
    pivot = engine.revenue_pivot()
    print(pivot.to_string(float_format=lambda x: f"{x:,.0f}"))

    print("\n=== 4. OLAP ROLL-UP (Yearly Revenue) ===")
    yearly = rollup_data(df, level="year", metric="net_revenue")
    print(yearly.to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

    print("\n=== 5. OLAP DRILL-DOWN (Product -> Category) ===")
    cat_dd = engine.drill_down(hierarchy="product", level="category")
    print(
        cat_dd[["category", "net_revenue", "gross_profit", "gross_margin_pct", "order_count"]].to_string(
            index=False, float_format=lambda x: f"{x:,.2f}"
        )
    )

    # 4. Rankings & Low-Margin Analysis
    print("\n=== 6. TOP 5 PRODUCTS BY REVENUE ===")
    print(
        engine.top_products(by="revenue", n=5)[
            ["rank", "product_name", "category", "net_revenue", "gross_margin_pct"]
        ].to_string(index=False, float_format=lambda x: f"{x:,.2f}")
    )

    print("\n=== 7. TOP 5 STORES BY PROFIT ===")
    print(
        engine.top_stores(by="profit", n=5)[
            ["rank", "store_name", "store_city", "net_revenue", "gross_profit", "gross_margin_pct"]
        ].to_string(index=False, float_format=lambda x: f"{x:,.2f}")
    )

    low_margin = engine.low_margin_products(threshold=10.0)
    print(f"\n=== 8. LOW-MARGIN PRODUCTS (<10%) — {len(low_margin)} found ===")
    if low_margin.empty:
        print("  No products fall below the 10.0% gross-margin threshold.")
    else:
        print(
            low_margin[["product_name", "net_revenue", "gross_profit", "gross_margin_pct"]]
            .head(10)
            .to_string(index=False, float_format=lambda x: f"{x:,.2f}")
        )

    # 5. Monthly Trends
    trends = engine.monthly_trends()
    print(f"\n=== 9. MONTHLY TRENDS (last 6 of {len(trends)} months) ===")
    print(
        trends[["year_month", "net_revenue", "order_count", "data_status", "monthly_growth_pct"]]
        .tail(6)
        .to_string(index=False, float_format=lambda x: f"{x:,.2f}")
    )

    # 6. Business Insights & Recommendations
    report = engine.insights(low_margin_threshold=10.0)
    print(f"\n=== 10. BUSINESS INSIGHTS ({len(report.insights)}) ===")
    for ins in report.insights:
        print(f"  - [{ins.severity.upper()}] {ins.title}: {ins.summary}")

    print(f"\n=== 11. RECOMMENDATIONS ({len(report.recommendations)}) ===")
    for rec in report.recommendations:
        print(f"  - [{rec.priority.upper()}] {rec.title}")
        print(f"      {rec.action}")

    # Save JSON snapshot report for Student 5 / documentation
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / "analytics_report.json"
    payload = {
        "kpis": kpis,
        "insights_report": report.to_dict(),
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved JSON report to: {out_path}")
    print("=" * 72)


if __name__ == "__main__":
    main()
