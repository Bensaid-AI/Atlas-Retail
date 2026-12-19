"""Tests for OLAP operations: Slice, Dice, Roll-up, Drill-down, Pivot (olap.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from retail_bi.analytics import (
    InvalidFilterError,
    SchemaValidationError,
    create_revenue_pivot,
    dice_data,
    drill_down_data,
    rollup_data,
    slice_data,
)


def test_slice_operation(analytics_df: pd.DataFrame) -> None:
    agadir = slice_data(analytics_df, "store_city", "Agadir")
    assert list(agadir["line_id"]) == ["L3"]

    electronics = slice_data(analytics_df, "category", "Electronics")
    assert list(electronics["line_id"]) == ["L1", "L3", "L5", "L6"]

    y2026 = slice_data(analytics_df, "year", 2026)
    assert len(y2026) == 6

    with pytest.raises(InvalidFilterError):
        slice_data(analytics_df, "store_city", ["Agadir", "Rabat"])


def test_dice_operation(analytics_df: pd.DataFrame) -> None:
    diced = dice_data(
        analytics_df,
        {
            "store_city": "Casablanca",
            "category": "Electronics",
            "year": 2026,
        },
    )
    assert list(diced["line_id"]) == ["L1"]

    multi_city = dice_data(
        analytics_df,
        {"store_city": ["Casablanca", "Agadir"], "month": 1},
    )
    assert list(multi_city["line_id"]) == ["L1", "L2", "L3"]


def test_rollup_daily_monthly_quarterly_yearly(analytics_df: pd.DataFrame) -> None:
    daily = rollup_data(analytics_df, level="day", metric="net_revenue")
    assert daily["net_revenue"].sum() == pytest.approx(24000.0)
    assert len(daily) == 4  # Jan 10, Jan 20, Feb 15, Mar 5

    monthly = rollup_data(daily, level="month", metric="net_revenue")
    assert list(monthly["year_month"]) == ["2026-01", "2026-02", "2026-03"]
    assert list(monthly["net_revenue"]) == pytest.approx([12200.0, 800.0, 11000.0])

    quarterly = rollup_data(monthly, level="quarter", metric="net_revenue")
    assert list(quarterly["year_quarter"]) == ["2026-Q1"]
    assert quarterly.loc[0, "net_revenue"] == pytest.approx(24000.0)

    yearly = rollup_data(quarterly, level="year", metric="net_revenue")
    assert list(yearly["year"]) == [2026]
    assert yearly.loc[0, "net_revenue"] == pytest.approx(24000.0)


def test_drill_down_product_and_date_hierarchies(analytics_df: pd.DataFrame) -> None:
    all_prod = drill_down_data(analytics_df, hierarchy="product", level="all")
    assert all_prod.loc[0, "net_revenue"] == pytest.approx(24000.0)
    assert all_prod.loc[0, "order_count"] == 4

    by_cat = drill_down_data(analytics_df, hierarchy="product", level="category")
    assert set(by_cat["category"]) == {"Accessories", "Electronics", "Home"}
    elec_rev = by_cat.loc[by_cat["category"] == "Electronics", "net_revenue"].iloc[0]
    assert elec_rev == pytest.approx(23000.0)

    elec_products = drill_down_data(
        analytics_df,
        hierarchy="product",
        level="product",
        filters={"category": "Electronics"},
    )
    assert list(elec_products["product_id"]) == ["P1", "P3"]
    assert list(elec_products["net_revenue"]) == pytest.approx([20000.0, 3000.0])

    date_month = drill_down_data(
        analytics_df,
        hierarchy="date",
        level="month",
        filters={"year": 2026, "quarter": 1},
    )
    assert list(date_month["month"]) == [1, 2, 3]


def test_create_revenue_pivot_with_totals(
    analytics_df: pd.DataFrame,
    empty_analytics_df: pd.DataFrame,
) -> None:
    pivot = create_revenue_pivot(analytics_df)
    assert "Total" in pivot.index
    assert "Total" in pivot.columns
    assert pivot.loc["Total", "Total"] == pytest.approx(24000.0)
    assert pivot.loc["Casablanca", "Electronics"] == pytest.approx(10000.0)
    assert pivot.loc["Casablanca", "Total"] == pytest.approx(11000.0)
    assert pivot.loc["Agadir", "Total"] == pytest.approx(2000.0)
    assert pivot.loc["Rabat", "Total"] == pytest.approx(11000.0)
    assert pivot.loc["Total", "Electronics"] == pytest.approx(23000.0)
    assert pivot.loc["Total", "Accessories"] == pytest.approx(200.0)
    assert pivot.loc["Total", "Home"] == pytest.approx(800.0)

    empty_pivot = create_revenue_pivot(empty_analytics_df)
    assert empty_pivot.loc["Total", "Total"] == 0.0


def test_olap_invalid_schema_and_levels(analytics_df: pd.DataFrame) -> None:
    with pytest.raises(SchemaValidationError):
        slice_data(analytics_df, "nonexistent_col", "x")
    with pytest.raises(InvalidFilterError):
        rollup_data(analytics_df, level="decade")
    with pytest.raises(InvalidFilterError):
        drill_down_data(analytics_df, hierarchy="unknown")
