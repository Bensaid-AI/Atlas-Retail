"""Store Performance page placeholder for Atlas Retail BI."""

from dashboard.components.filters import render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Store Performance",
    description="Revenue and profitability by city and store.",
    section="Analytics",
)

render_filter_status()

render_placeholder_section(
    heading="Visualizations Coming Soon",
    message=(
        "This page will compare retail branch performance across cities and "
        "regions. Charts and comparative tables will be implemented in "
        "subsequent tasks."
    ),
    planned_items=[
        "Store-level revenue and profitability rankings",
        "City and regional performance comparisons",
        "Store-by-category revenue matrix views",
    ],
)
