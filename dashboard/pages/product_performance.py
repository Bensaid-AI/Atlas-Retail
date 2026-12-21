"""Product Performance page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_category_drilldown_section,
    render_category_revenue_chart,
    render_quantity_margin_chart,
    render_top_products_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_category_revenue_chart(filtered_df)
render_top_products_chart(filtered_df, n=10)
render_quantity_margin_chart(filtered_df)
render_category_drilldown_section(filtered_df)
