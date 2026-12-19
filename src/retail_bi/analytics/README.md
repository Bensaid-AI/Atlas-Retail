# Atlas Retail BI — Analytics Module (`retail_bi.analytics`)

**Owner:** Student 4 — KPI Calculations and Business Analytics  
**Scope:** Reusable, Streamlit-independent analytical engine consuming the DuckDB Star Schema published by Student 3 and feeding Student 5's Streamlit/Plotly dashboard.

---

## 1. Module Architecture

```text
src/retail_bi/analytics/
├── __init__.py       # Stable public API exports for Student 5
├── exceptions.py     # Custom analytics exception hierarchy
├── models.py         # Dataclasses & schema constants (FilterCriteria, KPIResult, Insight, ...)
├── utils.py          # Logging timing decorator, validation, safe division, chunk generator
├── data_access.py    # Read-only DuckDB star-schema loader & Arrow batch generator
├── filters.py        # Global non-mutating DataFrame filtering
├── kpis.py           # 9 snapshot KPIs + consecutive-month revenue growth (KPI 10)
├── olap.py           # Slice, Dice, Roll-up, Drill-down, and Pivot matrix
├── rankings.py       # Top products/stores & product-level low-margin analysis
├── trends.py         # Continuous monthly, quarterly, and yearly trends (Plotly-ready)
├── insights.py       # Data-backed insights and actionable recommendations
├── engine.py         # AnalyticsEngine OOP facade wrapping loading, filters & analyses
└── README.md         # This documentation
```

For backward compatibility with the initial project layout, `src/retail_bi/kpis.py` re-exports all KPI functions from `retail_bi.analytics.kpis`. The analytics package never imports Streamlit or Plotly.

---

## 2. Required Input Schema

### DuckDB Star Schema (Student 3)

`load_analytical_data()` resolves the active snapshot via `retail_bi.load.read_current_manifest("warehouse")` (`warehouse/current.json`), opens it with `read_only=True`, and joins:

- `fact_sales` (grain: one valid completed order line)
- `dim_date` (`date_id`, continuous daily calendar)
- `dim_product` (`product_id`)
- `dim_customer` (`customer_id`)
- `dim_store` (`store_id`)

> **Important:** Both `dim_customer.city` and `dim_store.city` exist in the warehouse. The SQL query aliases them explicitly as `customer_city` and `store_city`, and aliases `dim_customer.segment` as `customer_segment`.

### Standardized Analytical DataFrame Columns

| Column | Source | Description |
| :--- | :--- | :--- |
| `date`, `year`, `quarter`, `month`, `day`, `weekday` | `dim_date` | Calendar attributes |
| `line_id`, `order_id`, `date_id` | `fact_sales` | Identifiers |
| `customer_id`, `customer_name`, `customer_segment`, `customer_city` | `dim_customer` | Customer attributes |
| `product_id`, `product_name`, `category` | `dim_product` | Product attributes |
| `store_id`, `store_name`, `store_city`, `region` | `dim_store` | Store attributes |
| `quantity`, `unit_price_mad`, `discount_rate`, `unit_cost_mad` | `fact_sales` | Transaction quantities & prices |
| `net_revenue`, `cost`, `gross_profit` | `fact_sales` | Precomputed ETL financials in MAD |

**Financial & Data Quality Rules:**
- Precomputed `net_revenue` and `cost` from Student 2's ETL (centime-precision, half-up rounding) are reused directly without unnecessary intermediate rounding.
- If a `status` column is present on an externally supplied DataFrame, non-completed rows are excluded with a warning log.
- Null/non-finite financial values, non-positive `quantity`, negative `cost`, or duplicate `line_id` values raise `SchemaValidationError` rather than being silently ignored.

---

## 3. KPI Definitions & Formulas (MAD)

