"""Shared global sub-bar filters and filtering helpers for Atlas Retail BI.

Reuses ``retail_bi.analytics.load_analytical_data()`` and
``retail_bi.analytics.apply_filters()`` so the dashboard shares the exact same
star-schema join and non-mutating filtering rules as the analytics package.
"""

from __future__ import annotations

import hashlib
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

# Shared state keys exposed to all dashboard pages
STATE_FILTERED_DF = "filtered_df"
STATE_RAW_ROW_COUNT = "raw_row_count"
STATE_FILTERED_ROW_COUNT = "filtered_row_count"
STATE_ACTIVE_FILTERS = "active_filters"
STATE_DATE_BOUNDS = "date_bounds"

# Mapping from chip kind to committed session-state key
_CHIP_STATE_KEYS: dict[str, str] = {
    "city": KEY_STORE_CITIES,
    "category": KEY_CATEGORIES,
    "segment": KEY_CUSTOMER_SEGMENTS,
}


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


def _is_date_filter_active(
    *,
    start_date: date | None,
    end_date: date | None,
    min_date: date | None,
    max_date: date | None,
) -> bool:
    """Return True if either date bound differs from full-dataset defaults."""
    return (
        (min_date is not None and start_date != min_date)
        or (max_date is not None and end_date != max_date)
    )


def reset_date_filter(min_date: date | None, max_date: date | None) -> None:
    """Reset only the date range filter to full-dataset bounds."""
    if min_date is not None:
        st.session_state[KEY_START_DATE] = min_date
    elif KEY_START_DATE in st.session_state:
        del st.session_state[KEY_START_DATE]

    if max_date is not None:
        st.session_state[KEY_END_DATE] = max_date
    elif KEY_END_DATE in st.session_state:
        del st.session_state[KEY_END_DATE]


def clear_filter_group(state_key: str) -> None:
    """Clear all selected values for a single multi-select filter group."""
    st.session_state[state_key] = []


def normalize_all_selected(state_key: str, all_options: Sequence[str]) -> None:
    """Turn a filter back to empty ('All') when every available option is selected."""
    if not all_options:
        return
    current = set(st.session_state.get(state_key, []))
    if set(all_options).issubset(current):
        st.session_state[state_key] = []


def remove_filter_value(state_key: str, value: str) -> None:
    """Remove a single selected value from a multi-select filter without affecting others."""
    current = list(st.session_state.get(state_key, []))
    st.session_state[state_key] = [item for item in current if item != value]


def reset_filter_state(min_date: date | None, max_date: date | None) -> None:
    """Reset all global filter states to full-dataset defaults."""
    reset_date_filter(min_date, max_date)

    for list_key in (
        KEY_STORE_CITIES,
        KEY_CATEGORIES,
        KEY_CUSTOMER_SEGMENTS,
    ):
        st.session_state[list_key] = []


def _format_short_date(value: date | None, fallback: str) -> str:
    """Format a date concisely (e.g., ``Jun 21, 2025``) in a cross-platform way."""
    if value is None:
        return fallback
    return f"{value.strftime('%b')} {value.day}, {value.year}"


def _format_filter_trigger_label(values: Sequence[str]) -> str:
    """Format the inline popover trigger value for a multi-select filter."""
    if not values:
        return "All"
    if len(values) == 1:
        return str(values[0])
    return f"{values[0]} +{len(values) - 1}"


def _chip_button_key(kind: str, value: str) -> str:
    """Build a deterministic, collision-free Streamlit key for a filter chip button."""
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:8]
    return f"atlas_remove_{kind}_{digest}"


