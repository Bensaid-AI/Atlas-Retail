"""Shared global sidebar filters and filtering helpers for Atlas Retail BI.

Reuses ``retail_bi.analytics.load_analytical_data()`` and
``retail_bi.analytics.apply_filters()`` so the dashboard shares the exact same
star-schema join and non-mutating filtering rules as the analytics package.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from dashboard.utils.database import (
    DEFAULT_WAREHOUSE_DIR,
    get_database_path,
    load_dimensions,
)
from retail_bi.analytics import apply_filters, load_analytical_data
from retail_bi.analytics.exceptions import DataAccessError, InvalidFilterError

# Widget session-state keys
KEY_START_DATE = "atlas_filter_start_date"
KEY_END_DATE = "atlas_filter_end_date"
KEY_STORE_CITIES = "atlas_filter_store_cities"
KEY_CATEGORIES = "atlas_filter_categories"
KEY_CUSTOMER_SEGMENTS = "atlas_filter_customer_segments"

# Shared state keys exposed to all dashboard pages
STATE_FILTERED_DF = "filtered_df"
STATE_RAW_ROW_COUNT = "raw_row_count"
STATE_FILTERED_ROW_COUNT = "filtered_row_count"
STATE_ACTIVE_FILTERS = "active_filters"
STATE_DATE_BOUNDS = "date_bounds"


def _file_signature(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


@st.cache_data(show_spinner=False)
def _load_analytical_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
) -> pd.DataFrame:
    """Cache the joined analytical dataset keyed by DuckDB snapshot signature."""
    del mtime_ns, size_bytes  # Used solely to invalidate cache when snapshot updates.
    return load_analytical_data(db_path=Path(resolved_path))


def load_dashboard_data(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> tuple[pd.DataFrame, dict[str, list[str]], tuple[date | None, date | None]]:
    """Load the analytical dataset and real filter options from the warehouse.

    Options are read from the actual dimension tables:
    - ``store_city`` from ``dim_store.city`` (not ``dim_customer.city``)
    - ``category`` from ``dim_product.category``
    - ``customer_segment`` from ``dim_customer.segment``

    Returns:
        Tuple of ``(analytical_df, options_dict, (min_date, max_date))``.
    """
    resolved = get_database_path(warehouse_dir=warehouse_dir)
    resolved_str, mtime_ns, size_bytes = _file_signature(resolved)

    analytical_df = _load_analytical_cached(resolved_str, mtime_ns, size_bytes)
    dimensions = load_dimensions(db_path=resolved)

    store_cities = sorted(
        dimensions["dim_store"]["city"].dropna().astype(str).unique().tolist()
    )
    categories = sorted(
        dimensions["dim_product"]["category"].dropna().astype(str).unique().tolist()
    )
    customer_segments = sorted(
        dimensions["dim_customer"]["segment"].dropna().astype(str).unique().tolist()
    )

    min_date: date | None = None
    max_date: date | None = None
    if "date" in analytical_df.columns and not analytical_df.empty:
        valid_dates = pd.to_datetime(analytical_df["date"], errors="coerce").dropna()
        if not valid_dates.empty:
            min_date = valid_dates.min().date()
            max_date = valid_dates.max().date()

    options = {
        "store_cities": store_cities,
        "categories": categories,
        "customer_segments": customer_segments,
    }
    return analytical_df, options, (min_date, max_date)


def filter_analytical_data(
    df: pd.DataFrame,
    *,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    store_cities: Sequence[str] | None = None,
    categories: Sequence[str] | None = None,
    customer_segments: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Apply all four global filters to the analytical DataFrame without mutation.

    Empty selections (``None`` or ``[]``) mean "All" (no restriction for that filter).
    Reuses ``retail_bi.analytics.apply_filters()`` for consistent column handling,
    date normalization, case-insensitive matching, and safe empty-result handling.
    """
    city_filter = list(store_cities) if store_cities else None
    category_filter = list(categories) if categories else None
    segment_filter = list(customer_segments) if customer_segments else None

    return apply_filters(
        df,
        start_date=start_date,
        end_date=end_date,
        store_city=city_filter,
        category=category_filter,
        customer_segment=segment_filter,
    )


