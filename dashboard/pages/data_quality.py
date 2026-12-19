"""Data Quality & Detail page placeholder for Atlas Retail BI."""

from dashboard.components.filters import render_filter_status
from dashboard.components.layout import render_page_header, render_placeholder_section

render_page_header(
    title="Data Quality & Detail",
    description="ETL status, quality indicators and transactions.",
    section="Data Governance",
)

render_filter_status()

render_placeholder_section(
    heading="Visualizations Coming Soon",
    message=(
        "This page will expose ETL pipeline status, warehouse freshness, "
        "data quality indicators, and detailed transaction records. These "
        "components will be implemented in subsequent tasks."
    ),
    planned_items=[
        "ETL run status and warehouse snapshot metadata",
        "Data quality and validation indicator views",
        "Searchable transaction-level detail table",
    ],
)