def build_active_filter_chips(
    *,
    start_date: date | None,
    end_date: date | None,
    min_date: date | None,
    max_date: date | None,
    store_cities: Sequence[str],
    categories: Sequence[str],
    customer_segments: Sequence[str],
) -> list[dict[str, str]]:
    """Build descriptors for each individually removable active filter chip."""
    chips: list[dict[str, str]] = []
    if _is_date_filter_active(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
    ) and (start_date is not None or end_date is not None):
        start_label = _format_short_date(start_date, "Start")
        end_label = _format_short_date(end_date, "End")
        chips.append(
            {
                "kind": "date",
                "label": f"{start_label} → {end_label}",
                "value": "",
                "help": "Clear date range filter.",
                "key": "atlas_remove_date_btn",
            }
        )

    for city in store_cities:
        chips.append(
            {
                "kind": "city",
                "label": city,
                "value": city,
                "help": f"Remove store city filter: {city}",
                "key": _chip_button_key("city", city),
            }
        )
    for category in categories:
        chips.append(
            {
                "kind": "category",
                "label": category,
                "value": category,
                "help": f"Remove product category filter: {category}",
                "key": _chip_button_key("category", category),
            }
        )
    for segment in customer_segments:
        chips.append(
            {
                "kind": "segment",
                "label": segment,
                "value": segment,
                "help": f"Remove customer segment filter: {segment}",
                "key": _chip_button_key("segment", segment),
            }
        )
    return chips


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
    if _is_date_filter_active(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
    ):
        count += 1
    if store_cities:
        count += 1
    if categories:
        count += 1
    if customer_segments:
        count += 1
    return count


def _render_multiselect_filter_item(
    *,
    container_key: str,
    prefix: str,
    widget_label: str,
    options: Sequence[str],
    placeholder: str,
    state_key: str,
    widget_help: str | None = None,
) -> None:
    """Render one inline direct multiselect filter (`Label: [All ⌄]`) inside the sub-bar."""
    with st.container(
        key=container_key,
        horizontal=True,
        wrap=False,
        width="content",
        vertical_alignment="center",
        gap="xxsmall",
    ):
        st.markdown(
            f'<span class="atlas-inline-filter-label">{escape(prefix)}:</span>',
            unsafe_allow_html=True,
        )
        st.multiselect(
            widget_label,
            options=options,
            placeholder=placeholder,
            key=state_key,
            label_visibility="collapsed",
            on_change=normalize_all_selected,
            args=(state_key, tuple(options)),
            help=widget_help,
        )


