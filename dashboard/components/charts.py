"""Reusable Plotly chart components for the Atlas Retail BI dashboard.

Reuses ``retail_bi.analytics.trends.monthly_revenue()`` and
``retail_bi.analytics.data_access.load_calendar_months()`` so time-series
aggregations and revenue definitions remain exclusively in the analytics layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.utils.database import DEFAULT_WAREHOUSE_DIR, get_database_path
from retail_bi.analytics.data_access import load_calendar_months
from retail_bi.analytics.exceptions import (
    DataAccessError,
    InvalidFilterError,
    SchemaValidationError,
)
from retail_bi.analytics.models import CURRENCY_CODE
from retail_bi.analytics.trends import monthly_revenue

# Atlas Retail corporate BI palette
ATLAS_NAVY = "#173D58"
ATLAS_BLUE = "#2878A8"
ATLAS_BLUE_FILL = "rgba(40, 120, 168, 0.12)"
ATLAS_GRID = "#E2E8F0"
ATLAS_TEXT = "#1E293B"
ATLAS_MUTED = "#526477"

_TREND_REQUIRED_COLUMNS: tuple[str, ...] = ("date", "net_revenue")


def _file_signature(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


@st.cache_data(show_spinner=False)
def _load_verified_months_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
) -> tuple[str, ...]:
    """Cache continuous dim_date calendar months keyed by DuckDB snapshot signature."""
    del mtime_ns, size_bytes  # Used solely to invalidate cache when snapshot changes.
    periods = load_calendar_months(db_path=Path(resolved_path))
    return tuple(str(period) for period in periods)


def get_verified_calendar_months(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> tuple[str, ...] | None:
    """Safely load continuous calendar months from ``dim_date``, or ``None`` if unavailable."""
    try:
        resolved = get_database_path(warehouse_dir=warehouse_dir)
        resolved_str, mtime_ns, size_bytes = _file_signature(resolved)
        return _load_verified_months_cached(resolved_str, mtime_ns, size_bytes)
    except DataAccessError:
        return None


def compute_monthly_revenue_trend(
    df: pd.DataFrame | None,
    *,
    verified_months: Sequence[str] | None = None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered analytical records into a monthly revenue series.

    Delegates directly to ``retail_bi.analytics.trends.monthly_revenue()`` so
    net revenue and chronological ordering match the analytics package exactly.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _TREND_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build revenue trend: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        trend_df = monthly_revenue(df, verified_months=verified_months)
        return trend_df, None
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)


def _format_growth_label(value: object) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):+.2f}%"


def _format_optional_count(value: object) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{int(value):,}"


def _format_optional_pct(value: object) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):.2f}%"


def _format_optional_mad(value: object) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):,.2f} {CURRENCY_CODE}"


def build_revenue_trend_figure(trend_df: pd.DataFrame) -> go.Figure:
    """Build an interactive Plotly line chart for monthly Net Revenue (MAD)."""
    ordered = trend_df.sort_values("month_start", ascending=True).reset_index(drop=True)

    month_labels = ordered["month_start"].dt.strftime("%b %Y").tolist()
    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    growth_labels = (
        [_format_growth_label(v) for v in ordered["monthly_growth_pct"]]
        if "monthly_growth_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            month_labels,
            rev_labels,
            growth_labels,
            order_labels,
            margin_labels,
            strict=True,
        )
    )

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=ordered["month_start"],
            y=ordered["net_revenue"],
            mode="lines+markers",
            name="Net Revenue",
            line={"color": ATLAS_BLUE, "width": 3, "shape": "linear"},
            marker={
                "size": 7,
                "color": ATLAS_NAVY,
                "line": {"color": "#FFFFFF", "width": 1.5},
            },
            fill="tozeroy",
            fillcolor=ATLAS_BLUE_FILL,
            customdata=customdata,
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Net Revenue: <b>%{customdata[1]}</b><br>"
                "MoM Growth: %{customdata[2]}<br>"
                "Orders: %{customdata[3]}<br>"
                "Gross Margin: %{customdata[4]}"
                "<extra></extra>"
            ),
            connectgaps=False,
        )
    )

    tick_dtick = "M1" if len(ordered) <= 24 else None
    tick_angle = -35 if len(ordered) > 10 else 0

    fig.update_layout(
        title={
            "text": (
                "<b>Monthly Net Revenue Trend (MAD)</b>"
                "<br><span style='font-size:12px;color:#526477;'>"
                "Aggregated by calendar month • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={
            "family": "Segoe UI, Inter, -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif",
            "color": ATLAS_TEXT,
            "size": 12,
        },
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=420,
        margin={"l": 20, "r": 24, "t": 72, "b": 64},
        hovermode="closest",
        hoverlabel={
            "bgcolor": ATLAS_NAVY,
            "bordercolor": ATLAS_NAVY,
            "font": {"color": "#FFFFFF", "size": 12},
        },
        showlegend=False,
        xaxis={
            "title": {"text": "Month", "font": {"size": 12, "color": ATLAS_MUTED}},
            "type": "date",
            "tickformat": "%b %Y",
            "dtick": tick_dtick,
            "tickangle": tick_angle,
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickcolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": {"text": "Net Revenue (MAD)", "font": {"size": 12, "color": ATLAS_MUTED}},
            "tickformat": ",.0f",
            "ticksuffix": " MAD",
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def render_revenue_trend_chart(
    df: pd.DataFrame | None,
    *,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame:
    """Render the interactive monthly Net Revenue chart on Executive Overview."""
    st.markdown(
        '<p class="atlas-section-heading">Revenue Performance Over Time</p>',
        unsafe_allow_html=True,
    )

    verified_months = get_verified_calendar_months(warehouse_dir=warehouse_dir)
    trend_df, error_message = compute_monthly_revenue_trend(
        df,
        verified_months=verified_months,
    )

    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if trend_df.empty:
        with st.container(border=True):
            st.info(
                "No sales data available for the selected filters to display "
                "the monthly revenue trend. Adjust or reset the filters to "
                "view revenue over time."
            )
        return trend_df

    fig = build_revenue_trend_figure(trend_df)
    with st.container(border=True):
        st.plotly_chart(
            fig,
            width="stretch",
            theme=None,
            config={
                "displayModeBar": "hover",
                "displaylogo": False,
                "modeBarButtonsToRemove": ["lasso2d", "select2d"],
            },
        )

    return trend_df
