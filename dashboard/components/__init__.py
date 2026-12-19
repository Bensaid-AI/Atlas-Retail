"""Reusable UI layout and filter helpers for the Atlas Retail Streamlit dashboard."""

from dashboard.components.charts import (
    build_revenue_trend_figure,
    compute_monthly_revenue_trend,
    get_verified_calendar_months,
    render_revenue_trend_chart,
)
from dashboard.components.filters import (
    STATE_ACTIVE_FILTERS,
    STATE_DATE_BOUNDS,
    STATE_FILTERED_DF,
    STATE_FILTERED_ROW_COUNT,
    STATE_RAW_ROW_COUNT,
    filter_analytical_data,
    load_dashboard_data,
    render_filter_status,
    render_global_filters,
    reset_filter_state,
)
from dashboard.components.kpi_cards import (
    KPICard,
    build_executive_kpi_cards,
    compute_kpis_from_frame,
    format_count,
    format_mad,
    format_percent,
    render_executive_kpis,
    render_kpi_cards,
)
from dashboard.components.layout import (
    load_styles,
    render_page_header,
    render_placeholder_section,
    render_sidebar_footer,
)

__all__ = [
    "KPICard",
    "STATE_ACTIVE_FILTERS",
    "STATE_DATE_BOUNDS",
    "STATE_FILTERED_DF",
    "STATE_FILTERED_ROW_COUNT",
    "STATE_RAW_ROW_COUNT",
    "build_executive_kpi_cards",
    "build_revenue_trend_figure",
    "compute_kpis_from_frame",
    "compute_monthly_revenue_trend",
    "filter_analytical_data",
    "format_count",
    "format_mad",
    "format_percent",
    "get_verified_calendar_months",
    "load_dashboard_data",
    "load_styles",
    "render_executive_kpis",
    "render_filter_status",
    "render_global_filters",
    "render_kpi_cards",
    "render_page_header",
    "render_placeholder_section",
    "render_revenue_trend_chart",
    "render_sidebar_footer",
    "reset_filter_state",
]
