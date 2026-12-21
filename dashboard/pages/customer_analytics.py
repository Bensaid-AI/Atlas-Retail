"""Customer Analytics page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_customer_segment_chart,
    render_top_customers_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_customer_segment_chart(filtered_df)
render_top_customers_chart(filtered_df, n=10)
