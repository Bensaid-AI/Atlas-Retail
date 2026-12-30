"""Tests for KPI calculations, data quality guards, and DuckDB access (kpis.py)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from retail_bi.analytics import (
    AnalyticsEngine,
    DataAccessError,
    SchemaValidationError,
    calculate_active_customers,
    calculate_all_kpis,
    calculate_average_order_value,
    calculate_cogs,
    calculate_gross_margin,
    calculate_gross_profit,
    calculate_monthly_growth,
    calculate_net_revenue,
    calculate_order_count,
    calculate_repeat_purchase_rate,
    calculate_units_sold,
    iter_analytical_chunks,
    iter_dataframe_chunks,
    load_analytical_data,
    load_calendar_months,
)
from retail_bi.load import load_and_publish


def test_known_dataset_all_kpis(analytics_df: pd.DataFrame) -> None:
    assert calculate_net_revenue(analytics_df) == pytest.approx(24000.0)
    assert calculate_cogs(analytics_df) == pytest.approx(17850.0)
    assert calculate_gross_profit(analytics_df) == pytest.approx(6150.0)
    assert calculate_gross_margin(analytics_df) == pytest.approx(25.625)
    assert calculate_order_count(analytics_df) == 4
    assert calculate_average_order_value(analytics_df) == pytest.approx(6000.0)
    assert calculate_units_sold(analytics_df) == 8
    assert calculate_active_customers(analytics_df) == 3
    assert calculate_repeat_purchase_rate(analytics_df) == pytest.approx(100.0 / 3.0)

    summary = calculate_all_kpis(analytics_df)
    assert summary["net_revenue"] == pytest.approx(24000.0)
    assert summary["cogs"] == pytest.approx(17850.0)
    assert summary["gross_profit"] == pytest.approx(6150.0)
    assert summary["gross_margin"] == pytest.approx(25.625)
    assert summary["order_count"] == 4
    assert summary["average_order_value"] == pytest.approx(6000.0)
    assert summary["units_sold"] == 8
    assert summary["active_customers"] == 3
    assert summary["repeat_purchase_rate"] == pytest.approx(100.0 / 3.0)
    assert summary["currency"] == "MAD"


def test_empty_dataframe_kpis(empty_analytics_df: pd.DataFrame) -> None:
    summary = calculate_all_kpis(empty_analytics_df)
    assert summary["net_revenue"] == 0.0
    assert summary["cogs"] == 0.0
    assert summary["gross_profit"] == 0.0
    assert summary["gross_margin"] is None
    assert summary["order_count"] == 0
    assert summary["average_order_value"] is None
    assert summary["units_sold"] == 0
    assert summary["active_customers"] == 0
    assert summary["repeat_purchase_rate"] is None


def test_zero_revenue_kpis(analytics_df: pd.DataFrame) -> None:
    zero_df = analytics_df.iloc[0:2].copy()
    zero_df["net_revenue"] = 0.0
    zero_df["cost"] = 100.0
    zero_df["gross_profit"] = -100.0

    assert calculate_net_revenue(zero_df) == 0.0
    assert calculate_gross_margin(zero_df) is None
    assert calculate_average_order_value(zero_df) == 0.0


def test_multi_line_single_order_not_double_counted(analytics_df: pd.DataFrame) -> None:
    # C3 placed ONE order (O4) with TWO sales lines (L5, L6).
    c3_df = analytics_df.loc[analytics_df["customer_id"] == "C3"].copy()
    assert len(c3_df) == 2
    assert calculate_order_count(c3_df) == 1
    assert calculate_average_order_value(c3_df) == pytest.approx(11000.0)
    assert calculate_repeat_purchase_rate(c3_df) == pytest.approx(0.0)


def test_multiple_orders_same_customer_repeat_rate() -> None:
    df = pd.DataFrame(
        {
            "line_id": ["L1", "L2", "L3", "L4"],
            "order_id": ["O1", "O2", "O3", "O3"],
            "customer_id": ["C1", "C1", "C2", "C2"],
            "quantity": [1, 1, 1, 1],
            "net_revenue": [100.0, 200.0, 50.0, 50.0],
            "cost": [60.0, 120.0, 30.0, 30.0],
        }
    )
    # C1 has 2 orders (repeat), C2 has 1 order across 2 lines (not repeat).
    assert calculate_active_customers(df) == 2
    assert calculate_order_count(df) == 3
    assert calculate_repeat_purchase_rate(df) == pytest.approx(50.0)


def test_zero_previous_month_revenue_and_gap_growth() -> None:
    monthly = pd.DataFrame(
        {
            "year_month": ["2026-01", "2026-02", "2026-04", "2026-05"],
            "net_revenue": [0.0, 500.0, 1000.0, 800.0],
        }
    )
    result = calculate_monthly_growth(monthly)
    # 2026-01: no previous month
    assert pd.isna(result.loc[0, "monthly_growth_pct"])
    # 2026-02: previous month revenue is 0.0 -> N/A
    assert pd.isna(result.loc[1, "monthly_growth_pct"])
    # 2026-04: missing 2026-03 -> N/A (must NOT compare against 2026-02!)
    assert pd.isna(result.loc[2, "monthly_growth_pct"])
    # 2026-05: negative growth vs 2026-04 -> (800 - 1000) / 1000 * 100 = -20.0
    assert result.loc[3, "monthly_growth_pct"] == pytest.approx(-20.0)


def test_invalid_schema_and_corrupt_financials(analytics_df: pd.DataFrame) -> None:
    with pytest.raises(SchemaValidationError, match="net_revenue"):
        calculate_all_kpis(analytics_df.drop(columns=["net_revenue"]))

    dup_df = pd.concat([analytics_df.iloc[[0]], analytics_df.iloc[[0]]], ignore_index=True)
    with pytest.raises(SchemaValidationError, match="Duplicate 'line_id'"):
        calculate_net_revenue(dup_df)

    nan_df = analytics_df.copy()
    nan_df.loc[0, "net_revenue"] = float("nan")
    with pytest.raises(SchemaValidationError, match="null value"):
        calculate_net_revenue(nan_df)


def test_cancelled_status_rows_excluded(analytics_df: pd.DataFrame) -> None:
    df = analytics_df.iloc[[0, 1]].copy()
    df["status"] = ["completed", "cancelled"]
    assert calculate_net_revenue(df) == pytest.approx(10000.0)


def test_duckdb_warehouse_integration_and_chunk_generator(tmp_path: Path) -> None:
    """Verify full compatibility with Student 3's published DuckDB star schema."""
    processed_dir = tmp_path / "processed"
    warehouse_dir = tmp_path / "warehouse"
    processed_dir.mkdir()

    pd.DataFrame(
        {
            "product_id": ["P001", "P002"],
            "product_name": ["Laptop", "Mouse"],
            "category": ["Electronics", "Accessories"],
            "unit_cost_mad": [5000.0, 100.0],
        }
    ).to_parquet(processed_dir / "dim_product.parquet", index=False)

    pd.DataFrame(
        {
            "customer_id": ["C001"],
            "customer_name": ["Amina"],
            "segment": ["VIP"],
            "city": ["Casablanca"],
        }
    ).to_parquet(processed_dir / "dim_customer.parquet", index=False)

    pd.DataFrame(
        {
            "store_id": ["S001"],
            "store_name": ["Atlas Agadir"],
            "city": ["Agadir"],
            "region": ["Souss-Massa"],
        }
    ).to_parquet(processed_dir / "dim_store.parquet", index=False)

    pd.DataFrame(
        {
            "line_id": ["L001", "L002"],
            "order_id": ["O001", "O002"],
            "order_date": ["2026-01-05", "2026-03-10"],
            "product_id": ["P001", "P002"],
            "customer_id": ["C001", "C001"],
            "store_id": ["S001", "S001"],
            "quantity": [1, 2],
            "unit_price_mad": [7000.0, 200.0],
            "discount_rate": [0.0, 0.0],
            "unit_cost_mad": [5000.0, 100.0],
            "net_revenue": [7000.0, 400.0],
            "cost": [5000.0, 200.0],
            "gross_profit": [2000.0, 200.0],
        }
    ).to_parquet(processed_dir / "fact_sales.parquet", index=False)

    load_and_publish(processed_dir, warehouse_dir, run_id="test_analytics")

    loaded = load_analytical_data(warehouse_dir=warehouse_dir, store_city="Agadir")
    assert len(loaded) == 2
    assert set(loaded["customer_city"]) == {"Casablanca"}
    assert set(loaded["store_city"]) == {"Agadir"}
    assert set(loaded["customer_segment"]) == {"VIP"}

    # Full configured calendar; February 2026 is a verified no-sales month.
    months = load_calendar_months(warehouse_dir=warehouse_dir)
    assert list(months.astype(str)) == list(pd.period_range("2025-01", "2026-11", freq="M").astype(str))

    engine = AnalyticsEngine.from_warehouse(warehouse_dir=warehouse_dir)
    from retail_bi.analytics.models import FilterCriteria
    trend = engine.monthly_trends(FilterCriteria(start_date="2026-01-01", end_date="2026-03-31"))
    assert list(trend["data_status"]) == ["observed", "verified_zero", "observed"]
    assert trend.loc[1, "net_revenue"] == 0.0

    # Generator streaming checks
    chunks = list(iter_analytical_chunks(warehouse_dir=warehouse_dir, chunk_size=1))
    assert len(chunks) == 2
    assert sum(len(c) for c in chunks) == 2

    df_chunks = list(iter_dataframe_chunks(loaded, chunk_size=1))
    assert len(df_chunks) == 2

    with pytest.raises(DataAccessError):
        load_analytical_data(db_path=tmp_path / "missing.duckdb")


def test_kpis_compatibility_module_reexports() -> None:
    from retail_bi import kpis as compat_kpis

    assert compat_kpis.calculate_all_kpis is calculate_all_kpis
