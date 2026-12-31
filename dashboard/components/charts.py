"""Reusable Plotly chart components for the Atlas Retail BI dashboard.

Reuses ``retail_bi.analytics.trends.monthly_revenue()`` and
``retail_bi.analytics.data_access.load_calendar_months()`` so time-series
aggregations and revenue definitions remain exclusively in the analytics layer.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from dashboard.components.rich_chart import render_rich_chart
from dashboard.utils.database import DEFAULT_WAREHOUSE_DIR, get_database_path
from retail_bi.analytics.data_access import load_calendar_months
from retail_bi.analytics.exceptions import (
    DataAccessError,
    InvalidFilterError,
    SchemaValidationError,
)
from retail_bi.analytics.models import CURRENCY_CODE
from retail_bi.analytics.olap import (
    create_revenue_pivot,
    drill_down_data,
    rollup_data,
)
from retail_bi.analytics.rankings import (
    top_products_by_revenue,
    top_stores_by_profit,
    top_stores_by_revenue,
)
from retail_bi.analytics.trends import monthly_revenue
from retail_bi.analytics.utils import prepare_financial_frame, safe_divide

# Atlas Retail Taskati-inspired soft vibrant chart palette
TASKATI_INDIGO = "#5B50A3"
TASKATI_PINK = "#F06292"
TASKATI_ORCHID = "#9B59B6"
TASKATI_PERIWINKLE = "#6B8AFD"
TASKATI_PALETTE: tuple[str, ...] = (
    TASKATI_INDIGO,
    TASKATI_PINK,
    TASKATI_ORCHID,
    TASKATI_PERIWINKLE,
)

# Shared chart semantic aliases (kept for backward compatibility)
ATLAS_NAVY = TASKATI_INDIGO
ATLAS_BLUE = TASKATI_PERIWINKLE
ATLAS_BLUE_FILL = "rgba(155, 89, 182, 0.14)"
ATLAS_GRID = "#F0F2F8"
ATLAS_TEXT = "#1E2235"
ATLAS_MUTED = "#8A90A2"
_HOVER_BORDER = "#E6E8F0"

_TASKATI_HOVERLABEL: dict[str, object] = {
    "bgcolor": "#FFFFFF",
    "bordercolor": _HOVER_BORDER,
    "align": "left",
    "font": {
        "family": "Geist, Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Arial, sans-serif",
        "color": ATLAS_TEXT,
        "size": 12,
    },
}


def _currency_scale(max_val: float) -> tuple[float, str, str]:
    """Return ``(scale, unit_label, unit_short)`` for MAD chart axes."""
    if max_val >= 1_000_000:
        return 1_000_000.0, f"Millions {CURRENCY_CODE}", f"M {CURRENCY_CODE}"
    if max_val >= 1_000:
        return 1_000.0, f"Thousands {CURRENCY_CODE}", f"K {CURRENCY_CODE}"
    return 1.0, CURRENCY_CODE, CURRENCY_CODE


def _fmt_scaled_bar(val: object, scale: float) -> str:
    """Format a compact bar label matching the chart's unit scale."""
    num = pd.to_numeric(val, errors="coerce")
    if pd.isna(num):
        return ""
    scaled = float(num) / scale
    if scale == 1.0:
        return f"{scaled:,.0f}"
    return f"{scaled:,.1f}".rstrip("0").rstrip(".")


def _safe_float(val: object) -> float | None:
    """Return a finite Python float or ``None``."""
    num = pd.to_numeric(val, errors="coerce")
    if pd.isna(num):
        return None
    f = float(num)
    return f if np.isfinite(f) else None


def _pct_clamped(val: object) -> float | None:
    """Return a percentage clamped to ``[0, 100]`` for mini progress bars."""
    f = _safe_float(val)
    if f is None:
        return None
    return max(0.0, min(100.0, f))


def _interpolate_hex(start_hex: str, end_hex: str, ratio: float) -> str:
    """Linearly interpolate between two hex colors."""
    t = min(max(ratio, 0.0), 1.0)
    s = start_hex.lstrip("#")
    e = end_hex.lstrip("#")
    r = round(int(s[0:2], 16) + (int(e[0:2], 16) - int(s[0:2], 16)) * t)
    g = round(int(s[2:4], 16) + (int(e[2:4], 16) - int(s[2:4], 16)) * t)
    b = round(int(s[4:6], 16) + (int(e[4:6], 16) - int(s[4:6], 16)) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def _gradient_colors(count: int, start_hex: str, end_hex: str) -> list[str]:
    """Generate ``count`` smoothly interpolated hex colors from start to end."""
    if count <= 0:
        return []
    if count == 1:
        return [start_hex]
    return [_interpolate_hex(start_hex, end_hex, i / (count - 1)) for i in range(count)]


def _multi_gradient_colors(count: int, stops: Sequence[str]) -> list[str]:
    """Generate ``count`` smoothly interpolated hex colors across multiple stops."""
    if count <= 0 or not stops:
        return []
    if count == 1 or len(stops) == 1:
        return [stops[0]] * count
    max_seg = len(stops) - 1
    out: list[str] = []
    for idx in range(count):
        pos = (idx / (count - 1)) * max_seg
        seg = min(int(pos), max_seg - 1)
        out.append(_interpolate_hex(stops[seg], stops[seg + 1], pos - seg))
    return out


_TASKATI_GRADIENT_STOPS: tuple[str, ...] = (
    TASKATI_INDIGO,
    TASKATI_ORCHID,
    TASKATI_PINK,
    TASKATI_PERIWINKLE,
)

# Consistent color mapping shared by region and store-city charts.
_REGION_COLOR_MAP: dict[str, str] = {
    "souss-massa": TASKATI_INDIGO,
    "agadir": TASKATI_INDIGO,
    "casablanca-settat": TASKATI_PINK,
    "casablanca": TASKATI_PINK,
    "marrakech-safi": TASKATI_ORCHID,
    "marrakech": TASKATI_ORCHID,
    "rabat-salé-kénitra": TASKATI_PERIWINKLE,
    "rabat": TASKATI_PERIWINKLE,
}

_TREND_REQUIRED_COLUMNS: tuple[str, ...] = ("date", "net_revenue")
_CATEGORY_REQUIRED_COLUMNS: tuple[str, ...] = ("category", "net_revenue")
_TOP_PRODUCTS_REQUIRED_COLUMNS: tuple[str, ...] = ("product_id", "product_name", "net_revenue")
_QUANTITY_MARGIN_REQUIRED_COLUMNS: tuple[str, ...] = (
    "product_id",
    "product_name",
    "category",
    "quantity",
    "net_revenue",
)
_STORE_REQUIRED_COLUMNS: tuple[str, ...] = ("store_id", "store_name", "net_revenue")
_STORE_CITY_REQUIRED_COLUMNS: tuple[str, ...] = ("store_city", "net_revenue")
_PIVOT_REQUIRED_COLUMNS: tuple[str, ...] = ("store_city", "category", "net_revenue")
_CUSTOMER_SEGMENT_REQUIRED_COLUMNS: tuple[str, ...] = ("customer_segment", "net_revenue")
_CUSTOMER_CITY_REQUIRED_COLUMNS: tuple[str, ...] = ("customer_city", "net_revenue")
_TOP_CUSTOMERS_REQUIRED_COLUMNS: tuple[str, ...] = ("customer_id", "customer_name", "net_revenue")
_PLOT_FONT = "Geist, Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Arial, sans-serif"
_PLOTLY_CONFIG: dict[str, object] = {
    "displayModeBar": "hover",
    "displaylogo": False,
    "modeBarButtonsToRemove": ["lasso2d", "select2d"],
}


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


def _format_growth_html(value: object) -> str:
    if value is None or pd.isna(value):
        return "<span style='font-size:11px;color:#737373;'>N/A</span>"
    num = float(value)
    if not np.isfinite(num):
        return "<span style='font-size:11px;color:#737373;'>N/A</span>"
    if num > 0:
        return f"<span style='font-size:11px;color:#15803D;'><b>▲ {num:+.2f}%</b></span>"
    if num < 0:
        return f"<span style='font-size:11px;color:#B91C1C;'><b>▼ {num:+.2f}%</b></span>"
    return "<span style='font-size:11px;color:#525252;'><b>0.00%</b></span>"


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
        [_format_growth_html(v) for v in ordered["monthly_growth_pct"]]
        if "monthly_growth_pct" in ordered.columns
        else ["<span style='font-size:11px;color:#737373;'>N/A</span>"] * len(ordered)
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

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_rev = float(numeric_rev.max()) if numeric_rev.notna().any() else 0.0
    if max_rev >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_rev >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=ordered["month_start"],
            y=numeric_rev / scale,
            mode="lines+markers",
            name="Net Revenue",
            line={"color": "#9b59b6", "width": 2.2, "shape": "linear"},
            marker={
                "size": 6,
                "color": "#9b59b6",
                "line": {"color": "#FFFFFF", "width": 1.5},
            },
            fill="tozeroy",
            fillgradient={
                "type": "vertical",
                "start": 0,
                "colorscale": [
                    [0.0, "rgba(255, 255, 255, 0.0)"],
                    [0.35, "rgba(155, 89, 182, 0.05)"],
                    [0.7, "rgba(155, 89, 182, 0.30)"],
                    [1.0, "rgba(91, 80, 163, 0.62)"],
                ],
            },
            customdata=customdata,
            hovertemplate=(
                "<span style='font-size:11px;color:#64748B;'><b>%{customdata[0]}</b></span>"
                "<span style='font-size:10px;color:#94A3B8;'>     • Monthly Report</span><br>"
                "<span style='font-size:10px;color:#64748B;'>Total Revenue</span><br>"
                "<span style='font-size:17px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                "<span style='font-size:11px;color:#64748B;'>MoM Growth: </span>%{customdata[2]}<br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────────</span><br>"
                "<span style='font-size:11px;color:#64748B;'>Orders:  </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#64748B;'>Gross Margin:  </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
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
                f"<b>Monthly Net Revenue Trend ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Aggregated by calendar month • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={
            "family": _PLOT_FONT,
            "color": ATLAS_TEXT,
            "size": 12,
        },
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=420,
        margin={"l": 44, "r": 24, "t": 72, "b": 48},
        hovermode="closest",
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        xaxis={
            "title": None,
            "automargin": True,
            "type": "date",
            "tickformat": "%b %Y",
            "dtick": tick_dtick,
            "tickangle": tick_angle,
            "showgrid": False,
            "showspikes": True,
            "spikemode": "across",
            "spikesnap": "data",
            "spikecolor": "#D5D9E8",
            "spikedash": "dot",
            "spikethickness": 1,
            "linecolor": ATLAS_GRID,
            "tickcolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "ticklabelstandoff": 12,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def _trend_unit_scale(series: pd.Series) -> tuple[float, str]:
    """Return ``(scale, unit_label)`` for monthly MAD area trend charts."""
    numeric = pd.to_numeric(series, errors="coerce")
    max_abs = float(numeric.abs().max()) if numeric.notna().any() else 0.0
    if max_abs >= 1_000_000:
        return 1_000_000.0, f"Millions {CURRENCY_CODE}"
    if max_abs >= 1_000:
        return 1_000.0, f"Thousands {CURRENCY_CODE}"
    return 1.0, CURRENCY_CODE


def _render_monthly_area_trend_card(
    *,
    points: list[dict[str, object]],
    title: str,
    subtitle: str,
    metric_label: str,
    unit_label: str,
    container_key: str,
) -> None:
    """Render an offline interactive SVG gradient area chart card with hover tooltip."""
    is_dark = st.session_state.get("atlas_theme_mode", "light") == "dark"
    palette = (
        {
            "bg": "#141418",
            "title": "#D7D1FA",
            "subtitle": "#A1A1B2",
            "grid": "#24242E",
            "tick": "#A1A1B2",
            "spike": "#4C4C60",
            "card_bg": "#1A1A22",
            "card_border": "#323242",
            "card_shadow": "0 16px 36px rgba(0,0,0,0.55)",
            "text_main": "#F4F4F6",
            "text_muted": "#A1A1B2",
            "chip_bg": "#242430",
            "chip_border": "#343444",
            "chip_text": "#D4D4DC",
            "up_bg": "rgba(6,118,71,0.22)",
            "up_text": "#4ADE80",
            "down_bg": "rgba(180,35,24,0.24)",
            "down_text": "#F87171",
            "track": "#2C2840",
            "divider": "#2A2A35",
        }
        if is_dark
        else {
            "bg": "#FFFFFF",
            "title": "#5B50A3",
            "subtitle": "#666666",
            "grid": "#F0F2F8",
            "tick": "#8A90A2",
            "spike": "#CBD0E1",
            "card_bg": "#FFFFFF",
            "card_border": "#E8EBF2",
            "card_shadow": "0 14px 34px rgba(30,34,53,0.14)",
            "text_main": "#1E2235",
            "text_muted": "#64748B",
            "chip_bg": "#F1F5F9",
            "chip_border": "#E2E8F0",
            "chip_text": "#64748B",
            "up_bg": "#ECFDF3",
            "up_text": "#067647",
            "down_bg": "#FEF2F2",
            "down_text": "#B42318",
            "track": "#EAE8F4",
            "divider": "#ECEFF5",
        }
    )

    payload_json = json.dumps(
        {
            "points": points,
            "unit": unit_label,
            "currency": CURRENCY_CODE,
            "palette": palette,
        }
    )
    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%; height: 100%; overflow: hidden;
    background: {palette["bg"]};
    font-family: Geist, Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
  }}
  #wrap {{
    position: relative; width: 100%; height: 420px;
    background: {palette["bg"]};
    padding: 16px 20px 10px 20px;
    user-select: none;
  }}
  #title {{
    font-size: 17px; font-weight: 700; color: {palette["title"]};
    line-height: 1.25; margin-bottom: 2px;
  }}
  #subtitle {{
    font-size: 12px; color: {palette["subtitle"]}; margin-bottom: 6px;
  }}
  #chart {{ width: 100%; height: 348px; display: block; }}
  #tooltip {{
    position: absolute; top: 0; left: 0; width: 228px;
    background: {palette["card_bg"]};
    border: 1px solid {palette["card_border"]};
    border-radius: 11px;
    padding: 11px 13px;
    box-shadow: {palette["card_shadow"]};
    pointer-events: none;
    opacity: 0;
    transform: translateY(4px);
    transition: opacity 0.14s ease, transform 0.14s ease;
    z-index: 20;
  }}
  #tooltip.show {{ opacity: 1; transform: translateY(0); }}
  .tt-top {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }}
  .tt-date {{ display: inline-flex; align-items: center; gap: 5px; font-size: 11px; font-weight: 500; color: {palette["text_muted"]}; }}
  .tt-badge {{
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 9.5px; font-weight: 500; color: {palette["chip_text"]};
    background: {palette["chip_bg"]}; border: 1px solid {palette["chip_border"]};
    border-radius: 6px; padding: 2px 6px;
  }}
  .tt-dot {{ width: 5px; height: 5px; border-radius: 999px; background: {palette["text_muted"]}; }}
  .tt-label {{ font-size: 10.5px; color: {palette["text_muted"]}; margin-bottom: 1px; }}
  .tt-val-row {{ display: flex; align-items: baseline; gap: 6px; margin-bottom: 6px; flex-wrap: nowrap; }}
  .tt-val {{ font-size: 18px; font-weight: 700; letter-spacing: -0.025em; color: {palette["text_main"]}; font-variant-numeric: tabular-nums; line-height: 1.1; }}
  .tt-cur {{
    font-size: 9.5px; font-weight: 600; color: {palette["chip_text"]};
    background: {palette["chip_bg"]}; border-radius: 5px; padding: 1px 5px;
  }}
  .tt-growth-row {{ display: flex; align-items: center; gap: 6px; margin-bottom: 8px; }}
  .tt-pill {{ font-size: 10.5px; font-weight: 600; border-radius: 6px; padding: 2px 6px; font-variant-numeric: tabular-nums; }}
  .tt-growth-lbl {{ font-size: 10.5px; color: {palette["text_muted"]}; }}
  .tt-div {{ height: 1px; background: {palette["divider"]}; margin-bottom: 8px; }}
  .tt-row {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }}
  .tt-row:last-child {{ margin-bottom: 0; }}
  .tt-left {{ display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: {palette["text_muted"]}; }}
  .tt-ico {{
    width: 19px; height: 19px; border-radius: 5px;
    background: {palette["chip_bg"]}; border: 1px solid {palette["chip_border"]};
    color: {palette["chip_text"]}; font-size: 10px; font-weight: 700;
    display: inline-flex; align-items: center; justify-content: center;
  }}
  .tt-right {{ display: inline-flex; align-items: center; gap: 6px; }}
  .tt-num {{ font-size: 11.5px; font-weight: 700; color: {palette["text_main"]}; font-variant-numeric: tabular-nums; }}
  .tt-prog {{ width: 24px; height: 4px; border-radius: 999px; background: {palette["track"]}; overflow: hidden; display: inline-block; }}
  .tt-prog > span {{ display: block; height: 100%; border-radius: 999px; background: #9B59B6; }}
</style>
</head>
<body>
<div id="wrap">
  <div id="title">{title}</div>
  <div id="subtitle">{subtitle}</div>
  <svg id="chart"></svg>
  <div id="tooltip">
    <div class="tt-top">
      <span class="tt-date">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="3"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
        <span id="tt-month"></span>
      </span>
      <span class="tt-badge"><span class="tt-dot"></span>Monthly Report</span>
    </div>
    <div class="tt-label">{metric_label}</div>
    <div class="tt-val-row">
      <span class="tt-val" id="tt-val"></span>
      <span class="tt-cur">{CURRENCY_CODE}</span>
    </div>
    <div class="tt-growth-row">
      <span class="tt-pill" id="tt-growth"></span>
      <span class="tt-growth-lbl">MoM Growth</span>
    </div>
    <div class="tt-div"></div>
    <div class="tt-row">
      <span class="tt-left">
        <span class="tt-ico"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/></svg></span>
        Orders
      </span>
      <span class="tt-num" id="tt-orders"></span>
    </div>
    <div class="tt-row">
      <span class="tt-left"><span class="tt-ico">%</span>Gross Margin</span>
      <span class="tt-right">
        <span class="tt-num" id="tt-margin"></span>
        <span class="tt-prog"><span id="tt-bar"></span></span>
        <svg width="32" height="14" viewBox="0 0 42 18" fill="none">
          <defs><linearGradient id="spFill" x1="0" y1="0" x2="0" y2="18" gradientUnits="userSpaceOnUse"><stop stop-color="#9B59B6" stop-opacity="0.35"/><stop offset="1" stop-color="#9B59B6" stop-opacity="0"/></linearGradient></defs>
          <path d="M1 16 L9 11 L17 13 L27 5 L35 9 L41 2 L41 18 L1 18 Z" fill="url(#spFill)"/>
          <path d="M1 16 L9 11 L17 13 L27 5 L35 9 L41 2" stroke="#9B59B6" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
      </span>
    </div>
  </div>
</div>
<script>
const DATA = {payload_json};
const pts = DATA.points;
const pal = DATA.palette;
const wrap = document.getElementById("wrap");
const svg = document.getElementById("chart");
const tt = document.getElementById("tooltip");
const NS = "http://www.w3.org/2000/svg";

function el(tag, attrs) {{
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {{}})) node.setAttribute(k, v);
  return node;
}}

