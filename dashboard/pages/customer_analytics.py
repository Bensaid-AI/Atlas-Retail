"""Customer Analytics page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_customer_segment_chart,
    render_top_customers_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF, render_filter_status
from dashboard.components.layout import render_placeholder_section

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_customer_segment_chart(filtered_df)
render_top_customers_chart(filtered_df, n=10)

render_filter_status()

render_placeholder_section(
    heading="Additional Analysis Coming Soon",
    message=(
        "Additional customer retention and geographic distribution views "
        "will be added in subsequent tasks."
    ),
    planned_items=[
        "Active customer and repeat-purchase behaviour views",
        "Customer city distribution insights",
    ],
)
