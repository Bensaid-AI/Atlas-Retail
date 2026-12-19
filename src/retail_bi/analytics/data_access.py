"""Read-only DuckDB data access layer for the Atlas Retail star schema."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import date
import logging
from pathlib import Path
from types import TracebackType
from typing import Any

import duckdb
import pandas as pd

from retail_bi.analytics.exceptions import DataAccessError, InvalidFilterError
from retail_bi.analytics.models import (
    ANALYTICAL_COLUMNS,
    DateLike,
    FilterCriteria,
    MultiValueFilter,
)
from retail_bi.analytics.utils import measure_time, normalize_filter_values
from retail_bi.load import read_current_manifest

logger = logging.getLogger(__name__)

DEFAULT_WAREHOUSE_DIR = Path("warehouse")

_BASE_ANALYTICAL_QUERY = """
SELECT
    d.date AS date,
    d.year AS year,
    d.quarter AS quarter,
    d.month AS month,
    d.day AS day,
    d.weekday AS weekday,
    f.line_id AS line_id,
    f.order_id AS order_id,
    f.date_id AS date_id,
    f.customer_id AS customer_id,
    c.customer_name AS customer_name,
    c.segment AS customer_segment,
    c.city AS customer_city,
    f.product_id AS product_id,
    p.product_name AS product_name,
    p.category AS category,
    f.store_id AS store_id,
    s.store_name AS store_name,
    s.city AS store_city,
    s.region AS region,
    f.quantity AS quantity,
    f.unit_price_mad AS unit_price_mad,
    f.discount_rate AS discount_rate,
    f.unit_cost_mad AS unit_cost_mad,
    f.net_revenue AS net_revenue,
    f.cost AS cost,
    f.gross_profit AS gross_profit
FROM fact_sales AS f
INNER JOIN dim_date AS d ON f.date_id = d.date_id
INNER JOIN dim_product AS p ON f.product_id = p.product_id
INNER JOIN dim_customer AS c ON f.customer_id = c.customer_id
INNER JOIN dim_store AS s ON f.store_id = s.store_id
"""


def resolve_warehouse_path(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> Path:
    """Resolve the active DuckDB snapshot path.

    Reuses Student 3's ``read_current_manifest()`` when ``db_path`` is omitted so
    readers always open the latest validated snapshot published to
    ``warehouse/current.json``.
    """
    if db_path is not None:
        resolved = Path(db_path)
        if not resolved.exists():
            raise DataAccessError(f"DuckDB database file not found: {resolved}")
        return resolved

    wh_dir = Path(warehouse_dir)
    try:
        manifest = read_current_manifest(wh_dir)
    except FileNotFoundError as exc:
        raise DataAccessError(
            f"No published warehouse snapshot found in '{wh_dir}'. "
            "Run Student 3's load_and_publish() first or pass db_path explicitly."
        ) from exc
    except (OSError, ValueError) as exc:
        raise DataAccessError(
            f"Failed to read warehouse manifest in '{wh_dir}': {exc}"
        ) from exc

    snapshot_path = Path(manifest["snapshot_path"])
    if not snapshot_path.exists():
        # Fall back to snapshot_file relative to warehouse_dir (portable across machines).
        fallback = wh_dir / manifest.get("snapshot_file", "")
        if fallback.exists():
            return fallback
        raise DataAccessError(
            f"Warehouse manifest points to missing snapshot: {snapshot_path}"
        )
    return snapshot_path


class WarehouseConnection:
    """Context manager opening the active Atlas Retail DuckDB snapshot read-only.

    Example:
        >>> with WarehouseConnection(db_path="warehouse/atlas.duckdb") as con:
        ...     count = con.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
        *,
        read_only: bool = True,
    ) -> None:
        self.db_path = db_path
        self.warehouse_dir = Path(warehouse_dir)
        self.read_only = read_only
        self.resolved_path: Path | None = None
        self._connection: duckdb.DuckDBPyConnection | None = None

    def __enter__(self) -> duckdb.DuckDBPyConnection:
        self.resolved_path = resolve_warehouse_path(
            db_path=self.db_path,
            warehouse_dir=self.warehouse_dir,
        )
        try:
            self._connection = duckdb.connect(
                str(self.resolved_path),
                read_only=self.read_only,
            )
            logger.debug("Opened DuckDB warehouse read_only=%s: %s", self.read_only, self.resolved_path)
            return self._connection
        except duckdb.Error as exc:
            raise DataAccessError(
                f"Unable to connect to DuckDB snapshot '{self.resolved_path}': {exc}"
            ) from exc

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
            logger.debug("Closed DuckDB connection: %s", self.resolved_path)


def _to_iso_date(value: DateLike, *, field_name: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, pd.Timestamp):
        return value.isoformat()
    try:
        parsed = pd.to_datetime(value, errors="raise")
    except (ValueError, TypeError) as exc:
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}") from exc
    if pd.isna(parsed):
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}")
    return parsed.date().isoformat()