let activeIdx = -1;
function draw() {{
  const W = Math.max(320, svg.clientWidth || wrap.clientWidth - 40);
  const H = 348;
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const pad = {{ l: 50, r: 18, t: 16, b: 48 }};
  const cw = W - pad.l - pad.r;
  const ch = H - pad.t - pad.b;

  const validYs = pts.map(p => p.y).filter(v => v !== null && isFinite(v));
  const rawMaxY = validYs.length ? Math.max(...validYs, 0) : 1;
  const rawMinY = validYs.length ? Math.min(...validYs, 0) : 0;
  const niceMax = rawMaxY <= 0 && rawMinY >= 0 ? 1 : (rawMaxY > 0 ? rawMaxY * 1.12 : 0);
  const niceMin = rawMinY < 0 ? rawMinY * 1.12 : 0;
  const span = (niceMax - niceMin) || 1;
  const ticks = 5;

  const defs = el("defs");
  const grad = el("linearGradient", {{ id: "areaGrad", x1: "0", y1: "0", x2: "0", y2: "1" }});
  [[0, "#5B50A3", 0.56], [0.4, "#9B59B6", 0.28], [0.8, "#9B59B6", 0.05], [1, "#9B59B6", 0]].forEach(([o, c, a]) => {{
    grad.appendChild(el("stop", {{ offset: o, "stop-color": c, "stop-opacity": a }}));
  }});
  defs.appendChild(grad);
  svg.appendChild(defs);

  // Horizontal grid + Y ticks
  for (let i = 0; i <= ticks; i++) {{
    const val = niceMin + (span / ticks) * i;
    const y = pad.t + ch - (i / ticks) * ch;
    svg.appendChild(el("line", {{ x1: pad.l, y1: y, x2: W - pad.r, y2: y, stroke: pal.grid, "stroke-width": 1 }}));
    const lbl = el("text", {{ x: pad.l - 10, y: y + 4, "text-anchor": "end", fill: pal.tick, "font-size": 11 }});
    lbl.textContent = Math.abs(val) >= 10 ? val.toFixed(0) : val.toFixed(1).replace(/\\.0$/, "");
    svg.appendChild(lbl);
  }}

  const xAt = i => pts.length <= 1 ? pad.l + cw / 2 : pad.l + (i / (pts.length - 1)) * cw;
  const yAt = v => pad.t + ch - ((v - niceMin) / span) * ch;
  const baseY = yAt(Math.max(niceMin, Math.min(niceMax, 0)));

  // Build segments (preserve gaps for missing months)
  let segs = [], cur = [];
  pts.forEach((p, i) => {{
    if (p.y === null || !isFinite(p.y)) {{ if (cur.length) {{ segs.push(cur); cur = []; }} }}
    else cur.push([xAt(i), yAt(p.y), i]);
  }});
  if (cur.length) segs.push(cur);

  segs.forEach(s => {{
    const lineD = s.map((pt, idx) => `${{idx ? "L" : "M"}} ${{pt[0].toFixed(2)}} ${{pt[1].toFixed(2)}}`).join(" ");
    const areaD = `${{lineD}} L ${{s[s.length-1][0].toFixed(2)}} ${{baseY.toFixed(2)}} L ${{s[0][0].toFixed(2)}} ${{baseY.toFixed(2)}} Z`;
    svg.appendChild(el("path", {{ d: areaD, fill: "url(#areaGrad)" }}));
    svg.appendChild(el("path", {{ d: lineD, fill: "none", stroke: "#9B59B6", "stroke-width": 2.3, "stroke-linejoin": "round" }}));
  }});

  // X axis labels
  const step = pts.length > 14 ? Math.ceil(pts.length / 12) : 1;
  const angle = pts.length > 10 ? -32 : 0;
  pts.forEach((p, i) => {{
    if (i % step !== 0 && i !== pts.length - 1) return;
    const x = xAt(i), y = pad.t + ch + 18;
    const lbl = el("text", {{ x, y, "text-anchor": angle ? "end" : "middle", fill: pal.tick, "font-size": 10.5 }});
    if (angle) lbl.setAttribute("transform", `rotate(${{angle}} ${{x}} ${{y}})`);
    lbl.textContent = p.label;
    svg.appendChild(lbl);
  }});

  // Hover spike + active dot
  const spike = el("line", {{ x1: 0, y1: pad.t, x2: 0, y2: pad.t + ch, stroke: pal.spike, "stroke-width": 1.2, "stroke-dasharray": "4 4", opacity: 0 }});
  svg.appendChild(spike);
  const ring = el("circle", {{ r: 9, fill: "#9B59B6", "fill-opacity": 0.2, opacity: 0 }});
  svg.appendChild(ring);
  const dots = [];
  pts.forEach((p, i) => {{
    if (p.y === null || !isFinite(p.y)) {{ dots.push(null); return; }}
    const c = el("circle", {{ cx: xAt(i), cy: yAt(p.y), r: 4.5, fill: "#9B59B6", stroke: pal.bg, "stroke-width": 1.6 }});
    svg.appendChild(c);
    dots.push(c);
  }});

  const hit = el("rect", {{ x: pad.l, y: pad.t, width: cw, height: ch, fill: "transparent", cursor: "crosshair" }});
  svg.appendChild(hit);

  function showAt(i) {{
    const p = pts[i];
    if (!p || p.y === null) {{ hide(); return; }}
    if (activeIdx !== -1 && dots[activeIdx]) dots[activeIdx].setAttribute("r", 4.5);
    activeIdx = i;
    const cx = xAt(i), cy = yAt(p.y);
    if (dots[i]) dots[i].setAttribute("r", 6.5);
    spike.setAttribute("x1", cx); spike.setAttribute("x2", cx); spike.setAttribute("opacity", 1);
    ring.setAttribute("cx", cx); ring.setAttribute("cy", cy); ring.setAttribute("opacity", 1);

    document.getElementById("tt-month").textContent = p.label;
    document.getElementById("tt-val").textContent = p.val_text;
    document.getElementById("tt-orders").textContent = p.orders;
    document.getElementById("tt-margin").textContent = p.margin;
    document.getElementById("tt-bar").style.width = `${{p.margin_pct.toFixed(1)}}%`;
    const gEl = document.getElementById("tt-growth");
    if (p.growth === null) {{
      gEl.textContent = "N/A";
      gEl.style.background = pal.chip_bg; gEl.style.color = pal.chip_text;
    }} else if (p.growth >= 0) {{
      gEl.textContent = `↗ +${{p.growth.toFixed(2)}}%`;
      gEl.style.background = pal.up_bg; gEl.style.color = pal.up_text;
    }} else {{
      gEl.textContent = `↘ ${{p.growth.toFixed(2)}}%`;
      gEl.style.background = pal.down_bg; gEl.style.color = pal.down_text;
    }}

    // Position card smoothly beside hovered point (flip left if near right edge)
    const wrapW = wrap.clientWidth;
    const cardW = 228, cardH = tt.offsetHeight || 170;
    const svgTop = svg.offsetTop;
    let left = cx + 38;
    if (left + cardW > wrapW - 14) left = cx - cardW - 6;
    left = Math.max(12, Math.min(wrapW - cardW - 12, left));
    let top = svgTop + cy - cardH / 2;
    top = Math.max(12, Math.min(420 - cardH - 12, top));
    tt.style.left = `${{left}}px`;
    tt.style.top = `${{top}}px`;
    tt.classList.add("show");
  }}

  function hide() {{
    if (activeIdx !== -1 && dots[activeIdx]) dots[activeIdx].setAttribute("r", 4.5);
    activeIdx = -1;
    spike.setAttribute("opacity", 0);
    ring.setAttribute("opacity", 0);
    tt.classList.remove("show");
  }}

  hit.addEventListener("mousemove", (e) => {{
    const rect = svg.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    let best = -1, bestD = Infinity;
    pts.forEach((p, i) => {{
      if (p.y === null) return;
      const d = Math.abs(xAt(i) - mx);
      if (d < bestD) {{ bestD = d; best = i; }}
    }});
    if (best !== -1) showAt(best);
  }});
  hit.addEventListener("mouseleave", hide);
}}

