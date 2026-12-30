from pathlib import Path
import duckdb
import pandas as pd
import pytest

from retail_bi.load import (
    REQUIRED_COLUMNS,
    WarehouseError,
    load_and_publish,
    read_current_manifest,
)


def _write_clean_processed(processed_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)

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
            "segment": ["Retail"],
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
            "order_date": ["2025-01-01", "2025-01-03"],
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


def test_pipeline_twice_is_idempotent(tmp_path: Path) -> None:
    """Run load_and_publish() twice and verify counts, totals, and rows do not change."""
    processed_dir = tmp_path / "processed"
    warehouse_dir = tmp_path / "warehouse"
    _write_clean_processed(processed_dir)

    m1 = load_and_publish(processed_dir, warehouse_dir, run_id="run_001")
    m2 = load_and_publish(processed_dir, warehouse_dir, run_id="run_002")

    assert m1.table_counts == m2.table_counts
    assert m1.table_counts["dim_date"] == 699  # Full project period, including no-sale days
    assert m1.total_net_revenue == m2.total_net_revenue == 7400.0
    assert m1.total_cost == m2.total_cost == 5200.0
    assert m1.total_gross_profit == m2.total_gross_profit == 2200.0

    with (
        duckdb.connect(m1.snapshot_path, read_only=True) as con1,
        duckdb.connect(m2.snapshot_path, read_only=True) as con2,
    ):
        for table in REQUIRED_COLUMNS:
            df1 = con1.execute(f"SELECT * FROM {table} ORDER BY 1").fetchdf()
            df2 = con2.execute(f"SELECT * FROM {table} ORDER BY 1").fetchdf()
            pd.testing.assert_frame_equal(df1, df2)

    assert read_current_manifest(warehouse_dir)["run_id"] == "run_002"


def test_failed_publish_preserves_previous_snapshot(tmp_path: Path) -> None:
    """A failed load must leave warehouse/current.json pointing to the last valid snapshot."""
    processed_dir = tmp_path / "processed"
    warehouse_dir = tmp_path / "warehouse"
    _write_clean_processed(processed_dir)

    good = load_and_publish(processed_dir, warehouse_dir, run_id="run_good")

    bad_sales = pd.read_parquet(processed_dir / "fact_sales.parquet")
    bad_sales.loc[0, "product_id"] = "UNKNOWN_PRODUCT"
    bad_sales.to_parquet(processed_dir / "fact_sales.parquet", index=False)

    with pytest.raises(WarehouseError, match="Orphan foreign keys"):
        load_and_publish(processed_dir, warehouse_dir, run_id="run_bad")

    current = read_current_manifest(warehouse_dir)
    assert current["run_id"] == good.run_id
    assert current["snapshot_file"] == good.snapshot_file
    assert not list(warehouse_dir.glob(".staging_*"))
