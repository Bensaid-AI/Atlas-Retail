"""Read-only DuckDB connection and cached data loaders for the Streamlit dashboard.

This module connects to the active Atlas Retail star-schema warehouse snapshot
published via ``warehouse/current.json`` (reusing ``retail_bi.analytics`` path
resolution and ``retail_bi.load`` manifest loading). It does not modify the
warehouse and does not duplicate existing KPI or analytics calculations.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import streamlit as st

from retail_bi.analytics.data_access import resolve_warehouse_path
from retail_bi.analytics.exceptions import DataAccessError
from retail_bi.load import read_current_manifest

logger = logging.getLogger(__name__)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_WAREHOUSE_DIR: Path = PROJECT_ROOT / "warehouse"

FACT_TABLE: str = "fact_sales"
DIMENSION_TABLES: tuple[str, ...] = (
    "dim_date",
    "dim_product",
    "dim_customer",
    "dim_store",
)
REQUIRED_TABLES: tuple[str, ...] = (FACT_TABLE, *DIMENSION_TABLES)


def _quote_identifier(identifier: str) -> str:
    """Safely double-quote a DuckDB table identifier."""
    return '"' + identifier.replace('"', '""') + '"'


def _file_signature(path: Path) -> tuple[str, int, int]:
    """Build a cache key signature reflecting the file path, mtime, and size."""
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def get_database_path(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> Path:
    """Resolve the active DuckDB warehouse file path.

    When ``db_path`` is omitted, resolves the latest validated snapshot
    referenced by ``warehouse/current.json``.

    Args:
        db_path: Optional explicit path to a ``.duckdb`` file.
        warehouse_dir: Directory containing ``current.json``.

    Returns:
        Resolved absolute ``Path`` to the existing DuckDB file.

    Raises:
        DataAccessError: If the manifest is missing/unreadable or the target
            database file does not exist or is not a file.
    """
    resolved = resolve_warehouse_path(
        db_path=db_path,
        warehouse_dir=Path(warehouse_dir),
    ).resolve()

    if not resolved.exists():
        raise DataAccessError(f"DuckDB database file not found: {resolved}")
    if not resolved.is_file():
        raise DataAccessError(f"DuckDB database path is not a file: {resolved}")

    return resolved


def get_connection(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> duckdb.DuckDBPyConnection:
    """Open a read-only connection to the Atlas Retail DuckDB warehouse.

    Callers should manage the returned connection with a context manager so it
    is closed promptly after use::

        with get_connection() as con:
            tables = con.execute("SHOW TABLES").fetchall()

    Args:
        db_path: Optional explicit path to a ``.duckdb`` file.
        warehouse_dir: Directory containing ``current.json``.

    Returns:
        Read-only ``duckdb.DuckDBPyConnection``.

    Raises:
        DataAccessError: If the database file cannot be found or opened.
    """
    resolved = get_database_path(db_path=db_path, warehouse_dir=warehouse_dir)
    try:
        connection = duckdb.connect(str(resolved), read_only=True)
    except (duckdb.Error, OSError) as exc:
        logger.exception("Failed to connect to DuckDB database at %s", resolved)
        raise DataAccessError(
            f"Unable to open DuckDB database '{resolved}' in read-only mode: {exc}"
        ) from exc

    logger.debug("Opened read-only DuckDB connection: %s", resolved)
    return connection


def _list_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Return sorted list of table names in the connected DuckDB database."""
    rows = con.execute("SHOW TABLES").fetchall()
    return sorted(str(row[0]) for row in rows)


def _require_tables(
    con: duckdb.DuckDBPyConnection,
    required_tables: tuple[str, ...],
    db_path: Path,
) -> list[str]:
    """Verify required tables exist and return all available table names."""
    available = _list_tables(con)
    available_set = set(available)
    missing = [table for table in required_tables if table not in available_set]
    if missing:
        raise DataAccessError(
            f"Missing required table(s) in DuckDB database '{db_path}': "
            f"{missing}. Available tables: {available}"
        )
    return available


@st.cache_data(show_spinner=False)
def _load_sales_cached(resolved_path: str, mtime_ns: int, size_bytes: int) -> pd.DataFrame:
    """Cached internal loader for ``fact_sales`` keyed by snapshot signature."""
    del mtime_ns, size_bytes  # Used solely to invalidate cache when file changes.
    db_file = Path(resolved_path)
    try:
        with get_connection(db_path=db_file) as con:
            _require_tables(con, (FACT_TABLE,), db_file)
            df = con.execute(f"SELECT * FROM {_quote_identifier(FACT_TABLE)}").fetchdf()
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(
            f"Failed to load table '{FACT_TABLE}' from '{db_file}': {exc}"
        ) from exc

    logger.info("Loaded %d row(s) from '%s'.", len(df), FACT_TABLE)
    return df


