"""OLAP operations (Slice, Dice, Roll-up, Drill-down, Pivot) for Atlas Retail BI."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import logging
from typing import Any, Final

import pandas as pd

from retail_bi.analytics.exceptions import InvalidFilterError, SchemaValidationError
from retail_bi.analytics.utils import (
    ensure_canonical_columns,
    measure_time,
    safe_divide,
    validate_required_columns,
)

logger = logging.getLogger(__name__)

TIME_HIERARCHY: Final[tuple[str, ...]] = ("year", "quarter", "month", "day")
PRODUCT_HIERARCHY: Final[tuple[str, ...]] = ("all", "category", "product")

_TIME_LEVEL_KEYS: Final[dict[str, tuple[str, ...]]] = {
    "year": ("year",),
    "quarter": ("year", "quarter"),
    "month": ("year", "month"),
    "day": ("year", "month", "day"),
}

_SUPPORTED_AGGFUNCS: Final[set[str]] = {"sum", "mean", "min", "max", "count", "nunique"}


def _dimension_mask(series: pd.Series, target: Any) -> pd.Series:
    """Build a vectorized equality/membership mask handling strings case-insensitively."""
    is_collection = (
        isinstance(target, (list, tuple, set, frozenset)) and not isinstance(target, (str, bytes))
    )
    if is_collection:
        items = list(target)
        if not items:
            return pd.Series(False, index=series.index, dtype=bool)
        if all(isinstance(v, str) for v in items) and (
            pd.api.types.is_string_dtype(series) or series.dtype == object
        ):
            norm_targets = {v.strip().casefold() for v in items}
            norm_series = series.astype("string").str.strip().str.casefold()
            return norm_series.isin(norm_targets).fillna(False).astype(bool)
        return series.isin(items).fillna(False).astype(bool)

    if isinstance(target, str) and (
        pd.api.types.is_string_dtype(series) or series.dtype == object
    ):
        norm_series = series.astype("string").str.strip().str.casefold()
        return (norm_series == target.strip().casefold()).fillna(False).astype(bool)

    return (series == target).fillna(False).astype(bool)


def _ensure_time_columns(df: pd.DataFrame, required_levels: Sequence[str]) -> pd.DataFrame:
    """Ensure requested calendar columns exist, deriving them from ``date`` or ``month``."""
    missing = [col for col in required_levels if col not in df.columns]
    if not missing:
        return df

    frame = df.copy()
    if "date" in frame.columns:
        dt = pd.to_datetime(frame["date"], errors="raise")
        if "year" in missing:
            frame["year"] = dt.dt.year.astype("int64")
        if "quarter" in missing:
            frame["quarter"] = dt.dt.quarter.astype("int64")
        if "month" in missing:
            frame["month"] = dt.dt.month.astype("int64")
        if "day" in missing:
            frame["day"] = dt.dt.day.astype("int64")
        return frame

    # Support chaining monthly -> quarterly roll-ups when only 'year' & 'month' remain.
    if missing == ["quarter"] and "month" in frame.columns:
        frame["quarter"] = ((frame["month"].astype("int64") - 1) // 3) + 1
        return frame

    raise SchemaValidationError(
        f"Cannot derive time columns {missing}: no 'date' column present."
    )


def slice_data(
    df: pd.DataFrame,
    dimension: str,
    value: Any,
) -> pd.DataFrame:
    """OLAP Slice: select rows matching a single value along one dimension.

    Args:
        df: Analytical Pandas DataFrame.
        dimension: Column name to slice on (e.g., ``"store_city"``, ``"category"``, ``"year"``).
        value: Single target value (e.g., ``"Agadir"``, ``"Electronics"``, ``2026``).

    Returns:
        Filtered copy of ``df`` (original is not modified).

    Raises:
        SchemaValidationError: If ``dimension`` does not exist in ``df``.
        InvalidFilterError: If ``value`` is a collection instead of a single value.

    Example:
        >>> agadir_sales = slice_data(df, "store_city", "Agadir")
    """
    if isinstance(value, (list, tuple, set, frozenset)) and not isinstance(value, (str, bytes)):
        raise InvalidFilterError(
            "slice_data accepts a single dimension value; use dice_data for multiple values."
        )
    frame = ensure_canonical_columns(df)
    if dimension in TIME_HIERARCHY and dimension not in frame.columns and "date" in frame.columns:
        frame = _ensure_time_columns(frame, (dimension,))
    validate_required_columns(frame, (dimension,), context="slice_data")
    if frame.empty:
        return frame.copy()
    mask = _dimension_mask(frame[dimension], value)
    return frame.loc[mask].copy()


def dice_data(
    df: pd.DataFrame,
    conditions: Mapping[str, Any],
) -> pd.DataFrame:
    """OLAP Dice: apply multiple dimensional filter conditions simultaneously.

    Each entry maps a column name to either a single value or a collection of
    allowed values (logical AND across dimensions, OR within a collection).

    Args:
        df: Analytical Pandas DataFrame.
        conditions: Mapping such as ``{"store_city": "Casablanca", "category": "Electronics", "year": 2026}``.

    Returns:
        Filtered copy of ``df``.

    Raises:
        InvalidFilterError: If ``conditions`` is not a mapping.
        SchemaValidationError: If any referenced dimension is missing.
    """
    if not isinstance(conditions, Mapping):
        raise InvalidFilterError(
            f"dice_data: conditions must be a mapping, got {type(conditions).__name__}."
        )
    frame = ensure_canonical_columns(df)
    needed_time = [
        col for col in conditions if col in TIME_HIERARCHY and col not in frame.columns
    ]
    if needed_time and "date" in frame.columns:
        frame = _ensure_time_columns(frame, needed_time)
    if conditions:
        validate_required_columns(frame, list(conditions.keys()), context="dice_data")
    if frame.empty or not conditions:
        return frame.copy()

    mask = pd.Series(True, index=frame.index, dtype=bool)
    for col, target in conditions.items():
        mask &= _dimension_mask(frame[col], target)
    return frame.loc[mask].copy()


def _aggregate_frame(
    frame: pd.DataFrame,
    group_cols: Sequence[str],
    metric: str,
    aggfunc: str,
) -> pd.DataFrame:
    if aggfunc not in _SUPPORTED_AGGFUNCS:
        raise InvalidFilterError(
            f"Unsupported aggfunc {aggfunc!r}. Expected one of {sorted(_SUPPORTED_AGGFUNCS)}."
        )
    if frame.empty:
        return pd.DataFrame(columns=[*group_cols, metric])

    grouped = (
        frame.groupby(list(group_cols), dropna=False, as_index=False)[metric]
        .agg(aggfunc)
        .sort_values(list(group_cols))
        .reset_index(drop=True)
    )
    return grouped


@measure_time
def rollup_data(
    df: pd.DataFrame,
    level: str | Sequence[str] = "month",
    metric: str = "net_revenue",
    aggfunc: str = "sum",
) -> pd.DataFrame:
    """OLAP Roll-up: aggregate a metric up a time or custom dimensional hierarchy.

    Supports time roll-ups from daily -> monthly -> quarterly -> yearly as well as
    arbitrary dimensional hierarchies (e.g., ``["region", "store_city"]``).

    Args:
        df: Analytical Pandas DataFrame (daily, monthly, quarterly, or yearly grain).
        level: One of ``"day"``, ``"month"``, ``"quarter"``, ``"year"``, or a custom
            sequence of dimension column names.
        metric: Numeric column to aggregate (default ``"net_revenue"``).
        aggfunc: Aggregation function name (default ``"sum"``).

    Returns:
        Aggregated Pandas DataFrame sorted by hierarchy keys.

    Raises:
        InvalidFilterError: If ``level`` or ``aggfunc`` is invalid.
        SchemaValidationError: If required columns are missing.
    """
    frame = ensure_canonical_columns(df)
    if isinstance(level, str):
        norm_level = level.strip().lower()
        if norm_level not in _TIME_LEVEL_KEYS:
            raise InvalidFilterError(
                f"Unknown roll-up level {level!r}. "
                f"Choose from {sorted(_TIME_LEVEL_KEYS)} or pass a sequence of columns."
            )
        group_cols = list(_TIME_LEVEL_KEYS[norm_level])
        missing_time = [c for c in group_cols if c not in frame.columns]
        if missing_time:
            can_derive_from_month = (
                missing_time == ["quarter"] and "month" in frame.columns
            )
            if not frame.empty and ("date" in frame.columns or can_derive_from_month):
                frame = _ensure_time_columns(frame, group_cols)
            elif frame.empty:
                validate_required_columns(frame, (metric,), context="rollup_data")
                return pd.DataFrame(columns=[*group_cols, metric])
            else:
                raise SchemaValidationError(
                    f"rollup_data(level={level!r}): missing columns {missing_time} "
                    "and no 'date' column available to derive them."
                )
    else:
        group_cols = list(level)
        if not group_cols:
            raise InvalidFilterError("rollup_data: level sequence must not be empty.")

    validate_required_columns(frame, [*group_cols, metric], context="rollup_data")
    result = _aggregate_frame(frame, group_cols, metric, aggfunc)

    if isinstance(level, str) and not result.empty:
        norm_level = level.strip().lower()
        if norm_level == "month":
            result["year_month"] = (
                result["year"].astype(int).astype(str).str.zfill(4)
                + "-"
                + result["month"].astype(int).astype(str).str.zfill(2)
            )
        elif norm_level == "quarter":
            result["year_quarter"] = (
                result["year"].astype(int).astype(str).str.zfill(4)
                + "-Q"
                + result["quarter"].astype(int).astype(str)
            )
        elif norm_level == "day":
            result["date"] = pd.to_datetime(result[["year", "month", "day"]])

    return result


def _summarize_drill_metrics(df: pd.DataFrame, group_cols: Sequence[str]) -> pd.DataFrame:
    """Aggregate standard financial/volume metrics for drill-down output."""
    agg_spec: dict[str, tuple[str, str]] = {"net_revenue": ("net_revenue", "sum")}
    if "cost" in df.columns:
        agg_spec["cost"] = ("cost", "sum")
    if "gross_profit" in df.columns:
        agg_spec["gross_profit"] = ("gross_profit", "sum")
    if "quantity" in df.columns:
        agg_spec["quantity"] = ("quantity", "sum")
    if "order_id" in df.columns:
        agg_spec["order_count"] = ("order_id", "nunique")

    output_cols = [*group_cols, *agg_spec.keys(), "gross_margin_pct"]
    if df.empty:
        return pd.DataFrame(columns=output_cols)

    if not group_cols:
        totals = {
            name: (
                int(df[col].nunique(dropna=True))
                if func == "nunique"
                else float(df[col].sum())
            )
            for name, (col, func) in agg_spec.items()
        }
        row: dict[str, Any] = {"level": "All Products", **totals}
        if "gross_profit" in totals:
            row["gross_margin_pct"] = safe_divide(
                totals["gross_profit"], totals["net_revenue"], scale=100.0
            )
        elif "cost" in totals:
            row["gross_margin_pct"] = safe_divide(
                totals["net_revenue"] - totals["cost"],
                totals["net_revenue"],
                scale=100.0,
            )
        else:
            row["gross_margin_pct"] = None
        return pd.DataFrame([row])

    grouped = (
        df.groupby(list(group_cols), dropna=False, as_index=False)
        .agg(**agg_spec)
        .sort_values(list(group_cols))
        .reset_index(drop=True)
    )
    if "gross_profit" in grouped.columns:
        gp_series = grouped["gross_profit"]
    elif "cost" in grouped.columns:
        gp_series = grouped["net_revenue"] - grouped["cost"]
    else:
        gp_series = None

    if gp_series is not None:
        rev = grouped["net_revenue"].astype(float)
        grouped["gross_margin_pct"] = pd.Series(
            [safe_divide(g, r, scale=100.0) for g, r in zip(gp_series, rev, strict=True)],
            dtype="float64",
        )
    return grouped


@measure_time
def drill_down_data(
    df: pd.DataFrame,
    hierarchy: str = "product",
    level: str | None = None,
    filters: Mapping[str, Any] | None = None,
) -> pd.DataFrame:
    """OLAP Drill-down: navigate from summary levels to detailed dimensional levels.

    Supported hierarchies:
        - ``"product"``: ``"all"`` -> ``"category"`` -> ``"product"``
        - ``"date"``: ``"year"`` -> ``"quarter"`` -> ``"month"`` -> ``"day"``

    Args:
        df: Analytical Pandas DataFrame.
        hierarchy: ``"product"`` (default) or ``"date"``.
        level: Target detail level within the hierarchy. Defaults to
            ``"category"`` for ``"product"`` and ``"year"`` for ``"date"``.
        filters: Optional parent-level constraints applied before aggregating
            (e.g., ``{"category": "Electronics"}`` or ``{"year": 2026, "quarter": 1}``).

    Returns:
        Aggregated Pandas DataFrame at the requested drill-down level.

    Raises:
        InvalidFilterError: If ``hierarchy`` or ``level`` is unknown.
        SchemaValidationError: If required columns are missing.
    """
    frame = ensure_canonical_columns(df)
    norm_hierarchy = hierarchy.strip().lower()

    if norm_hierarchy == "product":
        target_level = (level or "category").strip().lower()
        if target_level == "all":
            group_cols: list[str] = []
        elif target_level == "category":
            group_cols = ["category"]
        elif target_level in {"product", "product_name"}:
            group_cols = [c for c in ("category", "product_id", "product_name") if c in frame.columns]
            if not any(c in group_cols for c in ("product_id", "product_name")):
                raise SchemaValidationError(
                    "drill_down_data(hierarchy='product', level='product') requires "
                    "'product_id' or 'product_name'."
                )
        else:
            raise InvalidFilterError(
                f"Invalid product drill-down level {level!r}. "
                f"Expected one of {list(PRODUCT_HIERARCHY)}."
            )
    elif norm_hierarchy == "date":
        target_level = (level or "year").strip().lower()
        if target_level not in _TIME_LEVEL_KEYS:
            raise InvalidFilterError(
                f"Invalid date drill-down level {level!r}. "
                f"Expected one of {list(TIME_HIERARCHY)}."
            )
        group_cols = list(_TIME_LEVEL_KEYS[target_level])
        if not frame.empty and "date" in frame.columns:
            frame = _ensure_time_columns(frame, group_cols)
    else:
        raise InvalidFilterError(
            f"Unknown hierarchy {hierarchy!r}. Expected 'product' or 'date'."
        )

    validate_required_columns(frame, [*group_cols, "net_revenue"], context="drill_down_data")

    if filters:
        frame = dice_data(frame, filters)

    return _summarize_drill_metrics(frame, group_cols)


@measure_time
def create_revenue_pivot(
    df: pd.DataFrame,
    *,
    index: str = "store_city",
    columns: str = "category",
    values: str = "net_revenue",
) -> pd.DataFrame:
    """Create a revenue pivot matrix with row totals, column totals, and grand total.

    Uses ``pandas.pivot_table`` with ``aggfunc="sum"`` and ``margins=True``.

    Args:
        df: Analytical Pandas DataFrame.
        index: Row dimension (default ``"store_city"``).
        columns: Column dimension (default ``"category"``).
        values: Numeric metric (default ``"net_revenue"``).

    Returns:
        Pivot DataFrame containing row totals, column totals, and a ``"Total"``
        grand total cell. Returns a 1x1 zero ``"Total"`` matrix when ``df`` is empty.

    Raises:
        SchemaValidationError: If required columns are missing.
    """
    frame = ensure_canonical_columns(df)
    validate_required_columns(
        frame,
        (index, columns, values),
        context="create_revenue_pivot",
    )

    if frame.empty:
        return pd.DataFrame(
            [[0.0]],
            index=pd.Index(["Total"], name=index),
            columns=pd.Index(["Total"], name=columns),
            dtype="float64",
        )

    pivot = pd.pivot_table(
        frame,
        values=values,
        index=index,
        columns=columns,
        aggfunc="sum",
        fill_value=0.0,
        margins=True,
        margins_name="Total",
    )
    return pivot.astype("float64")
