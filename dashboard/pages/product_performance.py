"""Product Performance page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_category_revenue_chart,
    render_top_products_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF, render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Product Performance",
    description="Product and category performance.",
    section="Analytics",
)

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_category_revenue_chart(filtered_df)
render_top_products_chart(filtered_df, n=10)

render_filter_status()

render_placeholder_section(
    heading="Additional Analysis Coming Soon",
    message=(
        "Additional product profitability and margin review views will be "
        "added in subsequent tasks."
    ),
    planned_items=[
        "Low-margin product review views",
    ],
)
