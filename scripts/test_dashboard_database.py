"""Connection verification test for the Atlas Retail Streamlit database module.

Verifies that ``dashboard.utils.database`` connects read-only to the actual
published DuckDB warehouse snapshot, inspects all tables and columns, loads
``fact_sales`` and required dimension tables, and reports any issues.

Usage:
    python scripts/test_dashboard_database.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb

# Ensure project root is importable when running this script directly.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.utils.database import (  # noqa: E402
    DIMENSION_TABLES,
    FACT_TABLE,
    get_connection,
    get_database_info,
    get_database_path,
    load_dimensions,
    load_sales,
)
from retail_bi.analytics.exceptions import DataAccessError  # noqa: E402


def main() -> int:
    print("=" * 76)
    print("ATLAS RETAIL BI — DASHBOARD DATABASE CONNECTION TEST")
    print("=" * 76)

    try:
        # 1. Resolve path and verify read-only connection
        db_path = get_database_path()
        print(f"\n[1] Database path : {db_path}")

        with get_connection() as con:
            check_row = con.execute("SELECT 1").fetchone()
            assert check_row == (1,), f"Unexpected probe result: {check_row}"

            # Confirm read-only enforcement without modifying the warehouse
            read_only_enforced = False
            try:
                con.execute("CREATE TABLE _ro_check (id INT)")
            except duckdb.InvalidInputException:
                read_only_enforced = True
            except duckdb.Error:
                read_only_enforced = True

        print(f"    Connection    : OK (read_only={read_only_enforced})")
        if not read_only_enforced:
            print("    WARNING       : Database connection did not block write attempt!")
            return 1

        # 2 & 3. Display all available tables, row counts, columns, and data types
        info = get_database_info()
        print(f"    File size     : {info['file_size_bytes']:,} bytes")
        print(f"    DuckDB ver.   : {info['duckdb_version']}")

        manifest = info.get("manifest")
        if manifest:
            print(f"    Active run_id : {manifest.get('run_id')}")
            print(f"    Published at  : {manifest.get('published_at')}")

        tables = info["tables"]
        print(f"\n[2] Available tables ({len(tables)}): {', '.join(tables)}")

        print("\n[3] Table schemas (columns and data types):")
        for table_name in tables:
            row_count = info["row_counts"].get(table_name, 0)
            print(f"\n    Table: {table_name} ({row_count:,} rows)")
            for col in info["columns"][table_name]:
                print(f"      - {col['name']:<20} {col['type']}")

        # 4, 5 & 6. Load fact_sales, print count and first 5 rows
        print(f"\n[4] Loading '{FACT_TABLE}' via load_sales()...")
        sales_df = load_sales()
        print(f"[5] Total records in '{FACT_TABLE}': {len(sales_df):,}")
        print(f"    Columns ({len(sales_df.columns)}): {list(sales_df.columns)}")
        print(f"\n[6] First 5 rows of '{FACT_TABLE}':")
        print(sales_df.head(5).to_string(index=False))

        # 7. Confirm all required dimension tables are available and loadable
        print("\n[7] Checking required dimension tables:")
        available_set = set(tables)
        missing_dims = [dim for dim in DIMENSION_TABLES if dim not in available_set]

        for dim_name in DIMENSION_TABLES:
            status = "AVAILABLE" if dim_name in available_set else "MISSING"
            print(f"    - {dim_name:<15} : {status}")

        if missing_dims:
            print(f"\nFAILED: Missing required dimension table(s): {missing_dims}")
            return 1

        dimensions = load_dimensions()
        print("\n    Loaded dimensions summary:")
        for dim_name, dim_df in dimensions.items():
            print(f"      - {dim_name:<15} : {len(dim_df):>6,} rows | columns={list(dim_df.columns)}")

        if info["missing_required_tables"]:
            print(
                f"\nFAILED: Missing required table(s): {info['missing_required_tables']}"
            )
            return 1

        print("\n" + "=" * 76)
        print("RESULT: SUCCESS — Streamlit dashboard database connection verified.")
        print("=" * 76)
        return 0

    except DataAccessError as exc:
        print(f"\nCONNECTION / DATA ACCESS ERROR: {exc}")
        return 1
    except Exception as exc:  # pragma: no cover - safety net for CLI reporting
        print(f"\nUNEXPECTED ERROR ({type(exc).__name__}): {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