| # | KPI | Function | Formula | Zero / Empty Handling |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Net Revenue | `calculate_net_revenue(df)` | `SUM(net_revenue)` | `0.0` |
| 2 | COGS | `calculate_cogs(df)` | `SUM(cost)` | `0.0` |
| 3 | Gross Profit | `calculate_gross_profit(df)` | `Net Revenue - COGS` | `0.0` |
| 4 | Gross Margin (%) | `calculate_gross_margin(df)` | `(Gross Profit / Net Revenue) * 100` | `None` |
| 5 | Order Count | `calculate_order_count(df)` | `COUNT(DISTINCT order_id)` | `0` |
| 6 | Average Order Value | `calculate_average_order_value(df)` | `Net Revenue / Distinct Order Count` | `None` |
| 7 | Units Sold | `calculate_units_sold(df)` | `SUM(quantity)` | `0` |
| 8 | Active Customers | `calculate_active_customers(df)` | `COUNT(DISTINCT customer_id)` | `0` |
| 9 | Repeat Purchase Rate (%) | `calculate_repeat_purchase_rate(df)` | `(Repeat Customers / Active Customers) * 100` | `None` |
| 10 | Monthly Revenue Growth (%) | `calculate_monthly_growth(monthly_df)` | `((Curr - PrevCalendarMonth) / PrevCalendarMonth) * 100` | `NaN` |

Example: an order `ORD-101` with 2 lines totalling `7,400.00 MAD` revenue and `5,200.00 MAD` cost counts as **1** order (AOV = `7,400.00 MAD`, Gross Profit = `2,200.00 MAD`, Gross Margin = `29.73%`).

`calculate_all_kpis(df)` returns all nine snapshot KPIs in one dictionary:

```python
{
    "net_revenue": 7400.0,
    "cogs": 5200.0,
    "gross_profit": 2200.0,
    "gross_margin": 29.72972972972973,
    "order_count": 1,
    "average_order_value": 7400.0,
    "units_sold": 3,
    "active_customers": 1,
    "repeat_purchase_rate": 0.0,
    "currency": "MAD",
}
```

---

## 4. OLAP Operations

| Operation | Function | Example |
| :--- | :--- | :--- |
| Slice | `slice_data(df, dimension, value)` | `slice_data(df, "store_city", "Agadir")` |
| Dice | `dice_data(df, conditions)` | `dice_data(df, {"store_city": "Casablanca", "category": "Electronics", "year": 2026})` |
| Roll-up | `rollup_data(df, level, metric)` | Daily → `"month"` → `"quarter"` → `"year"` (or `["region", "store_city"]`) |
| Drill-down | `drill_down_data(df, hierarchy, level, filters)` | Product: `all` → `category` → `product`; Date: `year` → `quarter` → `month` → `day` |
| Pivot Matrix | `create_revenue_pivot(df)` | Rows: `store_city`, Columns: `category`, Values: `net_revenue` (`sum`), with row/col/grand `Total` |

---

## 5. Product and Store Rankings

- `top_products_by_revenue(df, n=10)`
- `top_products_by_profit(df, n=10)`
- `top_stores_by_revenue(df, n=10)`
- `top_stores_by_profit(df, n=10)`

All ranking functions return a 1-based `rank` column, readable names, aggregated `net_revenue`, `cost`, `gross_profit`, `quantity`, `order_count`, and `gross_margin_pct`, sorted descending with deterministic ascending ID tie-breaking.

---

## 6. Low-Margin Product Analysis

```python
flagged = low_margin_products(df, threshold=10.0)
```

Computes product-level margin strictly from **aggregated** totals:

```text
Product Margin = (SUM(gross_profit) / SUM(net_revenue)) * 100
```

Never averages individual line margins. Includes negative-margin products, safely handles zero-revenue products (`include_zero_revenue=False` by default, no division by zero), and sorts by ascending `gross_margin_pct`.

---

## 7. Monthly Revenue Trends & Growth

```python
from retail_bi.analytics import load_calendar_months, monthly_revenue

verified = load_calendar_months()  # Continuous dim_date coverage from Student 3
trends = monthly_revenue(df, verified_months=verified)
```

Each month row includes `data_status`:
- `"observed"`: At least one completed sale recorded.
- `"verified_zero"`: No sales recorded, and the month is confirmed complete via `verified_months` (metric values set to `0.0` / `0`).
- `"missing_or_incomplete"`: Gap inside the date span not confirmed complete (metric values remain `NaN` — never silently converted to `0`).

