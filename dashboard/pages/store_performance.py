"""Store Performance page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import render_store_revenue_chart
from dashboard.components.filters import STATE_FILTERED_DF

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_store_revenue_chart(filtered_df)
