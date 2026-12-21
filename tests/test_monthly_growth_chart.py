"""Focused tests for the Executive Overview Monthly Revenue Growth (%) chart."""

from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import dashboard.components.charts as charts
from retail_bi.analytics import apply_filters, monthly_revenue


def _make_sales_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    """Build a minimal completed-orders analytical DataFrame for growth tests."""
    defaults = {
        "order_id": "O-0",
        "customer_id": "C-0",
        "product_id": "P-0",
        "store_id": "S-0",
        "store_city": "Casablanca",
        "category": "Electronics",
        "customer_segment": "VIP",
        "quantity": 1,
        "cost": 50.0,
        "gross_profit": 50.0,
        "status": "completed",
    }
    records = [{**defaults, **row} for row in rows]
    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"])
    return df


def _bar_trace(fig):
    return next(trace for trace in fig.data if trace.type == "bar")


def test_positive_negative_and_zero_growth_bars() -> None:
    df = _make_sales_frame(
        [
            {"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0},
            {"date": "2026-02-10", "order_id": "O-2", "net_revenue": 1250.0},  # +25%
            {"date": "2026-03-10", "order_id": "O-3", "net_revenue": 1000.0},  # -20%
            {"date": "2026-04-10", "order_id": "O-4", "net_revenue": 1000.0},  # 0%
        ]
    )
    trend_df = monthly_revenue(df)
    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)

    # First month has no preceding month -> None (no bar).
    assert bar.y[0] is None
    assert bar.y[1] == pytest.approx(25.0)
    assert bar.y[2] == pytest.approx(-20.0)
    assert bar.y[3] == pytest.approx(0.0)

    # Diverging violet gradient: max positive hits #a29bfe, max negative hits #6c5ce7.
    assert bar.marker.color[1] == "#a29bfe"
    assert bar.marker.color[2] == "#6c5ce7"
    assert bar.marker.color[3] == "#a29bfe"

    # Zero reference line present and axis titles removed.
    assert fig.layout.yaxis.zeroline is True
    assert fig.layout.xaxis.title.text is None
    assert fig.layout.yaxis.title.text is None

    # Hover metadata includes month, growth %, current & previous revenue, and notes.
    assert "No preceding calendar month" in bar.customdata[0][4]
    assert "▲ +25.00%" in bar.customdata[1][1]
    assert bar.customdata[1][2] == "1,250.00 MAD"
    assert bar.customdata[1][3] == "1,000.00 MAD"
    assert "▼ -20.00%" in bar.customdata[2][1]
    assert "0.00%" in bar.customdata[3][1]

    # Zero-growth and unavailable marker traces exist for hoverability.
    scatter_names = {t.name for t in fig.data if t.type == "scatter"}
    assert "Zero Growth" in scatter_names
    assert "Unavailable" in scatter_names


def test_previous_month_zero_revenue_avoids_infinity() -> None:
    df = _make_sales_frame(
        [
            {"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0},
            {"date": "2026-03-10", "order_id": "O-3", "net_revenue": 500.0},
        ]
    )
    # Verified zero February -> Feb growth is -100%, Mar growth is NaN (div by zero avoided).
    trend_df = monthly_revenue(df, verified_months=["2026-01", "2026-02", "2026-03"])
    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)

    assert bar.y[0] is None
    assert bar.y[1] == pytest.approx(-100.0)
    assert bar.y[2] is None
    assert "0.00 MAD" in bar.customdata[2][4]
    assert "N/A" in bar.customdata[2][1]
    assert all(y is None or np.isfinite(float(y)) for y in bar.y)


def test_missing_or_discontinuous_months_not_fabricated() -> None:
    df = _make_sales_frame(
        [
            {"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0},
            {"date": "2026-03-10", "order_id": "O-3", "net_revenue": 2000.0},
            {"date": "2026-04-10", "order_id": "O-4", "net_revenue": 2200.0},
        ]
    )
    # Without verified_months, Feb is missing_or_incomplete -> no growth across the gap.
    trend_df = monthly_revenue(df)
    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)

    assert list(trend_df["year_month"]) == ["2026-01", "2026-02", "2026-03", "2026-04"]
    assert trend_df.loc[1, "data_status"] == "missing_or_incomplete"
    assert pd.isna(trend_df.loc[1, "net_revenue"])
    assert bar.y[0] is None
    assert bar.y[1] is None
    assert bar.y[2] is None
    assert bar.y[3] == pytest.approx(10.0)
    assert "missing or incomplete" in bar.customdata[1][4].lower()
    assert "missing or incomplete" in bar.customdata[2][4].lower()


def test_chronological_ordering_preserved_for_unsorted_input() -> None:
    df = _make_sales_frame(
        [
            {"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0},
            {"date": "2026-02-10", "order_id": "O-2", "net_revenue": 1100.0},
            {"date": "2026-03-10", "order_id": "O-3", "net_revenue": 1650.0},
        ]
    )
    trend_df = monthly_revenue(df).iloc[[2, 0, 1]].reset_index(drop=True)
    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)

    months = [pd.Timestamp(ts).strftime("%Y-%m") for ts in bar.x]
    assert months == ["2026-01", "2026-02", "2026-03"]
    assert bar.y[0] is None
    assert bar.y[1] == pytest.approx(10.0)
    assert bar.y[2] == pytest.approx(50.0)


