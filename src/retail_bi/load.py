
"""
Warehouse & dimensional modeling layer for Atlas Retail BI (Student 3).

Implements a DuckDB star schema with:
- Full refresh from cleaned Parquet tables in data/processed/
- Continuous daily dim_date covering the full dataset period
- Strict validation (schema, PK uniqueness/non-null, FK integrity, financials)
- Staging-to-snapshot publishing with atomic warehouse/current.json promotion
- Guaranteed idempotency and failure safety (previous snapshot stays untouched)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict

import duckdb
import pandas as pd
from retail_bi.locking import exclusive_lock
from retail_bi.config import config

logger = logging.getLogger(__name__)


class WarehouseError(Exception):
    """Raised when warehouse build, validation, or publishing fails."""


@dataclass(frozen=True)
class SnapshotManifest:
    run_id: str
    snapshot_file: str
    snapshot_path: str
    published_at: str
    table_counts: Dict[str, int]
    total_net_revenue: float
    total_cost: float
    total_gross_profit: float
    quality_report_path: str | None = None


REQUIRED_COLUMNS: Dict[str, list[str]] = {
    "dim_date": ["date_id", "date", "year", "quarter", "month", "day", "weekday"],
    "dim_product": ["product_id", "product_name", "category", "unit_cost_mad"],
    "dim_customer": ["customer_id", "customer_name", "segment", "city"],
    "dim_store": ["store_id", "store_name", "city", "region"],
    "fact_sales": [
        "line_id",
        "order_id",
        "date_id",
        "product_id",
        "customer_id",
        "store_id",
        "quantity",
        "unit_price_mad",
        "discount_rate",
        "unit_cost_mad",
        "net_revenue",
        "cost",
        "gross_profit",
    ],
}


def build_dim_date(sales_df: pd.DataFrame) -> pd.DataFrame:
    """Create every configured calendar day, including days without sales."""
    date_col = next(
        (c for c in ("order_date", "sale_date", "date") if c in sales_df.columns),
        None,
    )
    if date_col is not None:
        dates = pd.to_datetime(sales_df[date_col], errors="raise")
    elif "date_id" in sales_df.columns:
        dates = pd.to_datetime(sales_df["date_id"].astype(str), format="%Y%m%d", errors="raise")
    else:
        raise WarehouseError(
            "fact_sales parquet must include a date column ('order_date', 'sale_date', 'date') "
            f"or 'date_id'. Found columns: {list(sales_df.columns)}"
        )

    all_days = pd.date_range(
        start=config.start_date,
        end=config.end_date,
        freq="D",
    )

    if dates.isna().any() or not dates.between(pd.Timestamp(config.start_date),
                                             pd.Timestamp(config.end_date)).all():
        raise WarehouseError("Fact dates are outside the configured dataset period")

    return pd.DataFrame(
        {
            "date_id": all_days.strftime("%Y%m%d").astype("int32"),
            "date": all_days.date,
            "year": all_days.year.astype("int16"),
            "quarter": all_days.quarter.astype("int8"),
            "month": all_days.month.astype("int8"),
            "day": all_days.day.astype("int8"),
            "weekday": all_days.day_name(),
        }
    )

def _prepare_fact_sales(sales_df: pd.DataFrame) -> pd.DataFrame:
    """Derive date_id (YYYYMMDD) if absent and enforce required fact columns."""
    df = sales_df.copy()

    if "date_id" not in df.columns:
        date_col = next(
            (c for c in ("order_date", "sale_date", "date") if c in df.columns),
            None,
        )
        if date_col is None:
            raise WarehouseError("Cannot derive 'date_id': no date column found in fact_sales.")
        df["date_id"] = (
            pd.to_datetime(df[date_col], errors="raise").dt.strftime("%Y%m%d").astype("int32")
        )

    missing = [c for c in REQUIRED_COLUMNS["fact_sales"] if c not in df.columns]
    if missing:
        raise WarehouseError(f"fact_sales missing required columns: {missing}")

    return df[REQUIRED_COLUMNS["fact_sales"]].copy()


def _create_tables(
    con: duckdb.DuckDBPyConnection,
    dim_date: pd.DataFrame,
    dim_product: pd.DataFrame,
    dim_customer: pd.DataFrame,
    dim_store: pd.DataFrame,
    fact_sales: pd.DataFrame,
) -> None:
    """Create star-schema tables in DuckDB from DataFrames."""
    tables = {
        "dim_date": dim_date,
        "dim_product": dim_product,
        "dim_customer": dim_customer,
        "dim_store": dim_store,
        "fact_sales": fact_sales,
    }
    for name, df in tables.items():
        tmp_view = f"_tmp_{name}"
        con.register(tmp_view, df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM {tmp_view}")
        con.unregister(tmp_view)


def validate_warehouse(
    con: duckdb.DuckDBPyConnection,
) -> tuple[Dict[str, int], float, float, float]:
    """Validate schema completeness, PK uniqueness, FK integrity, and financials."""
    existing_tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    for table_name, req_cols in REQUIRED_COLUMNS.items():
        if table_name not in existing_tables:
            raise WarehouseError(f"Missing required table: {table_name}")
        existing_cols = [r[0] for r in con.execute(f"DESCRIBE {table_name}").fetchall()]
        missing = [c for c in req_cols if c not in existing_cols]
        if missing:
            raise WarehouseError(f"Table '{table_name}' missing columns: {missing}")

    pk_map = {
        "dim_date": "date_id",
        "dim_product": "product_id",
        "dim_customer": "customer_id",
        "dim_store": "store_id",
        "fact_sales": "line_id",
    }
    table_counts: Dict[str, int] = {}
    for table_name, pk_col in pk_map.items():
        total, distinct_cnt, null_cnt = con.execute(
            f"""
            SELECT
                COUNT(*),
                COUNT(DISTINCT {pk_col}),
                SUM(CASE WHEN {pk_col} IS NULL THEN 1 ELSE 0 END)
            FROM {table_name}
            """
        ).fetchone()
        if null_cnt and null_cnt > 0:
            raise WarehouseError(f"Null primary key in {table_name}.{pk_col}")
        if total != distinct_cnt:
            raise WarehouseError(
                f"Duplicate primary key in {table_name}.{pk_col}: "
                f"{total} rows vs {distinct_cnt} distinct"
            )
        table_counts[table_name] = int(total)

    fk_checks = [
        ("date_id", "dim_date", "date_id"),
        ("product_id", "dim_product", "product_id"),
        ("customer_id", "dim_customer", "customer_id"),
        ("store_id", "dim_store", "store_id"),
    ]
    for fk_col, dim_table, dim_pk in fk_checks:
        orphans = con.execute(
            f"""
            SELECT COUNT(*)
            FROM fact_sales f
            LEFT JOIN {dim_table} d ON f.{fk_col} = d.{dim_pk}
            WHERE d.{dim_pk} IS NULL
            """
        ).fetchone()[0]
        if orphans > 0:
            raise WarehouseError(
                f"Orphan foreign keys: {orphans} rows in fact_sales.{fk_col} "
                f"missing in {dim_table}.{dim_pk}"
            )

    total_rev, total_cost, total_profit = con.execute(
        """
        SELECT
            COALESCE(ROUND(SUM(net_revenue), 2), 0.0),
            COALESCE(ROUND(SUM(cost), 2), 0.0),
            COALESCE(ROUND(SUM(gross_profit), 2), 0.0)
        FROM fact_sales
        """
    ).fetchone()

    if abs((total_rev - total_cost) - total_profit) > 0.05:
        raise WarehouseError(
            f"Financial reconciliation failed: {total_rev} - {total_cost} != {total_profit}"
        )

    return table_counts, float(total_rev), float(total_cost), float(total_profit)


def read_current_manifest(warehouse_dir: Path | str = Path("warehouse")) -> dict[str, Any]:
    """Read warehouse/current.json pointer to the active published snapshot."""
    manifest_path = Path(warehouse_dir) / "current.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No published warehouse manifest found at {manifest_path}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON via a temp file + os.replace."""
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def load_and_publish(
    processed_dir: Path | str = Path("data/processed"),
    warehouse_dir: Path | str = Path("warehouse"),
    run_id: str | None = None,
) -> SnapshotManifest:
    """Serialize all warehouse publishers, including direct Python API callers."""
    with exclusive_lock(Path(warehouse_dir) / ".publish.lock"):
        return _load_and_publish(processed_dir, warehouse_dir, run_id)


