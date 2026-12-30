from retail_bi.analytics.comparison import compare_previous_period


def test_prior_period_uses_same_filters(analytics_df):
    result = compare_previous_period(analytics_df, "2026-02-01", "2026-02-28", category="Electronics")
    assert result["current"]["net_revenue"] == 0
    assert result["previous"] is None  # Jan 4 predates fixture coverage (Jan 10)
    analytics_df.attrs["coverage_bounds"] = ("2026-01-01", "2026-03-31")
    result = compare_previous_period(analytics_df, "2026-02-01", "2026-02-28", category="Electronics")
    assert result["previous"]["net_revenue"] == 12000
    assert result["revenue_change_pct"] == -100


def test_zero_baseline_is_na(analytics_df):
    result = compare_previous_period(analytics_df, "2026-03-01", "2026-03-05", category="Electronics")
    assert result["baseline_covered"]
    assert result["revenue_change_pct"] is None