def test_non_finite_values_sanitized_in_figure() -> None:
    trend_df = pd.DataFrame(
        {
            "month_start": pd.to_datetime(["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"]),
            "net_revenue": [100.0, 200.0, 0.0, 150.0],
            "previous_month_revenue": [np.nan, 100.0, 200.0, 0.0],
            "monthly_growth_pct": [np.nan, np.inf, -np.inf, 10.0],
            "data_status": ["observed", "observed", "verified_zero", "observed"],
        }
    )
    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)

    assert bar.y[0] is None
    assert bar.y[1] is None
    assert bar.y[2] is None
    assert bar.y[3] == pytest.approx(10.0)
    assert "non-finite" in bar.customdata[1][4].lower()
    assert "non-finite" in bar.customdata[2][4].lower()
    assert all(y is None or np.isfinite(float(y)) for y in bar.y)


def test_chart_responds_to_all_global_filters() -> None:
    df = _make_sales_frame(
        [
            # Casablanca / Electronics / VIP (target series)
            {"date": "2026-01-10", "order_id": "O-1", "store_city": "Casablanca", "category": "Electronics", "customer_segment": "VIP", "net_revenue": 1000.0},
            {"date": "2026-02-10", "order_id": "O-2", "store_city": "Casablanca", "category": "Electronics", "customer_segment": "VIP", "net_revenue": 1500.0},
            {"date": "2026-03-10", "order_id": "O-3", "store_city": "Casablanca", "category": "Electronics", "customer_segment": "VIP", "net_revenue": 1200.0},
            # Different city, category, segment, and month that must be excluded
            {"date": "2026-01-10", "order_id": "O-4", "store_city": "Rabat", "category": "Electronics", "customer_segment": "VIP", "net_revenue": 5000.0},
            {"date": "2026-02-10", "order_id": "O-5", "store_city": "Casablanca", "category": "Clothing", "customer_segment": "VIP", "net_revenue": 5000.0},
            {"date": "2026-02-10", "order_id": "O-6", "store_city": "Casablanca", "category": "Electronics", "customer_segment": "Regular", "net_revenue": 5000.0},
            {"date": "2026-04-10", "order_id": "O-7", "store_city": "Casablanca", "category": "Electronics", "customer_segment": "VIP", "net_revenue": 9000.0},
        ]
    )

    filtered = apply_filters(
        df,
        start_date="2026-01-01",
        end_date="2026-03-31",
        store_city="Casablanca",
        category="Electronics",
        customer_segment="VIP",
    )
    trend_df, err = charts.compute_monthly_revenue_trend(filtered)
    assert err is None

    fig = charts.build_monthly_growth_figure(trend_df)
    bar = _bar_trace(fig)
    assert [pd.Timestamp(ts).strftime("%Y-%m") for ts in bar.x] == ["2026-01", "2026-02", "2026-03"]
    assert bar.y[0] is None
    assert bar.y[1] == pytest.approx(50.0)
    assert bar.y[2] == pytest.approx(-20.0)


def test_render_monthly_growth_chart_states_and_reuse() -> None:
    # 1. Empty DataFrame shows info message, no plotly chart.
    with (
        patch.object(charts, "get_verified_calendar_months", return_value=None),
        patch.object(charts.st, "markdown"),
        patch.object(charts.st, "container", side_effect=lambda **_kw: nullcontext()),
        patch.object(charts.st, "info") as mock_info,
        patch.object(charts, "render_rich_chart") as mock_plot,
    ):
        result = charts.render_monthly_growth_chart(pd.DataFrame())
    assert result.empty
    mock_info.assert_called_once()
    mock_plot.assert_not_called()

    # 2. Single month (no valid growth) shows unavailable message, no empty plot.
    single_df = _make_sales_frame(
        [{"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0}]
    )
    with (
        patch.object(charts, "get_verified_calendar_months", return_value=None),
        patch.object(charts.st, "markdown"),
        patch.object(charts.st, "container", side_effect=lambda **_kw: nullcontext()),
        patch.object(charts.st, "info") as mock_info,
        patch.object(charts, "render_rich_chart") as mock_plot,
    ):
        result = charts.render_monthly_growth_chart(single_df)
    assert len(result) == 1
    mock_info.assert_called_once()
    mock_plot.assert_not_called()

    # 3. Passing trend_df skips recomputing monthly_revenue and renders chart.
    multi_df = _make_sales_frame(
        [
            {"date": "2026-01-10", "order_id": "O-1", "net_revenue": 1000.0},
            {"date": "2026-02-10", "order_id": "O-2", "net_revenue": 1200.0},
        ]
    )
    precomputed = monthly_revenue(multi_df)
    with (
        patch.object(charts, "compute_monthly_revenue_trend") as mock_compute,
        patch.object(charts.st, "markdown"),
        patch.object(charts.st, "container", side_effect=lambda **_kw: nullcontext()),
        patch.object(charts, "render_rich_chart") as mock_plot,
    ):
        result = charts.render_monthly_growth_chart(multi_df, trend_df=precomputed)
    mock_compute.assert_not_called()
    mock_plot.assert_called_once()
    assert len(result) == 2
