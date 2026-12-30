"""Executive Overview page for Atlas Retail BI."""

import streamlit as st
import plotly.express as px
from retail_bi.analytics.comparison import compare_previous_period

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

if not trend_df.empty and "gross_profit" in trend_df:
    figure = px.line(trend_df, x="year_month", y="gross_profit", markers=True,
                     title="Monthly Gross Profit (MAD)",
                     labels={"year_month": "Month", "gross_profit": "Gross profit (MAD)"})
    figure.update_traces(line_color="#4F4599")
    st.plotly_chart(figure, width="stretch")

active = st.session_state.get("active_filters", {})
all_data = st.session_state.get("all_analytical_data")
if all_data is not None and not all_data.empty and active.get("is_valid_range"):
    comparison = compare_previous_period(
        all_data, active["start_date"], active["end_date"],
        store_city=active["store_cities"] or None,
        category=active["categories"] or None,
        customer_segment=active["customer_segments"] or None,
    )
    change = comparison["revenue_change_pct"]
    label = f"{change:+.2f}%" if change is not None else "N/A"
    st.caption(f"Revenue change versus previous equal-length period "
               f"({comparison['previous_start']} to {comparison['previous_end']}): {label}. "
               "N/A means the baseline is outside dataset coverage or has zero revenue.")