`calculate_monthly_growth()` compares **strictly consecutive calendar months** and sets `monthly_growth_pct` to `NaN` whenever the previous calendar month is absent, incomplete, or has zero revenue. Also provides `quarterly_revenue(df)` and `yearly_revenue(df)`.

---

## 8. Business Insights

`generate_business_insights(df, low_margin_threshold=10.0)` returns a `BusinessInsightsReport` containing:
- Structured `Insight` dataclasses with supporting numerical evidence (highest-revenue category, lowest-margin category, best-performing store, weakest gross-profit store, highest-revenue month, high-revenue low-margin products, repeat purchase rate).
- Actionable `Recommendation` dataclasses linked strictly to computed insights.
- Graceful `status="insufficient_data"` response on empty data (no fabricated conclusions).

---

## 9. Installation & Execution

```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies & package (editable)
python -m pip install -r requirements.txt
python -m pip install -e .
```

Quick usage example with the published DuckDB warehouse:

```python
from retail_bi.analytics import AnalyticsEngine, FilterCriteria

engine = AnalyticsEngine.from_warehouse()
criteria = FilterCriteria(
    start_date="2026-01-01",
    end_date="2026-06-30",
    store_city="Casablanca",
)

kpis = engine.kpis(criteria)
print(f"Net Revenue: {kpis['net_revenue']:,.2f} {kpis['currency']}")
```

---

## 10. Automated Testing

```powershell
pytest -v tests/test_filters.py tests/test_kpis.py tests/test_olap.py tests/test_rankings.py tests/test_trends.py tests/test_insights.py
```

All tests use deterministic synthetic fixtures independent of production data. DuckDB integration is tested against temporary warehouses built with Student 3's `load_and_publish()`.

---

## 11. Integration Example for Student 5 (Streamlit Dashboard)

```python
import streamlit as st
import plotly.express as px

from retail_bi.analytics import (
    apply_filters,
    calculate_all_kpis,
    create_revenue_pivot,
    generate_business_insights,
    load_analytical_data,
    load_calendar_months,
    low_margin_products,
    monthly_revenue,
    top_products_by_revenue,
    top_stores_by_profit,
)

# 1. Load once from DuckDB (cache in Streamlit layer)
@st.cache_data
def get_warehouse_data():
    return load_analytical_data(), load_calendar_months()

raw_df, verified_months = get_warehouse_data()

# 2. Apply sidebar filters consistently across the whole dashboard
filtered_df = apply_filters(
    raw_df,
    start_date="2026-01-01",
    end_date="2026-06-30",
    store_city=selected_cities,          # str, list[str], or None
    category=selected_categories,        # str, list[str], or None
    customer_segment=selected_segments,  # str, list[str], or None
)

# 3. Display KPI cards
kpis = calculate_all_kpis(filtered_df)
st.metric("Net Revenue", f"{kpis['net_revenue']:,.2f} MAD")
st.metric("Gross Margin", "N/A" if kpis["gross_margin"] is None else f"{kpis['gross_margin']:.2f}%")
st.metric("Orders", f"{kpis['order_count']:,}")
st.metric("AOV", "N/A" if kpis["average_order_value"] is None else f"{kpis['average_order_value']:,.2f} MAD")

# 4. Plot continuous monthly revenue trend
trend_df = monthly_revenue(filtered_df, verified_months=verified_months)
fig = px.line(trend_df, x="month_start", y="net_revenue", title="Monthly Revenue (MAD)")
st.plotly_chart(fig, use_container_width=True)

# 5. Render pivot, rankings, low-margin audit, and insights
pivot_df = create_revenue_pivot(filtered_df)
top_prod_df = top_products_by_revenue(filtered_df, n=10)
top_store_df = top_stores_by_profit(filtered_df, n=10)
risk_df = low_margin_products(filtered_df, threshold=10.0)
report = generate_business_insights(filtered_df, verified_months=verified_months)
```
