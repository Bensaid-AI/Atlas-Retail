"""Time-series revenue trends (monthly, quarterly, yearly) formatted for Plotly."""

from __future__ import annotations

from collections.abc import Iterable
import logging

import numpy as np
import pandas as pd

from retail_bi.analytics.exceptions import InvalidFilterError
from retail_bi.analytics.kpis import calculate_monthly_growth
from retail_bi.analytics.models import DateLike
from retail_bi.analytics.utils import (
    measure_time,
    prepare_financial_frame,
    safe_divide,
)

logger = logging.getLogger(__name__)

_MONTHLY_COLUMNS = [
    "year_month",
    "month_start",
    "year",
    "month",
    "net_revenue",
    "cost",
    "gross_profit",
    "gross_margin_pct",
    "quantity",
    "order_count",
    "data_status",
    "previous_month_revenue",
    "monthly_growth_pct",
]


def _normalize_verified_months(
    verified_months: Iterable[pd.Period | str] | None,
) -> set[pd.Period]:
    if verified_months is None:
        return set()
    result: set[pd.Period] = set()
    for item in verified_months:
        if isinstance(item, pd.Period):
            result.add(item.asfreq("M"))
        else:
            result.add(pd.Period(str(item), freq="M"))
    return result


def _parse_bound_period(value: DateLike, *, field_name: str) -> pd.Period | None:
    if value is None:
        return None
    try:
        ts = pd.Timestamp(value)
    except (ValueError, TypeError) as exc:
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}") from exc
    if pd.isna(ts):
        raise InvalidFilterError(f"Invalid {field_name} value: {value!r}")
    return ts.to_period("M")


