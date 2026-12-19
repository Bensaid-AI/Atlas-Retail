"""Tests for global analytical filtering (filters.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from retail_bi.analytics import (
    FilterCriteria,
    InvalidFilterError,
    SchemaValidationError,
    apply_filter_criteria,
    apply_filters,
)


def test_apply_filters_no_filters_returns_copy(analytics_df: pd.DataFrame) -> None:
    result = apply_filters(analytics_df)
    assert len(result) == len(analytics_df)
    assert result is not analytics_df
    result.iloc[0, result.columns.get_loc("net_revenue")] = -999.0
    assert analytics_df.iloc[0]["net_revenue"] == 10000.0


def test_date_range_filter_inclusive(analytics_df: pd.DataFrame) -> None:
    result = apply_filters(analytics_df, start_date="2026-01-20", end_date="2026-02-15")
    assert list(result["line_id"]) == ["L3", "L4"]


def test_store_city_filter_uses_store_not_customer_city(analytics_df: pd.DataFrame) -> None:
    # C2 lives in Marrakech, bought in Agadir (S2).
    assert apply_filters(analytics_df, store_city="Marrakech").empty
    agadir = apply_filters(analytics_df, store_city="agadir")
    assert list(agadir["line_id"]) == ["L3"]


def test_category_filter_single_and_multiple(analytics_df: pd.DataFrame) -> None:
    home = apply_filters(analytics_df, category="Home")
    assert list(home["line_id"]) == ["L4"]

    multi = apply_filters(analytics_df, category=["Home", "Accessories"])
    assert list(multi["line_id"]) == ["L2", "L4"]


def test_customer_segment_filter(analytics_df: pd.DataFrame) -> None:
    vip = apply_filters(analytics_df, customer_segment="VIP")
    assert list(vip["line_id"]) == ["L1", "L2", "L4"]

    # Also supports raw 'segment' alias column when 'customer_segment' is absent.
    aliased = analytics_df.rename(columns={"customer_segment": "segment"})
    assert list(apply_filters(aliased, customer_segment="Premium")["line_id"]) == ["L5", "L6"]


def test_combined_filters(analytics_df: pd.DataFrame) -> None:
    result = apply_filters(
        analytics_df,
        start_date="2026-01-01",
        end_date="2026-01-31",
        store_city="Casablanca",
        category="Electronics",
        customer_segment="VIP",
    )
    assert list(result["line_id"]) == ["L1"]


def test_apply_filter_criteria_matches_function(analytics_df: pd.DataFrame) -> None:
    criteria = FilterCriteria(
        start_date="2026-03-01",
        store_city=["Rabat"],
        customer_segment="Premium",
    )
    res_dc = apply_filter_criteria(analytics_df, criteria)
    res_fn = apply_filters(
        analytics_df,
        start_date="2026-03-01",
        store_city=["Rabat"],
        customer_segment="Premium",
    )
    pd.testing.assert_frame_equal(res_dc, res_fn)


def test_empty_dataframe_and_no_matches(
    analytics_df: pd.DataFrame,
    empty_analytics_df: pd.DataFrame,
) -> None:
    assert apply_filters(empty_analytics_df, store_city="Agadir").empty
    assert apply_filters(analytics_df, store_city="Tangier").empty


def test_incompatible_date_range_raises(analytics_df: pd.DataFrame) -> None:
    with pytest.raises(InvalidFilterError, match="Incompatible date range"):
        apply_filters(analytics_df, start_date="2026-05-01", end_date="2026-01-01")


def test_invalid_date_format_raises(analytics_df: pd.DataFrame) -> None:
    with pytest.raises(InvalidFilterError, match="Invalid start_date"):
        apply_filters(analytics_df, start_date="not-a-date")


def test_missing_filtered_column_raises(analytics_df: pd.DataFrame) -> None:
    broken = analytics_df.drop(columns=["category"])
    with pytest.raises(SchemaValidationError, match="category"):
        apply_filters(broken, category="Electronics")