def _load_and_publish(
    processed_dir: Path | str,
    warehouse_dir: Path | str,
    run_id: str | None,
) -> SnapshotManifest:
    """
    Full-refresh ETL load into a staging DuckDB snapshot, validate integrity,
    promote to an immutable versioned snapshot file, and atomically update
    warehouse/current.json.
    """
    processed_dir = Path(processed_dir)
    warehouse_dir = Path(warehouse_dir)
    warehouse_dir.mkdir(parents=True, exist_ok=True)

    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    staging_path = warehouse_dir / f".staging_{run_id}.duckdb"
    snapshot_file = f"atlas_retail_{run_id}.duckdb"
    snapshot_path = warehouse_dir / snapshot_file
    manifest_path = warehouse_dir / "current.json"

    if staging_path.exists() or snapshot_path.exists():
        raise WarehouseError(f"Run ID already exists: {run_id}")

    try:
        fact_raw = pd.read_parquet(processed_dir / "fact_sales.parquet")
        dim_product = pd.read_parquet(processed_dir / "dim_product.parquet")[
            REQUIRED_COLUMNS["dim_product"]
        ].copy()
        dim_customer = pd.read_parquet(processed_dir / "dim_customer.parquet")[
            REQUIRED_COLUMNS["dim_customer"]
        ].copy()
        dim_store = pd.read_parquet(processed_dir / "dim_store.parquet")[
            REQUIRED_COLUMNS["dim_store"]
        ].copy()

        dim_date = build_dim_date(fact_raw)
        fact_sales = _prepare_fact_sales(fact_raw)

        # Build and validate inside staging DuckDB file
        with duckdb.connect(str(staging_path)) as con:
            _create_tables(con, dim_date, dim_product, dim_customer, dim_store, fact_sales)
            table_counts, total_rev, total_cost, total_profit = validate_warehouse(con)

        # Connection closed -> atomically promote staging to versioned snapshot
        os.replace(staging_path, snapshot_path)

        # Atomically update warehouse/current.json pointer
        manifest = SnapshotManifest(
            run_id=run_id,
            snapshot_file=snapshot_file,
            snapshot_path=str(snapshot_path),
            published_at=datetime.now(timezone.utc).isoformat(),
            table_counts=table_counts,
            total_net_revenue=total_rev,
            total_cost=total_cost,
            total_gross_profit=total_profit,
            quality_report_path=(str((processed_dir / "quality_report.json").resolve())
                                 if (processed_dir / "quality_report.json").exists() else None),
        )
        _atomic_write_json(manifest_path, asdict(manifest))
        logger.info("Published warehouse snapshot %s (%s)", snapshot_file, run_id)
        return manifest

    except Exception:
        if staging_path.exists():
            staging_path.unlink(missing_ok=True)
        raise