@measure_time
def monthly_revenue(
    df: pd.DataFrame,
    *,
    expected_start: DateLike = None,
    expected_end: DateLike = None,
    verified_months: Iterable[pd.Period | str] | None = None,
) -> pd.DataFrame:
    """Aggregate Net Revenue into a continuous, Plotly-ready monthly time series.

    Distinguishes three month states in ``data_status``:
        - ``"observed"``: Month contains at least one completed transaction.
        - ``"verified_zero"``: Month has no transactions, and is explicitly confirmed
          as covered/complete via ``verified_months`` (e.g., from ``load_calendar_months()``).
          Metric values are set to ``0.0`` / ``0``.
        - ``"missing_or_incomplete"``: Month lies in the calendar span without any rows
          and was NOT confirmed complete. Metric values remain ``NaN`` rather than
          fabricating zeros.

    Args:
        df: Analytical Pandas DataFrame containing ``date`` and ``net_revenue``.
        expected_start: Optional start month overriding the dataset minimum date.
        expected_end: Optional end month overriding the dataset maximum date.
        verified_months: Optional collection of ``pd.Period`` / ``"YYYY-MM"`` strings
            known to have complete source coverage (typically from ``dim_date``).

    Returns:
        Chronologically ordered DataFrame with ``monthly_growth_pct`` calculated
        strictly across consecutive calendar months.
    """
    frame = prepare_financial_frame(df, ("date", "net_revenue"), context="monthly_revenue")
    start_bound = _parse_bound_period(expected_start, field_name="expected_start")
    end_bound = _parse_bound_period(expected_end, field_name="expected_end")
    if start_bound is not None and end_bound is not None and start_bound > end_bound:
        raise InvalidFilterError(
            f"Incompatible month range: expected_start ({start_bound}) > expected_end ({end_bound})."
        )

    verified_set = _normalize_verified_months(verified_months)

    if frame.empty and (start_bound is None or end_bound is None):
        return pd.DataFrame(columns=_MONTHLY_COLUMNS)

    if not frame.empty:
        dates = pd.to_datetime(frame["date"], errors="raise")
        frame = frame.copy()
        frame["_period"] = dates.dt.to_period("M")

        agg_spec: dict[str, tuple[str, str]] = {"net_revenue": ("net_revenue", "sum")}
        if "cost" in frame.columns:
            agg_spec["cost"] = ("cost", "sum")
        if "gross_profit" in frame.columns:
            agg_spec["gross_profit"] = ("gross_profit", "sum")
        if "quantity" in frame.columns:
            agg_spec["quantity"] = ("quantity", "sum")
        if "order_id" in frame.columns:
            agg_spec["order_count"] = ("order_id", "nunique")

        observed = frame.groupby("_period", as_index=True).agg(**agg_spec)
        if "gross_profit" not in observed.columns and "cost" in observed.columns:
            observed["gross_profit"] = observed["net_revenue"] - observed["cost"]

        range_start = start_bound if start_bound is not None else observed.index.min()
        range_end = end_bound if end_bound is not None else observed.index.max()
    else:
        observed = pd.DataFrame()
        range_start = start_bound
        range_end = end_bound

    full_periods = pd.period_range(start=range_start, end=range_end, freq="M")
    rows: list[dict[str, object]] = []

    has_cost = "cost" in frame.columns
    has_gp = "gross_profit" in frame.columns or has_cost
    has_qty = "quantity" in frame.columns
    has_orders = "order_id" in frame.columns

    for period in full_periods:
        base = {
            "year_month": str(period),
            "month_start": period.to_timestamp(how="start"),
            "year": int(period.year),
            "month": int(period.month),
        }
        if not observed.empty and period in observed.index:
            rec = observed.loc[period]
            rev = float(rec["net_revenue"])
            cost_val = float(rec["cost"]) if has_cost else np.nan
            gp_val = float(rec["gross_profit"]) if has_gp else np.nan
            margin = safe_divide(gp_val, rev, scale=100.0) if has_gp else None
            rows.append(
                {
                    **base,
                    "net_revenue": rev,
                    "cost": cost_val,
                    "gross_profit": gp_val,
                    "gross_margin_pct": margin if margin is not None else np.nan,
                    "quantity": int(rec["quantity"]) if has_qty else np.nan,
                    "order_count": int(rec["order_count"]) if has_orders else np.nan,
                    "data_status": "observed",
                }
            )
        elif period in verified_set:
            rows.append(
                {
                    **base,
                    "net_revenue": 0.0,
                    "cost": 0.0 if has_cost else np.nan,
                    "gross_profit": 0.0 if has_gp else np.nan,
                    "gross_margin_pct": np.nan,
                    "quantity": 0 if has_qty else np.nan,
                    "order_count": 0 if has_orders else np.nan,
                    "data_status": "verified_zero",
                }
            )
        else:
            rows.append(
                {
                    **base,
                    "net_revenue": np.nan,
                    "cost": np.nan,
                    "gross_profit": np.nan,
                    "gross_margin_pct": np.nan,
                    "quantity": np.nan,
                    "order_count": np.nan,
                    "data_status": "missing_or_incomplete",
                }
            )

    result = pd.DataFrame(rows)
    return calculate_monthly_growth(result)


