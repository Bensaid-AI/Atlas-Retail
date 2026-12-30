# Atlas Retail BI — Warehouse Design Decisions

## 1. Star Schema
- Centered on `fact_sales` surrounded by four conformed dimensions: `dim_date`, `dim_product`, `dim_customer`, and `dim_store`.
- Grain of `fact_sales` is **one valid completed order line**, preventing double-counting across multi-line orders.
- `dim_date` includes every calendar day in the dataset period (`YYYYMMDD` integer PK) so time-series rollups and growth comparisons never skip quiet days.

## 2. Full Refresh
- Mandatory implementation uses a **full refresh**: every run reads its cleaned Parquet files from `data/processed/<run_id>/` and builds all five DuckDB tables from scratch.
- Each run keeps its own processed and rejected outputs. The manifest links the quality report for the published snapshot; a failed later attempt cannot replace that evidence.

## 3. Idempotency
- Rerunning `load_and_publish()` on identical cleaned Parquet inputs always yields:
  - Identical table row counts
  - Zero duplicate primary keys
  - Identical `net_revenue`, `cost`, and `gross_profit` totals

## 4. Staging & Snapshot Publishing (`warehouse/current.json`)
1. Build tables inside a temporary staging file: `warehouse/.staging_<run_id>.duckdb`.
2. Run `validate_warehouse()` to enforce required columns, non-null unique PKs, zero orphan FKs, and financial reconciliation (`net_revenue - cost == gross_profit`).
3. On failure, close the connection, delete the staging file, and leave `warehouse/current.json` untouched so the previous valid snapshot remains active.
4. On success, close the connection, atomically rename staging to `warehouse/atlas_retail_<run_id>.duckdb` via `os.replace`, and atomically update `warehouse/current.json`.

## 5. Read / Write Coordination
- Writers always close their DuckDB connection inside a context manager before renaming files.
- Versioned snapshots prevent overwriting a `.duckdb` file that readers (e.g., Streamlit) currently have open.
- Readers resolve the active snapshot via `warehouse/current.json` and open it with `read_only=True`.
- Full ETL runs hold `warehouse/.etl.lock`; standalone publication holds `.publish.lock`.
  Locks use operating-system locking (`msvcrt` on Windows, `flock` on POSIX), fail
  immediately for competing processes and release automatically on exit/crash.
  Persistent lock files must not be deleted while a writer is active.
- Every date from 2025-01-01 to 2026-11-30 is included, even if boundary days have no sales.
- Prefect task results are not cached or persisted; each refresh must reread sources
  and rerun validation. Only transient extraction failures qualify for retries.