draw();
new ResizeObserver(draw).observe(wrap);
</script>
</body>
</html>"""

    with st.container(border=True, key=container_key):
        components.html(html_doc, height=424, scrolling=False)


def _compute_monthly_metric_growth(
    ordered_trend: pd.DataFrame,
    value_col: str,
) -> list[float | None]:
    """Compute consecutive-calendar-month MoM growth (%) for a monthly series."""
    if ordered_trend.empty or value_col not in ordered_trend.columns:
        return []
    periods = pd.to_datetime(ordered_trend["month_start"]).dt.to_period("M")
    values = pd.to_numeric(ordered_trend[value_col], errors="coerce").astype("float64")
    val_lookup = pd.Series(values.to_numpy(), index=periods)
    status_lookup: pd.Series | None = None
    if "data_status" in ordered_trend.columns:
        status_lookup = pd.Series(
            ordered_trend["data_status"].astype("string").to_numpy(),
            index=periods,
        )

    growth_values: list[float | None] = []
    for idx, period in enumerate(periods):
        curr_val = values.iloc[idx]
        curr_status = status_lookup.iloc[idx] if status_lookup is not None else None
        prev_period = period - 1
        prev_val = val_lookup.get(prev_period, np.nan)
        prev_status = (
            status_lookup.get(prev_period, None) if status_lookup is not None else None
        )
        if (
            pd.isna(curr_val)
            or not np.isfinite(float(curr_val))
            or pd.isna(prev_val)
            or not np.isfinite(float(prev_val))
            or float(prev_val) <= 0.0
            or curr_status == "missing_or_incomplete"
            or prev_status == "missing_or_incomplete"
        ):
            growth_values.append(None)
        else:
            growth_values.append(
                ((float(curr_val) - float(prev_val)) / float(prev_val)) * 100.0
            )
    return growth_values


def render_revenue_trend_chart(
    df: pd.DataFrame | None,
    *,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame:
    """Render the interactive monthly Net Revenue chart on Executive Overview."""

    verified_months = get_verified_calendar_months(warehouse_dir=warehouse_dir)
    trend_df, error_message = compute_monthly_revenue_trend(
        df,
        verified_months=verified_months,
    )

    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if trend_df.empty:
        with st.container(border=True, key="atlas_card_revenue_trend_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "the monthly revenue trend. Adjust or reset the filters to "
                "view revenue over time."
            )
        return trend_df

    ordered_trend = trend_df.sort_values("month_start", ascending=True).reset_index(drop=True)
    scale, unit_label = _trend_unit_scale(ordered_trend["net_revenue"])

    points: list[dict[str, object]] = []
    for _, row in ordered_trend.iterrows():
        rev_val = pd.to_numeric(row.get("net_revenue"), errors="coerce")
        growth_val = pd.to_numeric(row.get("monthly_growth_pct"), errors="coerce")
        orders_val = pd.to_numeric(row.get("order_count"), errors="coerce")
        margin_val = pd.to_numeric(row.get("gross_margin_pct"), errors="coerce")
        dt = pd.to_datetime(row["month_start"])
        points.append(
            {
                "label": dt.strftime("%b %Y"),
                "y": None if pd.isna(rev_val) else float(rev_val) / scale,
                "val_text": "N/A" if pd.isna(rev_val) else f"{float(rev_val):,.2f}",
                "growth": None if pd.isna(growth_val) else float(growth_val),
                "orders": "N/A" if pd.isna(orders_val) else f"{int(orders_val):,}",
                "margin": "N/A" if pd.isna(margin_val) else f"{float(margin_val):.2f}%",
                "margin_pct": 0.0 if pd.isna(margin_val) else max(0.0, min(100.0, float(margin_val))),
            }
        )

    _render_monthly_area_trend_card(
        points=points,
        title=f"Monthly Net Revenue Trend ({unit_label})",
        subtitle="Aggregated by calendar month • Completed orders only",
        metric_label="Total Revenue",
        unit_label=unit_label,
        container_key="atlas_card_revenue_trend",
    )

    return trend_df


def render_gross_profit_trend_chart(
    df: pd.DataFrame | None,
    *,
    trend_df: pd.DataFrame | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame:
    """Render the interactive monthly Gross Profit chart matching the Net Revenue Trend card."""
    if trend_df is None:
        verified_months = get_verified_calendar_months(warehouse_dir=warehouse_dir)
        trend_df, error_message = compute_monthly_revenue_trend(
            df,
            verified_months=verified_months,
        )
        if error_message:
            st.error(error_message)
            return pd.DataFrame()

    if trend_df.empty or "gross_profit" not in trend_df.columns:
        return pd.DataFrame()

    ordered_trend = trend_df.sort_values("month_start", ascending=True).reset_index(drop=True)
    gp_series = pd.to_numeric(ordered_trend["gross_profit"], errors="coerce")
    if gp_series.isna().all():
        return pd.DataFrame()

    scale, unit_label = _trend_unit_scale(gp_series)
    growth_values = _compute_monthly_metric_growth(ordered_trend, "gross_profit")

    points: list[dict[str, object]] = []
    for idx, row in ordered_trend.iterrows():
        gp_val = gp_series.iloc[idx]
        orders_val = pd.to_numeric(row.get("order_count"), errors="coerce")
        margin_val = pd.to_numeric(row.get("gross_margin_pct"), errors="coerce")
        dt = pd.to_datetime(row["month_start"])
        points.append(
            {
                "label": dt.strftime("%b %Y"),
                "y": None if pd.isna(gp_val) else float(gp_val) / scale,
                "val_text": "N/A" if pd.isna(gp_val) else f"{float(gp_val):,.2f}",
                "growth": growth_values[idx],
                "orders": "N/A" if pd.isna(orders_val) else f"{int(orders_val):,}",
                "margin": "N/A" if pd.isna(margin_val) else f"{float(margin_val):.2f}%",
                "margin_pct": 0.0 if pd.isna(margin_val) else max(0.0, min(100.0, float(margin_val))),
            }
        )

    _render_monthly_area_trend_card(
        points=points,
        title=f"Monthly Gross Profit Trend ({unit_label})",
        subtitle="Aggregated by calendar month • Completed orders only",
        metric_label="Gross Profit",
        unit_label=unit_label,
        container_key="atlas_card_gross_profit_trend",
    )

    return ordered_trend


def _unavailable_growth_reason(
    idx: int,
    *,
    curr_rev: object,
    prev_rev: object,
    curr_status: str | None,
    prev_status: str | None,
    raw_growth: object,
) -> str:
    """Return a concise explanation when monthly revenue growth is unavailable."""
    if raw_growth is not None and pd.notna(raw_growth):
        try:
            if not np.isfinite(float(raw_growth)):
                return "Unavailable (non-finite value excluded)"
        except (TypeError, ValueError):
            return "Unavailable (invalid growth value)"
    if curr_status == "missing_or_incomplete":
        return "Unavailable (month is missing or incomplete)"
    if prev_status == "missing_or_incomplete":
        return "Unavailable (previous calendar month is missing or incomplete)"
    if idx == 0 and (prev_rev is None or pd.isna(prev_rev)):
        return "No preceding calendar month available"
    if prev_rev is not None and pd.notna(prev_rev) and float(prev_rev) == 0.0:
        return "Unavailable (previous month revenue is 0.00 MAD)"
    if curr_rev is None or pd.isna(curr_rev):
        return "Unavailable (current month revenue is missing)"
    if prev_rev is None or pd.isna(prev_rev):
        return "Unavailable (previous calendar month is absent)"
    return "Unavailable"


def build_monthly_growth_figure(trend_df: pd.DataFrame) -> go.Figure:
    """Build a diverging Plotly bar chart for Monthly Revenue Growth (%).

    Expects output from ``retail_bi.analytics.trends.monthly_revenue()`` and
    sanitizes non-finite values so ``inf`` / ``-inf`` are never rendered.
    """
    ordered = trend_df.sort_values("month_start", ascending=True).reset_index(drop=True)

    month_starts = pd.to_datetime(ordered["month_start"])
    month_labels = month_starts.dt.strftime("%b %Y").tolist()

    curr_rev_series = (
        pd.to_numeric(ordered["net_revenue"], errors="coerce").astype("float64")
        if "net_revenue" in ordered.columns
        else pd.Series(np.nan, index=ordered.index, dtype="float64")
    )
    prev_rev_series = (
        pd.to_numeric(ordered["previous_month_revenue"], errors="coerce").astype("float64")
        if "previous_month_revenue" in ordered.columns
        else pd.Series(np.nan, index=ordered.index, dtype="float64")
    )
    raw_growth_series = (
        pd.to_numeric(ordered["monthly_growth_pct"], errors="coerce").astype("float64")
        if "monthly_growth_pct" in ordered.columns
        else pd.Series(np.nan, index=ordered.index, dtype="float64")
    )
    status_series = (
        ordered["data_status"].astype("string").tolist()
        if "data_status" in ordered.columns
        else [None] * len(ordered)
    )

    # Strictly guard against non-finite values (inf / -inf) from any caller.
    finite_mask = np.isfinite(raw_growth_series.to_numpy(dtype="float64"))
    clean_growth = raw_growth_series.where(finite_mask, np.nan)

    # Look up the immediately preceding calendar month's data_status so we can
    # accurately explain why growth is N/A across discontinuous/missing months.
    month_periods = month_starts.dt.to_period("M")
    status_by_period = {
        period: (str(st_val) if st_val is not None and not pd.isna(st_val) else None)
        for period, st_val in zip(month_periods, status_series, strict=True)
    }

    bar_y: list[float | None] = []
    bar_colors: list[str] = []
    bar_line_colors: list[str] = []
    bar_text: list[str] = []
    customdata: list[tuple[str, str, str, str, str]] = []

    zero_x: list[pd.Timestamp] = []
    zero_customdata: list[tuple[str, str, str, str, str]] = []
    na_x: list[pd.Timestamp] = []
    na_customdata: list[tuple[str, str, str, str, str]] = []

    show_bar_labels = len(ordered) <= 12

    pos_vals = clean_growth[clean_growth > 0]
    neg_vals = clean_growth[clean_growth < 0].abs()
    max_pos = float(pos_vals.max()) if not pos_vals.empty else 0.0
    max_neg = float(neg_vals.max()) if not neg_vals.empty else 0.0

    for idx in range(len(ordered)):
        m_ts = month_starts.iloc[idx]
        m_label = month_labels[idx]
        curr_val = curr_rev_series.iloc[idx]
        prev_val = prev_rev_series.iloc[idx]
        growth_val = clean_growth.iloc[idx]
        raw_val = raw_growth_series.iloc[idx]
        curr_status = (
            str(status_series[idx])
            if status_series[idx] is not None and not pd.isna(status_series[idx])
            else None
        )
        prev_status = status_by_period.get(month_periods.iloc[idx] - 1)

        curr_label = _format_optional_mad(curr_val)
        prev_label = _format_optional_mad(prev_val)
        growth_html = _format_growth_html(growth_val)

        if pd.isna(growth_val):
            reason = _unavailable_growth_reason(
                idx,
                curr_rev=curr_val,
                prev_rev=prev_val,
                curr_status=curr_status,
                prev_status=prev_status,
                raw_growth=raw_val,
            )
            note_html = f"<br><span style='font-size:10px;color:#737373;'><i>{reason}</i></span>"
            row_cd = (m_label, growth_html, curr_label, prev_label, note_html)
            bar_y.append(None)
            bar_colors.append(ATLAS_GRID)
            bar_line_colors.append(ATLAS_GRID)
            bar_text.append("")
            customdata.append(row_cd)
            na_x.append(m_ts)
            na_customdata.append(row_cd)
        else:
            g_float = float(growth_val)
            row_cd = (m_label, growth_html, curr_label, prev_label, "")
            bar_y.append(g_float)
            if g_float > 0:
                intensity = (
                    float(np.log1p(g_float) / np.log1p(max_pos))
                    if max_pos > 0
                    else 1.0
                )
                bar_colors.append(_interpolate_hex("#f3f1ff", "#a29bfe", intensity))
                bar_line_colors.append("#a29bfe")
            elif g_float < 0:
                intensity = (
                    float(np.log1p(abs(g_float)) / np.log1p(max_neg))
                    if max_neg > 0
                    else 1.0
                )
                bar_colors.append(_interpolate_hex("#d0c9ff", "#6c5ce7", intensity))
                bar_line_colors.append("#6c5ce7")
            else:
                bar_colors.append("#a29bfe")
                bar_line_colors.append("#a29bfe")
            bar_text.append(f"{g_float:+.1f}%" if show_bar_labels and g_float != 0 else ("0.0%" if show_bar_labels else ""))
            customdata.append(row_cd)
            if g_float == 0.0:
                zero_x.append(m_ts)
                zero_customdata.append(row_cd)

    hovertemplate = (
        f"<span style='font-size:11px;color:#64748B;'><b>%{{customdata[0]}}</b></span>"
        "<span style='font-size:10px;color:#94A3B8;'>   • MoM Growth</span><br>"
        f"<span style='font-size:16px;color:{TASKATI_INDIGO};'><b>%{{customdata[1]}}</b></span><br>"
        "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
        "<span style='font-size:11px;color:#64748B;'>Current Revenue: </span>"
        "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
        "<span style='font-size:11px;color:#64748B;'>Previous Revenue: </span>"
        "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span>"
        "%{customdata[4]}"
        "<extra></extra>"
    )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=month_starts,
            y=bar_y,
            name="MoM Growth (%)",
            marker={
                "color": bar_colors,
                "cornerradius": 6,
                "line": {"color": bar_line_colors, "width": 0.8},
            },
            text=bar_text if show_bar_labels else None,
            textposition="outside" if show_bar_labels else None,
            textfont={"size": 10, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=hovertemplate,
        )
    )

    if zero_x:
        fig.add_trace(
            go.Scatter(
                x=zero_x,
                y=[0.0] * len(zero_x),
                mode="markers",
                name="Zero Growth",
                marker={
                    "size": 6,
                    "color": ATLAS_NAVY,
                    "line": {"color": "#FFFFFF", "width": 1.2},
                },
                customdata=zero_customdata,
                hovertemplate=hovertemplate,
                showlegend=False,
            )
        )

    if na_x:
        fig.add_trace(
            go.Scatter(
                x=na_x,
                y=[0.0] * len(na_x),
                mode="markers",
                name="Unavailable",
                marker={
                    "size": 6,
                    "color": "#FFFFFF",
                    "line": {"color": "#A3A3A3", "width": 1.5},
                },
                customdata=na_customdata,
                hovertemplate=hovertemplate,
                showlegend=False,
            )
        )

    tick_dtick = "M1" if len(ordered) <= 24 else None
    tick_angle = -35 if len(ordered) > 10 else 0

    fig.update_layout(
        title={
            "text": (
                "<b>Monthly Revenue Growth (%)</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Month-over-month net revenue change • Light violet: positive • Deep violet: negative • Hollow dot: N/A"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={
            "family": _PLOT_FONT,
            "color": ATLAS_TEXT,
            "size": 12,
        },
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=380,
        margin={"l": 44, "r": 24, "t": 76, "b": 48},
        hovermode="closest",
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        barmode="relative",
        xaxis={
            "title": None,
            "automargin": True,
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
            "title": None,
            "automargin": True,
            "tickformat": ",.1~f",
            "ticksuffix": "%",
            "ticklabelstandoff": 10,
            "zeroline": True,
            "zerolinecolor": "#A3A3A3",
            "zerolinewidth": 1.25,
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def render_monthly_growth_chart(
    df: pd.DataFrame | None,
    *,
    trend_df: pd.DataFrame | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame:
    """Render the interactive Monthly Revenue Growth (%) diverging bar chart."""

    if trend_df is None:
        verified_months = get_verified_calendar_months(warehouse_dir=warehouse_dir)
        computed_df, error_message = compute_monthly_revenue_trend(
            df,
            verified_months=verified_months,
        )
        if error_message:
            st.error(error_message)
            return pd.DataFrame()
        series_df = computed_df
    else:
        series_df = trend_df

    if series_df.empty:
        with st.container(border=True, key="atlas_card_monthly_growth_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "monthly revenue growth. Adjust or reset the filters to view "
                "month-over-month changes."
            )
        return series_df

    has_valid_growth = False
    if "monthly_growth_pct" in series_df.columns:
        vals = pd.to_numeric(series_df["monthly_growth_pct"], errors="coerce").to_numpy(
            dtype="float64"
        )
        has_valid_growth = bool(np.isfinite(vals).any())

    if not has_valid_growth:
        with st.container(border=True, key="atlas_card_monthly_growth_unavailable"):
            st.info(
                "Monthly revenue growth is unavailable for the selected period. "
                "At least two consecutive calendar months with positive "
                "previous-month revenue are required to compute MoM growth."
            )
        return series_df

    ordered = series_df.sort_values("month_start", ascending=True).reset_index(drop=True)
    raw_growth = (
        pd.to_numeric(ordered["monthly_growth_pct"], errors="coerce")
        if "monthly_growth_pct" in ordered.columns
        else pd.Series([np.nan] * len(ordered), dtype="float64")
    )
    clean_growth = raw_growth.where(np.isfinite(raw_growth), np.nan)
    pos_vals = clean_growth[clean_growth > 0]
    neg_vals = clean_growth[clean_growth < 0].abs()
    max_pos = float(pos_vals.max()) if not pos_vals.empty else 0.0
    max_neg = float(neg_vals.max()) if not neg_vals.empty else 0.0

    month_periods = pd.to_datetime(ordered["month_start"]).dt.to_period("M")
    status_by_period = (
        dict(zip(month_periods, ordered["month_status"].tolist(), strict=True))
        if "month_status" in ordered.columns
        else {}
    )

    items: list[dict[str, object]] = []
    for idx in range(len(ordered)):
        row = ordered.iloc[idx]
        m_dt = pd.to_datetime(row["month_start"])
        m_label = m_dt.strftime("%b %Y")
        g_val = _safe_float(clean_growth.iloc[idx])
        curr_rev = row.get("net_revenue") if "net_revenue" in ordered.columns else None
        prev_rev = row.get("previous_net_revenue") if "previous_net_revenue" in ordered.columns else None
        curr_status = str(row["month_status"]) if "month_status" in ordered.columns and pd.notna(row.get("month_status")) else None
        prev_status = status_by_period.get(month_periods.iloc[idx] - 1)
        if g_val is None:
            reason = _unavailable_growth_reason(
                idx,
                curr_rev=curr_rev,
                prev_rev=prev_rev,
                curr_status=curr_status,
                prev_status=prev_status,
                raw_growth=raw_growth.iloc[idx],
            )
            bar_color = "#CBD0E1"
            stroke_color = "#A3A3A3"
            pill, pill_tone, val_text = "N/A", "neutral", "N/A"
        else:
            reason = ""
            if g_val > 0:
                intensity = float(np.log1p(g_val) / np.log1p(max_pos)) if max_pos > 0 else 1.0
                bar_color = _interpolate_hex("#f3f1ff", "#a29bfe", intensity)
                stroke_color = "#a29bfe"
                pill, pill_tone = "↗ Positive MoM", "up"
            elif g_val < 0:
                intensity = float(np.log1p(abs(g_val)) / np.log1p(max_neg)) if max_neg > 0 else 1.0
                bar_color = _interpolate_hex("#d0c9ff", "#6c5ce7", intensity)
                stroke_color = "#6c5ce7"
                pill, pill_tone = "↘ Negative MoM", "down"
            else:
                bar_color = "#a29bfe"
                stroke_color = "#a29bfe"
                pill, pill_tone = "→ Flat", "neutral"
            val_text = f"{g_val:+.2f}%"

        items.append(
            {
                "label": m_label,
                "y": g_val,
                "color": bar_color,
                "stroke": stroke_color,
                "card": {
                    "icon": "calendar",
                    "header": m_label,
                    "badge": "MoM Growth",
                    "badgeColor": stroke_color,
                    "label": "Month-over-Month Change",
                    "value": val_text,
                    "unit": "",
                    "pill": pill,
                    "pillTone": pill_tone,
                    "rows": [
                        {"icon": "wallet", "label": "Current", "value": _format_optional_mad(curr_rev)},
                        {"icon": "trend", "label": "Previous", "value": _format_optional_mad(prev_rev)},
                    ],
                    "note": reason,
                },
            }
        )

    spec = {
        "type": "vbar_diverging",
        "title": "Monthly Revenue Growth (%)",
        "subtitle": "Month-over-month net revenue change • Light violet: positive • Deep violet: negative • Hollow dot: N/A",
        "items": items,
    }
    with st.container(border=True, key="atlas_card_monthly_growth"):
        render_rich_chart(spec, height=380)

    return series_df


def compute_category_revenue(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered Net Revenue by product category (highest first).

    Delegates to ``retail_bi.analytics.olap.drill_down_data()``.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _CATEGORY_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build category revenue chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        grouped = drill_down_data(df, hierarchy="product", level="category")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if grouped.empty:
        return grouped, None

    ordered = grouped.sort_values(
        by=["net_revenue", "category"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    total_rev = float(ordered["net_revenue"].sum())
    if total_rev > 0.0:
        ordered["revenue_share_pct"] = (ordered["net_revenue"].astype(float) / total_rev) * 100.0
    else:
        ordered["revenue_share_pct"] = float("nan")

    return ordered, None


def build_category_revenue_figure(category_df: pd.DataFrame) -> go.Figure:
    """Build a grouped vertical Plotly bar chart of Net Revenue and Gross Profit by category."""
    ordered = category_df.sort_values(
        by=["net_revenue", "category"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    categories = ordered["category"].astype(str).tolist()
    has_profit = "gross_profit" in ordered.columns

    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    qty_labels = (
        [_format_optional_count(v) for v in ordered["quantity"]]
        if "quantity" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            categories,
            share_labels,
            margin_labels,
            order_labels,
            qty_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    numeric_profit = (
        pd.to_numeric(ordered["gross_profit"], errors="coerce")
        if has_profit
        else pd.Series(dtype="float64")
    )
    max_rev = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    max_profit = (
        float(numeric_profit.abs().max()) if has_profit and numeric_profit.notna().any() else 0.0
    )
    max_val = max(max_rev, max_profit)
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    rev_colors = (
        TASKATI_INDIGO
        if has_profit
        else _multi_gradient_colors(len(categories), _TASKATI_GRADIENT_STOPS)
    )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Net Revenue",
            x=categories,
            y=numeric_rev / scale,
            marker={"color": rev_colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="outside",
            textfont={"size": 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:16px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    if has_profit:
        fig.add_trace(
            go.Bar(
                name="Gross Profit",
                x=categories,
                y=numeric_profit / scale,
                marker={"color": TASKATI_PINK, "cornerradius": 8, "line": {"width": 0}},
                text=[
                    ""
                    if pd.isna(v)
                    else (
                        f"{float(v) / scale:,.0f}"
                        if scale == 1.0
                        else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                    )
                    for v in numeric_profit
                ],
                textposition="outside",
                textfont={"size": 11, "color": ATLAS_MUTED},
                cliponaxis=False,
                customdata=customdata,
                hovertemplate=(
                    f"<span style='font-size:16px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                    "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                    "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
                    "<extra></extra>"
                ),
            )
        )

    title_text = (
        f"<b>Revenue and Gross Profit by Category ({unit_label})</b>"
        "<br><span style='font-size:12px;color:#666666;'>"
        "Sorted by net revenue • Completed orders only"
        "</span>"
        if has_profit
        else f"<b>Revenue by Product Category ({unit_label})</b>"
        "<br><span style='font-size:12px;color:#666666;'>"
        "Sorted highest to lowest • Completed orders only"
        "</span>"
    )

    fig.update_layout(
        title={
            "text": title_text,
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=420,
        margin={"l": 48, "r": 24, "t": 84, "b": 54},
        hoverlabel=_TASKATI_HOVERLABEL,
        barmode="group",
        bargap=0.26,
        bargroupgap=0.1,
        showlegend=has_profit,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "font": {"size": 12, "color": ATLAS_TEXT},
        },
        xaxis={
            "title": None,
            "automargin": True,
            "categoryorder": "array",
            "categoryarray": categories,
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "ticklabelstandoff": 10,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zeroline": True,
            "zerolinecolor": "#D5D9E8",
            "zerolinewidth": 1,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def render_category_revenue_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Revenue and Gross Profit by Category bar chart."""

    category_df, error_message = compute_category_revenue(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if category_df.empty:
        with st.container(border=True, key="atlas_card_category_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "revenue and gross profit by product category. Adjust or reset "
                "the filters to view category performance."
            )
        return category_df

    ordered = category_df.sort_values(
        by=["net_revenue", "category"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    has_profit = "gross_profit" in ordered.columns
    num_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    num_gp = pd.to_numeric(ordered["gross_profit"], errors="coerce") if has_profit else pd.Series(dtype="float64")
    max_val = max(
        float(num_rev.abs().max()) if num_rev.notna().any() else 0.0,
        float(num_gp.abs().max()) if has_profit and num_gp.notna().any() else 0.0,
    )
    scale, unit_label, _ = _currency_scale(max_val)

    categories = ordered["category"].astype(str).tolist()
    rev_cards = []
    gp_cards = []
    for _, row in ordered.iterrows():
        cat = str(row["category"])
        share_pct = _safe_float(row.get("revenue_share_pct"))
        margin_pct = _safe_float(row.get("gross_margin_pct"))
        orders_txt = _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"
        qty_txt = _format_optional_count(row.get("quantity")) if "quantity" in ordered.columns else "N/A"
        common_rows = [
            {"icon": "cart", "label": "Orders", "value": orders_txt},
            {"icon": "box", "label": "Units Sold", "value": qty_txt},
            {
                "symbol": "%",
                "label": "Gross Margin",
                "value": _format_optional_pct(margin_pct),
                "barPct": _pct_clamped(margin_pct),
                "barColor": "#9B59B6",
                "spark": True,
            },
        ]
        rev_cards.append(
            {
                "icon": "tag",
                "header": cat,
                "badge": "Net Revenue",
                "badgeColor": TASKATI_INDIGO,
                "label": "Category Net Revenue",
                "value": "N/A" if pd.isna(row.get("net_revenue")) else f"{float(row['net_revenue']):,.2f}",
                "unit": CURRENCY_CODE,
                "pill": f"{share_pct:.2f}%" if share_pct is not None else "N/A",
                "pillTone": "accent",
                "pillLabel": "Revenue Share",
                "rows": common_rows,
            }
        )
        if has_profit:
            gp_cards.append(
                {
                    "icon": "tag",
                    "header": cat,
                    "badge": "Gross Profit",
                    "badgeColor": TASKATI_PINK,
                    "label": "Category Gross Profit",
                    "value": "N/A" if pd.isna(row.get("gross_profit")) else f"{float(row['gross_profit']):,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{margin_pct:.2f}%" if margin_pct is not None else "N/A",
                    "pillTone": "up",
                    "pillLabel": "Gross Margin",
                    "rows": [
                        {"icon": "wallet", "label": "Net Revenue", "value": _format_optional_mad(row.get("net_revenue"))},
                        {"icon": "cart", "label": "Orders", "value": orders_txt},
                        {
                            "symbol": "%",
                            "label": "Rev. Share",
                            "value": _format_optional_pct(share_pct),
                            "barPct": _pct_clamped(share_pct),
                            "barColor": TASKATI_PINK,
                        },
                    ],
                }
            )

    series = [
        {
            "name": "Net Revenue",
            "color": TASKATI_INDIGO,
            "values": [_safe_float(v / scale) if pd.notna(v) else None for v in num_rev],
            "texts": [_fmt_scaled_bar(v, scale) for v in num_rev],
            "cards": rev_cards,
        }
    ]
    if has_profit:
        series.append(
            {
                "name": "Gross Profit",
                "color": TASKATI_PINK,
                "values": [_safe_float(v / scale) if pd.notna(v) else None for v in num_gp],
                "texts": [_fmt_scaled_bar(v, scale) for v in num_gp],
                "cards": gp_cards,
            }
        )

    spec = {
        "type": "vbar_grouped",
        "title": f"Revenue and Gross Profit by Category ({unit_label})" if has_profit else f"Revenue by Product Category ({unit_label})",
        "subtitle": "Sorted by net revenue • Completed orders only",
        "categories": categories,
        "series": series,
    }
    with st.container(border=True, key="atlas_card_category"):
        render_rich_chart(spec, height=400)

    return category_df


def compute_top_products_revenue(
    df: pd.DataFrame | None,
    *,
    n: int = 10,
) -> tuple[pd.DataFrame, str | None]:
    """Return top ``n`` products ranked by Net Revenue (MAD).

    Delegates to ``retail_bi.analytics.rankings.top_products_by_revenue()``.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _TOP_PRODUCTS_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build top products chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        ranked = top_products_by_revenue(df, n=n)
        return ranked, None
    except (SchemaValidationError, InvalidFilterError, ValueError) as exc:
        return pd.DataFrame(), str(exc)


def build_top_products_figure(top_products_df: pd.DataFrame) -> go.Figure:
    """Build a horizontal Plotly bar chart for the Top 10 products by Net Revenue (MAD)."""
    ordered = top_products_df.sort_values(
        by=["net_revenue", "product_id"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    # Reverse for display so the #1 highest-revenue product appears at the top.
    display_order = ordered["product_name"].astype(str).tolist()
    colors = _multi_gradient_colors(
        len(display_order),
        (TASKATI_INDIGO, TASKATI_PERIWINKLE, TASKATI_ORCHID),
    )

    rank_labels = (
        [f"#{int(r)}" for r in ordered["rank"]]
        if "rank" in ordered.columns
        else [f"#{i + 1}" for i in range(len(ordered))]
    )
    category_labels = (
        ordered["category"].astype(str).tolist()
        if "category" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    qty_labels = (
        [_format_optional_count(v) for v in ordered["quantity"]]
        if "quantity" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            display_order,
            category_labels,
            rev_labels,
            rank_labels,
            margin_labels,
            qty_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_val = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    chart_height = max(360, 120 + 36 * len(ordered))
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=numeric_rev / scale,
            y=display_order,
            orientation="h",
            marker={"color": colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="outside",
            textfont={"size": 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:14px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:10px;color:#737373;'>%{customdata[3]} • %{customdata[1]}</span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#64748B;'>Net Revenue: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#64748B;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span><br>"
                "<span style='font-size:11px;color:#64748B;'>Units Sold: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    fig.update_layout(
        title={
            "text": (
                f"<b>Top {len(ordered)} Products by Revenue ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Ranked highest to lowest net revenue • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=chart_height,
        margin={"l": 24, "r": 64, "t": 72, "b": 48},
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        xaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "ticklabelstandoff": 10,
            "categoryorder": "array",
            "categoryarray": display_order[::-1],
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
    )
    return fig


def render_top_products_chart(
    df: pd.DataFrame | None,
    *,
    n: int = 10,
) -> pd.DataFrame:
    """Render the interactive Top N Products by Revenue horizontal bar chart."""

    top_products_df, error_message = compute_top_products_revenue(df, n=n)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if top_products_df.empty:
        with st.container(border=True, key="atlas_card_top_products_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "top products by revenue. Adjust or reset the filters to view "
                "product rankings."
            )
        return top_products_df

    ordered = top_products_df.sort_values(
        by=["net_revenue", "product_id"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    num_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_val = float(num_rev.abs().max()) if num_rev.notna().any() else 0.0
    scale, unit_label, _ = _currency_scale(max_val)
    colors = _multi_gradient_colors(len(ordered), (TASKATI_INDIGO, TASKATI_PERIWINKLE, TASKATI_ORCHID))

    items = []
    for idx, row in ordered.iterrows():
        name = str(row["product_name"])
        rank_txt = f"#{int(row['rank'])}" if "rank" in ordered.columns else f"#{idx + 1}"
        cat_txt = str(row["category"]) if "category" in ordered.columns else "Product"
        margin_pct = _safe_float(row.get("gross_margin_pct")) if "gross_margin_pct" in ordered.columns else None
        qty_txt = _format_optional_count(row.get("quantity")) if "quantity" in ordered.columns else "N/A"
        rev_val = _safe_float(row.get("net_revenue"))
        items.append(
            {
                "label": name,
                "x": None if rev_val is None else rev_val / scale,
                "color": colors[idx],
                "text": _fmt_scaled_bar(rev_val, scale),
                "card": {
                    "icon": "box",
                    "header": name,
                    "badge": f"{rank_txt} • {cat_txt}",
                    "badgeColor": colors[idx],
                    "label": "Net Revenue",
                    "value": "N/A" if rev_val is None else f"{rev_val:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{margin_pct:.2f}%" if margin_pct is not None else "N/A",
                    "pillTone": "up" if (margin_pct or 0) >= 15 else "warn",
                    "pillLabel": "Gross Margin",
                    "rows": [
                        {"icon": "box", "label": "Units Sold", "value": qty_txt},
                        {
                            "symbol": "%",
                            "label": "Margin",
                            "value": _format_optional_pct(margin_pct),
                            "barPct": _pct_clamped(margin_pct),
                            "barColor": "#9B59B6",
                            "spark": True,
                        },
                    ],
                },
            }
        )

    chart_height = max(360, 108 + 34 * len(ordered))
    spec = {
        "type": "hbar",
        "title": f"Top {len(ordered)} Products by Revenue ({unit_label})",
        "subtitle": "Ranked highest to lowest net revenue • Completed orders only",
        "items": items,
    }
    with st.container(border=True, key="atlas_card_top_products"):
        render_rich_chart(spec, height=chart_height)

    return top_products_df


def compute_store_revenue(
    df: pd.DataFrame | None,
    *,
    selected_region: str | None = None,
    metric: str = "revenue",
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered Net Revenue or Gross Profit by region or store.

    - When ``selected_region`` is ``None`` or ``"All Regions"`` (and ``region``
      is available), aggregates to the **region** level using
      ``retail_bi.analytics.olap.rollup_data()``.
    - When a specific ``selected_region`` is provided, filters to that region
      and ranks stores using ``top_stores_by_revenue()`` or
      ``top_stores_by_profit()``.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    norm_metric = metric.strip().lower()
    if norm_metric not in {"revenue", "profit"}:
        return pd.DataFrame(), f"Unsupported store metric {metric!r}; use 'revenue' or 'profit'."

    is_region_summary = (
        not selected_region or selected_region.strip() == "All Regions"
    ) and "region" in df.columns

    if is_region_summary:
        req = ["region", "net_revenue"]
        if norm_metric == "profit" and "gross_profit" not in df.columns:
            req.append("gross_profit")
        missing_cols = [col for col in req if col not in df.columns]
        if missing_cols:
            return (
                pd.DataFrame(),
                f"Cannot build regional comparison: missing required column(s) {missing_cols}.",
            )
        if df.empty:
            return pd.DataFrame(), None

        try:
            region_df = rollup_data(df, level=["region"], metric="net_revenue", aggfunc="sum")
            if "gross_profit" in df.columns:
                gp_df = rollup_data(df, level=["region"], metric="gross_profit", aggfunc="sum")
                region_df = region_df.merge(gp_df, on="region", how="left")
            if "cost" in df.columns:
                cost_df = rollup_data(df, level=["region"], metric="cost", aggfunc="sum")
                region_df = region_df.merge(cost_df, on="region", how="left")
            if "order_id" in df.columns:
                orders_df = (
                    rollup_data(df, level=["region"], metric="order_id", aggfunc="nunique")
                    .rename(columns={"order_id": "order_count"})
                )
                region_df = region_df.merge(orders_df, on="region", how="left")
            if "store_id" in df.columns:
                stores_df = (
                    rollup_data(df, level=["region"], metric="store_id", aggfunc="nunique")
                    .rename(columns={"store_id": "store_count"})
                )
                region_df = region_df.merge(stores_df, on="region", how="left")
            if "quantity" in df.columns:
                qty_df = rollup_data(df, level=["region"], metric="quantity", aggfunc="sum")
                region_df = region_df.merge(qty_df, on="region", how="left")
        except (SchemaValidationError, InvalidFilterError) as exc:
            return pd.DataFrame(), str(exc)

        if region_df.empty:
            return region_df, None

        if "gross_profit" in region_df.columns:
            region_df["gross_margin_pct"] = pd.Series(
                [
                    safe_divide(gp, rev, scale=100.0)
                    for gp, rev in zip(
                        pd.to_numeric(region_df["gross_profit"], errors="coerce"),
                        pd.to_numeric(region_df["net_revenue"], errors="coerce"),
                        strict=True,
                    )
                ],
                index=region_df.index,
                dtype="float64",
            )

        sort_col = "gross_profit" if norm_metric == "profit" else "net_revenue"
        ranked = region_df.sort_values(
            by=[sort_col, "region"],
            ascending=[False, True],
            na_position="last",
        ).reset_index(drop=True)
        ranked.insert(0, "rank", range(1, len(ranked) + 1))

        total_rev = float(ranked["net_revenue"].sum())
        ranked["revenue_share_pct"] = (
            (ranked["net_revenue"].astype(float) / total_rev) * 100.0
            if total_rev > 0.0
            else float("nan")
        )
        return ranked, None

    # Store-level ranking (filtered to selected_region when specified).
    missing_cols = [col for col in _STORE_REQUIRED_COLUMNS if col not in df.columns]
    if norm_metric == "profit" and "gross_profit" not in df.columns and "cost" not in df.columns:
        missing_cols.append("gross_profit (or cost)")
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build store revenue chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    scoped = df
    if selected_region and selected_region.strip() != "All Regions" and "region" in df.columns:
        scoped = df.loc[df["region"].astype(str) == selected_region].copy()

    if scoped.empty:
        return pd.DataFrame(), None

    store_count = int(scoped["store_id"].nunique(dropna=False))
    if store_count == 0:
        return pd.DataFrame(), None

    try:
        if norm_metric == "profit":
            ranked = top_stores_by_profit(scoped, n=store_count)
        else:
            ranked = top_stores_by_revenue(scoped, n=store_count)
    except (SchemaValidationError, InvalidFilterError, ValueError) as exc:
        return pd.DataFrame(), str(exc)

    if ranked.empty:
        return ranked, None

    total_rev = float(ranked["net_revenue"].sum())
    if total_rev > 0.0:
        ranked["revenue_share_pct"] = (ranked["net_revenue"].astype(float) / total_rev) * 100.0
    else:
        ranked["revenue_share_pct"] = float("nan")

    return ranked, None


def build_store_revenue_figure(
    store_df: pd.DataFrame,
    *,
    selected_region: str | None = None,
    metric: str = "revenue",
) -> go.Figure:
    """Build a sorted Plotly bar chart of Net Revenue or Gross Profit by region or store."""
    norm_metric = metric.strip().lower()
    is_profit = norm_metric == "profit" and "gross_profit" in store_df.columns
    value_col = "gross_profit" if is_profit else "net_revenue"
    metric_label = "Gross Profit" if is_profit else "Net Revenue"

    is_region_level = (
        "region" in store_df.columns
        and "store_name" not in store_df.columns
    )
    label_col = "region" if is_region_level else "store_name"
    tie_col = "region" if is_region_level else "store_id"

    ordered = store_df.sort_values(
        by=[value_col, tie_col],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    labels = ordered[label_col].astype(str).tolist()
    numeric_val = pd.to_numeric(ordered[value_col], errors="coerce")
    max_val = float(numeric_val.abs().max()) if numeric_val.notna().any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    profit_labels = (
        [_format_optional_mad(v) for v in ordered["gross_profit"]]
        if "gross_profit" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    extra_labels = (
        [_format_optional_count(v) for v in ordered["store_count"]]
        if is_region_level and "store_count" in ordered.columns
        else (
            ordered["store_city"].astype(str).tolist()
            if (not is_region_level and "store_city" in ordered.columns)
            else ["N/A"] * len(ordered)
        )
    )
    extra_title = "Active Stores" if is_region_level else "City"
    counterpart_title = "Net Revenue" if is_profit else "Gross Profit"
    counterpart_labels = rev_labels if is_profit else profit_labels

    customdata = list(
        zip(
            labels,
            extra_labels,
            counterpart_labels,
            share_labels,
            margin_labels,
            order_labels,
            strict=True,
        )
    )

    bar_colors = [
        _REGION_COLOR_MAP.get(label.strip().casefold(), TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
        for idx, label in enumerate(labels)
    ]

    numeric_margin = (
        pd.to_numeric(ordered["gross_margin_pct"], errors="coerce")
        if "gross_margin_pct" in ordered.columns
        else pd.Series(dtype="float64")
    )
    has_margin = bool(
        "gross_margin_pct" in ordered.columns and numeric_margin.notna().any()
    )
    scaled_val = numeric_val / scale
    max_scaled = float(scaled_val.max()) if scaled_val.notna().any() else 0.0

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name=metric_label,
            x=labels,
            y=scaled_val,
            yaxis="y",
            showlegend=False,
            marker={"color": bar_colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_val
            ],
            textposition="inside" if has_margin else "outside",
            insidetextanchor="middle",
            textfont={"size": 12 if has_margin else 11, "color": "#FFFFFF" if has_margin else ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                f"<span style='font-size:11px;color:#666666;'>{extra_title}: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                f"<span style='font-size:11px;color:#666666;'>{counterpart_title}: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    layout_yaxis2: dict[str, object] | None = None
    if has_margin:
        fig.add_trace(
            go.Scatter(
                name="Gross Margin (%)",
                x=labels,
                y=numeric_margin,
                yaxis="y2",
                mode="lines+markers+text",
                line={"color": "#E11D48", "width": 2.4},
                marker={
                    "size": 9,
                    "color": "#E11D48",
                    "line": {"color": "#FFFFFF", "width": 2},
                },
                text=["" if pd.isna(v) else f"{float(v):.2f}%" for v in numeric_margin],
                textposition="top center",
                textfont={"size": 11, "color": "#E11D48"},
                cliponaxis=False,
                customdata=customdata,
                hovertemplate=(
                    f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                    "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                    f"<span style='font-size:11px;color:#666666;'>{extra_title}: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                    f"<span style='font-size:11px;color:#666666;'>{counterpart_title}: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span>"
                    "<extra></extra>"
                ),
            )
        )
        m_min = float(numeric_margin.min())
        m_max = float(numeric_margin.max())
        m_span = max(m_max - m_min, 0.8)
        layout_yaxis2 = {
            "title": None,
            "overlaying": "y",
            "side": "right",
            "range": [m_min - m_span * 1.9, m_max + m_span * 0.45],
            "ticksuffix": "%",
            "tickformat": ".1f",
            "showgrid": False,
            "zeroline": False,
            "tickfont": {"color": "#E11D48", "size": 11},
        }

    margin_suffix = " & Gross Margin" if has_margin else ""
    if is_region_level:
        title_main = f"{metric_label}{margin_suffix} by Region ({unit_label})"
        subtitle = "Drill-down level: Region • Pick a region above to inspect its stores"
    elif selected_region and selected_region != "All Regions":
        title_main = f"{metric_label}{margin_suffix} by Store in {selected_region} ({unit_label})"
        subtitle = f"Drill-down level: Store ({len(ordered)} stores) • Sorted highest to lowest"
    else:
        title_main = f"{metric_label}{margin_suffix} by Store ({unit_label})"
        subtitle = "Sorted highest to lowest • Completed orders only"

    tick_angle = -25 if len(labels) > 5 else 0

    layout_kwargs: dict[str, object] = {
        "title": {
            "text": (
                f"<b>{title_main}</b>"
                f"<br><span style='font-size:12px;color:#666666;'>{subtitle}</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        "font": {"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        "paper_bgcolor": "#FFFFFF",
        "plot_bgcolor": "#FFFFFF",
        "height": 420,
        "margin": {"l": 48, "r": 52 if has_margin else 24, "t": 78, "b": 60 if tick_angle else 48},
        "hoverlabel": _TASKATI_HOVERLABEL,
        "showlegend": has_margin,
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "font": {"size": 12, "color": ATLAS_TEXT},
        },
        "xaxis": {
            "title": None,
            "automargin": True,
            "categoryorder": "array",
            "categoryarray": labels,
            "tickangle": tick_angle,
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
        "yaxis": {
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "ticklabelstandoff": 10,
            "range": [0.0, max_scaled * 1.45] if (has_margin and max_scaled > 0.0) else None,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zeroline": True,
            "zerolinecolor": "#D5D9E8",
            "zerolinewidth": 1,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    }
    if layout_yaxis2 is not None:
        layout_kwargs["yaxis2"] = layout_yaxis2

    fig.update_layout(**layout_kwargs)
    return fig


def render_store_revenue_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the Region-to-Store comparison card (metric toggle + chart + table)."""
    if df is None or (df.empty and len(df.columns) == 0):
        with st.container(border=True, key="atlas_card_store_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "regional or store performance. Adjust or reset the filters to "
                "view store rankings."
            )
        return pd.DataFrame()

    if df.empty:
        with st.container(border=True, key="atlas_card_store_empty"):
            st.info(
                "No records match the currently selected filters. Adjust or reset "
                "the filters to explore regional and store performance."
            )
        return pd.DataFrame()

    has_region = "region" in df.columns
    available_regions = (
        sorted(df["region"].dropna().astype(str).unique().tolist())
        if has_region
        else []
    )
    region_options = ["All Regions", *available_regions] if len(available_regions) > 1 else available_regions

    region_key = "atlas_store_drilldown_region"
    if has_region:
        if len(available_regions) == 1:
            st.session_state[region_key] = available_regions[0]
        elif st.session_state.get(region_key) not in region_options:
            st.session_state[region_key] = "All Regions"

    metric_key = "atlas_store_drilldown_metric"
    if st.session_state.get(metric_key) not in {"Net Revenue", "Gross Profit"}:
        st.session_state[metric_key] = "Net Revenue"

    with st.container(border=True, key="atlas_card_store", gap="xxsmall"):
        region_col, metric_col = st.columns([1.6, 1.4], vertical_alignment="bottom")
        with region_col:
            if has_region and region_options:
                selected_region = st.selectbox(
                    "Select region to drill down",
                    options=region_options,
                    key=region_key,
                    help=(
                        "Choose 'All Regions' for the regional overview, or pick a "
                        "region to inspect its individual stores."
                    ),
                )
            else:
                selected_region = None
        with metric_col:
            selected_metric_label = st.segmented_control(
                "Metric",
                options=["Net Revenue", "Gross Profit"],
                selection_mode="single",
                key=metric_key,
                width="stretch",
            )
            if not selected_metric_label:
                selected_metric_label = "Net Revenue"

        metric_param = "profit" if selected_metric_label == "Gross Profit" else "revenue"
        store_df, error_message = compute_store_revenue(
            df,
            selected_region=selected_region,
            metric=metric_param,
        )
        if error_message:
            st.error(error_message)
            return pd.DataFrame()

        if store_df.empty:
            st.info("No sales data available for the selected region and active filters.")
            return store_df

        is_profit = metric_param == "profit" and "gross_profit" in store_df.columns
        val_col = "gross_profit" if is_profit else "net_revenue"
        metric_lbl = "Gross Profit" if is_profit else "Net Revenue"
        is_reg = "region" in store_df.columns and "store_name" not in store_df.columns
        label_col = "region" if is_reg else "store_name"
        tie_col = "region" if is_reg else "store_id"

        ordered_s = store_df.sort_values(
            by=[val_col, tie_col],
            ascending=[False, True],
            na_position="last",
        ).reset_index(drop=True)
        num_s = pd.to_numeric(ordered_s[val_col], errors="coerce")
        max_s = float(num_s.abs().max()) if num_s.notna().any() else 0.0
        scale_s, unit_s, _ = _currency_scale(max_s)
        has_margin = "gross_margin_pct" in ordered_s.columns

        items_s = []
        for idx, row in ordered_s.iterrows():
            lbl = str(row[label_col])
            city_key = str(row["region"]).strip().casefold() if "region" in ordered_s.columns else str(row.get("store_city", lbl)).strip().casefold()
            color = _REGION_COLOR_MAP.get(city_key, TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
            val = _safe_float(row.get(val_col))
            margin_v = _safe_float(row.get("gross_margin_pct")) if has_margin else None
            share_v = _safe_float(row.get("revenue_share_pct")) if "revenue_share_pct" in ordered_s.columns else None
            other_lbl = "Net Revenue" if is_profit else "Gross Profit"
            other_val = _format_optional_mad(row.get("net_revenue" if is_profit else "gross_profit"))
            extra_lbl = "Active Stores" if is_reg else "City"
            extra_val = _format_optional_count(row.get("store_count")) if is_reg else str(row.get("store_city", "N/A"))
            items_s.append(
                {
                    "label": lbl,
                    "x": None,
                    "y": None if val is None else val / scale_s,
                    "line_y": margin_v,
                    "line_text": f"{margin_v:.2f}%" if margin_v is not None else "",
                    "color": color,
                    "text": _fmt_scaled_bar(val, scale_s),
                    "card": {
                        "icon": "store",
                        "header": lbl,
                        "badge": "Region" if is_reg else "Store",
                        "badgeColor": color,
                        "label": metric_lbl,
                        "value": "N/A" if val is None else f"{val:,.2f}",
                        "unit": CURRENCY_CODE,
                        "pill": f"{share_v:.2f}%" if share_v is not None else "N/A",
                        "pillTone": "accent",
                        "pillLabel": "Revenue Share" if is_reg else "Region Share",
                        "rows": [
                            {"icon": "wallet", "label": other_lbl, "value": other_val},
                            {"icon": "pin" if not is_reg else "store", "label": extra_lbl, "value": extra_val},
                            {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered_s.columns else "N/A"},
                            {
                                "symbol": "%",
                                "label": "Gross Margin",
                                "value": _format_optional_pct(margin_v),
                                "barPct": _pct_clamped(margin_v),
                                "barColor": "#E11D48",
                                "spark": True,
                            },
                        ],
                    },
                }
            )

        legend_s = [{"label": metric_lbl, "color": TASKATI_INDIGO, "kind": "bar"}]
        if has_margin:
            legend_s.append({"label": "Gross Margin (%)", "color": "#E11D48", "kind": "line"})

        title_s = (
            f"{metric_lbl} & Gross Margin by Region ({unit_s})"
            if is_reg
            else f"{selected_region} Stores — {metric_lbl} ({unit_s})"
        )
        spec_s = {
            "type": "vbar",
            "title": title_s,
            "subtitle": "Distinct color per region • Red line: gross margin (%) • Completed orders only",
            "legend": legend_s,
            "items": items_s,
            "line": {"color": "#E11D48"} if has_margin else None,
        }
        render_rich_chart(spec_s, height=400)

    is_region_level = "region" in store_df.columns and "store_name" not in store_df.columns
    id_col = "region" if is_region_level else "store_id"

    display_cols = ["region"] if is_region_level else ["store_id", "store_name"]
    if not is_region_level and "store_city" in store_df.columns:
        display_cols.append("store_city")
    for col in (
        "net_revenue",
        "cost",
        "gross_profit",
        "gross_margin_pct",
        "revenue_share_pct",
        "store_count" if is_region_level else "quantity",
        "order_count",
    ):
        if col in store_df.columns:
            display_cols.append(col)

    column_config: dict[str, object] = {
        "region": st.column_config.TextColumn("REGION", alignment="left"),
        "store_id": st.column_config.TextColumn("STORE ID", alignment="left"),
        "store_name": st.column_config.TextColumn("STORE", alignment="center"),
        "store_city": st.column_config.TextColumn("CITY", alignment="center"),
        "net_revenue": st.column_config.NumberColumn(
            "NET REVENUE", format="%.2f MAD", alignment="center"
        ),
        "cost": st.column_config.NumberColumn("COGS", format="%.2f MAD", alignment="center"),
        "gross_profit": st.column_config.NumberColumn(
            "GROSS PROFIT", format="%.2f MAD", alignment="center"
        ),
        "gross_margin_pct": st.column_config.NumberColumn(
            "GROSS MARGIN", format="%.2f%%", alignment="center"
        ),
        "revenue_share_pct": st.column_config.NumberColumn(
            "REVENUE SHARE" if is_region_level else "REGION SHARE",
            format="%.2f%%",
            alignment="center",
        ),
        "store_count": st.column_config.NumberColumn("STORES", format="%d", alignment="center"),
        "quantity": st.column_config.NumberColumn("UNITS SOLD", format="%d", alignment="center"),
        "order_count": st.column_config.NumberColumn("ORDERS", format="%d", alignment="center"),
    }

    table_df = store_df[display_cols].copy()
    styled_table: pd.DataFrame | object = table_df
    if not table_df.empty:
        styler = table_df.style
        body_cols = [c for c in table_df.columns if c not in (id_col, "gross_margin_pct")]
        if body_cols:
            styler = styler.set_properties(subset=body_cols, **{"color": "#666666"})
        styler = styler.set_properties(subset=[id_col], **{"color": TASKATI_INDIGO})
        if "gross_margin_pct" in table_df.columns:
            valid_margins = pd.to_numeric(table_df["gross_margin_pct"], errors="coerce").dropna()
            median_margin = float(valid_margins.median()) if not valid_margins.empty else 0.0

            def _store_margin_style(val: object) -> str:
                if pd.isna(val):
                    return "color: #8A90A2;"
                num = float(val)
                if num < 10.0:
                    return "background-color: #FEF2F2; color: #B42318;"
                if num < median_margin:
                    return "background-color: #FFFBEB; color: #B45309;"
                return "background-color: #ECFDF3; color: #067647;"

            styler = styler.map(_store_margin_style, subset=["gross_margin_pct"])
        styled_table = styler

    row_px = 46
    table_height = 42 + row_px * max(len(table_df), 1)

    export_df = table_df.copy()
    for col in ("net_revenue", "cost", "gross_profit", "gross_margin_pct", "revenue_share_pct"):
        if col in export_df.columns:
            export_df[col] = pd.to_numeric(export_df[col], errors="coerce").round(2)
    export_df = export_df.rename(
        columns={
            "region": "Region",
            "store_id": "Store ID",
            "store_name": "Store",
            "store_city": "City",
            "net_revenue": "Net Revenue (MAD)",
            "cost": "COGS (MAD)",
            "gross_profit": "Gross Profit (MAD)",
            "gross_margin_pct": "Gross Margin (%)",
            "revenue_share_pct": "Revenue Share (%)" if is_region_level else "Region Share (%)",
            "store_count": "Stores",
            "quantity": "Units Sold",
            "order_count": "Orders",
        }
    )
    excel_csv_bytes = (
        "sep=;\r\n" + export_df.to_csv(index=False, sep=";", decimal=",")
    ).encode("utf-8-sig")
    export_slug = (
        str(selected_region).lower().replace(" ", "_")
        if (selected_region and selected_region != "All Regions")
        else "regions"
    )

    with st.container(border=True, key="atlas_card_store_table", gap="small"):
        st.dataframe(
            styled_table,
            width="stretch",
            height=table_height,
            row_height=row_px,
            hide_index=True,
            column_config={k: v for k, v in column_config.items() if k in display_cols},
        )
        with st.container(
            key="atlas_store_table_footer",
            horizontal=True,
            wrap=False,
            horizontal_alignment="left",
            vertical_alignment="center",
        ):
            st.download_button(
                label="Export CSV (Excel)",
                data=excel_csv_bytes,
                file_name=f"atlas_store_{export_slug}_{metric_param}.csv",
                mime="text/csv",
                key="atlas_store_export_csv_btn",
                type="tertiary",
                icon=":material/download:",
                help="Downloads all rows formatted for Excel with separate columns and rounded decimals.",
            )

    return store_df


def compute_store_city_revenue(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered Net Revenue by ``store_city`` (highest first).

    Delegates to ``retail_bi.analytics.olap.rollup_data()`` strictly using
    ``store_city`` (never ``customer_city``).
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _STORE_CITY_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build store city revenue chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        city_df = rollup_data(df, level=["store_city"], metric="net_revenue", aggfunc="sum")
        if "gross_profit" in df.columns:
            gp_df = rollup_data(df, level=["store_city"], metric="gross_profit", aggfunc="sum")
            city_df = city_df.merge(gp_df, on="store_city", how="left")
        if "order_id" in df.columns:
            orders_df = (
                rollup_data(df, level=["store_city"], metric="order_id", aggfunc="nunique")
                .rename(columns={"order_id": "order_count"})
            )
            city_df = city_df.merge(orders_df, on="store_city", how="left")
        if "store_id" in df.columns:
            stores_df = (
                rollup_data(df, level=["store_city"], metric="store_id", aggfunc="nunique")
                .rename(columns={"store_id": "store_count"})
            )
            city_df = city_df.merge(stores_df, on="store_city", how="left")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if city_df.empty:
        return city_df, None

    ordered = city_df.sort_values(
        by=["net_revenue", "store_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    total_rev = float(ordered["net_revenue"].sum())
    if total_rev > 0.0:
        ordered["revenue_share_pct"] = (ordered["net_revenue"].astype(float) / total_rev) * 100.0
    else:
        ordered["revenue_share_pct"] = float("nan")

    if "gross_profit" in ordered.columns:
        ordered["gross_margin_pct"] = ordered.apply(
            lambda row: (
                (float(row["gross_profit"]) / float(row["net_revenue"])) * 100.0
                if pd.notna(row["gross_profit"]) and float(row["net_revenue"]) != 0.0
                else float("nan")
            ),
            axis=1,
        )

    return ordered, None


def build_store_city_revenue_figure(city_df: pd.DataFrame) -> go.Figure:
    """Build a combo chart of Net Revenue bars and Gross Margin (%) line by ``store_city``."""
    ordered = city_df.sort_values(
        by=["net_revenue", "store_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    cities = ordered["store_city"].astype(str).tolist()
    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    numeric_margin = (
        pd.to_numeric(ordered["gross_margin_pct"], errors="coerce")
        if "gross_margin_pct" in ordered.columns
        else pd.Series(dtype="float64")
    )
    has_margin = bool(
        "gross_margin_pct" in ordered.columns and numeric_margin.notna().any()
    )

    colors = [
        _REGION_COLOR_MAP.get(city.strip().casefold(), TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
        for idx, city in enumerate(cities)
    ]

    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    profit_labels = (
        [_format_optional_mad(v) for v in ordered["gross_profit"]]
        if "gross_profit" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    store_count_labels = (
        [_format_optional_count(v) for v in ordered["store_count"]]
        if "store_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            cities,
            rev_labels,
            share_labels,
            profit_labels,
            margin_labels,
            order_labels,
            store_count_labels,
            strict=True,
        )
    )

    max_val = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    scaled_rev = numeric_rev / scale
    max_scaled = float(scaled_rev.max()) if scaled_rev.notna().any() else 0.0

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Net Revenue",
            x=cities,
            y=scaled_rev,
            yaxis="y",
            marker={"color": colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="inside" if has_margin else "outside",
            insidetextanchor="middle",
            textfont={"size": 12 if has_margin else 11, "color": "#FFFFFF" if has_margin else ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Active Stores: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[6]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    layout_yaxis2: dict[str, object] | None = None
    if has_margin:
        fig.add_trace(
            go.Scatter(
                name="Gross Margin (%)",
                x=cities,
                y=numeric_margin,
                yaxis="y2",
                mode="lines+markers+text",
                line={"color": "#E11D48", "width": 2.4},
                marker={
                    "size": 9,
                    "color": "#E11D48",
                    "line": {"color": "#FFFFFF", "width": 2},
                },
                text=["" if pd.isna(v) else f"{float(v):.2f}%" for v in numeric_margin],
                textposition="top center",
                textfont={"size": 11, "color": "#E11D48"},
                cliponaxis=False,
                customdata=customdata,
                hovertemplate=(
                    f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                    "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                    "<span style='font-size:11px;color:#666666;'>Net Revenue: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Active Stores: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[6]}</b></span>"
                    "<extra></extra>"
                ),
            )
        )
        m_min = float(numeric_margin.min())
        m_max = float(numeric_margin.max())
        m_span = max(m_max - m_min, 0.8)
        # Position the margin line cleanly in the upper band above the revenue bars.
        layout_yaxis2 = {
            "title": None,
            "overlaying": "y",
            "side": "right",
            "range": [m_min - m_span * 1.9, m_max + m_span * 0.45],
            "ticksuffix": "%",
            "tickformat": ".1f",
            "showgrid": False,
            "zeroline": False,
            "tickfont": {"color": "#E11D48", "size": 11},
        }

    title_text = (
        f"<b>Revenue and Gross Margin by Store City ({unit_label})</b>"
        "<br><span style='font-size:12px;color:#666666;'>"
        "Store branch city (store_city) • Sorted by net revenue • Completed orders only"
        "</span>"
        if has_margin
        else f"<b>Revenue by Store City ({unit_label})</b>"
        "<br><span style='font-size:12px;color:#666666;'>"
        "Grouped by store branch city (store_city) • Sorted highest to lowest"
        "</span>"
    )

    layout_kwargs: dict[str, object] = {
        "title": {
            "text": title_text,
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        "font": {"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        "paper_bgcolor": "#FFFFFF",
        "plot_bgcolor": "#FFFFFF",
        "height": 420,
        "margin": {"l": 48, "r": 52 if has_margin else 24, "t": 84, "b": 54},
        "hoverlabel": _TASKATI_HOVERLABEL,
        "showlegend": has_margin,
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "font": {"size": 12, "color": ATLAS_TEXT},
        },
        "xaxis": {
            "title": None,
            "automargin": True,
            "categoryorder": "array",
            "categoryarray": cities,
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
        "yaxis": {
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "ticklabelstandoff": 10,
            "range": [0.0, max_scaled * 1.45] if (has_margin and max_scaled > 0.0) else None,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    }
    if layout_yaxis2 is not None:
        layout_kwargs["yaxis2"] = layout_yaxis2

    fig.update_layout(**layout_kwargs)
    return fig


def render_store_city_revenue_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Revenue by Store City bar chart."""

    city_df, error_message = compute_store_city_revenue(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if city_df.empty:
        with st.container(border=True, key="atlas_card_store_city_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "revenue by store city. Adjust or reset the filters to view "
                "city performance."
            )
        return city_df

    ordered = city_df.sort_values(
        by=["net_revenue", "store_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    num_c = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_c = float(num_c.abs().max()) if num_c.notna().any() else 0.0
    scale_c, unit_c, _ = _currency_scale(max_c)
    has_margin = "gross_margin_pct" in ordered.columns

    items = []
    for idx, row in ordered.iterrows():
        city = str(row["store_city"])
        color = _REGION_COLOR_MAP.get(city.strip().casefold(), TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
        val = _safe_float(row.get("net_revenue"))
        margin_v = _safe_float(row.get("gross_margin_pct")) if has_margin else None
        share_v = _safe_float(row.get("revenue_share_pct")) if "revenue_share_pct" in ordered.columns else None
        items.append(
            {
                "label": city,
                "y": None if val is None else val / scale_c,
                "line_y": margin_v,
                "line_text": f"{margin_v:.2f}%" if margin_v is not None else "",
                "color": color,
                "text": _fmt_scaled_bar(val, scale_c),
                "card": {
                    "icon": "pin",
                    "header": city,
                    "badge": "Store City",
                    "badgeColor": color,
                    "label": "Net Revenue",
                    "value": "N/A" if val is None else f"{val:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{share_v:.2f}%" if share_v is not None else "N/A",
                    "pillTone": "accent",
                    "pillLabel": "Revenue Share",
                    "rows": [
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(row.get("gross_profit")) if "gross_profit" in ordered.columns else "N/A"},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"},
                        {"icon": "store", "label": "Active Stores", "value": _format_optional_count(row.get("store_count")) if "store_count" in ordered.columns else "N/A"},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": _format_optional_pct(margin_v),
                            "barPct": _pct_clamped(margin_v),
                            "barColor": "#E11D48",
                            "spark": True,
                        },
                    ],
                },
            }
        )

    legend = [{"label": "Net Revenue", "color": TASKATI_INDIGO, "kind": "bar"}]
    if has_margin:
        legend.append({"label": "Gross Margin (%)", "color": "#E11D48", "kind": "line"})

    spec = {
        "type": "vbar",
        "title": f"Revenue and Gross Margin by Store City ({unit_c})" if has_margin else f"Revenue by Store City ({unit_c})",
        "subtitle": "Store branch city (store_city) • Sorted by net revenue • Completed orders only",
        "legend": legend,
        "items": items,
        "line": {"color": "#E11D48"} if has_margin else None,
    }
    with st.container(border=True, key="atlas_card_store_city"):
        render_rich_chart(spec, height=400)

    return city_df


def compute_customer_segment_revenue(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered Net Revenue by ``customer_segment`` (highest first).

    Delegates financial validation to ``prepare_financial_frame()`` and
    aggregations to ``retail_bi.analytics.olap.rollup_data()`` so all business
    definitions remain in the analytics layer.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _CUSTOMER_SEGMENT_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build customer segment revenue chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        frame = prepare_financial_frame(
            df,
            _CUSTOMER_SEGMENT_REQUIRED_COLUMNS,
            context="compute_customer_segment_revenue",
        )
        segment_df = rollup_data(
            frame,
            level=["customer_segment"],
            metric="net_revenue",
            aggfunc="sum",
        )
        if "gross_profit" in frame.columns:
            gp_df = rollup_data(
                frame,
                level=["customer_segment"],
                metric="gross_profit",
                aggfunc="sum",
            )
            segment_df = segment_df.merge(gp_df, on="customer_segment", how="left")
        if "order_id" in frame.columns:
            orders_df = (
                rollup_data(
                    frame,
                    level=["customer_segment"],
                    metric="order_id",
                    aggfunc="nunique",
                )
                .rename(columns={"order_id": "order_count"})
            )
            segment_df = segment_df.merge(orders_df, on="customer_segment", how="left")
        if "quantity" in frame.columns:
            qty_df = rollup_data(
                frame,
                level=["customer_segment"],
                metric="quantity",
                aggfunc="sum",
            )
            segment_df = segment_df.merge(qty_df, on="customer_segment", how="left")
        if "customer_id" in frame.columns:
            cust_df = (
                rollup_data(
                    frame,
                    level=["customer_segment"],
                    metric="customer_id",
                    aggfunc="nunique",
                )
                .rename(columns={"customer_id": "active_customers"})
            )
            segment_df = segment_df.merge(cust_df, on="customer_segment", how="left")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if segment_df.empty:
        return segment_df, None

    ordered = segment_df.sort_values(
        by=["net_revenue", "customer_segment"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    total_rev = float(ordered["net_revenue"].sum())
    ordered["revenue_share_pct"] = pd.Series(
        [
            safe_divide(float(rev), total_rev, scale=100.0)
            for rev in ordered["net_revenue"].to_numpy(dtype=float)
        ],
        index=ordered.index,
        dtype="float64",
    )

    if "gross_profit" in ordered.columns:
        ordered["gross_margin_pct"] = pd.Series(
            [
                safe_divide(float(gp), float(rev), scale=100.0)
                if pd.notna(gp)
                else None
                for gp, rev in zip(
                    ordered["gross_profit"].to_numpy(dtype=float),
                    ordered["net_revenue"].to_numpy(dtype=float),
                    strict=True,
                )
            ],
            index=ordered.index,
            dtype="float64",
        )

    return ordered, None


def build_customer_segment_figure(segment_df: pd.DataFrame) -> go.Figure:
    """Build a Plotly donut chart of Net Revenue share by customer segment."""
    ordered = segment_df.sort_values(
        by=["net_revenue", "customer_segment"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    segments = ordered["customer_segment"].astype(str).tolist()
    colors = [TASKATI_PALETTE[idx % len(TASKATI_PALETTE)] for idx in range(len(segments))]

    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    profit_labels = (
        [_format_optional_mad(v) for v in ordered["gross_profit"]]
        if "gross_profit" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    qty_labels = (
        [_format_optional_count(v) for v in ordered["quantity"]]
        if "quantity" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    cust_labels = (
        [_format_optional_count(v) for v in ordered["active_customers"]]
        if "active_customers" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            segments,
            rev_labels,
            share_labels,
            profit_labels,
            margin_labels,
            order_labels,
            qty_labels,
            cust_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce").fillna(0.0).clip(lower=0.0)
    total_rev = float(numeric_rev.sum())
    if total_rev >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        total_display = f"{total_rev / scale:,.1f}".rstrip("0").rstrip(".")
    elif total_rev >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        total_display = f"{total_rev / scale:,.1f}".rstrip("0").rstrip(".")
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        total_display = f"{total_rev:,.0f}"

    fig = go.Figure(
        data=go.Pie(
            labels=segments,
            values=numeric_rev,
            hole=0.62,
            sort=False,
            direction="clockwise",
            marker={
                "colors": colors,
                "line": {"color": "#FFFFFF", "width": 3},
            },
            textinfo="percent",
            textfont={"size": 12, "color": "#FFFFFF", "family": _PLOT_FONT},
            textposition="inside",
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0][0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Net Revenue: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][1]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][4]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][5]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Active Customers: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[0][7]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    center_label = (
        f"<b style='font-size:24px;color:{ATLAS_TEXT};'>{total_display}</b>"
        f"<br><span style='font-size:11px;color:{ATLAS_MUTED};'>{unit_label}</span>"
    )
    fig.update_layout(
        title={
            "text": (
                f"<b>Revenue by Customer Segment ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Share of net revenue • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=480,
        margin={"l": 20, "r": 20, "t": 78, "b": 56},
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=True,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.02,
            "xanchor": "center",
            "x": 0.5,
            "font": {"size": 12, "color": ATLAS_TEXT},
        },
        annotations=[
            {
                "text": center_label,
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "align": "center",
                "font": {"family": _PLOT_FONT},
            }
        ],
    )
    return fig


def render_customer_segment_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Revenue by Customer Segment bar chart."""

    segment_df, error_message = compute_customer_segment_revenue(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if segment_df.empty:
        with st.container(border=True, key="atlas_card_segment_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "revenue by customer segment. Adjust or reset the filters to "
                "view segment performance."
            )
        return segment_df

    ordered = segment_df.sort_values(
        by=["net_revenue", "customer_segment"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    total_rev = float(pd.to_numeric(ordered["net_revenue"], errors="coerce").fillna(0).sum())
    scale_d, unit_d, _ = _currency_scale(total_rev)
    center_val = f"{total_rev / scale_d:,.1f}" if scale_d > 1 else f"{total_rev:,.0f}"

    items = []
    for idx, row in ordered.iterrows():
        seg = str(row["customer_segment"])
        color = TASKATI_PALETTE[idx % len(TASKATI_PALETTE)]
        val = _safe_float(row.get("net_revenue"))
        share_v = _safe_float(row.get("revenue_share_pct")) if "revenue_share_pct" in ordered.columns else None
        margin_v = _safe_float(row.get("gross_margin_pct")) if "gross_margin_pct" in ordered.columns else None
        items.append(
            {
                "label": seg,
                "value": max(0.0, val or 0.0),
                "color": color,
                "pctText": f"{share_v:.1f}%" if share_v is not None else "",
                "card": {
                    "icon": "users",
                    "header": seg,
                    "badge": "Segment",
                    "badgeColor": color,
                    "label": "Segment Revenue",
                    "value": "N/A" if val is None else f"{val:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{share_v:.2f}%" if share_v is not None else "N/A",
                    "pillTone": "accent",
                    "pillLabel": "Revenue Share",
                    "rows": [
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(row.get("gross_profit")) if "gross_profit" in ordered.columns else "N/A"},
                        {"icon": "users", "label": "Customers", "value": _format_optional_count(row.get("active_customers")) if "active_customers" in ordered.columns else "N/A"},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": _format_optional_pct(margin_v),
                            "barPct": _pct_clamped(margin_v),
                            "barColor": color,
                            "spark": True,
                        },
                    ],
                },
            }
        )

    spec = {
        "type": "donut",
        "title": "Revenue by Customer Segment",
        "subtitle": "Share of net revenue • Click legend to filter",
        "centerValue": center_val,
        "centerUnit": unit_d,
        "items": items,
    }
    with st.container(border=True, key="atlas_card_segment"):
        render_rich_chart(spec, height=430)

    return segment_df


def compute_top_customers_revenue(
    df: pd.DataFrame | None,
    *,
    n: int = 10,
) -> tuple[pd.DataFrame, str | None]:
    """Return top ``n`` customers ranked by Net Revenue (MAD).

    Uses ``prepare_financial_frame()``, ``rollup_data()``, and ``safe_divide()``
    from ``retail_bi.analytics``. Ties in ``net_revenue`` are broken
    deterministically by ascending ``customer_id`` (matching ``rankings.py``).
    """
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        return pd.DataFrame(), f"Ranking size 'n' must be a positive integer, got {n!r}."

    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _TOP_CUSTOMERS_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build top customers chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        frame = prepare_financial_frame(
            df,
            _TOP_CUSTOMERS_REQUIRED_COLUMNS,
            context="compute_top_customers_revenue",
        )
        grouped = rollup_data(
            frame,
            level=["customer_id"],
            metric="net_revenue",
            aggfunc="sum",
        )
        meta_cols = [
            col
            for col in ("customer_name", "customer_segment", "customer_city")
            if col in frame.columns
        ]
        if meta_cols:
            meta_df = (
                frame[["customer_id", *meta_cols]]
                .groupby("customer_id", as_index=False, dropna=False)
                .first()
            )
            grouped = meta_df.merge(grouped, on="customer_id", how="right")
        if "gross_profit" in frame.columns:
            gp_df = rollup_data(
                frame,
                level=["customer_id"],
                metric="gross_profit",
                aggfunc="sum",
            )
            grouped = grouped.merge(gp_df, on="customer_id", how="left")
        if "order_id" in frame.columns:
            orders_df = (
                rollup_data(
                    frame,
                    level=["customer_id"],
                    metric="order_id",
                    aggfunc="nunique",
                )
                .rename(columns={"order_id": "order_count"})
            )
            grouped = grouped.merge(orders_df, on="customer_id", how="left")
        if "quantity" in frame.columns:
            qty_df = rollup_data(
                frame,
                level=["customer_id"],
                metric="quantity",
                aggfunc="sum",
            )
            grouped = grouped.merge(qty_df, on="customer_id", how="left")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if grouped.empty:
        return grouped, None

    if "gross_profit" in grouped.columns:
        grouped["gross_margin_pct"] = pd.Series(
            [
                safe_divide(float(gp), float(rev), scale=100.0)
                if pd.notna(gp)
                else None
                for gp, rev in zip(
                    grouped["gross_profit"].to_numpy(dtype=float),
                    grouped["net_revenue"].to_numpy(dtype=float),
                    strict=True,
                )
            ],
            index=grouped.index,
            dtype="float64",
        )

    ranked = (
        grouped.sort_values(
            by=["net_revenue", "customer_id"],
            ascending=[False, True],
            na_position="last",
        )
        .head(n)
        .reset_index(drop=True)
    )
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    return ranked, None


def build_top_customers_figure(top_customers_df: pd.DataFrame) -> go.Figure:
    """Build a horizontal Plotly bar chart for the Top 10 customers by Net Revenue (MAD)."""
    ordered = top_customers_df.sort_values(
        by=["net_revenue", "customer_id"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    raw_names = ordered["customer_name"].astype(str).tolist()
    name_counts = pd.Series(raw_names).value_counts()
    display_labels = [
        f"{name} ({cid})" if name_counts[name] > 1 else name
        for name, cid in zip(raw_names, ordered["customer_id"].astype(str).tolist(), strict=True)
    ]
    colors = _multi_gradient_colors(
        len(display_labels),
        (TASKATI_ORCHID, TASKATI_PINK, TASKATI_PERIWINKLE),
    )

    rank_labels = (
        [f"#{int(r)}" for r in ordered["rank"]]
        if "rank" in ordered.columns
        else [f"#{i + 1}" for i in range(len(ordered))]
    )
    id_labels = ordered["customer_id"].astype(str).tolist()
    segment_labels = (
        ordered["customer_segment"].astype(str).tolist()
        if "customer_segment" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    city_labels = (
        ordered["customer_city"].astype(str).tolist()
        if "customer_city" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    rev_labels = [_format_optional_mad(v) for v in ordered["net_revenue"]]
    profit_labels = (
        [_format_optional_mad(v) for v in ordered["gross_profit"]]
        if "gross_profit" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    qty_labels = (
        [_format_optional_count(v) for v in ordered["quantity"]]
        if "quantity" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            raw_names,
            rank_labels,
            id_labels,
            segment_labels,
            city_labels,
            rev_labels,
            profit_labels,
            margin_labels,
            order_labels,
            qty_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_val = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    chart_height = max(360, 120 + 36 * len(ordered))
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=numeric_rev / scale,
            y=display_labels,
            orientation="h",
            marker={"color": colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="outside",
            textfont={"size": 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:11px;color:#737373;'>%{customdata[1]} • %{customdata[2]} • %{customdata[3]}</span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Residence City: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[6]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[7]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[8]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[9]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    fig.update_layout(
        title={
            "text": (
                f"<b>Top {len(ordered)} Customers by Revenue ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Ranked highest to lowest net revenue (ties broken by customer ID) • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=chart_height,
        margin={"l": 24, "r": 64, "t": 72, "b": 48},
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        xaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "ticklabelstandoff": 10,
            "categoryorder": "array",
            "categoryarray": display_labels[::-1],
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
    )
    return fig


def render_top_customers_chart(
    df: pd.DataFrame | None,
    *,
    n: int = 10,
) -> pd.DataFrame:
    """Render the interactive Top N Customers by Revenue horizontal bar chart."""

    top_customers_df, error_message = compute_top_customers_revenue(df, n=n)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if top_customers_df.empty:
        with st.container(border=True, key="atlas_card_top_customers_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "top customers by revenue. Adjust or reset the filters to view "
                "customer rankings."
            )
        return top_customers_df

    ordered = top_customers_df.sort_values(
        by=["net_revenue", "customer_id"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    num_r = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_r = float(num_r.abs().max()) if num_r.notna().any() else 0.0
    scale, unit_label, _ = _currency_scale(max_r)
    colors = _multi_gradient_colors(len(ordered), (TASKATI_INDIGO, TASKATI_PERIWINKLE, TASKATI_ORCHID))

    items = []
    for idx, row in ordered.iterrows():
        name = str(row.get("customer_name", row.get("customer_id", "Customer")))
        cust_id = str(row.get("customer_id", "N/A"))
        rank_txt = f"#{int(row['rank'])}" if "rank" in ordered.columns else f"#{idx + 1}"
        seg_txt = str(row.get("customer_segment", "Customer"))
        city_txt = str(row.get("customer_city", "N/A"))
        rev_val = _safe_float(row.get("net_revenue"))
        margin_v = _safe_float(row.get("gross_margin_pct")) if "gross_margin_pct" in ordered.columns else None
        qty_txt = _format_optional_count(row.get("quantity")) if "quantity" in ordered.columns else "N/A"
        items.append(
            {
                "label": name,
                "x": None if rev_val is None else rev_val / scale,
                "color": colors[idx],
                "text": _fmt_scaled_bar(rev_val, scale),
                "card": {
                    "icon": "users",
                    "header": name,
                    "badge": f"{rank_txt} • {seg_txt}",
                    "badgeColor": colors[idx],
                    "label": f"Total Spent • {cust_id}",
                    "value": "N/A" if rev_val is None else f"{rev_val:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": city_txt,
                    "pillTone": "accent",
                    "pillLabel": "Residence",
                    "rows": [
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(row.get("gross_profit")) if "gross_profit" in ordered.columns else "N/A"},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"},
                        {"icon": "box", "label": "Units Sold", "value": qty_txt},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": _format_optional_pct(margin_v),
                            "barPct": _pct_clamped(margin_v),
                            "barColor": "#9B59B6",
                            "spark": True,
                        },
                    ],
                },
            }
        )

    chart_height = max(360, 108 + 32 * len(ordered))
    spec = {
        "type": "hbar",
        "title": f"Top {len(ordered)} Customers by Revenue ({unit_label})",
        "subtitle": "Ranked highest to lowest net revenue • Completed orders only",
        "items": items,
    }
    with st.container(border=True, key="atlas_card_top_customers"):
        render_rich_chart(spec, height=430 if len(ordered) <= 10 else chart_height)

    return top_customers_df


def compute_product_quantity_margin(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate product-level Units Sold, Gross Margin (%), and Net Revenue.

    Delegates to ``retail_bi.analytics.olap.drill_down_data(hierarchy="product", level="product")``.
    Products with undefined margin (e.g. zero net revenue) are excluded from the
    scatter coordinates so plotting never fails or fabricates a 0% margin.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [
        col for col in _QUANTITY_MARGIN_REQUIRED_COLUMNS if col not in df.columns
    ]
    if "gross_profit" not in df.columns and "cost" not in df.columns:
        missing_cols.append("gross_profit (or cost)")
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build quantity vs. margin chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        grouped = drill_down_data(df, hierarchy="product", level="product")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if grouped.empty or "gross_margin_pct" not in grouped.columns:
        return pd.DataFrame(), None

    qty_num = pd.to_numeric(grouped["quantity"], errors="coerce")
    margin_num = pd.to_numeric(grouped["gross_margin_pct"], errors="coerce")
    valid = grouped.loc[qty_num.notna() & margin_num.notna() & np.isfinite(margin_num)].copy()
    valid["quantity"] = qty_num.loc[valid.index].astype(float)
    valid["gross_margin_pct"] = margin_num.loc[valid.index].astype(float)
    return valid.reset_index(drop=True), None


def build_quantity_margin_figure(products_df: pd.DataFrame) -> go.Figure:
    """Build an interactive bubble scatter chart of Units Sold vs. Gross Margin (%).

    Bubble area is scaled by Net Revenue (MAD), colored by category, with dashed
    median crosshairs dividing products into four performance quadrants.
    """
    frame = products_df.copy()
    qty_vals = pd.to_numeric(frame["quantity"], errors="coerce")
    margin_vals = pd.to_numeric(frame["gross_margin_pct"], errors="coerce")
    rev_vals = pd.to_numeric(frame["net_revenue"], errors="coerce").fillna(0.0).clip(lower=0.0)

    median_qty = float(qty_vals.median()) if qty_vals.notna().any() else 0.0
    median_margin = float(margin_vals.median()) if margin_vals.notna().any() else 0.0

    max_rev = float(rev_vals.max()) if not rev_vals.empty else 0.0
    max_marker_size = 42.0
    sizeref = (2.0 * max_rev / (max_marker_size**2)) if max_rev > 0.0 else 1.0

    categories = sorted(frame["category"].astype(str).unique().tolist())

    fig = go.Figure()
    for idx, cat in enumerate(categories):
        sub = frame.loc[frame["category"].astype(str) == cat].reset_index(drop=True)
        color = TASKATI_PALETTE[idx % len(TASKATI_PALETTE)]

        sub_rev_size = pd.to_numeric(sub["net_revenue"], errors="coerce").fillna(0.0).clip(lower=0.0)
        names = sub["product_name"].astype(str).tolist()
        qty_labels = [_format_optional_count(v) for v in sub["quantity"]]
        margin_labels = [_format_optional_pct(v) for v in sub["gross_margin_pct"]]
        rev_labels = [_format_optional_mad(v) for v in sub["net_revenue"]]
        profit_labels = (
            [_format_optional_mad(v) for v in sub["gross_profit"]]
            if "gross_profit" in sub.columns
            else ["N/A"] * len(sub)
        )
        order_labels = (
            [_format_optional_count(v) for v in sub["order_count"]]
            if "order_count" in sub.columns
            else ["N/A"] * len(sub)
        )

        customdata = list(
            zip(
                names,
                [cat] * len(sub),
                qty_labels,
                margin_labels,
                rev_labels,
                profit_labels,
                order_labels,
                strict=True,
            )
        )

        fig.add_trace(
            go.Scatter(
                name=cat,
                x=sub["quantity"],
                y=sub["gross_margin_pct"],
                mode="markers",
                marker={
                    "size": sub_rev_size,
                    "sizemode": "area",
                    "sizeref": sizeref,
                    "sizemin": 8,
                    "color": color,
                    "opacity": 0.72,
                    "line": {"color": "#FFFFFF", "width": 1.2},
                },
                customdata=customdata,
                hovertemplate=(
                    f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                    "<span style='font-size:11px;color:#737373;'>%{customdata[1]}</span><br>"
                    "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                    "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Net Revenue: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[6]}</b></span>"
                    "<extra></extra>"
                ),
            )
        )

    # Auto-fit ranges with breathing room so tight margin clusters spread out clearly.
    x_min, x_max = float(qty_vals.min()), float(qty_vals.max())
    y_min, y_max = float(margin_vals.min()), float(margin_vals.max())
    x_pad = max((x_max - x_min) * 0.08, 10.0)
    y_pad = max((y_max - y_min) * 0.18, 0.5)

    # Median crosshairs for the 4 quadrants.
    fig.add_vline(
        x=median_qty,
        line_width=1.2,
        line_dash="dash",
        line_color="#CBD0E1",
        annotation_text=f"Median Qty: {median_qty:,.0f}",
        annotation_position="top",
        annotation_font={"size": 10, "color": ATLAS_MUTED},
    )
    fig.add_hline(
        y=median_margin,
        line_width=1.2,
        line_dash="dash",
        line_color="#CBD0E1",
        annotation_text=f"Median Margin: {median_margin:.2f}%",
        annotation_position="right",
        annotation_font={"size": 10, "color": ATLAS_MUTED},
    )

    # Highlight low-margin (10%) or loss-making (0%) thresholds only when relevant.
    if y_min < 0.0:
        fig.add_hline(
            y=0.0,
            line_width=1.2,
            line_dash="dot",
            line_color="#E11D48",
            annotation_text="0% Break-even",
            annotation_position="left",
            annotation_font={"size": 10, "color": "#E11D48"},
        )
    elif y_min < 10.0:
        fig.add_hline(
            y=10.0,
            line_width=1.2,
            line_dash="dot",
            line_color=TASKATI_PINK,
            annotation_text="10% Low-Margin Threshold",
            annotation_position="left",
            annotation_font={"size": 10, "color": TASKATI_PINK},
        )

    quadrant_labels = (
        (0.01, 0.97, "left", "top", "Low Qty • High Margin", "#8A90A2"),
        (0.99, 0.97, "right", "top", "High Qty • High Margin (Stars)", "#5B50A3"),
        (0.01, 0.03, "left", "bottom", "Low Qty • Low Margin", "#8A90A2"),
        (0.99, 0.03, "right", "bottom", "High Qty • Low Margin (Watchlist)", "#C03966"),
    )
    for qx, qy, xanchor, yanchor, label, color in quadrant_labels:
        fig.add_annotation(
            x=qx,
            y=qy,
            xref="x domain",
            yref="y domain",
            xanchor=xanchor,
            yanchor=yanchor,
            text=label,
            showarrow=False,
            font={"size": 10, "color": color},
            opacity=0.85,
        )

    fig.update_layout(
        title={
            "text": (
                "<b>Quantity vs. Gross Margin by Product</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Bubble size = net revenue • Dashed lines = medians • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=480,
        margin={"l": 54, "r": 32, "t": 92, "b": 58},
        hovermode="closest",
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=True,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "font": {"size": 12, "color": ATLAS_TEXT},
            "itemsizing": "constant",
        },
        xaxis={
            "title": {"text": "Units Sold", "font": {"size": 12, "color": ATLAS_MUTED}},
            "automargin": True,
            "range": [max(0.0, x_min - x_pad), x_max + x_pad],
            "tickformat": ",.0f",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zeroline": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": {"text": "Gross Margin (%)", "font": {"size": 12, "color": ATLAS_MUTED}},
            "automargin": True,
            "range": [y_min - y_pad, y_max + y_pad],
            "ticksuffix": "%",
            "tickformat": ".1f",
            "ticklabelstandoff": 8,
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zeroline": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def render_quantity_margin_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Quantity vs. Margin bubble scatter chart."""

    products_df, error_message = compute_product_quantity_margin(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if products_df.empty:
        with st.container(border=True, key="atlas_card_quantity_margin_empty"):
            st.info(
                "No product data with defined gross margin is available for the "
                "selected filters. Adjust or reset the filters to view quantity "
                "vs. margin performance."
            )
        return products_df

    ordered = products_df.copy()
    ordered["quantity"] = pd.to_numeric(ordered["quantity"], errors="coerce")
    ordered["gross_margin_pct"] = pd.to_numeric(ordered["gross_margin_pct"], errors="coerce")
    ordered["net_revenue"] = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    ordered = ordered.dropna(subset=["quantity", "gross_margin_pct", "net_revenue"]).reset_index(drop=True)

    categories_sorted = sorted(ordered["category"].astype(str).unique().tolist())
    cat_colors = {c: TASKATI_PALETTE[i % len(TASKATI_PALETTE)] for i, c in enumerate(categories_sorted)}
    median_qty = float(ordered["quantity"].median()) if not ordered.empty else None
    median_margin = float(ordered["gross_margin_pct"].median()) if not ordered.empty else None

    points = []
    for _, row in ordered.iterrows():
        cat = str(row["category"])
        color = cat_colors[cat]
        p_name = str(row.get("product_name", row.get("product_id", "Product")))
        qty_v = _safe_float(row["quantity"])
        margin_v = _safe_float(row["gross_margin_pct"])
        rev_v = _safe_float(row["net_revenue"])
        if qty_v is None or margin_v is None or rev_v is None:
            continue
        is_star = (median_qty is not None and qty_v >= median_qty) and (median_margin is not None and margin_v >= median_margin)
        is_low_m = margin_v < 10.0
        pill = "Low Margin" if is_low_m else ("Star Product" if is_star else "Balanced")
        pill_tone = "down" if is_low_m else ("up" if is_star else "accent")
        points.append(
            {
                "x": qty_v,
                "y": margin_v,
                "size": max(0.0, rev_v),
                "category": cat,
                "color": color,
                "card": {
                    "icon": "box",
                    "header": p_name,
                    "badge": cat,
                    "badgeColor": color,
                    "label": "Net Revenue (Bubble Size)",
                    "value": f"{rev_v:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": pill,
                    "pillTone": pill_tone,
                    "pillLabel": f"Margin {margin_v:.2f}%",
                    "rows": [
                        {"icon": "box", "label": "Units Sold", "value": f"{int(round(qty_v)):,}"},
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(row.get("gross_profit")) if "gross_profit" in ordered.columns else "N/A"},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": f"{margin_v:.2f}%",
                            "barPct": _pct_clamped(margin_v),
                            "barColor": color,
                            "spark": True,
                        },
                    ],
                },
            }
        )

    spec = {
        "type": "bubble",
        "title": "Quantity vs. Gross Margin Analysis",
        "subtitle": "Bubble size = net revenue • Click category legend to filter • Dashed lines = medians",
        "xTitle": "Units Sold",
        "medianX": median_qty,
        "medianY": median_margin,
        "categories": [{"name": c, "color": cat_colors[c]} for c in categories_sorted],
        "points": points,
    }
    with st.container(border=True, key="atlas_card_quantity_margin"):
        render_rich_chart(spec, height=440)

    if df is not None and "product_id" in df.columns:
        total_products = int(df["product_id"].nunique(dropna=True))
        omitted = total_products - len(products_df)
        if omitted > 0:
            st.caption(
                f"{omitted} product(s) with undefined gross margin (zero net revenue) "
                "are omitted from the plot."
            )

    return products_df


def compute_category_product_drilldown(
    df: pd.DataFrame | None,
    *,
    selected_category: str | None = None,
) -> tuple[pd.DataFrame, str | None]:
    """Compute OLAP drill-down data from category summary to product detail.

    Delegates to ``retail_bi.analytics.olap.drill_down_data()``.
    When ``selected_category`` is ``None`` (or ``"All Categories"``), returns
    category-level totals. Otherwise returns product-level totals filtered to
    that category.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    is_product_level = bool(
        selected_category and selected_category.strip() != "All Categories"
    )
    required_cols = (
        ("category", "product_id", "product_name", "net_revenue")
        if is_product_level
        else ("category", "net_revenue")
    )
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build drill-down view: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        if is_product_level:
            grouped = drill_down_data(
                df,
                hierarchy="product",
                level="product",
                filters={"category": selected_category},
            )
        else:
            grouped = drill_down_data(df, hierarchy="product", level="category")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if grouped.empty:
        return grouped, None

    tie_col = "product_id" if is_product_level else "category"
    ordered = grouped.sort_values(
        by=["net_revenue", tie_col],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    total_rev = float(ordered["net_revenue"].sum())
    if total_rev > 0.0:
        ordered["revenue_share_pct"] = (
            ordered["net_revenue"].astype(float) / total_rev
        ) * 100.0
    else:
        ordered["revenue_share_pct"] = float("nan")

    return ordered, None


def build_category_drilldown_figure(
    drill_df: pd.DataFrame,
    *,
    selected_category: str | None = None,
) -> go.Figure:
    """Build a horizontal grouped bar chart for Category-to-Product drill-down."""
    is_product_level = bool(
        selected_category and selected_category.strip() != "All Categories"
    )
    label_col = "product_name" if is_product_level else "category"
    tie_col = "product_id" if is_product_level else "category"

    ordered = drill_df.sort_values(
        by=["net_revenue", tie_col],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    raw_labels = ordered[label_col].astype(str).tolist()
    if is_product_level and "product_id" in ordered.columns:
        counts = pd.Series(raw_labels).value_counts()
        display_labels = [
            f"{name} ({pid})" if counts[name] > 1 else name
            for name, pid in zip(
                raw_labels, ordered["product_id"].astype(str).tolist(), strict=True
            )
        ]
    else:
        display_labels = raw_labels

    has_profit = "gross_profit" in ordered.columns

    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    qty_labels = (
        [_format_optional_count(v) for v in ordered["quantity"]]
        if "quantity" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            raw_labels,
            share_labels,
            margin_labels,
            order_labels,
            qty_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    numeric_profit = (
        pd.to_numeric(ordered["gross_profit"], errors="coerce")
        if has_profit
        else pd.Series(dtype="float64")
    )
    max_rev = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    max_profit = (
        float(numeric_profit.abs().max())
        if has_profit and numeric_profit.notna().any()
        else 0.0
    )
    max_val = max(max_rev, max_profit)
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    rev_colors = (
        TASKATI_INDIGO
        if has_profit
        else _multi_gradient_colors(len(display_labels), _TASKATI_GRADIENT_STOPS)
    )
    share_caption = "Category Share" if is_product_level else "Revenue Share"

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Net Revenue",
            x=numeric_rev / scale,
            y=display_labels,
            orientation="h",
            marker={"color": rev_colors, "cornerradius": 6, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="outside",
            textfont={"size": 10 if is_product_level else 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                f"<span style='font-size:11px;color:#666666;'>{share_caption}: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    if has_profit:
        fig.add_trace(
            go.Bar(
                name="Gross Profit",
                x=numeric_profit / scale,
                y=display_labels,
                orientation="h",
                marker={"color": TASKATI_PINK, "cornerradius": 6, "line": {"width": 0}},
                text=[
                    ""
                    if pd.isna(v)
                    else (
                        f"{float(v) / scale:,.0f}"
                        if scale == 1.0
                        else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                    )
                    for v in numeric_profit
                ],
                textposition="outside",
                textfont={"size": 10 if is_product_level else 11, "color": ATLAS_MUTED},
                cliponaxis=False,
                customdata=customdata,
                hovertemplate=(
                    f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                    "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                    "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                    f"<span style='font-size:11px;color:#666666;'>{share_caption}: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                    "<span style='font-size:11px;color:#666666;'>Units Sold: </span>"
                    "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
                    "<extra></extra>"
                ),
            )
        )

    if is_product_level:
        title_text = (
            f"<b>Products in {selected_category} ({unit_label})</b>"
            "<br><span style='font-size:12px;color:#666666;'>"
            f"Drill-down level: Product ({len(ordered)} items) • Sorted by net revenue"
            "</span>"
        )
        chart_height = max(400, 110 + 30 * len(ordered))
    else:
        title_text = (
            f"<b>Category Overview ({unit_label})</b>"
            "<br><span style='font-size:12px;color:#666666;'>"
            "Drill-down level: Category • Select a category above to inspect its products"
            "</span>"
        )
        chart_height = max(360, 130 + 44 * len(ordered))

    fig.update_layout(
        title={
            "text": title_text,
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=chart_height,
        margin={"l": 24, "r": 58, "t": 70, "b": 48},
        hoverlabel=_TASKATI_HOVERLABEL,
        barmode="group",
        bargap=0.28,
        bargroupgap=0.08,
        showlegend=has_profit,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "font": {"size": 12, "color": ATLAS_TEXT},
        },
        xaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zeroline": True,
            "zerolinecolor": "#D5D9E8",
            "zerolinewidth": 1,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "ticklabelstandoff": 10,
            "categoryorder": "array",
            "categoryarray": display_labels[::-1],
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 11 if is_product_level else 12},
        },
    )
    return fig


def render_category_drilldown_section(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Category-to-Product drill-down selector, chart, and table."""

    if df is None or (df.empty and len(df.columns) == 0):
        with st.container(border=True, key="atlas_card_drilldown_nodata"):
            st.info(
                "No sales data available for the selected filters to drill down "
                "from category to product. Adjust or reset the filters to explore "
                "product details."
            )
        return pd.DataFrame()

    if "category" not in df.columns:
        st.error("Cannot build drill-down view: missing required column 'category'.")
        return pd.DataFrame()

    if df.empty:
        with st.container(border=True, key="atlas_card_drilldown_empty"):
            st.info(
                "No records match the currently selected filters. Adjust or reset "
                "the filters to drill down into categories and products."
            )
        return pd.DataFrame()

    available_categories = sorted(df["category"].dropna().astype(str).unique().tolist())
    options = ["All Categories", *available_categories]

    state_key = "atlas_drilldown_category"
    if len(available_categories) == 1:
        default_selection = available_categories[0]
        if st.session_state.get(state_key) not in available_categories:
            st.session_state[state_key] = default_selection
    elif st.session_state.get(state_key) not in options:
        st.session_state[state_key] = "All Categories"

    drill_df = pd.DataFrame()
    with st.container(border=True, key="atlas_card_drilldown", gap="xxsmall"):
        ctrl_col, _ = st.columns([1.4, 2.6], vertical_alignment="bottom")
        with ctrl_col:
            selected_label = st.selectbox(
                "Select category to drill down",
                options=options if len(available_categories) > 1 else available_categories,
                key=state_key,
                help=(
                    "Choose 'All Categories' for the category summary, or pick a "
                    "single category to inspect every product inside it."
                ),
            )

        is_product_level = selected_label != "All Categories"
        drill_df, error_message = compute_category_product_drilldown(
            df,
            selected_category=selected_label if is_product_level else None,
        )
        if error_message:
            st.error(error_message)
            return pd.DataFrame()

        if drill_df.empty:
            st.info(
                "No sales records found for the selected category and active filters."
            )
            return drill_df

        num_rev = pd.to_numeric(drill_df["net_revenue"], errors="coerce")
        has_profit = "gross_profit" in drill_df.columns
        num_gp = pd.to_numeric(drill_df["gross_profit"], errors="coerce") if has_profit else pd.Series(dtype="float64")
        max_val = max(
            float(num_rev.abs().max()) if num_rev.notna().any() else 0.0,
            float(num_gp.abs().max()) if has_profit and num_gp.notna().any() else 0.0,
        )
        scale_d, unit_d, _ = _currency_scale(max_val)
        share_caption = "Category Share" if is_product_level else "Revenue Share"

        label_col = "product_name" if is_product_level else "category"
        ordered_d = drill_df.sort_values(
            by=["net_revenue", "product_id" if is_product_level else "category"],
            ascending=[False, True],
            na_position="last",
        ).reset_index(drop=True)
        # Show top 15 visually inside the chart for crisp readability; full list stays in paginated table below.
        chart_rows = ordered_d.head(15) if is_product_level else ordered_d
        cats_d = chart_rows[label_col].astype(str).tolist()
        cards_d = []
        for _, row in chart_rows.iterrows():
            nm = str(row[label_col])
            rev_v = _safe_float(row.get("net_revenue"))
            gp_v = _safe_float(row.get("gross_profit")) if has_profit else None
            share_v = _safe_float(row.get("revenue_share_pct")) if "revenue_share_pct" in chart_rows.columns else None
            margin_v = _safe_float(row.get("gross_margin_pct")) if "gross_margin_pct" in chart_rows.columns else None
            cards_d.append(
                {
                    "icon": "box" if is_product_level else "tag",
                    "header": nm,
                    "badge": selected_label if is_product_level else "Category",
                    "badgeColor": TASKATI_INDIGO,
                    "label": "Net Revenue",
                    "value": "N/A" if rev_v is None else f"{rev_v:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{share_v:.2f}%" if share_v is not None else "N/A",
                    "pillTone": "accent",
                    "pillLabel": share_caption,
                    "rows": [
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(gp_v)},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in chart_rows.columns else "N/A"},
                        {"icon": "box", "label": "Units Sold", "value": _format_optional_count(row.get("quantity")) if "quantity" in chart_rows.columns else "N/A"},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": _format_optional_pct(margin_v),
                            "barPct": _pct_clamped(margin_v),
                            "barColor": TASKATI_PINK,
                            "spark": True,
                        },
                    ],
                }
            )

        series_d = [
            {
                "name": "Net Revenue",
                "color": TASKATI_INDIGO,
                "values": [_safe_float(v / scale_d) if pd.notna(v) else None for v in pd.to_numeric(chart_rows["net_revenue"], errors="coerce")],
                "texts": [_fmt_scaled_bar(v, scale_d) for v in chart_rows["net_revenue"]],
            }
        ]
        if has_profit:
            series_d.append(
                {
                    "name": "Gross Profit",
                    "color": TASKATI_PINK,
                    "values": [_safe_float(v / scale_d) if pd.notna(v) else None for v in pd.to_numeric(chart_rows["gross_profit"], errors="coerce")],
                    "texts": [_fmt_scaled_bar(v, scale_d) for v in chart_rows["gross_profit"]],
                }
            )

        drill_title = (
            f"{selected_label} — Product Revenue & Profit ({unit_d})"
            if is_product_level
            else f"Category Summary — Revenue & Profit ({unit_d})"
        )
        drill_subtitle = (
            f"Showing top {len(chart_rows)} of {len(ordered_d)} products • Full list in table below"
            if is_product_level and len(ordered_d) > len(chart_rows)
            else "Click legend to toggle series • Completed orders only"
        )
        chart_h = max(320, 100 + 36 * len(chart_rows))
        render_rich_chart(
            {
                "type": "hbar_grouped",
                "title": drill_title,
                "subtitle": drill_subtitle,
                "categories": cats_d,
                "series": series_d,
                "cards": cards_d,
            },
            height=min(560, chart_h),
        )

    # Formatted detail table matching the current drill-down level.
    display_cols = (
        ["product_id", "product_name"] if is_product_level else ["category"]
    )
    for col in (
        "net_revenue",
        "cost",
        "gross_profit",
        "gross_margin_pct",
        "revenue_share_pct",
        "quantity",
        "order_count",
    ):
        if col in drill_df.columns:
            display_cols.append(col)

    column_config: dict[str, object] = {
        "category": st.column_config.TextColumn("CATEGORY", alignment="left"),
        "product_id": st.column_config.TextColumn("PRODUCT ID", alignment="left"),
        "product_name": st.column_config.TextColumn("PRODUCT", alignment="center"),
        "net_revenue": st.column_config.NumberColumn(
            "NET REVENUE", format="%.2f MAD", alignment="center"
        ),
        "cost": st.column_config.NumberColumn("COGS", format="%.2f MAD", alignment="center"),
        "gross_profit": st.column_config.NumberColumn(
            "GROSS PROFIT", format="%.2f MAD", alignment="center"
        ),
        "gross_margin_pct": st.column_config.NumberColumn(
            "GROSS MARGIN", format="%.2f%%", alignment="center"
        ),
        "revenue_share_pct": st.column_config.NumberColumn(
            "CATEGORY SHARE" if is_product_level else "REVENUE SHARE",
            format="%.2f%%",
            alignment="center",
        ),
        "quantity": st.column_config.NumberColumn("UNITS SOLD", format="%d", alignment="center"),
        "order_count": st.column_config.NumberColumn("ORDERS", format="%d", alignment="center"),
    }

    table_df = drill_df[display_cols].copy()
    page_size = 10
    total_rows = len(table_df)
    total_pages = max(1, (total_rows + page_size - 1) // page_size)
    page_key = "atlas_drilldown_page"
    scope_key = "atlas_drilldown_page_scope"
    current_scope = (selected_label, total_rows)
    if st.session_state.get(scope_key) != current_scope:
        st.session_state[scope_key] = current_scope
        st.session_state[page_key] = 1

    current_page = int(st.session_state.get(page_key, 1))
    current_page = min(max(current_page, 1), total_pages)
    st.session_state[page_key] = current_page

    start_idx = (current_page - 1) * page_size
    end_idx = min(start_idx + page_size, total_rows)
    page_df = table_df.iloc[start_idx:end_idx].copy()

    # Apply subtle SaaS table styling via Pandas Styler while keeping native sort/search/resize.
    id_col = "product_id" if is_product_level else "category"
    styled_page: pd.DataFrame | object = page_df
    if not page_df.empty:
        styler = page_df.style
        body_cols = [
            col for col in page_df.columns if col not in (id_col, "gross_margin_pct")
        ]
        if body_cols:
            styler = styler.set_properties(
                subset=body_cols,
                **{"color": "#666666"},
            )
        styler = styler.set_properties(
            subset=[id_col],
            **{"color": TASKATI_INDIGO},
        )
        if "gross_margin_pct" in page_df.columns:
            valid_margins = pd.to_numeric(table_df["gross_margin_pct"], errors="coerce").dropna()
            median_margin = float(valid_margins.median()) if not valid_margins.empty else 0.0

            def _margin_badge_style(val: object) -> str:
                if pd.isna(val):
                    return "color: #8A90A2;"
                num = float(val)
                if num < 10.0:
                    return "background-color: #FEF2F2; color: #B42318;"
                if num < median_margin:
                    return "background-color: #FFFBEB; color: #B45309;"
                return "background-color: #ECFDF3; color: #067647;"

            styler = styler.map(_margin_badge_style, subset=["gross_margin_pct"])
        styled_page = styler

    row_px = 46
    table_height = 42 + row_px * max(len(page_df), 1)

    export_df = table_df.copy()
    for col in ("net_revenue", "cost", "gross_profit", "gross_margin_pct", "revenue_share_pct"):
        if col in export_df.columns:
            export_df[col] = pd.to_numeric(export_df[col], errors="coerce").round(2)
    export_df = export_df.rename(
        columns={
            "category": "Category",
            "product_id": "Product ID",
            "product_name": "Product",
            "net_revenue": "Net Revenue (MAD)",
            "cost": "COGS (MAD)",
            "gross_profit": "Gross Profit (MAD)",
            "gross_margin_pct": "Gross Margin (%)",
            "revenue_share_pct": (
                "Category Share (%)" if is_product_level else "Revenue Share (%)"
            ),
            "quantity": "Units Sold",
            "order_count": "Orders",
        }
    )
    excel_csv_bytes = (
        "sep=;\r\n" + export_df.to_csv(index=False, sep=";", decimal=",")
    ).encode("utf-8-sig")
    export_slug = (
        str(selected_label).lower().replace(" ", "_") if is_product_level else "categories"
    )

    with st.container(border=True, key="atlas_card_drilldown_table", gap="small"):
        st.dataframe(
            styled_page,
            width="stretch",
            height=table_height,
            row_height=row_px,
            hide_index=True,
            column_config={k: v for k, v in column_config.items() if k in display_cols},
        )
        with st.container(
            key="atlas_drilldown_pagination",
            horizontal=True,
            wrap=False,
            horizontal_alignment="distribute",
            vertical_alignment="center",
            gap="small",
        ):
            st.download_button(
                label="Export CSV (Excel)",
                data=excel_csv_bytes,
                file_name=f"atlas_drilldown_{export_slug}.csv",
                mime="text/csv",
                key="atlas_drilldown_export_csv_btn",
                type="tertiary",
                icon=":material/download:",
                help="Downloads all rows formatted for Excel with separate columns and rounded decimals.",
            )
            if total_pages > 1:
                # Build compact page window with ellipsis when total_pages > 5.
                if total_pages <= 5:
                    page_items: list[int | None] = list(range(1, total_pages + 1))
                elif current_page <= 3:
                    page_items = [1, 2, 3, None, total_pages]
                elif current_page >= total_pages - 2:
                    page_items = [1, None, total_pages - 2, total_pages - 1, total_pages]
                else:
                    page_items = [
                        1,
                        None,
                        current_page - 1,
                        current_page,
                        current_page + 1,
                        None,
                        total_pages,
                    ]

                with st.container(
                    key="atlas_drilldown_page_controls",
                    horizontal=True,
                    wrap=False,
                    horizontal_alignment="right",
                    vertical_alignment="center",
                    gap="xxsmall",
                ):
                    st.button(
                        "Previous",
                        key="atlas_drilldown_prev_btn",
                        type="tertiary",
                        icon=":material/chevron_left:",
                        icon_position="left",
                        disabled=current_page <= 1,
                        on_click=st.session_state.__setitem__,
                        args=(page_key, current_page - 1),
                    )
                    for idx, item in enumerate(page_items):
                        if item is None:
                            st.markdown(
                                "<span class='atlas-pagination-ellipsis'>&hellip;</span>",
                                unsafe_allow_html=True,
                            )
                        else:
                            is_active = item == current_page
                            st.button(
                                str(item),
                                key=f"atlas_drilldown_page_btn_{idx}_{item}",
                                type="secondary" if is_active else "tertiary",
                                on_click=st.session_state.__setitem__,
                                args=(page_key, item),
                            )
                    st.button(
                        "Next",
                        key="atlas_drilldown_next_btn",
                        type="tertiary",
                        icon=":material/chevron_right:",
                        icon_position="right",
                        disabled=current_page >= total_pages,
                        on_click=st.session_state.__setitem__,
                        args=(page_key, current_page + 1),
                    )

    return drill_df


def compute_city_category_pivot(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Compute the ``store_city`` × ``category`` Net Revenue pivot matrix with totals.

    Delegates to ``retail_bi.analytics.olap.create_revenue_pivot()``.
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _PIVOT_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build city-category pivot: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        pivot = create_revenue_pivot(
            df,
            index="store_city",
            columns="category",
            values="net_revenue",
        )
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    return pivot, None


def build_city_category_heatmap_figure(pivot_df: pd.DataFrame) -> go.Figure:
    """Build a Plotly heatmap of Net Revenue by ``store_city`` and ``category``.

    Excludes the ``"Total"`` summary row/column from the color scale so grand
    totals never wash out individual cell differences.
    """
    row_labels_all = [str(idx) for idx in pivot_df.index]
    col_labels_all = [str(col) for col in pivot_df.columns]

    body_rows = [r for r in row_labels_all if r != "Total"]
    body_cols = [c for c in col_labels_all if c != "Total"]

    matrix = pivot_df.copy()
    matrix.index = row_labels_all
    matrix.columns = col_labels_all

    if not body_rows or not body_cols:
        body = matrix
        body_rows = list(body.index)
        body_cols = list(body.columns)
    else:
        # Sort cities (top-to-bottom) and categories (left-to-right) by Total descending.
        if "Total" in matrix.columns:
            body_rows = sorted(
                body_rows,
                key=lambda r: (-float(matrix.loc[r, "Total"]), r),
            )
        if "Total" in matrix.index:
            body_cols = sorted(
                body_cols,
                key=lambda c: (-float(matrix.loc["Total", c]), c),
            )
        body = matrix.loc[body_rows, body_cols]

    z_raw = body.to_numpy(dtype=float)
    max_val = float(np.nanmax(np.abs(z_raw))) if z_raw.size and np.isfinite(z_raw).any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE

    z_scaled = z_raw / scale
    z_min = float(np.nanmin(z_scaled)) if z_scaled.size and np.isfinite(z_scaled).any() else 0.0
    z_max = float(np.nanmax(z_scaled)) if z_scaled.size and np.isfinite(z_scaled).any() else 0.0
    z_span = z_max - z_min

    grand_total = (
        float(matrix.loc["Total", "Total"])
        if "Total" in matrix.index and "Total" in matrix.columns
        else float(np.nansum(z_raw))
    )

    customdata: list[list[list[str]]] = []
    annotations: list[dict[str, object]] = []
    for r_idx, city in enumerate(body_rows):
        row_total = (
            float(matrix.loc[city, "Total"])
            if "Total" in matrix.columns
            else float(np.nansum(z_raw[r_idx]))
        )
        row_meta: list[list[str]] = []
        for c_idx, cat in enumerate(body_cols):
            val = float(z_raw[r_idx, c_idx])
            scaled_val = float(z_scaled[r_idx, c_idx])
            col_total = (
                float(matrix.loc["Total", cat])
                if "Total" in matrix.index
                else float(np.nansum(z_raw[:, c_idx]))
            )
            share_total = _format_optional_pct(
                (val / grand_total) * 100.0 if grand_total > 0.0 else float("nan")
            )
            share_city = _format_optional_pct(
                (val / row_total) * 100.0 if row_total > 0.0 else float("nan")
            )
            share_cat = _format_optional_pct(
                (val / col_total) * 100.0 if col_total > 0.0 else float("nan")
            )
            row_meta.append([city, cat, _format_optional_mad(val), share_total, share_city, share_cat])

            label_text = (
                f"{scaled_val:,.0f}"
                if scale == 1.0
                else f"{scaled_val:,.1f}".rstrip("0").rstrip(".")
            )
            ratio = ((scaled_val - z_min) / z_span) if z_span > 0.0 else 0.0
            annotations.append(
                {
                    "x": cat,
                    "y": city,
                    "text": f"<b>{label_text}</b>",
                    "showarrow": False,
                    "font": {
                        "size": 12,
                        "color": "#FFFFFF" if ratio >= 0.45 else ATLAS_TEXT,
                        "family": _PLOT_FONT,
                    },
                }
            )
        customdata.append(row_meta)

    colorscale = [
        [0.0, "#F4F2FA"],
        [0.25, "#D9D0F2"],
        [0.6, "#9B59B6"],
        [1.0, "#5B50A3"],
    ]

    fig = go.Figure(
        data=go.Heatmap(
            z=z_scaled,
            x=body_cols,
            y=body_rows,
            colorscale=colorscale,
            xgap=4,
            ygap=4,
            showscale=True,
            colorbar={
                "title": {"text": unit_label, "font": {"size": 11, "color": ATLAS_MUTED}},
                "tickfont": {"size": 10, "color": ATLAS_MUTED},
                "thickness": 14,
                "len": 0.9,
                "outlinewidth": 0,
            },
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:11px;color:#737373;'>%{customdata[1]}</span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Net Revenue: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Share of Total: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Share of City: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Share of Category: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    chart_height = max(320, 145 + 54 * len(body_rows))
    fig.update_layout(
        title={
            "text": (
                f"<b>Revenue by Store City & Category ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Store branch city (store_city) × category • Totals in table below • Completed orders only"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=chart_height,
        margin={"l": 104, "r": 28, "t": 78, "b": 44},
        hoverlabel=_TASKATI_HOVERLABEL,
        annotations=annotations,
        xaxis={
            "title": None,
            "side": "bottom",
            "automargin": True,
            "showgrid": False,
            "zeroline": False,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "ticklabelstandoff": 10,
            "autorange": "reversed",
            "showgrid": False,
            "zeroline": False,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
    )
    return fig


def render_city_category_pivot_section(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the City × Category revenue heatmap and pivot totals table."""
    pivot_df, error_message = compute_city_category_pivot(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if pivot_df.empty:
        with st.container(border=True, key="atlas_card_pivot_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "the city × category revenue matrix. Adjust or reset the filters "
                "to view cross-category performance."
            )
        return pivot_df

    hm_df = pivot_df.copy()
    hm_df.index = [str(idx) for idx in hm_df.index]
    hm_df.columns = [str(col) for col in hm_df.columns]
    row_names = [r for r in hm_df.index if r != "Total"]
    col_names = [c for c in hm_df.columns if c != "Total"]
    if "Total" in hm_df.columns:
        row_names = sorted(row_names, key=lambda r: (-float(hm_df.loc[r, "Total"]), r))
    if "Total" in hm_df.index:
        col_names = sorted(col_names, key=lambda c: (-float(hm_df.loc["Total", c]), c))

    sub_hm = hm_df.loc[row_names, col_names]
    max_hm = float(pd.to_numeric(sub_hm.to_numpy().ravel(), errors="coerce").max()) if sub_hm.size else 0.0
    scale_h, unit_h, unit_short_h = _currency_scale(max_hm if np.isfinite(max_hm) else 0.0)
    grand_total = float(sub_hm.to_numpy(dtype=float).sum()) if sub_hm.size else 0.0

    matrix_h = []
    texts_h = []
    cards_h = []
    for r_name in row_names:
        row_vals, row_txts, row_cards = [], [], []
        row_sum = float(sub_hm.loc[r_name].sum())
        for c_name in col_names:
            raw_v = _safe_float(sub_hm.loc[r_name, c_name]) or 0.0
            scaled_v = raw_v / scale_h
            row_vals.append(scaled_v)
            row_txts.append(f"{scaled_v:,.1f}" if scale_h > 1 else f"{raw_v:,.0f}")
            col_sum = float(sub_hm[c_name].sum())
            city_share = (raw_v / row_sum * 100.0) if row_sum > 0 else 0.0
            cat_share = (raw_v / col_sum * 100.0) if col_sum > 0 else 0.0
            total_share = (raw_v / grand_total * 100.0) if grand_total > 0 else 0.0
            row_cards.append(
                {
                    "icon": "grid",
                    "header": f"{r_name} × {c_name}",
                    "badge": "Pivot Cell",
                    "badgeColor": TASKATI_INDIGO,
                    "label": "Net Revenue",
                    "value": f"{raw_v:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{city_share:.1f}%",
                    "pillTone": "accent",
                    "pillLabel": f"of {r_name}",
                    "rows": [
                        {"icon": "pin", "label": "City Total", "value": f"{row_sum:,.2f} {CURRENCY_CODE}"},
                        {"icon": "tag", "label": f"of {c_name}", "value": f"{cat_share:.2f}%"},
                        {
                            "symbol": "%",
                            "label": "Total Share",
                            "value": f"{total_share:.2f}%",
                            "barPct": _pct_clamped(total_share),
                            "barColor": "#9B59B6",
                            "spark": True,
                        },
                    ],
                }
            )
        matrix_h.append(row_vals)
        texts_h.append(row_txts)
        cards_h.append(row_cards)

    with st.container(border=True, key="atlas_card_pivot_heatmap"):
        render_rich_chart(
            {
                "type": "heatmap",
                "title": f"Revenue by Store City & Category ({unit_h})",
                "subtitle": "Store branch city (store_city) × category • Totals in table below • Completed orders only",
                "rows": row_names,
                "cols": col_names,
                "matrix": matrix_h,
                "texts": texts_h,
                "cards": cards_h,
                "unitShort": unit_short_h,
            },
            height=max(320, 120 + 54 * len(row_names)),
        )

    # Full pivot matrix WITH row totals, column totals, and grand total.
    table_df = pivot_df.copy()
    table_df.index = [str(idx) for idx in table_df.index]
    table_df.columns = [str(col) for col in table_df.columns]

    # Put cities in descending total order and keep "Total" row pinned last.
    body_rows = [r for r in table_df.index if r != "Total"]
    if "Total" in table_df.columns:
        body_rows = sorted(body_rows, key=lambda r: (-float(table_df.loc[r, "Total"]), r))
    ordered_rows = [*body_rows, "Total"] if "Total" in table_df.index else body_rows

    body_cols = [c for c in table_df.columns if c != "Total"]
    if "Total" in table_df.index:
        body_cols = sorted(body_cols, key=lambda c: (-float(table_df.loc["Total", c]), c))
    ordered_cols = [*body_cols, "Total"] if "Total" in table_df.columns else body_cols

    table_df = table_df.loc[ordered_rows, ordered_cols].reset_index()
    table_df = table_df.rename(columns={table_df.columns[0]: "store_city"})

    column_config: dict[str, object] = {
        "store_city": st.column_config.TextColumn("STORE CITY", alignment="left"),
    }
    for col in ordered_cols:
        column_config[col] = st.column_config.NumberColumn(
            col.upper(),
            format="%.2f MAD",
            alignment="center",
        )

    styled_pivot: pd.DataFrame | object = table_df
    if not table_df.empty:
        styler = table_df.style
        data_cols = [c for c in table_df.columns if c != "store_city"]
        if data_cols:
            styler = styler.set_properties(subset=data_cols, **{"color": "#666666"})
        styler = styler.set_properties(subset=["store_city"], **{"color": TASKATI_INDIGO})
        if "Total" in table_df.columns:
            styler = styler.set_properties(
                subset=["Total"],
                **{"background-color": "#F5F3FA", "color": "#1E2235"},
            )
        total_row_indices = table_df.index[table_df["store_city"] == "Total"].tolist()
        if total_row_indices:
            styler = styler.set_properties(
                subset=pd.IndexSlice[total_row_indices, :],
                **{"background-color": "#F5F3FA", "color": "#1E2235"},
            )
        styled_pivot = styler

    row_px = 46
    table_height = 42 + row_px * max(len(table_df), 1)

    export_df = table_df.copy()
    for col in ordered_cols:
        export_df[col] = pd.to_numeric(export_df[col], errors="coerce").round(2)
    export_df = export_df.rename(columns={"store_city": "Store City"})
    excel_csv_bytes = (
        "sep=;\r\n" + export_df.to_csv(index=False, sep=";", decimal=",")
    ).encode("utf-8-sig")

    with st.container(border=True, key="atlas_card_pivot_table", gap="small"):
        st.dataframe(
            styled_pivot,
            width="stretch",
            height=table_height,
            row_height=row_px,
            hide_index=True,
            column_config=column_config,
        )
        with st.container(
            key="atlas_pivot_table_footer",
            horizontal=True,
            wrap=False,
            horizontal_alignment="left",
            vertical_alignment="center",
        ):
            st.download_button(
                label="Export CSV (Excel)",
                data=excel_csv_bytes,
                file_name="atlas_city_category_pivot.csv",
                mime="text/csv",
                key="atlas_pivot_export_csv_btn",
                type="tertiary",
                icon=":material/download:",
                help="Downloads the city × category matrix with totals formatted for Excel.",
            )

    return pivot_df


def compute_customer_city_revenue(
    df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, str | None]:
    """Aggregate filtered Net Revenue by ``customer_city`` (residence city).

    Delegates to ``retail_bi.analytics.olap.rollup_data()`` strictly using
    ``customer_city`` (never ``store_city``).
    """
    if df is None or (df.empty and len(df.columns) == 0):
        return pd.DataFrame(), None

    missing_cols = [col for col in _CUSTOMER_CITY_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            pd.DataFrame(),
            f"Cannot build customer city chart: missing required column(s) {missing_cols}.",
        )

    if df.empty:
        return pd.DataFrame(), None

    try:
        city_df = rollup_data(df, level=["customer_city"], metric="net_revenue", aggfunc="sum")
        if "gross_profit" in df.columns:
            gp_df = rollup_data(df, level=["customer_city"], metric="gross_profit", aggfunc="sum")
            city_df = city_df.merge(gp_df, on="customer_city", how="left")
        if "order_id" in df.columns:
            orders_df = (
                rollup_data(df, level=["customer_city"], metric="order_id", aggfunc="nunique")
                .rename(columns={"order_id": "order_count"})
            )
            city_df = city_df.merge(orders_df, on="customer_city", how="left")
        if "customer_id" in df.columns:
            cust_df = (
                rollup_data(df, level=["customer_city"], metric="customer_id", aggfunc="nunique")
                .rename(columns={"customer_id": "active_customers"})
            )
            city_df = city_df.merge(cust_df, on="customer_city", how="left")
    except (SchemaValidationError, InvalidFilterError) as exc:
        return pd.DataFrame(), str(exc)

    if city_df.empty:
        return city_df, None

    ordered = city_df.sort_values(
        by=["net_revenue", "customer_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    total_rev = float(ordered["net_revenue"].sum())
    ordered["revenue_share_pct"] = (
        (ordered["net_revenue"].astype(float) / total_rev) * 100.0
        if total_rev > 0.0
        else float("nan")
    )

    if "gross_profit" in ordered.columns:
        ordered["gross_margin_pct"] = pd.Series(
            [
                safe_divide(gp, rev, scale=100.0)
                for gp, rev in zip(
                    pd.to_numeric(ordered["gross_profit"], errors="coerce"),
                    pd.to_numeric(ordered["net_revenue"], errors="coerce"),
                    strict=True,
                )
            ],
            index=ordered.index,
            dtype="float64",
        )

    return ordered, None


def build_customer_city_figure(city_df: pd.DataFrame) -> go.Figure:
    """Build a sorted Plotly bar chart of Net Revenue by customer residence city."""
    ordered = city_df.sort_values(
        by=["net_revenue", "customer_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)

    cities = ordered["customer_city"].astype(str).tolist()
    colors = [
        _REGION_COLOR_MAP.get(city.strip().casefold(), TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
        for idx, city in enumerate(cities)
    ]

    share_labels = (
        [_format_optional_pct(v) for v in ordered["revenue_share_pct"]]
        if "revenue_share_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    profit_labels = (
        [_format_optional_mad(v) for v in ordered["gross_profit"]]
        if "gross_profit" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    margin_labels = (
        [_format_optional_pct(v) for v in ordered["gross_margin_pct"]]
        if "gross_margin_pct" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    order_labels = (
        [_format_optional_count(v) for v in ordered["order_count"]]
        if "order_count" in ordered.columns
        else ["N/A"] * len(ordered)
    )
    cust_labels = (
        [_format_optional_count(v) for v in ordered["active_customers"]]
        if "active_customers" in ordered.columns
        else ["N/A"] * len(ordered)
    )

    customdata = list(
        zip(
            cities,
            share_labels,
            profit_labels,
            margin_labels,
            order_labels,
            cust_labels,
            strict=True,
        )
    )

    numeric_rev = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_val = float(numeric_rev.abs().max()) if numeric_rev.notna().any() else 0.0
    if max_val >= 1_000_000:
        scale = 1_000_000.0
        unit_label = f"Millions {CURRENCY_CODE}"
        tick_format = ",.1~f"
    elif max_val >= 1_000:
        scale = 1_000.0
        unit_label = f"Thousands {CURRENCY_CODE}"
        tick_format = ",.1~f"
    else:
        scale = 1.0
        unit_label = CURRENCY_CODE
        tick_format = ",.0f"

    fig = go.Figure(
        data=go.Bar(
            x=cities,
            y=numeric_rev / scale,
            marker={"color": colors, "cornerradius": 8, "line": {"width": 0}},
            text=[
                ""
                if pd.isna(v)
                else (
                    f"{float(v) / scale:,.0f}"
                    if scale == 1.0
                    else f"{float(v) / scale:,.1f}".rstrip("0").rstrip(".")
                )
                for v in numeric_rev
            ],
            textposition="outside",
            textfont={"size": 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:11px;color:#737373;'>Customer residence city</span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Active Customers: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[5]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Revenue Share: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Profit: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Gross Margin: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[3]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Orders: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[4]}</b></span>"
                "<extra></extra>"
            ),
        )
    )

    fig.update_layout(
        title={
            "text": (
                f"<b>Revenue by Customer Residence City ({unit_label})</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Customer residence (customer_city), not store branch location • Sorted highest to lowest"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 17, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=400,
        margin={"l": 48, "r": 24, "t": 78, "b": 48},
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        xaxis={
            "title": None,
            "automargin": True,
            "categoryorder": "array",
            "categoryarray": cities,
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "tickformat": tick_format,
            "ticklabelstandoff": 10,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
    )
    return fig


def render_customer_city_chart(df: pd.DataFrame | None) -> pd.DataFrame:
    """Render the interactive Revenue by Customer Residence City bar chart."""
    city_df, error_message = compute_customer_city_revenue(df)
    if error_message:
        st.error(error_message)
        return pd.DataFrame()

    if city_df.empty:
        with st.container(border=True, key="atlas_card_customer_city_empty"):
            st.info(
                "No sales data available for the selected filters to display "
                "revenue by customer residence city. Adjust or reset the filters "
                "to view customer geography."
            )
        return city_df

    ordered = city_df.sort_values(
        by=["net_revenue", "customer_city"],
        ascending=[False, True],
        na_position="last",
    ).reset_index(drop=True)
    num_cc = pd.to_numeric(ordered["net_revenue"], errors="coerce")
    max_cc = float(num_cc.abs().max()) if num_cc.notna().any() else 0.0
    scale_cc, unit_cc, _ = _currency_scale(max_cc)

    items = []
    for idx, row in ordered.iterrows():
        city = str(row["customer_city"])
        color = _REGION_COLOR_MAP.get(city.strip().casefold(), TASKATI_PALETTE[idx % len(TASKATI_PALETTE)])
        val = _safe_float(row.get("net_revenue"))
        share_v = _safe_float(row.get("revenue_share_pct")) if "revenue_share_pct" in ordered.columns else None
        margin_v = _safe_float(row.get("gross_margin_pct")) if "gross_margin_pct" in ordered.columns else None
        items.append(
            {
                "label": city,
                "y": None if val is None else val / scale_cc,
                "color": color,
                "text": _fmt_scaled_bar(val, scale_cc),
                "card": {
                    "icon": "pin",
                    "header": city,
                    "badge": "Residence",
                    "badgeColor": color,
                    "label": "Customer City Revenue",
                    "value": "N/A" if val is None else f"{val:,.2f}",
                    "unit": CURRENCY_CODE,
                    "pill": f"{share_v:.2f}%" if share_v is not None else "N/A",
                    "pillTone": "accent",
                    "pillLabel": "Revenue Share",
                    "rows": [
                        {"icon": "wallet", "label": "Gross Profit", "value": _format_optional_mad(row.get("gross_profit")) if "gross_profit" in ordered.columns else "N/A"},
                        {"icon": "users", "label": "Customers", "value": _format_optional_count(row.get("active_customers")) if "active_customers" in ordered.columns else "N/A"},
                        {"icon": "cart", "label": "Orders", "value": _format_optional_count(row.get("order_count")) if "order_count" in ordered.columns else "N/A"},
                        {
                            "symbol": "%",
                            "label": "Gross Margin",
                            "value": _format_optional_pct(margin_v),
                            "barPct": _pct_clamped(margin_v),
                            "barColor": color,
                            "spark": True,
                        },
                    ],
                },
            }
        )

    spec = {
        "type": "vbar",
        "title": f"Revenue by Customer Residence City ({unit_cc})",
        "subtitle": "Where customers live (customer_city) • Sorted highest to lowest • Completed orders only",
        "items": items,
    }
    with st.container(border=True, key="atlas_card_customer_city"):
        render_rich_chart(spec, height=390)

    return city_df
