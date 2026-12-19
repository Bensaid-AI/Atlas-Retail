"""Product and store rankings plus low-margin product analysis."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from retail_bi.analytics.exceptions import SchemaValidationError
from retail_bi.analytics.utils import (
    measure_time,
    prepare_financial_frame,
    safe_divide,
)

logger = logging.getLogger(__name__)


def _validate_top_n(n: int) -> None:
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        raise ValueError(f"Ranking size 'n' must be a positive integer, got {n!r}.")


def _aggregate_entity(
    df: pd.DataFrame,
    *,
    id_col: str,
    name_col: str,
    extra_cols: tuple[str, ...],
    required_metric_cols: tuple[str, ...],
    context: str,
) -> pd.DataFrame:
    """Group and aggregate revenue, cost, profit, volume, and margin by entity ID."""
    required = (id_col, name_col, *required_metric_cols)
    frame = prepare_financial_frame(df, required, context=context)

    present_extra = [col for col in extra_cols if col in frame.columns]
    base_cols = [id_col, name_col, *present_extra]
    metric_cols = ["net_revenue", "cost", "gross_profit", "quantity", "order_count", "gross_margin_pct"]
    if frame.empty:
        return pd.DataFrame(columns=[*base_cols, *metric_cols])

    agg_spec: dict[str, tuple[str, str]] = {
        name_col: (name_col, "first"),
        **{col: (col, "first") for col in present_extra},
        "net_revenue": ("net_revenue", "sum"),
    }
    if "cost" in frame.columns:
        agg_spec["cost"] = ("cost", "sum")
    if "gross_profit" in frame.columns:
        agg_spec["gross_profit"] = ("gross_profit", "sum")
    if "quantity" in frame.columns:
        agg_spec["quantity"] = ("quantity", "sum")
    if "order_id" in frame.columns:
        agg_spec["order_count"] = ("order_id", "nunique")

    grouped = frame.groupby(id_col, as_index=False, dropna=False).agg(**agg_spec)

    # Derive gross_profit from aggregated revenue and cost when cost is available
    # and gross_profit was not explicitly supplied.
    if "gross_profit" not in grouped.columns and "cost" in grouped.columns:
        grouped["gross_profit"] = grouped["net_revenue"] - grouped["cost"]

    if "gross_profit" in grouped.columns:
        grouped["gross_margin_pct"] = pd.Series(
            [
                safe_divide(gp, rev, scale=100.0)
                for gp, rev in zip(
                    grouped["gross_profit"].to_numpy(dtype=float),
                    grouped["net_revenue"].to_numpy(dtype=float),
                    strict=True,
                )
            ],
            index=grouped.index,
            dtype="float64",
        )
    else:
        grouped["gross_margin_pct"] = np.nan

    return grouped


def _rank_top_n(
    grouped: pd.DataFrame,
    *,
    sort_col: str,
    id_col: str,
    n: int,
) -> pd.DataFrame:
    if grouped.empty:
        empty = grouped.copy()
        empty.insert(0, "rank", pd.Series(dtype="int64"))
        return empty
    ranked = (
        grouped.sort_values(by=[sort_col, id_col], ascending=[False, True], na_position="last")
        .head(n)
        .reset_index(drop=True)
    )
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    return ranked


@measure_time
def top_products_by_revenue(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the top ``n`` products ranked by total Net Revenue (MAD).

    Ties are broken deterministically by ascending ``product_id``.
    """
    _validate_top_n(n)
    grouped = _aggregate_entity(
        df,
        id_col="product_id",
        name_col="product_name",
        extra_cols=("category",),
        required_metric_cols=("net_revenue",),
        context="top_products_by_revenue",
    )
    return _rank_top_n(grouped, sort_col="net_revenue", id_col="product_id", n=n)


@measure_time
def top_products_by_profit(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the top ``n`` products ranked by total Gross Profit (MAD).

    Ties are broken deterministically by ascending ``product_id``.
    """
    _validate_top_n(n)
    req = ("net_revenue", "cost") if "gross_profit" not in df.columns else ("net_revenue", "gross_profit")
    grouped = _aggregate_entity(
        df,
        id_col="product_id",
        name_col="product_name",
        extra_cols=("category",),
        required_metric_cols=req,
        context="top_products_by_profit",
    )
    return _rank_top_n(grouped, sort_col="gross_profit", id_col="product_id", n=n)


@measure_time
def top_stores_by_revenue(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the top ``n`` stores ranked by total Net Revenue (MAD).

    Ties are broken deterministically by ascending ``store_id``.
    """
    _validate_top_n(n)
    grouped = _aggregate_entity(
        df,
        id_col="store_id",
        name_col="store_name",
        extra_cols=("store_city", "region"),
        required_metric_cols=("net_revenue",),
        context="top_stores_by_revenue",
    )
    return _rank_top_n(grouped, sort_col="net_revenue", id_col="store_id", n=n)


@measure_time
def top_stores_by_profit(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the top ``n`` stores ranked by total Gross Profit (MAD).

    Ties are broken deterministically by ascending ``store_id``.
    """
    _validate_top_n(n)
    req = ("net_revenue", "cost") if "gross_profit" not in df.columns else ("net_revenue", "gross_profit")
    grouped = _aggregate_entity(
        df,
        id_col="store_id",
        name_col="store_name",
        extra_cols=("store_city", "region"),
        required_metric_cols=req,
        context="top_stores_by_profit",
    )
    return _rank_top_n(grouped, sort_col="gross_profit", id_col="store_id", n=n)


@measure_time
def low_margin_products(
    df: pd.DataFrame,
    threshold: float = 10.0,
    *,
    include_zero_revenue: bool = False,
) -> pd.DataFrame:
    """Identify products whose aggregated Gross Margin (%) is below ``threshold``.

    Formula (computed strictly from product-level totals, never line averages):
        ``Product Margin = (Total Product Gross Profit / Total Product Net Revenue) * 100``

    Args:
        df: Analytical Pandas DataFrame.
        threshold: Margin threshold percentage (default ``10.0``%).
        include_zero_revenue: If ``True``, also include products with zero total
            revenue (whose margin is undefined / ``NaN``). Defaults to ``False``.

    Returns:
        DataFrame sorted by ascending ``gross_margin_pct`` (tie-broken by ``product_id``)
        containing ``product_id``, ``product_name``, ``category`` (when present),
        ``net_revenue``, ``gross_profit``, and ``gross_margin_pct``.
        Negative-margin products are always included.

    Raises:
        SchemaValidationError: If required columns or financial values are invalid.
    """
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise SchemaValidationError(
            f"low_margin_products: threshold must be numeric, got {type(threshold).__name__}."
        )

    req = ("net_revenue", "cost") if "gross_profit" not in df.columns else ("net_revenue", "gross_profit")
    grouped = _aggregate_entity(
        df,
        id_col="product_id",
        name_col="product_name",
        extra_cols=("category",),
        required_metric_cols=req,
        context="low_margin_products",
    )
    if grouped.empty:
        return grouped

    below_mask = grouped["gross_margin_pct"] < float(threshold)
    if include_zero_revenue:
        zero_rev_mask = grouped["net_revenue"] == 0.0
        selected = grouped.loc[below_mask | zero_rev_mask].copy()
    else:
        selected = grouped.loc[below_mask.fillna(False)].copy()

    return (
        selected.sort_values(
            by=["gross_margin_pct", "product_id"],
            ascending=[True, True],
            na_position="last",
        )
        .reset_index(drop=True)
    )
