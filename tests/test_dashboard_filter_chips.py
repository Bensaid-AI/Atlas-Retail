"""Unit tests for inline sub-bar global filters and removable X buttons."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import date
from unittest.mock import patch

import pandas as pd
import streamlit as st

import dashboard.components.filters as f
from dashboard.components.filters import (
    KEY_CATEGORIES,
    KEY_CUSTOMER_SEGMENTS,
    KEY_END_DATE,
    KEY_START_DATE,
    KEY_STORE_CITIES,
    build_active_filter_chips,
    clear_filter_group,
    count_active_filters,
    normalize_all_selected,
    remove_filter_value,
    reset_date_filter,
)


def test_build_active_filter_chips_empty_at_defaults() -> None:
    chips = build_active_filter_chips(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        min_date=date(2025, 1, 1),
        max_date=date(2025, 12, 31),
        store_cities=[],
        categories=[],
        customer_segments=[],
    )
    assert chips == []


def test_build_active_filter_chips_creates_individual_unique_chips() -> None:
    chips = build_active_filter_chips(
        start_date=date(2025, 3, 1),
        end_date=date(2025, 12, 31),
        min_date=date(2025, 1, 1),
        max_date=date(2025, 12, 31),
        store_cities=["Casablanca", "Rabat"],
        categories=["Electronics"],
        customer_segments=["Casablanca"],  # Same text as a city must still have unique key
    )

    assert [c["kind"] for c in chips] == [
        "date",
        "city",
        "city",
        "category",
        "segment",
    ]
    assert [c["label"] for c in chips] == [
        "Mar 1, 2025 → Dec 31, 2025",
        "Casablanca",
        "Rabat",
        "Electronics",
        "Casablanca",
    ]
    assert len({c["key"] for c in chips}) == len(chips)


def test_reset_date_filter_preserves_other_filters() -> None:
    st.session_state.clear()
    min_d, max_d = date(2025, 1, 1), date(2025, 12, 31)
    st.session_state[KEY_START_DATE] = date(2025, 4, 1)
    st.session_state[KEY_END_DATE] = date(2025, 6, 30)
    st.session_state[KEY_STORE_CITIES] = ["Casablanca"]
    st.session_state[KEY_CATEGORIES] = ["Home"]
    st.session_state[KEY_CUSTOMER_SEGMENTS] = ["VIP"]

    reset_date_filter(min_d, max_d)

    assert st.session_state[KEY_START_DATE] == min_d
    assert st.session_state[KEY_END_DATE] == max_d
    assert st.session_state[KEY_STORE_CITIES] == ["Casablanca"]
    assert st.session_state[KEY_CATEGORIES] == ["Home"]
    assert st.session_state[KEY_CUSTOMER_SEGMENTS] == ["VIP"]
    assert (
        count_active_filters(
            start_date=st.session_state[KEY_START_DATE],
            end_date=st.session_state[KEY_END_DATE],
            min_date=min_d,
            max_date=max_d,
            store_cities=st.session_state[KEY_STORE_CITIES],
            categories=st.session_state[KEY_CATEGORIES],
            customer_segments=st.session_state[KEY_CUSTOMER_SEGMENTS],
        )
        == 3
    )


def test_clear_filter_group_clears_only_target_dimension() -> None:
    st.session_state.clear()
    st.session_state[KEY_STORE_CITIES] = ["Casablanca", "Rabat"]
    st.session_state[KEY_CATEGORIES] = ["Electronics"]

    clear_filter_group(KEY_STORE_CITIES)

    assert st.session_state[KEY_STORE_CITIES] == []
    assert st.session_state[KEY_CATEGORIES] == ["Electronics"]


def test_remove_filter_value_removes_only_target_value() -> None:
    st.session_state.clear()
    st.session_state[KEY_STORE_CITIES] = ["Casablanca", "Rabat", "Agadir"]
    st.session_state[KEY_CATEGORIES] = ["Electronics"]

    remove_filter_value(KEY_STORE_CITIES, "Rabat")

    assert st.session_state[KEY_STORE_CITIES] == ["Casablanca", "Agadir"]
    assert st.session_state[KEY_CATEGORIES] == ["Electronics"]


def test_normalize_all_selected_collapses_full_selection_to_all() -> None:
    all_cities = ["Agadir", "Casablanca", "Rabat"]
    st.session_state.clear()

    # Partial selection stays unchanged
    st.session_state[KEY_STORE_CITIES] = ["Agadir", "Casablanca"]
    normalize_all_selected(KEY_STORE_CITIES, all_cities)
    assert st.session_state[KEY_STORE_CITIES] == ["Agadir", "Casablanca"]

    # Selecting every option automatically resets back to [] ("All")
    st.session_state[KEY_STORE_CITIES] = ["Agadir", "Casablanca", "Rabat"]
    normalize_all_selected(KEY_STORE_CITIES, all_cities)
    assert st.session_state[KEY_STORE_CITIES] == []

    # Empty options list is a safe no-op
    st.session_state[KEY_STORE_CITIES] = ["Agadir"]
    normalize_all_selected(KEY_STORE_CITIES, [])
    assert st.session_state[KEY_STORE_CITIES] == ["Agadir"]


def test_render_global_filters_direct_multiselects_and_date_popover() -> None:
    df = pd.DataFrame(
        {
            "date": [
                pd.Timestamp("2025-01-01"),
                pd.Timestamp("2025-06-01"),
                pd.Timestamp("2025-12-31"),
            ],
            "store_city": ["Casablanca", "Rabat", "Agadir"],
            "category": ["Electronics", "Home", "Accessories"],
            "customer_segment": ["VIP", "Standard", "Premium"],
            "net_revenue": [100.0, 200.0, 300.0],
        }
    )
    opts = {
        "store_cities": ["Agadir", "Casablanca", "Rabat"],
        "categories": ["Accessories", "Electronics", "Home"],
        "customer_segments": ["Premium", "Standard", "VIP"],
    }
    bounds = (date(2025, 1, 1), date(2025, 12, 31))

    st.session_state.clear()
    st.session_state[KEY_START_DATE] = date(2025, 2, 1)
    st.session_state[KEY_END_DATE] = date(2025, 12, 31)
    st.session_state[KEY_STORE_CITIES] = ["Casablanca", "Rabat"]
    st.session_state[KEY_CATEGORIES] = ["Home"]
    st.session_state[KEY_CUSTOMER_SEGMENTS] = []

    def _run_render() -> tuple[list[dict], list[dict], list[dict]]:
        captured_buttons: list[dict] = []
        captured_popovers: list[dict] = []
        captured_multiselects: list[dict] = []

        def _fake_button(label: str, **kwargs: object) -> bool:
            captured_buttons.append({"label": label, **kwargs})
            return False

        def _fake_popover(label: str, **kwargs: object):
            captured_popovers.append({"label": label, **kwargs})
            return nullcontext()

        def _fake_multiselect(label: str, **kwargs: object):
            captured_multiselects.append({"label": label, **kwargs})
            return st.session_state.get(kwargs["key"], [])

        with (
            patch.object(f, "load_dashboard_data", return_value=(df, opts, bounds)),
            patch.object(f.st, "container", side_effect=lambda **_kw: nullcontext()),
            patch.object(f.st, "popover", side_effect=_fake_popover),
            patch.object(f.st, "button", side_effect=_fake_button),
            patch.object(f.st, "date_input"),
            patch.object(f.st, "multiselect", side_effect=_fake_multiselect),
            patch.object(f.st, "columns", side_effect=lambda n: [nullcontext()] * n),
            patch.object(f.st, "caption"),
            patch.object(f.st, "error"),
            patch.object(f.st, "markdown"),
        ):
            f.render_global_filters()
        return captured_popovers, captured_multiselects, captured_buttons

    popovers, multiselects, buttons = _run_render()
    # Only Date uses a popover; City, Category, and Segment are rendered directly inline
    assert [p["label"] for p in popovers] == ["Feb 1, 2025 → Dec 31, 2025"]
    assert [m["key"] for m in multiselects] == [
        KEY_STORE_CITIES,
        KEY_CATEGORIES,
        KEY_CUSTOMER_SEGMENTS,
    ]
    assert all(m["label_visibility"] == "collapsed" for m in multiselects)
    assert all(m["placeholder"] == "All" for m in multiselects)
    assert all(m["on_change"] is normalize_all_selected for m in multiselects)

    btn_keys = {b["key"] for b in buttons}
    assert "atlas_remove_date_btn" in btn_keys
    assert "atlas_reset_filters_btn" in btn_keys
    reset_btn = next(b for b in buttons if b["key"] == "atlas_reset_filters_btn")
    assert reset_btn["disabled"] is False

    # Click Date X button -> only date filter reset
    date_btn = next(b for b in buttons if b["key"] == "atlas_remove_date_btn")
    date_btn["on_click"](*date_btn["args"])
    assert st.session_state[KEY_START_DATE] == date(2025, 1, 1)
    assert st.session_state[KEY_END_DATE] == date(2025, 12, 31)
    assert st.session_state[KEY_STORE_CITIES] == ["Casablanca", "Rabat"]
    assert st.session_state[KEY_CATEGORIES] == ["Home"]

    # Clear all filters -> Reset button stays visible and becomes disabled
    reset_btn["on_click"](*reset_btn["args"])
    updated_popovers, _, default_buttons = _run_render()
    assert [p["label"] for p in updated_popovers] == ["Jan 1, 2025 → Dec 31, 2025"]
    default_reset = next(b for b in default_buttons if b["key"] == "atlas_reset_filters_btn")
    assert default_reset["label"] == ""
    assert default_reset["icon"] == ":material/restart_alt:"
    assert default_reset["disabled"] is True
    assert "atlas_remove_date_btn" not in {b["key"] for b in default_buttons}
