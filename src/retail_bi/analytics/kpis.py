"""Mandatory business KPI calculations for Atlas Retail BI.

All monetary values are in Moroccan Dirhams (MAD).
Precomputed ``net_revenue`` and ``cost`` columns from Student 2's ETL are used
directly without unnecessary intermediate rounding.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from retail_bi.analytics.exceptions import SchemaValidationError
from retail_bi.analytics.models import KPI_REQUIRED_COLUMNS, KPIResult
from retail_bi.analytics.utils import (
    measure_time,
    prepare_financial_frame,
    safe_divide,
    validate_required_columns,
)

logger = logging.getLogger(__name__)


def calculate_net_revenue(df: pd.DataFrame) -> float:
    """Calculate total Net Revenue in MAD: ``SUM(net_revenue)``.

    Args:
        df: Analytical DataFrame containing ``net_revenue``.

    Returns:
        Total net revenue in MAD (``0.0`` for empty input).

    Raises:
        SchemaValidationError: If ``net_revenue`` is missing or invalid.
    """
    frame = prepare_financial_frame(df, ("net_revenue",), context="calculate_net_revenue")
    if frame.empty:
        return 0.0
    return float(frame["net_revenue"].sum())


def calculate_cogs(df: pd.DataFrame) -> float:
    """Calculate total Cost of Goods Sold (COGS) in MAD: ``SUM(cost)``.

    Args:
        df: Analytical DataFrame containing ``cost``.

    Returns:
        Total cost in MAD (``0.0`` for empty input).

    Raises:
        SchemaValidationError: If ``cost`` is missing or invalid.
    """
    frame = prepare_financial_frame(df, ("cost",), context="calculate_cogs")
    if frame.empty:
        return 0.0
    return float(frame["cost"].sum())


def calculate_gross_profit(df: pd.DataFrame) -> float:
    """Calculate Gross Profit in MAD: ``Net Revenue - COGS``.

    Args:
        df: Analytical DataFrame containing ``net_revenue`` and ``cost``.

    Returns:
        Total gross profit in MAD (``0.0`` for empty input).

    Raises:
        SchemaValidationError: If required financial columns are missing or invalid.
    """
    frame = prepare_financial_frame(
        df,
        ("net_revenue", "cost"),
        context="calculate_gross_profit",
    )
    if frame.empty:
        return 0.0
    return float(frame["net_revenue"].sum()) - float(frame["cost"].sum())


def calculate_gross_margin(df: pd.DataFrame) -> float | None:
    """Calculate Gross Margin percentage: ``(Gross Profit / Net Revenue) * 100``.

    Returns ``None`` when net revenue is zero or input is empty.
    """
    frame = prepare_financial_frame(
        df,
        ("net_revenue", "cost"),
        context="calculate_gross_margin",
    )
    if frame.empty:
        return None
    net_revenue = float(frame["net_revenue"].sum())
    gross_profit = net_revenue - float(frame["cost"].sum())
    return safe_divide(gross_profit, net_revenue, scale=100.0)


def calculate_order_count(df: pd.DataFrame) -> int:
    """Calculate distinct completed orders: ``COUNT(DISTINCT order_id)``."""
    frame = prepare_financial_frame(
        df,
        ("order_id",),
        context="calculate_order_count",
        validate_financials=False,
    )
    if frame.empty:
        return 0
    return int(frame["order_id"].nunique(dropna=True))


def calculate_average_order_value(df: pd.DataFrame) -> float | None:
    """Calculate Average Order Value (AOV): ``Net Revenue / Distinct Order Count``.

    Returns ``None`` when there are zero distinct orders.
    """
    frame = prepare_financial_frame(
        df,
        ("order_id", "net_revenue"),
        context="calculate_average_order_value",
    )
    if frame.empty:
        return None
    orders = int(frame["order_id"].nunique(dropna=True))
    net_revenue = float(frame["net_revenue"].sum())
    return safe_divide(net_revenue, orders)


def calculate_units_sold(df: pd.DataFrame) -> int:
    """Calculate total Units Sold: ``SUM(quantity)``."""
    frame = prepare_financial_frame(df, ("quantity",), context="calculate_units_sold")
    if frame.empty:
        return 0
    return int(frame["quantity"].sum())


def calculate_active_customers(df: pd.DataFrame) -> int:
    """Calculate Active Customers: ``COUNT(DISTINCT customer_id)``."""
    frame = prepare_financial_frame(
        df,
        ("customer_id",),
        context="calculate_active_customers",
        validate_financials=False,
    )
    if frame.empty:
        return 0
    return int(frame["customer_id"].nunique(dropna=True))


def calculate_repeat_purchase_rate(df: pd.DataFrame) -> float | None:
    """Calculate Repeat Purchase Rate (%) based on distinct ``order_id`` per customer.

    A repeat customer placed at least two distinct completed orders during the
    selected period. Multiple lines sharing the same ``order_id`` count as one order.

    Formula:
        ``(Number of repeat customers / Number of active customers) * 100``

    Returns ``None`` when there are zero active customers.
    """
    frame = prepare_financial_frame(
        df,
        ("customer_id", "order_id"),
        context="calculate_repeat_purchase_rate",
        validate_financials=False,
    )
    if frame.empty:
        return None
    orders_per_customer = frame.groupby("customer_id", dropna=True)["order_id"].nunique()
    active_customers = int(len(orders_per_customer))
    if active_customers == 0:
        return None
    repeat_customers = int((orders_per_customer >= 2).sum())
    return safe_divide(repeat_customers, active_customers, scale=100.0)


def _extract_month_periods(df: pd.DataFrame) -> pd.PeriodIndex:
    """Extract canonical monthly ``PeriodIndex`` from a monthly time-series DataFrame."""
    if "year_month" in df.columns:
        try:
            return pd.PeriodIndex(df["year_month"].astype(str), freq="M")
        except (ValueError, TypeError) as exc:
            raise SchemaValidationError(
                f"calculate_monthly_growth: invalid 'year_month' values: {exc}"
            ) from exc
    if "month_start" in df.columns:
        dates = pd.to_datetime(df["month_start"], errors="coerce")
        if dates.isna().any():
            raise SchemaValidationError(
                "calculate_monthly_growth: 'month_start' contains unparseable dates."
            )
        return dates.dt.to_period("M")
    if "year" in df.columns and "month" in df.columns:
        labels = [
            f"{int(y):04d}-{int(m):02d}"
            for y, m in zip(df["year"], df["month"], strict=True)
        ]
        return pd.PeriodIndex(labels, freq="M")
    raise SchemaValidationError(
        "calculate_monthly_growth requires either 'year_month', 'month_start', "
        "or both 'year' and 'month' columns."
    )


def calculate_monthly_growth(monthly_df: pd.DataFrame) -> pd.DataFrame:
    """Calculate month-over-month (MoM) revenue growth (%) across consecutive calendar months.

    Formula:
        ``((Current Month Revenue - Previous Calendar Month Revenue)
           / Previous Calendar Month Revenue) * 100``

    Rules:
        - Strictly compares consecutive calendar months (never unrelated rows).
        - Returns ``NaN`` (N/A) when the previous calendar month is absent,
          incomplete/missing, or has zero revenue.
        - Returns ``NaN`` when the current month is marked ``missing_or_incomplete``.
        - Supports negative growth values.
        - Does not mutate ``monthly_df``.

    Args:
        monthly_df: Monthly aggregated DataFrame containing ``net_revenue`` and
            a month identifier (``year_month``, ``month_start``, or ``year``+``month``).

    Returns:
        Sorted copy of ``monthly_df`` with added columns:
        ``previous_month_revenue`` and ``monthly_growth_pct``.
    """
    validate_required_columns(monthly_df, ("net_revenue",), context="calculate_monthly_growth")
    if monthly_df.empty:
        empty = monthly_df.copy()
        empty["previous_month_revenue"] = pd.Series(dtype="float64")
        empty["monthly_growth_pct"] = pd.Series(dtype="float64")
        return empty

    result = monthly_df.copy()
    periods = _extract_month_periods(result)
    if periods.duplicated().any():
        raise SchemaValidationError(
            "calculate_monthly_growth: duplicate calendar months detected in input."
        )

    order = periods.argsort()
    result = result.iloc[order].reset_index(drop=True)
    sorted_periods = periods[order]

    # Vectorized calendar-month lookup (compares strictly period - 1, never unrelated rows).
    period_series = pd.Series(sorted_periods, index=result.index)
    prev_periods = period_series - 1

    rev_series = pd.to_numeric(result["net_revenue"], errors="coerce").astype("float64")
    rev_lookup = pd.Series(rev_series.to_numpy(), index=sorted_periods)
    prev_rev = prev_periods.map(rev_lookup).astype("float64")

    if "data_status" in result.columns:
        status_norm = result["data_status"].astype("string")
        curr_incomplete = (status_norm == "missing_or_incomplete").fillna(False)
        status_lookup = pd.Series(status_norm.to_numpy(), index=sorted_periods)
        prev_incomplete = (prev_periods.map(status_lookup) == "missing_or_incomplete").fillna(False)
        prev_rev = prev_rev.mask(prev_incomplete, np.nan)
    else:
        curr_incomplete = pd.Series(False, index=result.index, dtype=bool)
        prev_incomplete = pd.Series(False, index=result.index, dtype=bool)

    valid_mask = (
        ~curr_incomplete
        & ~prev_incomplete
        & rev_series.notna()
        & prev_rev.notna()
        & (prev_rev != 0.0)
    )

    growth = pd.Series(np.nan, index=result.index, dtype="float64")
    growth.loc[valid_mask] = (
        (rev_series.loc[valid_mask] - prev_rev.loc[valid_mask]) / prev_rev.loc[valid_mask]
    ) * 100.0

    result["previous_month_revenue"] = prev_rev
    result["monthly_growth_pct"] = growth
    return result


@measure_time
def calculate_kpis_summary(df: pd.DataFrame) -> KPIResult:
    """Compute all nine snapshot KPIs in a single pass and return a ``KPIResult``."""
    frame = prepare_financial_frame(df, KPI_REQUIRED_COLUMNS, context="calculate_all_kpis")
    if frame.empty:
        return KPIResult(
            net_revenue=0.0,
            cogs=0.0,
            gross_profit=0.0,
            gross_margin=None,
            order_count=0,
            average_order_value=None,
            units_sold=0,
            active_customers=0,
            repeat_purchase_rate=None,
        )

    net_revenue = float(frame["net_revenue"].sum())
    cogs = float(frame["cost"].sum())
    gross_profit = net_revenue - cogs
    gross_margin = safe_divide(gross_profit, net_revenue, scale=100.0)
    order_count = int(frame["order_id"].nunique(dropna=True))
    average_order_value = safe_divide(net_revenue, order_count)
    units_sold = int(frame["quantity"].sum())

    orders_per_customer = frame.groupby("customer_id", dropna=True)["order_id"].nunique()
    active_customers = int(len(orders_per_customer))
    repeat_customers = int((orders_per_customer >= 2).sum())
    repeat_purchase_rate = safe_divide(repeat_customers, active_customers, scale=100.0)

    return KPIResult(
        net_revenue=net_revenue,
        cogs=cogs,
        gross_profit=gross_profit,
        gross_margin=gross_margin,
        order_count=order_count,
        average_order_value=average_order_value,
        units_sold=units_sold,
        active_customers=active_customers,
        repeat_purchase_rate=repeat_purchase_rate,
    )


def calculate_all_kpis(df: pd.DataFrame) -> dict[str, Any]:
    """Calculate all nine snapshot KPIs and return a documented dictionary.

    Keys returned:
        - ``net_revenue`` (float): Total Net Revenue in MAD.
        - ``cogs`` (float): Total Cost of Goods Sold in MAD.
        - ``gross_profit`` (float): Net Revenue minus COGS in MAD.
        - ``gross_margin`` (float | None): Gross Profit / Net Revenue * 100.
        - ``order_count`` (int): Distinct completed ``order_id`` count.
        - ``average_order_value`` (float | None): Net Revenue / Order Count.
        - ``units_sold`` (int): Total ``quantity`` sold.
        - ``active_customers`` (int): Distinct ``customer_id`` count.
        - ``repeat_purchase_rate`` (float | None): % of active customers with >= 2 distinct orders.
        - ``currency`` (str): Currency code (``"MAD"``).

    Note:
        Monthly Revenue Growth (KPI 10) requires time-series context and is provided
        by ``calculate_monthly_growth()`` and ``monthly_revenue()``.
    """
    return calculate_kpis_summary(df).to_dict()
