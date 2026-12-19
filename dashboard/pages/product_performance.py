"""Product Performance page placeholder for Atlas Retail BI."""

from dashboard.components.filters import render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Product Performance",
    description="Product and category performance.",
    section="Analytics",
)

render_filter_status()

render_placeholder_section(
    heading="Visualizations Coming Soon",
    message=(
        "This page will explore product-level and category-level revenue, "
        "profitability, and margin insights. Visualizations will be "
        "implemented in subsequent tasks."
    ),
    planned_items=[
        "Category revenue and profitability breakdown",
        "Top-performing product rankings",
        "Low-margin product review views",
    ],
)
