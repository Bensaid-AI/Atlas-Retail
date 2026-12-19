"""Global analytical filtering shared across KPIs, OLAP, rankings, and trends."""

from __future__ import annotations

import logging
from typing import Final

import pandas as pd

from retail_bi.analytics.exceptions import InvalidFilterError
from retail_bi.analytics.models import (
    FILTER_CATEGORY_COLUMN,
    FILTER_DATE_COLUMN,
    FILTER_SEGMENT_COLUMN,
    FILTER_STORE_CITY_COLUMN,
    DateLike,
    FilterCriteria,
    MultiValueFilter,
)
from retail_bi.analytics.utils import (
    ensure_canonical_columns,
    normalize_filter_values,
    validate_required_columns,
)

logger = logging.getLogger(__name__)

_DIMENSION_FILTERS: Final[tuple[tuple[str, str], ...]] = (
    ("store_city", FILTER_STORE_CITY_COLUMN),
    ("category", FILTER_CATEGORY_COLUMN),
    ("customer_segment", FILTER_SEGMENT_COLUMN),
)


def _parse_filter_date(value: DateLike, *, field_name: str) -> pd.Timestamp | None:
    if value is None:
        return None
    try:
        ts = pd.Timestamp(value)
    except (ValueError, TypeError) as exc:
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}") from exc
    if pd.isna(ts):
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}")
    return ts.normalize()


def _filter_mask_for_values(
    series: pd.Series,
    values: list[str],
) -> pd.Series:
    """Build a vectorized case-insensitive trimmed membership mask."""
    if not values:
        return pd.Series(False, index=series.index, dtype=bool)
    normalized_targets = {v.strip().casefold() for v in values}
    normalized_series = series.astype("string").str.strip().str.casefold()
    return normalized_series.isin(normalized_targets).fillna(False).astype(bool)


def apply_filters(
    df: pd.DataFrame,
    start_date: DateLike = None,
    end_date: DateLike = None,
    store_city: MultiValueFilter = None,
    category: MultiValueFilter = None,
    customer_segment: MultiValueFilter = None,
) -> pd.DataFrame:
    """Filter the analytical DataFrame using consistent, non-mutating rules.

    Args:
        df: Analytical Pandas DataFrame (typically from ``load_analytical_data()``).
        start_date: Optional inclusive lower bound on ``date``.
        end_date: Optional inclusive upper bound on ``date``.
        store_city: Optional store city name or collection of store cities.
        category: Optional product category or collection of categories.
        customer_segment: Optional customer segment or collection of segments.

    Returns:
        A new Pandas DataFrame containing only matching rows (original is unchanged).

    Raises:
        InvalidFilterError: If ``start_date > end_date`` or a date cannot be parsed.
        SchemaValidationError: If a filtered column is missing from ``df``.

    Example:
        >>> filtered = apply_filters(
        ...     df,
        ...     start_date="2026-01-01",
        ...     end_date="2026-03-31",
        ...     store_city="Casablanca",
        ...     category="Electronics",
        ... )
    """
    if not isinstance(df, pd.DataFrame):
        raise InvalidFilterError(
            f"apply_filters: expected a pandas DataFrame, got {type(df).__name__}."
        )

    start_ts = _parse_filter_date(start_date, field_name="start_date")
    end_ts = _parse_filter_date(end_date, field_name="end_date")
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise InvalidFilterError(
            f"Incompatible date range: start_date ({start_ts.date()}) "
            f"is after end_date ({end_ts.date()})."
        )

    frame = ensure_canonical_columns(df)

    # Validate required columns for every active filter, even when df is empty.
    required_cols: list[str] = []
    if start_ts is not None or end_ts is not None:
        required_cols.append(FILTER_DATE_COLUMN)

    parsed_dim_filters: list[tuple[str, list[str]]] = []
    raw_dim_values = {
        "store_city": store_city,
        "category": category,
        "customer_segment": customer_segment,
    }
    for param_name, col_name in _DIMENSION_FILTERS:
        norm_values = normalize_filter_values(raw_dim_values[param_name], field_name=param_name)
        if norm_values is not None:
            required_cols.append(col_name)
            parsed_dim_filters.append((col_name, norm_values))

    if required_cols:
        validate_required_columns(frame, required_cols, context="apply_filters")

    if frame.empty:
        return frame.copy()

    mask = pd.Series(True, index=frame.index, dtype=bool)

    if start_ts is not None or end_ts is not None:
        dates = pd.to_datetime(frame[FILTER_DATE_COLUMN], errors="coerce").dt.normalize()
        if start_ts is not None:
            mask &= dates >= start_ts
        if end_ts is not None:
            mask &= dates <= end_ts

    for col_name, norm_values in parsed_dim_filters:
        mask &= _filter_mask_for_values(frame[col_name], norm_values)

    result = frame.loc[mask].copy()
    logger.debug("apply_filters reduced rows from %d to %d.", len(frame), len(result))
    return result


def apply_filter_criteria(df: pd.DataFrame, criteria: FilterCriteria) -> pd.DataFrame:
    """Apply a structured ``FilterCriteria`` dataclass to an analytical DataFrame."""
    return apply_filters(
        df,
        start_date=criteria.start_date,
        end_date=criteria.end_date,
        store_city=criteria.store_city,
        category=criteria.category,
        customer_segment=criteria.customer_segment,
    )
