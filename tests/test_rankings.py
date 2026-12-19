"""Tests for product/store rankings and low-margin analysis (rankings.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from retail_bi.analytics import (
    low_margin_products,
    top_products_by_profit,
    top_products_by_revenue,
    top_stores_by_profit,
    top_stores_by_revenue,
)


def test_top_products_by_revenue_and_profit(analytics_df: pd.DataFrame) -> None:
    rev = top_products_by_revenue(analytics_df, n=3)
    assert list(rev["rank"]) == [1, 2, 3]
    assert list(rev["product_id"]) == ["P1", "P3", "P4"]
    assert list(rev["net_revenue"]) == pytest.approx([20000.0, 3000.0, 800.0])

    profit = top_products_by_profit(analytics_df, n=4)
    assert list(profit["product_id"]) == ["P1", "P3", "P2", "P4"]
    assert list(profit["gross_profit"]) == pytest.approx([6000.0, 150.0, 100.0, -100.0])


def test_top_stores_by_revenue_tie_breaking_and_profit(analytics_df: pd.DataFrame) -> None:
    # S1 and S3 tie at 11,000 MAD revenue -> S1 precedes S3 by ascending store_id.
    rev = top_stores_by_revenue(analytics_df, n=3)
    assert list(rev["store_id"]) == ["S1", "S3", "S2"]
    assert list(rev["net_revenue"]) == pytest.approx([11000.0, 11000.0, 2000.0])

    # S3 beats S1 on gross profit (3,050 vs 3,000).
    profit = top_stores_by_profit(analytics_df, n=3)
    assert list(profit["store_id"]) == ["S3", "S1", "S2"]
    assert list(profit["gross_profit"]) == pytest.approx([3050.0, 3000.0, 100.0])


def test_low_margin_products_aggregated_and_negative(analytics_df: pd.DataFrame) -> None:
    flagged = low_margin_products(analytics_df, threshold=10.0)
    assert list(flagged["product_id"]) == ["P4", "P3"]
    assert list(flagged["product_name"]) == ["Coffee Maker", "Smartwatch Lite"]
    assert list(flagged["gross_margin_pct"]) == pytest.approx([-12.5, 5.0])


def test_low_margin_uses_aggregated_totals_not_average_line_margins() -> None:
    # Line 1: rev=100, gp=50 (50% line margin)
    # Line 2: rev=900, gp=0  (0% line margin)
    # Naive mean of line margins = 25% (WRONG!).
    # True aggregated margin = 50 / 1000 * 100 = 5% (flagged below 10%!).
    df = pd.DataFrame(
        {
            "line_id": ["L1", "L2"],
            "product_id": ["PX", "PX"],
            "product_name": ["Mixed Margin Item", "Mixed Margin Item"],
            "net_revenue": [100.0, 900.0],
            "cost": [50.0, 900.0],
            "gross_profit": [50.0, 0.0],
        }
    )
    flagged = low_margin_products(df, threshold=10.0)
    assert len(flagged) == 1
    assert flagged.loc[0, "gross_margin_pct"] == pytest.approx(5.0)


def test_low_margin_handles_zero_revenue_safely() -> None:
    df = pd.DataFrame(
        {
            "line_id": ["L1"],
            "product_id": ["PZ"],
            "product_name": ["Free Sample"],
            "net_revenue": [0.0],
            "cost": [20.0],
            "gross_profit": [-20.0],
        }
    )
    assert low_margin_products(df, threshold=10.0).empty
    included = low_margin_products(df, threshold=10.0, include_zero_revenue=True)
    assert len(included) == 1
    assert pd.isna(included.loc[0, "gross_margin_pct"])


def test_rankings_empty_and_invalid_n(empty_analytics_df: pd.DataFrame) -> None:
    assert top_products_by_revenue(empty_analytics_df).empty
    assert top_stores_by_profit(empty_analytics_df).empty
    assert low_margin_products(empty_analytics_df).empty

    with pytest.raises(ValueError):
        top_products_by_revenue(empty_analytics_df, n=0)
