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
    accent: str = "navy"  # "navy" or "blue"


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
        ),
        KPICard(
            label="Gross Profit (MAD)",
            value=format_mad(kpis.get("gross_profit"), currency=currency),
            subtitle=profit_note,
            accent="navy",
        ),
        KPICard(
            label="Gross Margin (%)",
            value=format_percent(gross_margin),
            subtitle=margin_note,
            accent="blue",
        ),
        KPICard(
            label="Total Orders",
            value=format_count(kpis.get("order_count")),
            subtitle=orders_note,
            accent="blue",
        ),
        KPICard(
            label="Average Order Value (MAD)",
            value=format_mad(avg_order_value, currency=currency),
            subtitle=aov_note,
            accent="navy",
        ),
        KPICard(
            label="Units Sold",
            value=format_count(kpis.get("units_sold")),
            subtitle=units_note,
            accent="blue",
        ),
    ]


def render_kpi_cards(
    cards: Sequence[KPICard],
    *,
    section_title: str | None = None,
) -> None:
    """Render a responsive grid of KPI summary cards styled for Atlas Retail BI."""
    cards_markup = []
    for card in cards:
        accent_class = (
            "atlas-kpi-card--blue" if card.accent == "blue" else "atlas-kpi-card--navy"
        )
        cards_markup.append(
            f'<div class="atlas-kpi-card {accent_class}">'
            f'<span class="atlas-kpi-label">{escape(card.label)}</span>'
            f'<span class="atlas-kpi-value">{escape(card.value)}</span>'
            f'<span class="atlas-kpi-subtitle">{escape(card.subtitle)}</span>'
            "</div>"
        )

    header_html = (
        f'<p class="atlas-section-heading">{escape(section_title)}</p>'
        if section_title
        else ""
    )

    st.markdown(
        f"""
        <div class="atlas-kpi-section">
            {header_html}
            <div class="atlas-kpi-grid">
                {"".join(cards_markup)}
            </div>
        </div>
        """,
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
    render_kpi_cards(cards, section_title="Key Performance Indicators")

    if is_empty:
        st.info(
            "No completed sales records match the active global filters. "
            "Adjust the filters or reset them to view full-dataset KPIs."
        )

    return kpis