@measure_time
def quarterly_revenue(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate Net Revenue, profit, volume, and QoQ growth by calendar quarter."""
    frame = prepare_financial_frame(df, ("date", "net_revenue"), context="quarterly_revenue")
    cols = [
        "year_quarter",
        "year",
        "quarter",
        "net_revenue",
        "cost",
        "gross_profit",
        "gross_margin_pct",
        "quantity",
        "order_count",
        "quarterly_growth_pct",
    ]
    if frame.empty:
        return pd.DataFrame(columns=cols)

    frame = frame.copy()
    frame["_period"] = pd.to_datetime(frame["date"], errors="raise").dt.to_period("Q")

    agg_spec: dict[str, tuple[str, str]] = {"net_revenue": ("net_revenue", "sum")}
    if "cost" in frame.columns:
        agg_spec["cost"] = ("cost", "sum")
    if "gross_profit" in frame.columns:
        agg_spec["gross_profit"] = ("gross_profit", "sum")
    if "quantity" in frame.columns:
        agg_spec["quantity"] = ("quantity", "sum")
    if "order_id" in frame.columns:
        agg_spec["order_count"] = ("order_id", "nunique")

    grouped = frame.groupby("_period", as_index=True).agg(**agg_spec).sort_index()
    if "gross_profit" not in grouped.columns and "cost" in grouped.columns:
        grouped["gross_profit"] = grouped["net_revenue"] - grouped["cost"]

    rev_by_q = {p: float(r) for p, r in grouped["net_revenue"].items()}
    rows: list[dict[str, object]] = []
    for period, rec in grouped.iterrows():
        rev = float(rec["net_revenue"])
        prev_rev = rev_by_q.get(period - 1)
        growth = (
            ((rev - prev_rev) / prev_rev) * 100.0
            if prev_rev is not None and prev_rev != 0.0
            else np.nan
        )
        gp_val = float(rec["gross_profit"]) if "gross_profit" in grouped.columns else np.nan
        margin = safe_divide(gp_val, rev, scale=100.0) if pd.notna(gp_val) else None
        rows.append(
            {
                "year_quarter": f"{period.year:04d}-Q{period.quarter}",
                "year": int(period.year),
                "quarter": int(period.quarter),
                "net_revenue": rev,
                "cost": float(rec["cost"]) if "cost" in grouped.columns else np.nan,
                "gross_profit": gp_val,
                "gross_margin_pct": margin if margin is not None else np.nan,
                "quantity": int(rec["quantity"]) if "quantity" in grouped.columns else np.nan,
                "order_count": int(rec["order_count"]) if "order_count" in grouped.columns else np.nan,
                "quarterly_growth_pct": growth,
            }
        )
    return pd.DataFrame(rows)


@measure_time
def yearly_revenue(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate Net Revenue, profit, volume, and YoY growth by calendar year."""
    frame = prepare_financial_frame(df, ("date", "net_revenue"), context="yearly_revenue")
    cols = [
        "year",
        "net_revenue",
        "cost",
        "gross_profit",
        "gross_margin_pct",
        "quantity",
        "order_count",
        "yearly_growth_pct",
    ]
    if frame.empty:
        return pd.DataFrame(columns=cols)

    frame = frame.copy()
    frame["year"] = pd.to_datetime(frame["date"], errors="raise").dt.year.astype("int64")

    agg_spec: dict[str, tuple[str, str]] = {"net_revenue": ("net_revenue", "sum")}
    if "cost" in frame.columns:
        agg_spec["cost"] = ("cost", "sum")
    if "gross_profit" in frame.columns:
        agg_spec["gross_profit"] = ("gross_profit", "sum")
    if "quantity" in frame.columns:
        agg_spec["quantity"] = ("quantity", "sum")
    if "order_id" in frame.columns:
        agg_spec["order_count"] = ("order_id", "nunique")

    grouped = frame.groupby("year", as_index=True).agg(**agg_spec).sort_index()
    if "gross_profit" not in grouped.columns and "cost" in grouped.columns:
        grouped["gross_profit"] = grouped["net_revenue"] - grouped["cost"]

    rev_by_y = {int(y): float(r) for y, r in grouped["net_revenue"].items()}
    rows: list[dict[str, object]] = []
    for year, rec in grouped.iterrows():
        y_int = int(year)
        rev = float(rec["net_revenue"])
        prev_rev = rev_by_y.get(y_int - 1)
        growth = (
            ((rev - prev_rev) / prev_rev) * 100.0
            if prev_rev is not None and prev_rev != 0.0
            else np.nan
        )
        gp_val = float(rec["gross_profit"]) if "gross_profit" in grouped.columns else np.nan
        margin = safe_divide(gp_val, rev, scale=100.0) if pd.notna(gp_val) else None
        rows.append(
            {
                "year": y_int,
                "net_revenue": rev,
                "cost": float(rec["cost"]) if "cost" in grouped.columns else np.nan,
                "gross_profit": gp_val,
                "gross_margin_pct": margin if margin is not None else np.nan,
                "quantity": int(rec["quantity"]) if "quantity" in grouped.columns else np.nan,
                "order_count": int(rec["order_count"]) if "order_count" in grouped.columns else np.nan,
                "yearly_growth_pct": growth,
            }
        )
    return pd.DataFrame(rows)
