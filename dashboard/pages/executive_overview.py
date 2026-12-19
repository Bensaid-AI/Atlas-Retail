"""Executive Overview page placeholder for Atlas Retail BI."""

from dashboard.components.filters import render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Executive Overview",
    description="Sales, revenue and profitability overview.",
    section="Analytics",
)

render_filter_status()

render_placeholder_section(
    heading="Visualizations Coming Soon",
    message=(
        "This page will provide a high-level summary of overall business "
        "performance across Atlas Retail. Charts, KPIs, and interactive "
        "controls will be added in subsequent tasks."
    ),
    planned_items=[
        "High-level sales, revenue, and profitability summary",
        "Time-series revenue and margin trends",
        "Summary comparisons and executive highlights",
    ],
)
