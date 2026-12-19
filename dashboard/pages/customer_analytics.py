"""Customer Analytics page placeholder for Atlas Retail BI."""

from dashboard.components.filters import render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Customer Analytics",
    description="Customer segments and purchasing behaviour.",
    section="Analytics",
)

render_filter_status()

render_placeholder_section(
    heading="Visualizations Coming Soon",
    message=(
        "This page will examine customer segmentation, retention, and "
        "purchasing behaviour across Atlas Retail. Charts and tables will "
        "be implemented in subsequent tasks."
    ),
    planned_items=[
        "Customer segment contribution analysis",
        "Active customer and repeat-purchase behaviour views",
        "Customer city distribution insights",
    ],
)