def load_sales(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.DataFrame:
    """Load the ``fact_sales`` table into a Pandas DataFrame (cached by Streamlit).

    Preserves the exact column names defined in the DuckDB warehouse.

    Args:
        db_path: Optional explicit path to a ``.duckdb`` file.
        warehouse_dir: Directory containing ``current.json``.

    Returns:
        Pandas DataFrame containing all rows and columns of ``fact_sales``.

    Raises:
        DataAccessError: If the database cannot be opened or ``fact_sales`` is missing.
    """
    resolved = get_database_path(db_path=db_path, warehouse_dir=warehouse_dir)
    resolved_str, mtime_ns, size_bytes = _file_signature(resolved)
    return _load_sales_cached(resolved_str, mtime_ns, size_bytes)


@st.cache_data(show_spinner=False)
def _load_dimensions_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
) -> dict[str, pd.DataFrame]:
    """Cached internal loader for all required dimension tables in one connection."""
    del mtime_ns, size_bytes  # Used solely to invalidate cache when file changes.
    db_file = Path(resolved_path)
    dimensions: dict[str, pd.DataFrame] = {}
    try:
        with get_connection(db_path=db_file) as con:
            _require_tables(con, DIMENSION_TABLES, db_file)
            for table_name in DIMENSION_TABLES:
                dimensions[table_name] = con.execute(
                    f"SELECT * FROM {_quote_identifier(table_name)}"
                ).fetchdf()
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(
            f"Failed to load dimension tables from '{db_file}': {exc}"
        ) from exc

    logger.info(
        "Loaded %d dimension table(s): %s",
        len(dimensions),
        {name: len(df) for name, df in dimensions.items()},
    )
    return dimensions


def load_dimensions(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> dict[str, pd.DataFrame]:
    """Load all dashboard dimension tables in a single read-only connection.

    Preserves the exact column names defined in the DuckDB warehouse and uses
    Streamlit caching so repeated dashboard reruns do not reopen the database.

    Args:
        db_path: Optional explicit path to a ``.duckdb`` file.
        warehouse_dir: Directory containing ``current.json``.

    Returns:
        Dictionary mapping each dimension table name (``dim_date``,
        ``dim_product``, ``dim_customer``, ``dim_store``) to its DataFrame.

    Raises:
        DataAccessError: If the database cannot be opened or any required
            dimension table is missing.
    """
    resolved = get_database_path(db_path=db_path, warehouse_dir=warehouse_dir)
    resolved_str, mtime_ns, size_bytes = _file_signature(resolved)
    return _load_dimensions_cached(resolved_str, mtime_ns, size_bytes)


@st.cache_data(show_spinner=False)
def _get_database_info_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
    warehouse_dir_str: str | None,
) -> dict[str, Any]:
    """Cached internal inspector returning schema metadata and debug info."""
    del mtime_ns  # Used solely to invalidate cache when file changes.
    db_file = Path(resolved_path)

    manifest: dict[str, Any] | None = None
    if warehouse_dir_str is not None:
        try:
            manifest = read_current_manifest(Path(warehouse_dir_str))
        except (FileNotFoundError, OSError, ValueError):
            manifest = None

    row_counts: dict[str, int] = {}
    columns: dict[str, list[dict[str, Any]]] = {}
    schema: dict[str, dict[str, str]] = {}

    try:
        with get_connection(db_path=db_file) as con:
            tables = _list_tables(con)
            for table_name in tables:
                quoted = _quote_identifier(table_name)
                count_row = con.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()
                row_counts[table_name] = int(count_row[0]) if count_row else 0

                described = con.execute(f"DESCRIBE {quoted}").fetchall()
                table_cols: list[dict[str, Any]] = []
                table_schema: dict[str, str] = {}
                for col in described:
                    col_name = str(col[0])
                    col_type = str(col[1])
                    table_cols.append(
                        {
                            "name": col_name,
                            "type": col_type,
                            "null": col[2],
                            "key": col[3],
                            "default": col[4],
                        }
                    )
                    table_schema[col_name] = col_type
                columns[table_name] = table_cols
                schema[table_name] = table_schema
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(
            f"Failed to inspect schema metadata for '{db_file}': {exc}"
        ) from exc

    available_set = set(tables)
    missing_required = [t for t in REQUIRED_TABLES if t not in available_set]

    return {
        "database_path": str(db_file),
        "file_size_bytes": size_bytes,
        "read_only": True,
        "duckdb_version": duckdb.__version__,
        "manifest": manifest,
        "tables": tables,
        "required_tables": list(REQUIRED_TABLES),
        "missing_required_tables": missing_required,
        "row_counts": row_counts,
        "columns": columns,
        "schema": schema,
    }


def get_database_info(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> dict[str, Any]:
    """Return available tables, columns, data types, row counts, and debug info.

    Args:
        db_path: Optional explicit path to a ``.duckdb`` file.
        warehouse_dir: Directory containing ``current.json``.

    Returns:
        Dictionary with keys ``database_path``, ``file_size_bytes``,
        ``read_only``, ``duckdb_version``, ``manifest``, ``tables``,
        ``required_tables``, ``missing_required_tables``, ``row_counts``,
        ``columns``, and ``schema``.

    Raises:
        DataAccessError: If the database cannot be located, opened, or inspected.
    """
    resolved = get_database_path(db_path=db_path, warehouse_dir=warehouse_dir)
    resolved_str, mtime_ns, size_bytes = _file_signature(resolved)
    manifest_dir = str(Path(warehouse_dir)) if db_path is None else None
    return _get_database_info_cached(resolved_str, mtime_ns, size_bytes, manifest_dir)
