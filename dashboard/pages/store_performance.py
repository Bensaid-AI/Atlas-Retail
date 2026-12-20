"""Store Performance page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_store_city_revenue_chart,
    render_store_revenue_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF, render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Store Performance",
    description="Revenue and profitability by city and store.",
    section="Analytics",
)

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_store_revenue_chart(filtered_df)
render_store_city_revenue_chart(filtered_df)

render_filter_status()

render_placeholder_section(
    heading="Additional Analysis Coming Soon",
    message=(
        "Additional regional and cross-category matrix views will be added "
        "in subsequent tasks."
    ),
    planned_items=[
        "Store-by-category revenue matrix views",
    ],
)