def _build_parameterized_query(
    *,
    start_date: DateLike = None,
    end_date: DateLike = None,
    store_city: MultiValueFilter = None,
    category: MultiValueFilter = None,
    customer_segment: MultiValueFilter = None,
) -> tuple[str, list[Any]]:
    """Build a parameterized DuckDB SELECT query joining fact_sales and dimensions."""
    start_iso = _to_iso_date(start_date, field_name="start_date")
    end_iso = _to_iso_date(end_date, field_name="end_date")
    if start_iso is not None and end_iso is not None and start_iso > end_iso:
        raise InvalidFilterError(
            f"Incompatible date range: start_date ({start_iso}) > end_date ({end_iso})."
        )

    clauses: list[str] = []
    params: list[Any] = []

    if start_iso is not None:
        clauses.append("d.date >= CAST(? AS DATE)")
        params.append(start_iso)
    if end_iso is not None:
        clauses.append("d.date <= CAST(? AS DATE)")
        params.append(end_iso)

    column_filters: Sequence[tuple[str, str, MultiValueFilter]] = (
        ("store_city", "s.city", store_city),
        ("category", "p.category", category),
        ("customer_segment", "c.segment", customer_segment),
    )
    for field_name, sql_col, raw_value in column_filters:
        values = normalize_filter_values(raw_value, field_name=field_name)
        if values is None:
            continue
        if len(values) == 0:
            # Explicit empty selection matches zero rows.
            clauses.append("1 = 0")
            continue
        placeholders = ", ".join("?" for _ in values)
        clauses.append(f"{sql_col} IN ({placeholders})")
        params.extend(values)

    query = _BASE_ANALYTICAL_QUERY
    if clauses:
        query += "\nWHERE " + "\n  AND ".join(clauses)
    query += "\nORDER BY d.date, f.order_id, f.line_id"
    return query, params


def _standardize_loaded_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize dtypes of the DataFrame returned by DuckDB."""
    if df.empty:
        return df.reindex(columns=list(ANALYTICAL_COLUMNS))
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    return df


@measure_time
def load_analytical_data(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
    *,
    start_date: DateLike = None,
    end_date: DateLike = None,
    store_city: MultiValueFilter = None,
    category: MultiValueFilter = None,
    customer_segment: MultiValueFilter = None,
) -> pd.DataFrame:
    """Load the joined star-schema dataset from DuckDB into a Pandas DataFrame.

    Args:
        db_path: Optional direct path to a ``.duckdb`` snapshot. When omitted,
            resolves the active snapshot from ``warehouse_dir/current.json``.
        warehouse_dir: Directory containing ``current.json`` (default ``"warehouse"``).
        start_date: Optional inclusive lower bound pushed down via SQL parameter.
        end_date: Optional inclusive upper bound pushed down via SQL parameter.
        store_city: Optional store city (or list of cities) filter pushed down.
        category: Optional product category (or list) filter pushed down.
        customer_segment: Optional customer segment (or list) filter pushed down.

    Returns:
        Pandas DataFrame containing all logical columns defined in
        ``ANALYTICAL_COLUMNS``.

    Raises:
        DataAccessError: If the warehouse snapshot cannot be resolved or queried.
        InvalidFilterError: If provided SQL filter parameters are invalid.
    """
    query, params = _build_parameterized_query(
        start_date=start_date,
        end_date=end_date,
        store_city=store_city,
        category=category,
        customer_segment=customer_segment,
    )
    try:
        with WarehouseConnection(db_path=db_path, warehouse_dir=warehouse_dir) as con:
            df = con.execute(query, params).fetchdf()
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(f"Failed to query analytical dataset: {exc}") from exc

    standardized = _standardize_loaded_frame(df)
    logger.info("Loaded %d analytical row(s) from warehouse.", len(standardized))
    return standardized


def load_calendar_months(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> pd.PeriodIndex:
    """Return all calendar months covered by ``dim_date`` in the active warehouse.

    Student 3 constructs ``dim_date`` as a continuous daily calendar spanning the
    entire dataset period. Passing this result as ``verified_months`` to
    ``monthly_revenue()`` lets trends distinguish verified zero-sales months from
    missing or incomplete data.
    """
    query = """
        SELECT DISTINCT year, month
        FROM dim_date
        ORDER BY year, month
    """
    try:
        with WarehouseConnection(db_path=db_path, warehouse_dir=warehouse_dir) as con:
            df = con.execute(query).fetchdf()
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(f"Failed to query dim_date calendar coverage: {exc}") from exc

    if df.empty:
        return pd.PeriodIndex([], freq="M")
    labels = [f"{int(row.year):04d}-{int(row.month):02d}" for row in df.itertuples(index=False)]
    return pd.PeriodIndex(labels, freq="M")


def iter_analytical_chunks(
    db_path: Path | str | None = None,
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
    *,
    chunk_size: int = 10_000,
    criteria: FilterCriteria | None = None,
) -> Iterator[pd.DataFrame]:
    """Stream analytical rows from DuckDB in fixed-size DataFrame chunks.

    Uses a Python generator backed by DuckDB's Arrow record batch reader to avoid
    materializing the entire joined dataset in memory at once.

    Args:
        db_path: Optional explicit ``.duckdb`` snapshot path.
        warehouse_dir: Directory containing ``current.json``.
        chunk_size: Maximum rows per yielded DataFrame chunk (> 0).
        criteria: Optional ``FilterCriteria`` pushed down into parameterized SQL.

    Yields:
        Standardized Pandas DataFrame chunks.

    Raises:
        ValueError: If ``chunk_size`` <= 0.
        DataAccessError: If the warehouse query fails.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be > 0, got {chunk_size}.")

    active = criteria or FilterCriteria()
    query, params = _build_parameterized_query(
        start_date=active.start_date,
        end_date=active.end_date,
        store_city=active.store_city,
        category=active.category,
        customer_segment=active.customer_segment,
    )
    try:
        with WarehouseConnection(db_path=db_path, warehouse_dir=warehouse_dir) as con:
            relation = con.sql(query, params=params)
            reader = relation.to_arrow_reader(batch_size=chunk_size)
            for batch in reader:
                chunk_df = batch.to_pandas()
                if not chunk_df.empty:
                    yield _standardize_loaded_frame(chunk_df)
    except DataAccessError:
        raise
    except duckdb.Error as exc:
        raise DataAccessError(f"Failed while streaming analytical chunks: {exc}") from exc
