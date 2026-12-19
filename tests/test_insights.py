"""Tests for data-backed business insights and recommendations (insights.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from retail_bi.analytics import generate_business_insights


def test_generate_business_insights_full_dataset(analytics_df: pd.DataFrame) -> None:
    report = generate_business_insights(analytics_df, low_margin_threshold=10.0)

    assert report.status == "ok"
    assert report.row_count == 6
    assert len(report.insights) >= 5
    assert len(report.recommendations) >= 2

    by_id = {ins.insight_id: ins for ins in report.insights}
    assert by_id["top_revenue_category"].evidence["category"] == "Electronics"
    assert by_id["top_revenue_category"].metric_value == pytest.approx(23000.0)

    assert by_id["lowest_margin_category"].evidence["category"] == "Home"
    assert by_id["lowest_margin_category"].metric_value == pytest.approx(-12.5)

    assert by_id["highest_revenue_month"].evidence["year_month"] == "2026-01"
    assert by_id["highest_revenue_month"].metric_value == pytest.approx(12200.0)

    assert by_id["weakest_profit_store"].evidence["store_id"] == "S2"
    assert by_id["weakest_profit_store"].metric_value == pytest.approx(100.0)

    # P3 (3,000 MAD rev, 5% margin) is >= median product rev (1,900 MAD) and < 10% margin.
    assert "high_revenue_low_margin_products" in by_id
    assert by_id["high_revenue_low_margin_products"].evidence["top_exposed_product"] == "Smartwatch Lite"

    assert by_id["repeat_purchase_rate"].metric_value == pytest.approx(33.33, abs=0.01)

    payload = report.to_dict()
    assert payload["status"] == "ok"
    assert isinstance(payload["insights"], list)
    assert isinstance(payload["recommendations"], list)


def test_generate_business_insights_empty_dataset(empty_analytics_df: pd.DataFrame) -> None:
    report = generate_business_insights(empty_analytics_df)
    assert report.status == "insufficient_data"
    assert report.insights == ()
    assert report.recommendations == ()
    assert report.row_count == 0
    assert len(report.notes) >= 1
