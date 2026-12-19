"""Tests for monthly, quarterly, and yearly trends (trends.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from retail_bi.analytics import (
    InvalidFilterError,
    monthly_revenue,
    quarterly_revenue,
    yearly_revenue,
)


def test_monthly_revenue_continuous_and_growth(analytics_df: pd.DataFrame) -> None:
    trends = monthly_revenue(analytics_df)
    assert list(trends["year_month"]) == ["2026-01", "2026-02", "2026-03"]
    assert list(trends["net_revenue"]) == pytest.approx([12200.0, 800.0, 11000.0])
    assert list(trends["data_status"]) == ["observed", "observed", "observed"]
    assert pd.isna(trends.loc[0, "monthly_growth_pct"])
    assert trends.loc[1, "monthly_growth_pct"] == pytest.approx(
        ((800.0 - 12200.0) / 12200.0) * 100.0
    )
    assert trends.loc[2, "monthly_growth_pct"] == pytest.approx(
        ((11000.0 - 800.0) / 800.0) * 100.0
    )


def test_missing_month_vs_verified_zero_month(analytics_df: pd.DataFrame) -> None:
    # Remove February row -> gap between 2026-01 and 2026-03.
    gapped = analytics_df.loc[analytics_df["month"] != 2].copy()

    # Without verified_months: Feb MUST be missing_or_incomplete with NaN (NOT 0!).
    unverified = monthly_revenue(gapped)
    assert list(unverified["year_month"]) == ["2026-01", "2026-02", "2026-03"]
    feb_u = unverified.loc[1]
    assert feb_u["data_status"] == "missing_or_incomplete"
    assert pd.isna(feb_u["net_revenue"])
    assert pd.isna(unverified.loc[2, "monthly_growth_pct"])

    # With verified_months including Feb: Feb is verified_zero (0.0), Mar growth is N/A (div by 0).
    verified = monthly_revenue(gapped, verified_months=["2026-01", "2026-02", "2026-03"])
    feb_v = verified.loc[1]
    assert feb_v["data_status"] == "verified_zero"
    assert feb_v["net_revenue"] == 0.0
    assert feb_v["order_count"] == 0
    assert verified.loc[1, "monthly_growth_pct"] == pytest.approx(-100.0)
    assert pd.isna(verified.loc[2, "monthly_growth_pct"])


def test_quarterly_and_yearly_revenue(analytics_df: pd.DataFrame) -> None:
    q_df = quarterly_revenue(analytics_df)
    assert list(q_df["year_quarter"]) == ["2026-Q1"]
    assert q_df.loc[0, "net_revenue"] == pytest.approx(24000.0)
    assert q_df.loc[0, "order_count"] == 4

    y_df = yearly_revenue(analytics_df)
    assert list(y_df["year"]) == [2026]
    assert y_df.loc[0, "net_revenue"] == pytest.approx(24000.0)


def test_trends_empty_and_invalid_bounds(empty_analytics_df: pd.DataFrame) -> None:
    assert monthly_revenue(empty_analytics_df).empty
    assert quarterly_revenue(empty_analytics_df).empty
    assert yearly_revenue(empty_analytics_df).empty

    with pytest.raises(InvalidFilterError):
        monthly_revenue(
            empty_analytics_df,
            expected_start="2026-06-01",
            expected_end="2026-01-01",
        )
