"""Reusable KPI formatting and card components for Atlas Retail BI.

Reuses ``retail_bi.analytics.kpis.calculate_all_kpis()`` directly so all
business metric definitions stay in the analytics package with zero duplication.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from typing import Any

import pandas as pd
import streamlit as st

from retail_bi.analytics.exceptions import SchemaValidationError
from retail_bi.analytics.kpis import calculate_all_kpis
from retail_bi.analytics.models import CURRENCY_CODE, KPI_REQUIRED_COLUMNS


@dataclass(frozen=True)
class KPICard:
    """Presentation model for a single BI KPI summary card."""

    label: str
    value: str
    subtitle: str
    accent: str = "navy"  # kept for backward compatibility
    variant: str = "bars"  # "bars", "icon_spark", "icon_sand", "icon_sage", "featured"
    icon: str = "bag"  # "users", "bag", "orders", "percent", "box"


def format_mad(value: float | int | None, currency: str = CURRENCY_CODE) -> str:
    """Format a monetary amount in Moroccan Dirhams (MAD), or ``N/A`` when undefined."""
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):,.2f} {currency}"


def format_percent(value: float | int | None, decimals: int = 2) -> str:
    """Format a percentage value with fixed decimal precision, or ``N/A`` when undefined."""
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):.{decimals}f}%"


def format_count(value: int | float | None) -> str:
    """Format an integer count with thousands separators, or ``N/A`` when undefined."""
    if value is None or pd.isna(value):
        return "N/A"
    return f"{int(value):,}"


def compute_kpis_from_frame(
    df: pd.DataFrame | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Safely compute snapshot KPIs from the shared filtered DataFrame.

    Delegates all calculations to ``retail_bi.analytics.kpis.calculate_all_kpis()``.

    Returns:
        Tuple ``(kpis_dict, error_message)``. When ``df`` is ``None`` or a
        schema-less empty fallback DataFrame (e.g. warehouse unavailable),
        returns a safe zero/``None`` KPI dictionary with no crash.
    """
    if df is None:
        return (
            {
                "net_revenue": 0.0,
                "cogs": 0.0,
                "gross_profit": 0.0,
                "gross_margin": None,
                "order_count": 0,
                "average_order_value": None,
                "units_sold": 0,
                "active_customers": 0,
                "repeat_purchase_rate": None,
                "currency": CURRENCY_CODE,
            },
            None,
        )

    if df.empty and len(df.columns) == 0:
        # Handle fallback empty DataFrame created before warehouse data is available.
        return (
            {
                "net_revenue": 0.0,
                "cogs": 0.0,
                "gross_profit": 0.0,
                "gross_margin": None,
                "order_count": 0,
                "average_order_value": None,
                "units_sold": 0,
                "active_customers": 0,
                "repeat_purchase_rate": None,
                "currency": CURRENCY_CODE,
            },
            None,
        )

    missing_cols = [col for col in KPI_REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return (
            None,
            f"Cannot compute KPIs: missing required column(s) {missing_cols}.",
        )

    try:
        return calculate_all_kpis(df), None
    except SchemaValidationError as exc:
        return None, str(exc)


def build_executive_kpi_cards(
    kpis: dict[str, Any],
    *,
    is_empty: bool = False,
) -> list[KPICard]:
    """Build the six Executive Overview KPI cards from a ``calculate_all_kpis()`` dict."""
    currency = str(kpis.get("currency", CURRENCY_CODE))
    gross_margin = kpis.get("gross_margin")
    avg_order_value = kpis.get("average_order_value")

    margin_note = (
        "No net revenue in selection"
        if gross_margin is None
        else "Gross profit / net revenue"
    )
    aov_note = (
        "No orders in selection"
        if avg_order_value is None
        else "Net revenue / distinct orders"
    )
    revenue_note = "No matching records" if is_empty else "Total net sales revenue"
    profit_note = "No matching records" if is_empty else "Net revenue minus COGS"
    orders_note = "No matching records" if is_empty else "Distinct completed orders"
    units_note = "No matching records" if is_empty else "Total quantity sold"

    return [
        KPICard(
            label="Total Revenue (MAD)",
            value=format_mad(kpis.get("net_revenue"), currency=currency),
            subtitle=revenue_note,
            accent="navy",
            variant="bars",
        ),
        KPICard(
            label="Gross Profit (MAD)",
            value=format_mad(kpis.get("gross_profit"), currency=currency),
            subtitle=profit_note,
            accent="navy",
            variant="featured",
        ),
        KPICard(
            label="Gross Margin (%)",
            value=format_percent(gross_margin),
            subtitle=margin_note,
            accent="blue",
            variant="icon_spark",
            icon="percent",
        ),
        KPICard(
            label="Total Orders",
            value=format_count(kpis.get("order_count")),
            subtitle=orders_note,
            accent="blue",
            variant="icon_sage",
            icon="orders",
        ),
        KPICard(
            label="Average Order Value (MAD)",
            value=format_mad(avg_order_value, currency=currency),
            subtitle=aov_note,
            accent="navy",
            variant="icon_sand",
            icon="bag",
        ),
        KPICard(
            label="Units Sold",
            value=format_count(kpis.get("units_sold")),
            subtitle=units_note,
            accent="blue",
            variant="bars",
        ),
    ]


def _icon_svg(icon: str, color: str) -> str:
    """Return a clean outline SVG icon for circular KPI badges."""
    paths = {
        "orders": (
            '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>'
            '<circle cx="9" cy="7" r="4"/>'
            '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/>'
            '<path d="M16 3.13a4 4 0 0 1 0 7.75"/>'
        ),
        "bag": (
            '<path d="M12 2c2 0 3 1.5 3 2.5L13.5 7h-3L9 4.5C9 3.5 10 2 12 2Z"/>'
            '<path d="M10.5 7C7.5 8.5 5 12 5 15.5 5 19.5 8 22 12 22s7-2.5 7-6.5C19 12 16.5 8.5 13.5 7Z"/>'
            '<path d="M12 11.5v6"/><path d="M14 13.2a2 2 0 0 0-2-1.2c-1.1 0-2 .6-2 1.5s.9 1.3 2 1.5 2 .6 2 1.5-.9 1.5-2 1.5a2 2 0 0 1-2-1.2"/>'
        ),
        "percent": (
            '<circle cx="9" cy="9" r="2.2"/>'
            '<circle cx="15" cy="15" r="2.2"/>'
            '<path d="M16.5 7.5 7.5 16.5"/>'
        ),
        "box": (
            '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>'
            '<path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>'
        ),
    }
    body = paths.get(icon, paths["bag"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def _mini_bars_svg() -> str:
    """Decorative rounded vertical bar glyph in Taskati indigo/orchid tones."""
    return (
        '<svg class="atlas-kpi-bars" xmlns="http://www.w3.org/2000/svg" '
        'width="54" height="44" viewBox="0 0 54 44" aria-hidden="true">'
        '<rect x="2" y="2" width="6" height="40" rx="3" fill="#F1EFFA"/>'
        '<rect x="2" y="13" width="6" height="29" rx="3" fill="#5B50A3"/>'
        '<rect x="13" y="2" width="6" height="40" rx="3" fill="#F1EFFA"/>'
        '<rect x="13" y="24" width="6" height="18" rx="3" fill="#6B8AFD"/>'
        '<rect x="24" y="2" width="6" height="40" rx="3" fill="#F1EFFA"/>'
        '<rect x="24" y="16" width="6" height="26" rx="3" fill="#9B59B6"/>'
        '<rect x="35" y="2" width="6" height="40" rx="3" fill="#F1EFFA"/>'
        '<rect x="35" y="8" width="6" height="34" rx="3" fill="#F06292"/>'
        '<rect x="46" y="2" width="6" height="40" rx="3" fill="#F1EFFA"/>'
        '<rect x="46" y="30" width="6" height="12" rx="3" fill="#5B50A3"/>'
        '</svg>'
    )


def _spark_svg(gradient_id: str, start_color: str, mid_color: str, path_d: str, stroke_w: str = "3") -> str:
    """Decorative smooth fading line glyph matching the reference KPI cards."""
    return (
        f'<svg class="atlas-kpi-spark" xmlns="http://www.w3.org/2000/svg" '
        f'width="72" height="44" viewBox="0 0 72 44" fill="none" aria-hidden="true">'
        f'<defs><linearGradient id="{gradient_id}" x1="0" y1="0" x2="72" y2="0" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0%" stop-color="{start_color}" stop-opacity="0.95"/>'
        f'<stop offset="70%" stop-color="{mid_color}" stop-opacity="0.55"/>'
        f'<stop offset="100%" stop-color="{mid_color}" stop-opacity="0.08"/>'
        f'</linearGradient></defs>'
        f'<path d="{path_d}" stroke="url(#{gradient_id})" stroke-width="{stroke_w}" '
        f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )


def render_kpi_cards(
    cards: Sequence[KPICard],
    *,
    section_title: str | None = None,
) -> None:
    """Render a responsive grid of white KPI summary cards with colorful icon accents."""
    icon_styles: dict[str, tuple[str, str, str]] = {
        "orders": ("#5B50A3", "#F4F2FA", "#DDD6F3"),
        "bag": ("#D97706", "#FFFBEB", "#FDE68A"),
        "percent": ("#E11D48", "#FFF1F2", "#FECDD3"),
        "box": ("#4F6EF7", "#EEF2FF", "#C7D2FE"),
    }

    cards_markup = []
    for idx, card in enumerate(cards):
        left_badge = ""
        right_visual = ""

        if card.variant == "bars":
            right_visual = _mini_bars_svg()
        elif card.variant == "featured":
            left_badge = (
                '<div class="atlas-kpi-badge" style="background:#ECFDF3;border-color:#ABEFC6;">'
                '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24" '
                'fill="none" stroke="#067647" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" '
                'aria-hidden="true"><path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/></svg>'
                '</div>'
            )
            right_visual = _spark_svg(
                f"atlas-spark-feat-{idx}",
                "#067647",
                "#34D399",
                "M4 38 C12 6, 20 8, 28 24 C35 38, 42 36, 48 16 C51 8, 56 8, 69 8",
                stroke_w="2.6",
            )
        elif card.variant == "icon_spark":
            stroke, bg, border = icon_styles.get(card.icon, icon_styles["bag"])
            left_badge = (
                f'<div class="atlas-kpi-badge" style="background:{bg};border-color:{border};">'
                f'{_icon_svg(card.icon, stroke)}</div>'
            )
            right_visual = _spark_svg(
                f"atlas-spark-light-{idx}",
                "#F06292",
                "#9B59B6",
                "M4 34 C14 34, 20 34, 25 22 C30 10, 36 6, 44 13 C50 18, 58 20, 68 20",
                stroke_w="2.4",
            )
        elif card.variant in ("icon_sand", "icon_sage"):
            stroke, bg, border = icon_styles.get(card.icon, icon_styles["bag"])
            left_badge = (
                f'<div class="atlas-kpi-badge" style="background:{bg};border-color:{border};">'
                f'{_icon_svg(card.icon, stroke)}</div>'
            )

        cards_markup.append(
            f'<div class="atlas-kpi-card">'
            f'{left_badge}'
            f'<div class="atlas-kpi-body">'
            f'<span class="atlas-kpi-label">{escape(card.label)}</span>'
            f'<span class="atlas-kpi-value">{escape(card.value)}</span>'
            f'<span class="atlas-kpi-subtitle">{escape(card.subtitle)}</span>'
            f'</div>'
            f'{right_visual}'
            f'</div>'
        )

    header_html = (
        f'<p class="atlas-section-heading">{escape(section_title)}</p>'
        if section_title
        else ""
    )

    st.markdown(
        f'<div class="atlas-kpi-section">{header_html}'
        f'<div class="atlas-kpi-grid">{"".join(cards_markup)}</div></div>',
        unsafe_allow_html=True,
    )


def render_executive_kpis(df: pd.DataFrame | None) -> dict[str, Any] | None:
    """Compute and render the six Executive Overview KPI cards from ``df``."""
    kpis, error_message = compute_kpis_from_frame(df)
    if error_message:
        st.error(error_message)
        return None

    assert kpis is not None
    is_empty = df is None or df.empty
    cards = build_executive_kpi_cards(kpis, is_empty=is_empty)
    render_kpi_cards(cards)

    if is_empty:
        st.info(
            "No completed sales records match the active global filters. "
            "Adjust the filters or reset them to view full-dataset KPIs."
        )

    return kpis