def _initialize_filter_state(min_date: date | None, max_date: date | None) -> None:
    """Initialize sidebar filter session-state keys on first load."""
    if min_date is not None:
        st.session_state.setdefault(KEY_START_DATE, min_date)
    if max_date is not None:
        st.session_state.setdefault(KEY_END_DATE, max_date)
    st.session_state.setdefault(KEY_STORE_CITIES, [])
    st.session_state.setdefault(KEY_CATEGORIES, [])
    st.session_state.setdefault(KEY_CUSTOMER_SEGMENTS, [])


def reset_filter_state(min_date: date | None, max_date: date | None) -> None:
    """Reset all global filter widget states to full-dataset defaults."""
    if min_date is not None:
        st.session_state[KEY_START_DATE] = min_date
    elif KEY_START_DATE in st.session_state:
        del st.session_state[KEY_START_DATE]

    if max_date is not None:
        st.session_state[KEY_END_DATE] = max_date
    elif KEY_END_DATE in st.session_state:
        del st.session_state[KEY_END_DATE]

    st.session_state[KEY_STORE_CITIES] = []
    st.session_state[KEY_CATEGORIES] = []
    st.session_state[KEY_CUSTOMER_SEGMENTS] = []


def render_global_filters(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame | None:
    """Render shared sidebar filters, apply them, and publish results to session_state.

    Populates:
    - ``st.session_state["filtered_df"]``
    - ``st.session_state["raw_row_count"]``
    - ``st.session_state["filtered_row_count"]``
    - ``st.session_state["active_filters"]``
    - ``st.session_state["date_bounds"]``
    """
    try:
        analytical_df, options, (min_date, max_date) = load_dashboard_data(
            warehouse_dir=warehouse_dir
        )
    except DataAccessError as exc:
        st.sidebar.markdown(
            '<p class="atlas-sidebar-section-label">Global Filters</p>',
            unsafe_allow_html=True,
        )
        st.sidebar.error(f"Warehouse unavailable: {exc}")
        st.session_state[STATE_FILTERED_DF] = pd.DataFrame()
        st.session_state[STATE_RAW_ROW_COUNT] = 0
        st.session_state[STATE_FILTERED_ROW_COUNT] = 0
        st.session_state[STATE_DATE_BOUNDS] = (None, None)
        st.session_state[STATE_ACTIVE_FILTERS] = {
            "start_date": None,
            "end_date": None,
            "store_cities": [],
            "categories": [],
            "customer_segments": [],
            "is_valid_range": False,
            "validation_error": str(exc),
        }
        return None

    _initialize_filter_state(min_date, max_date)
    st.session_state[STATE_DATE_BOUNDS] = (min_date, max_date)

    st.sidebar.markdown(
        '<div class="atlas-sidebar-divider"></div>'
        '<p class="atlas-sidebar-section-label">Global Filters</p>',
        unsafe_allow_html=True,
    )

    # Filter 1: Date Range (intentionally unclamped so empty-range queries work gracefully)
    st.sidebar.markdown(
        '<p class="atlas-filter-group-label">Date Range</p>',
        unsafe_allow_html=True,
    )
    start_date: date | None = st.sidebar.date_input(
        "Start date",
        key=KEY_START_DATE,
        format="YYYY-MM-DD",
        help="Inclusive lower bound based on transaction date.",
    )
    end_date: date | None = st.sidebar.date_input(
        "End date",
        key=KEY_END_DATE,
        format="YYYY-MM-DD",
        help="Inclusive upper bound based on transaction date.",
    )

    if min_date is not None and max_date is not None:
        st.sidebar.markdown(
            f'<p class="atlas-filter-hint">Available: {min_date.isoformat()} to {max_date.isoformat()}</p>',
            unsafe_allow_html=True,
        )

    # Filter 2: Store City (strictly dim_store.city -> store_city)
    selected_cities: list[str] = st.sidebar.multiselect(
        "Store City",
        options=options["store_cities"],
        placeholder="All store cities",
        key=KEY_STORE_CITIES,
        help="Filters by the store branch city (store_city), not the customer city.",
    )

    # Filter 3: Product Category (dim_product.category -> category)
    selected_categories: list[str] = st.sidebar.multiselect(
        "Product Category",
        options=options["categories"],
        placeholder="All categories",
        key=KEY_CATEGORIES,
    )

    # Filter 4: Customer Segment (dim_customer.segment -> customer_segment)
    selected_segments: list[str] = st.sidebar.multiselect(
        "Customer Segment",
        options=options["customer_segments"],
        placeholder="All segments",
        key=KEY_CUSTOMER_SEGMENTS,
    )

    # Reset Filters button (callback updates widget keys before next rerun)
    st.sidebar.button(
        "Reset Filters",
        key="atlas_reset_filters_btn",
        on_click=reset_filter_state,
        args=(min_date, max_date),
        width="stretch",
        icon=":material/restart_alt:",
    )

    # Apply filters & validate date range
    is_valid_range = True
    validation_error: str | None = None
    if start_date is not None and end_date is not None and start_date > end_date:
        is_valid_range = False
        validation_error = (
            f"Start date ({start_date.isoformat()}) cannot be after "
            f"end date ({end_date.isoformat()})."
        )
        st.sidebar.error(validation_error)
        filtered_df = analytical_df.iloc[0:0].copy()
    else:
        try:
            filtered_df = filter_analytical_data(
                analytical_df,
                start_date=start_date,
                end_date=end_date,
                store_cities=selected_cities,
                categories=selected_categories,
                customer_segments=selected_segments,
            )
        except InvalidFilterError as exc:
            is_valid_range = False
            validation_error = str(exc)
            st.sidebar.error(validation_error)
            filtered_df = analytical_df.iloc[0:0].copy()

    st.session_state[STATE_FILTERED_DF] = filtered_df
    st.session_state[STATE_RAW_ROW_COUNT] = int(len(analytical_df))
    st.session_state[STATE_FILTERED_ROW_COUNT] = int(len(filtered_df))
    st.session_state[STATE_ACTIVE_FILTERS] = {
        "start_date": start_date,
        "end_date": end_date,
        "store_cities": list(selected_cities),
        "categories": list(selected_categories),
        "customer_segments": list(selected_segments),
        "is_valid_range": is_valid_range,
        "validation_error": validation_error,
    }
    return filtered_df


def _format_selection(values: Sequence[str], default_label: str = "All") -> str:
    return ", ".join(values) if values else default_label


def render_filter_status() -> None:
    """Render the temporary filter validation panel from shared session state."""
    active: dict[str, Any] | None = st.session_state.get(STATE_ACTIVE_FILTERS)
    if not active:
        st.info("Global filters are not initialized yet.")
        return

    raw_count = int(st.session_state.get(STATE_RAW_ROW_COUNT, 0))
    filtered_count = int(st.session_state.get(STATE_FILTERED_ROW_COUNT, 0))

    start_val = active.get("start_date")
    end_val = active.get("end_date")
    start_str = start_val.isoformat() if hasattr(start_val, "isoformat") else str(start_val or "All")
    end_str = end_val.isoformat() if hasattr(end_val, "isoformat") else str(end_val or "All")
    date_range_str = f"{start_str} to {end_str}"

    cities_str = _format_selection(active.get("store_cities", []))
    categories_str = _format_selection(active.get("categories", []))
    segments_str = _format_selection(active.get("customer_segments", []))

    notice_html = ""
    if not active.get("is_valid_range", True):
        err_msg = escape(str(active.get("validation_error") or "Invalid filter range."))
        notice_html = (
            f'<div class="atlas-filter-notice atlas-filter-notice--error">{err_msg}</div>'
        )
    elif filtered_count == 0:
        notice_html = (
            '<div class="atlas-filter-notice">'
            "No records match the currently selected filters. "
            "Adjust the filters or click Reset Filters to restore the full dataset."
            "</div>"
        )

    st.markdown(
        f"""
        <div class="atlas-filter-status-card">
            <div class="atlas-filter-status-header">
                <span class="atlas-filter-status-tag">Temporary Filter Validation</span>
                <span class="atlas-filter-status-title">Active Global Filter State</span>
            </div>
            <div class="atlas-filter-status-grid">
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Date Range</span>
                    <span class="atlas-filter-status-val">{escape(date_range_str)}</span>
                </div>
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Store Cities (store_city)</span>
                    <span class="atlas-filter-status-val">{escape(cities_str)}</span>
                </div>
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Product Categories</span>
                    <span class="atlas-filter-status-val">{escape(categories_str)}</span>
                </div>
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Customer Segments</span>
                    <span class="atlas-filter-status-val">{escape(segments_str)}</span>
                </div>
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Records Before Filtering</span>
                    <span class="atlas-filter-status-val atlas-mono">{raw_count:,}</span>
                </div>
                <div class="atlas-filter-status-item">
                    <span class="atlas-filter-status-key">Records After Filtering</span>
                    <span class="atlas-filter-status-val atlas-mono">{filtered_count:,}</span>
                </div>
            </div>
            {notice_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
