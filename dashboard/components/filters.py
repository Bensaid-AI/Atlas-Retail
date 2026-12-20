"""Shared global navbar filters (dialog) and filtering helpers for Atlas Retail BI.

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

# Committed filter session-state keys (shared across all dashboard pages)
KEY_START_DATE = "atlas_filter_start_date"
KEY_END_DATE = "atlas_filter_end_date"
KEY_STORE_CITIES = "atlas_filter_store_cities"
KEY_CATEGORIES = "atlas_filter_categories"
KEY_CUSTOMER_SEGMENTS = "atlas_filter_customer_segments"

# Draft widget keys used strictly inside the Global Filters dialog
DRAFT_START_DATE = "atlas_dialog_start_date"
DRAFT_END_DATE = "atlas_dialog_end_date"
DRAFT_STORE_CITIES = "atlas_dialog_store_cities"
DRAFT_CATEGORIES = "atlas_dialog_categories"
DRAFT_CUSTOMER_SEGMENTS = "atlas_dialog_customer_segments"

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
    """Initialize committed global filter session-state keys on first load."""
    if min_date is not None:
        st.session_state.setdefault(KEY_START_DATE, min_date)
    if max_date is not None:
        st.session_state.setdefault(KEY_END_DATE, max_date)
    st.session_state.setdefault(KEY_STORE_CITIES, [])
    st.session_state.setdefault(KEY_CATEGORIES, [])
    st.session_state.setdefault(KEY_CUSTOMER_SEGMENTS, [])


def _seed_dialog_draft_from_committed(min_date: date | None, max_date: date | None) -> None:
    """Copy committed filter selections into dialog draft widget keys."""
    start_val = st.session_state.get(KEY_START_DATE, min_date)
    end_val = st.session_state.get(KEY_END_DATE, max_date)
    if start_val is not None:
        st.session_state[DRAFT_START_DATE] = start_val
    elif DRAFT_START_DATE in st.session_state:
        del st.session_state[DRAFT_START_DATE]

    if end_val is not None:
        st.session_state[DRAFT_END_DATE] = end_val
    elif DRAFT_END_DATE in st.session_state:
        del st.session_state[DRAFT_END_DATE]

    st.session_state[DRAFT_STORE_CITIES] = list(st.session_state.get(KEY_STORE_CITIES, []))
    st.session_state[DRAFT_CATEGORIES] = list(st.session_state.get(KEY_CATEGORIES, []))
    st.session_state[DRAFT_CUSTOMER_SEGMENTS] = list(
        st.session_state.get(KEY_CUSTOMER_SEGMENTS, [])
    )


def reset_filter_state(min_date: date | None, max_date: date | None) -> None:
    """Reset both committed and dialog draft filter states to full-dataset defaults."""
    for start_key in (KEY_START_DATE, DRAFT_START_DATE):
        if min_date is not None:
            st.session_state[start_key] = min_date
        elif start_key in st.session_state:
            del st.session_state[start_key]

    for end_key in (KEY_END_DATE, DRAFT_END_DATE):
        if max_date is not None:
            st.session_state[end_key] = max_date
        elif end_key in st.session_state:
            del st.session_state[end_key]

    for list_key in (
        KEY_STORE_CITIES,
        KEY_CATEGORIES,
        KEY_CUSTOMER_SEGMENTS,
        DRAFT_STORE_CITIES,
        DRAFT_CATEGORIES,
        DRAFT_CUSTOMER_SEGMENTS,
    ):
        st.session_state[list_key] = []


def count_active_filters(
    *,
    start_date: date | None,
    end_date: date | None,
    min_date: date | None,
    max_date: date | None,
    store_cities: Sequence[str],
    categories: Sequence[str],
    customer_segments: Sequence[str],
) -> int:
    """Count how many of the four global filters differ from full-dataset defaults."""
    count = 0
    date_changed = (
        (min_date is not None and start_date != min_date)
        or (max_date is not None and end_date != max_date)
    )
    if date_changed:
        count += 1
    if store_cities:
        count += 1
    if categories:
        count += 1
    if customer_segments:
        count += 1
    return count


def _build_active_summary(
    *,
    start_date: date | None,
    end_date: date | None,
    min_date: date | None,
    max_date: date | None,
    store_cities: Sequence[str],
    categories: Sequence[str],
    customer_segments: Sequence[str],
) -> str:
    """Build a short human-readable summary of active filters for the navbar."""
    parts: list[str] = []
    date_changed = (
        (min_date is not None and start_date != min_date)
        or (max_date is not None and end_date != max_date)
    )
    if date_changed and start_date is not None and end_date is not None:
        parts.append(f"{start_date.isoformat()} → {end_date.isoformat()}")
    if store_cities:
        parts.append(", ".join(store_cities))
    if categories:
        parts.append(", ".join(categories))
    if customer_segments:
        parts.append(", ".join(customer_segments))
    return " · ".join(parts) if parts else "All data"


@st.dialog("Global Filters", width="small", icon=":material/tune:")
def _open_filters_dialog(
    options: dict[str, list[str]],
    min_date: date | None,
    max_date: date | None,
) -> None:
    """Modal dialog displaying the four global filters with Apply and Reset actions."""
    # Ensure draft keys exist even if opened directly
    if DRAFT_STORE_CITIES not in st.session_state:
        _seed_dialog_draft_from_committed(min_date, max_date)

    st.caption("Filters apply across all Atlas Retail dashboard pages.")

    date_col_start, date_col_end = st.columns(2)
    with date_col_start:
        draft_start: date | None = st.date_input(
            "Start date",
            key=DRAFT_START_DATE,
            format="YYYY-MM-DD",
            help="Inclusive lower bound based on transaction date.",
        )
    with date_col_end:
        draft_end: date | None = st.date_input(
            "End date",
            key=DRAFT_END_DATE,
            format="YYYY-MM-DD",
            help="Inclusive upper bound based on transaction date.",
        )

    if min_date is not None and max_date is not None:
        st.caption(f"Available range: {min_date.isoformat()} to {max_date.isoformat()}")

    draft_cities: list[str] = st.multiselect(
        "Store City",
        options=options["store_cities"],
        placeholder="All store cities",
        key=DRAFT_STORE_CITIES,
        help="Filters by the store branch city (store_city), not the customer city.",
    )
    draft_categories: list[str] = st.multiselect(
        "Product Category",
        options=options["categories"],
        placeholder="All categories",
        key=DRAFT_CATEGORIES,
    )
    draft_segments: list[str] = st.multiselect(
        "Customer Segment",
        options=options["customer_segments"],
        placeholder="All segments",
        key=DRAFT_CUSTOMER_SEGMENTS,
    )

    invalid_range = (
        draft_start is not None and draft_end is not None and draft_start > draft_end
    )
    if invalid_range:
        st.error(
            f"Start date ({draft_start.isoformat()}) cannot be after "
            f"end date ({draft_end.isoformat()})."
        )

    st.divider()
    btn_reset_col, btn_apply_col = st.columns(2)
    with btn_reset_col:
        st.button(
            "Reset Filters",
            key="atlas_dialog_reset_btn",
            on_click=reset_filter_state,
            args=(min_date, max_date),
            width="stretch",
            icon=":material/restart_alt:",
        )
    with btn_apply_col:
        apply_clicked = st.button(
            "Apply Filters",
            key="atlas_dialog_apply_btn",
            type="primary",
            width="stretch",
            icon=":material/check:",
            disabled=invalid_range,
        )

    if apply_clicked and not invalid_range:
        if draft_start is not None:
            st.session_state[KEY_START_DATE] = draft_start
        if draft_end is not None:
            st.session_state[KEY_END_DATE] = draft_end
        st.session_state[KEY_STORE_CITIES] = list(draft_cities)
        st.session_state[KEY_CATEGORIES] = list(draft_categories)
        st.session_state[KEY_CUSTOMER_SEGMENTS] = list(draft_segments)
        st.rerun()


def render_global_filters(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame | None:
    """Render a right-aligned navbar Filters button that opens a filter dialog.

    Applies committed filters from ``st.session_state`` and publishes results to:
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
        with st.container(
            key="atlas_top_navbar",
            horizontal=True,
            horizontal_alignment="right",
            vertical_alignment="center",
        ):
            st.error(f"Warehouse unavailable: {exc}")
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

    start_date: date | None = st.session_state.get(KEY_START_DATE, min_date)
    end_date: date | None = st.session_state.get(KEY_END_DATE, max_date)
    selected_cities: list[str] = list(st.session_state.get(KEY_STORE_CITIES, []))
    selected_categories: list[str] = list(st.session_state.get(KEY_CATEGORIES, []))
    selected_segments: list[str] = list(st.session_state.get(KEY_CUSTOMER_SEGMENTS, []))

    active_count = count_active_filters(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
        store_cities=selected_cities,
        categories=selected_categories,
        customer_segments=selected_segments,
    )
    summary_text = _build_active_summary(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
        store_cities=selected_cities,
        categories=selected_categories,
        customer_segments=selected_segments,
    )
    button_label = f"Filters ({active_count})" if active_count > 0 else "Filters"

    # Top navigation bar aligned to the right (no filters in the sidebar)
    with st.container(
        key="atlas_top_navbar",
        horizontal=True,
        horizontal_alignment="right",
        vertical_alignment="center",
        gap="small",
    ):
        chip_class = "atlas-navbar-chip atlas-navbar-chip--active" if active_count > 0 else "atlas-navbar-chip"
        st.markdown(
            f'<span class="{chip_class}">{escape(summary_text)}</span>',
            unsafe_allow_html=True,
        )
        if active_count > 0:
            st.button(
                "Reset",
                key="atlas_reset_filters_btn",
                on_click=reset_filter_state,
                args=(min_date, max_date),
                icon=":material/restart_alt:",
                help="Restore all filters to full dataset defaults.",
            )
        open_clicked = st.button(
            button_label,
            key="atlas_open_filters_btn",
            on_click=_seed_dialog_draft_from_committed,
            args=(min_date, max_date),
            type="primary" if active_count > 0 else "secondary",
            icon=":material/tune:",
            help="Open global filters dialog.",
        )

    if open_clicked:
        _open_filters_dialog(options, min_date, max_date)

    # Apply committed filters & validate date range
    is_valid_range = True
    validation_error: str | None = None
    if start_date is not None and end_date is not None and start_date > end_date:
        is_valid_range = False
        validation_error = (
            f"Start date ({start_date.isoformat()}) cannot be after "
            f"end date ({end_date.isoformat()})."
        )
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
            filtered_df = analytical_df.iloc[0:0].copy()

    st.session_state[STATE_FILTERED_DF] = filtered_df
    st.session_state[STATE_RAW_ROW_COUNT] = int(len(analytical_df))
    st.session_state[STATE_FILTERED_ROW_COUNT] = int(len(filtered_df))
    st.session_state[STATE_ACTIVE_FILTERS] = {
        "start_date": start_date,
        "end_date": end_date,
        "store_cities": selected_cities,
        "categories": selected_categories,
        "customer_segments": selected_segments,
        "active_count": active_count,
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
