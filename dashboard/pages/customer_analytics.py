"""Customer Analytics page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_customer_city_chart,
    render_customer_segment_chart,
    render_top_customers_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF
from dashboard.components.kpi_cards import (
    KPICard,
    compute_kpis_from_frame,
    format_count,
    format_mad,
    format_percent,
    render_kpi_cards,
)
from retail_bi.analytics.models import CURRENCY_CODE

filtered_df = st.session_state.get(STATE_FILTERED_DF)

kpis, error_message = compute_kpis_from_frame(filtered_df)
if error_message:
    st.error(error_message)
elif kpis is not None:
    is_empty = filtered_df is None or filtered_df.empty
    currency = str(kpis.get("currency", CURRENCY_CODE))
    repeat_rate = kpis.get("repeat_purchase_rate")
    avg_order_value = kpis.get("average_order_value")

    render_kpi_cards(
        [
            KPICard(
                label="Active Customers",
                value=format_count(kpis.get("active_customers")),
                subtitle="No matching records" if is_empty else "Distinct customers with orders",
                variant="icon_sage",
                icon="orders",
            ),
            KPICard(
                label="Repeat Purchase Rate (%)",
                value=format_percent(repeat_rate),
                subtitle=(
                    "No customers in selection"
                    if repeat_rate is None
                    else "Customers with ≥ 2 distinct orders"
                ),
                variant="featured",
            ),
            KPICard(
                label="Average Order Value (MAD)",
                value=format_mad(avg_order_value, currency=currency),
                subtitle=(
                    "No orders in selection"
                    if avg_order_value is None
                    else "Net revenue / distinct orders"
                ),
                variant="icon_sand",
                icon="bag",
            ),
        ]
    )
    if is_empty:
        st.info(
            "No completed sales records match the active global filters. "
            "Adjust the filters or reset them to view customer KPIs."
        )

left_col, right_col = st.columns([1, 1.35], gap="medium")
with left_col:
    render_customer_segment_chart(filtered_df)
with right_col:
    render_top_customers_chart(filtered_df, n=10)

render_customer_city_chart(filtered_df)
