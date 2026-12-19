"""Reusable utilities for logging, timing, validation, and chunked processing."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from functools import wraps
import logging
import time
from typing import Any, ParamSpec, TypeVar

import numpy as np
import pandas as pd

from retail_bi.analytics.exceptions import SchemaValidationError

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

# Canonical aliases mapped to the standard analytical DataFrame column names.
# Keeps compatibility if a caller passes raw warehouse dimension column names.
COLUMN_ALIASES: dict[str, str] = {
    "segment": "customer_segment",
    "order_date": "date",
}


def measure_time(
    func: Callable[P, R] | None = None,
    *,
    level: int = logging.INFO,
    label: str | None = None,
) -> Callable[P, R] | Callable[[Callable[P, R]], Callable[P, R]]:
    """Log execution duration of an analytical function using ``functools.wraps``.

    Can be used with or without parentheses:
        ``@measure_time`` or ``@measure_time(level=logging.DEBUG, label="kpis")``.
    """

    def decorator(target: Callable[P, R]) -> Callable[P, R]:
        display_name = label or target.__qualname__

        @wraps(target)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            start = time.perf_counter()
            try:
                return target(*args, **kwargs)
            finally:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                logger.log(level, "%s executed in %.2f ms", display_name, elapsed_ms)

        return wrapper

    if func is not None:
        return decorator(func)
    return decorator


def safe_divide(
    numerator: float | int,
    denominator: float | int,
    *,
    scale: float = 1.0,
) -> float | None:
    """Safely divide two scalars, returning ``None`` when denominator is zero or NaN."""
    if pd.isna(numerator) or pd.isna(denominator) or float(denominator) == 0.0:
        return None
    result = (float(numerator) / float(denominator)) * scale
    if not np.isfinite(result):
        return None
    return result


def validate_required_columns(
    df: pd.DataFrame,
    required: Sequence[str],
    *,
    context: str = "analytics",
) -> None:
    """Validate that ``df`` is a Pandas DataFrame containing all required columns.

    Raises:
        SchemaValidationError: If ``df`` is not a DataFrame or required columns are missing.
    """
    if not isinstance(df, pd.DataFrame):
        raise SchemaValidationError(
            f"{context}: expected a pandas DataFrame, got {type(df).__name__}."
        )
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise SchemaValidationError(
            f"{context}: missing required columns {missing}. "
            f"Available columns: {list(df.columns)}"
        )


def ensure_canonical_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Return a shallow-copied DataFrame with unambiguous alias columns mapped.

    Only renames an alias if the canonical target column is not already present.
    Never mutates the caller's DataFrame.
    """
    rename_map = {
        src: dst
        for src, dst in COLUMN_ALIASES.items()
        if src in df.columns and dst not in df.columns
    }
    if rename_map:
        logger.debug("Mapping analytical column aliases: %s", rename_map)
        return df.rename(columns=rename_map)
    return df


def exclude_non_completed_orders(df: pd.DataFrame) -> pd.DataFrame:
    """Exclude cancelled or non-completed rows if a ``status`` column is present."""
    if "status" not in df.columns or df.empty:
        return df
    status_norm = df["status"].astype("string").str.strip().str.lower()
    completed_mask = status_norm == "completed"
    dropped = int((~completed_mask).sum())
    if dropped > 0:
        logger.warning(
            "Excluded %d non-completed transaction row(s) based on 'status' column.",
            dropped,
        )
        return df.loc[completed_mask].copy()
    return df


def validate_financial_records(
    df: pd.DataFrame,
    *,
    numeric_columns: Sequence[str] = ("net_revenue", "cost", "quantity"),
    check_line_id_unique: bool = True,
) -> None:
    """Verify financial columns are numeric, finite, non-null, and free of duplicates.

    Does not silently drop invalid financial records—raises ``SchemaValidationError``
    so upstream ETL/data quality issues surface immediately.
    """
    if df.empty:
        return

    for col in numeric_columns:
        if col not in df.columns:
            continue
        series = df[col]
        if not pd.api.types.is_numeric_dtype(series):
            raise SchemaValidationError(
                f"Financial column '{col}' must be numeric, got dtype {series.dtype}."
            )
        if series.isna().any():
            raise SchemaValidationError(
                f"Financial column '{col}' contains {int(series.isna().sum())} null value(s)."
            )
        values = series.to_numpy(dtype=float, copy=False)
        if not np.isfinite(values).all():
            raise SchemaValidationError(
                f"Financial column '{col}' contains non-finite value(s) (inf/-inf)."
            )

    if "quantity" in df.columns and (df["quantity"] <= 0).any():
        bad_count = int((df["quantity"] <= 0).sum())
        raise SchemaValidationError(
            f"Column 'quantity' contains {bad_count} non-positive value(s)."
        )

    if "cost" in df.columns and (df["cost"] < 0).any():
        bad_count = int((df["cost"] < 0).sum())
        raise SchemaValidationError(
            f"Column 'cost' contains {bad_count} negative value(s)."
        )

    if check_line_id_unique and "line_id" in df.columns:
        dup_count = int(df["line_id"].duplicated().sum())
        if dup_count > 0:
            raise SchemaValidationError(
                f"Duplicate 'line_id' values detected: {dup_count} duplicate row(s)."
            )


def prepare_financial_frame(
    df: pd.DataFrame,
    required: Sequence[str],
    *,
    context: str,
    validate_financials: bool = True,
) -> pd.DataFrame:
    """Apply canonical alias mapping, schema validation, status check, and financial checks."""
    if not isinstance(df, pd.DataFrame):
        raise SchemaValidationError(
            f"{context}: expected a pandas DataFrame, got {type(df).__name__}."
        )
    frame = ensure_canonical_columns(df)
    validate_required_columns(frame, required, context=context)
    frame = exclude_non_completed_orders(frame)
    if validate_financials:
        numeric_cols = [
            col for col in ("net_revenue", "cost", "gross_profit", "quantity") if col in frame.columns
        ]
        validate_financial_records(frame, numeric_columns=numeric_cols)
    return frame


def normalize_filter_values(value: Any, *, field_name: str) -> list[str] | None:
    """Normalize a single string or iterable of strings into a cleaned list.

    Returns ``None`` when ``value`` is ``None``.
    """
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, Sequence) or isinstance(value, set):
        result: list[str] = []
        for item in value:
            if not isinstance(item, str):
                result.append(str(item).strip())
            else:
                result.append(item.strip())
        return result
    raise SchemaValidationError(
        f"Filter '{field_name}' must be a string, sequence of strings, or None; "
        f"got {type(value).__name__}."
    )


def iter_dataframe_chunks(
    df: pd.DataFrame,
    chunk_size: int = 10_000,
) -> Iterator[pd.DataFrame]:
    """Yield contiguous DataFrame slices without copying the full table upfront.

    Args:
        df: Source Pandas DataFrame.
        chunk_size: Positive number of rows per yielded chunk.

    Yields:
        Non-empty DataFrame slices of length up to ``chunk_size``.

    Raises:
        ValueError: If ``chunk_size`` is not strictly positive.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be > 0, got {chunk_size}.")
    total_rows = len(df)
    for start in range(0, total_rows, chunk_size):
        yield df.iloc[start : start + chunk_size]