def render_global_filters(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame | None:
    """Render the inline global filters bar directly under the top navbar.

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
            key="atlas_filter_subbar",
            horizontal=True,
            horizontal_alignment="left",
            vertical_alignment="center",
            gap="medium",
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
    normalize_all_selected(KEY_STORE_CITIES, options["store_cities"])
    normalize_all_selected(KEY_CATEGORIES, options["categories"])
    normalize_all_selected(KEY_CUSTOMER_SEGMENTS, options["customer_segments"])
    st.session_state[STATE_DATE_BOUNDS] = (min_date, max_date)

    # Read current values before rendering inline popovers
    start_date: date | None = st.session_state.get(KEY_START_DATE, min_date)
    end_date: date | None = st.session_state.get(KEY_END_DATE, max_date)
    selected_cities: list[str] = list(st.session_state.get(KEY_STORE_CITIES, []))
    selected_categories: list[str] = list(st.session_state.get(KEY_CATEGORIES, []))
    selected_segments: list[str] = list(st.session_state.get(KEY_CUSTOMER_SEGMENTS, []))

    date_changed = _is_date_filter_active(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
    )
    active_count = count_active_filters(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
        store_cities=selected_cities,
        categories=selected_categories,
        customer_segments=selected_segments,
    )

    date_label = (
        f"{_format_short_date(start_date, 'Start')} → {_format_short_date(end_date, 'End')}"
        if (start_date is not None or end_date is not None)
        else "All dates"
    )

    # Full-width sub-bar attached directly under the top navbar, centered filters
    with st.container(
        key="atlas_filter_subbar",
        horizontal=True,
        wrap=True,
        horizontal_alignment="center",
        vertical_alignment="center",
        gap="small",
    ):
        with st.container(
            key="atlas_inline_filters",
            horizontal=True,
            wrap=True,
            width="content",
            horizontal_alignment="center",
            vertical_alignment="center",
            gap=0,
        ):
            # 1) Date range filter
            with st.container(
                key="atlas_inline_filter_date",
                horizontal=True,
                wrap=False,
                width="content",
                vertical_alignment="center",
                gap="xxsmall",
            ):
                st.markdown(
                    '<span class="atlas-inline-filter-label">Date:</span>',
                    unsafe_allow_html=True,
                )
                with st.popover(
                    date_label,
                    key="atlas_inline_filter_date_popover",
                    type="tertiary",
                    help="Filter by transaction date range.",
                    width="content",
                    wrap=False,
                ):
                    date_col_start, date_col_end = st.columns(2)
                    with date_col_start:
                        st.date_input(
                            "Start date",
                            key=KEY_START_DATE,
                            format="YYYY-MM-DD",
                            help="Inclusive lower bound based on transaction date.",
                        )
                    with date_col_end:
                        st.date_input(
                            "End date",
                            key=KEY_END_DATE,
                            format="YYYY-MM-DD",
                            help="Inclusive upper bound based on transaction date.",
                        )
                    if min_date is not None and max_date is not None:
                        st.caption(
                            f"Available: {min_date.isoformat()} to {max_date.isoformat()}"
                        )
                    popover_start = st.session_state.get(KEY_START_DATE, min_date)
                    popover_end = st.session_state.get(KEY_END_DATE, max_date)
                    if (
                        popover_start is not None
                        and popover_end is not None
                        and popover_start > popover_end
                    ):
                        st.error(
                            f"Start date ({popover_start.isoformat()}) cannot be after "
                            f"end date ({popover_end.isoformat()})."
                        )
                    if _is_date_filter_active(
                        start_date=popover_start,
                        end_date=popover_end,
                        min_date=min_date,
                        max_date=max_date,
                    ):
                        st.button(
                            "Clear dates",
                            key="atlas_popover_clear_dates_btn",
                            on_click=reset_date_filter,
                            args=(min_date, max_date),
                            type="tertiary",
                            icon=":material/close:",
                            icon_position="right",
                        )
                if date_changed:
                    st.button(
                        "",
                        key="atlas_remove_date_btn",
                        on_click=reset_date_filter,
                        args=(min_date, max_date),
                        type="tertiary",
                        icon=":material/close:",
                        help="Clear date range filter.",
                    )

            # 2) Store City filter (direct inline input)
            _render_multiselect_filter_item(
                container_key="atlas_inline_filter_city",
                prefix="City",
                widget_label="Store City",
                options=options["store_cities"],
                placeholder="All",
                state_key=KEY_STORE_CITIES,
                widget_help="Filters by the store branch city (store_city), not the customer city.",
            )

            # 3) Product Category filter (direct inline input)
            _render_multiselect_filter_item(
                container_key="atlas_inline_filter_category",
                prefix="Category",
                widget_label="Product Category",
                options=options["categories"],
                placeholder="All",
                state_key=KEY_CATEGORIES,
            )

            # 4) Customer Segment filter (direct inline input)
            _render_multiselect_filter_item(
                container_key="atlas_inline_filter_segment",
                prefix="Segment",
                widget_label="Customer Segment",
                options=options["customer_segments"],
                placeholder="All",
                state_key=KEY_CUSTOMER_SEGMENTS,
            )

            # Reset all icon button (always visible, disabled when no filters are active)
            st.button(
                "",
                key="atlas_reset_filters_btn",
                on_click=reset_filter_state,
                args=(min_date, max_date),
                type="tertiary",
                icon=":material/restart_alt:",
                disabled=active_count == 0,
                help="Restore all filters to full dataset defaults.",
            )

    # Re-read state after inline filter widgets have executed
    start_date = st.session_state.get(KEY_START_DATE, min_date)
    end_date = st.session_state.get(KEY_END_DATE, max_date)
    selected_cities = list(st.session_state.get(KEY_STORE_CITIES, []))
    selected_categories = list(st.session_state.get(KEY_CATEGORIES, []))
    selected_segments = list(st.session_state.get(KEY_CUSTOMER_SEGMENTS, []))

    active_count = count_active_filters(
        start_date=start_date,
        end_date=end_date,
        min_date=min_date,
        max_date=max_date,
        store_cities=selected_cities,
        categories=selected_categories,
        customer_segments=selected_segments,
    )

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
    st.session_state["all_analytical_data"] = analytical_df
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
            "Adjust the filters or clear them to restore the full dataset."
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
