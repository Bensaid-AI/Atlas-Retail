"""Executive Overview page for Atlas Retail BI."""

import streamlit as st

from dashboard.components.charts import (
    render_monthly_growth_chart,
    render_revenue_trend_chart,
)
from dashboard.components.filters import STATE_FILTERED_DF
from dashboard.components.kpi_cards import render_executive_kpis

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_executive_kpis(filtered_df)
trend_df = render_revenue_trend_chart(filtered_df)
render_monthly_growth_chart(
    filtered_df,
    trend_df=trend_df if not trend_df.empty else None,
)
