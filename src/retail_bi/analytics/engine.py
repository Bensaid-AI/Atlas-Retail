"""High-level object-oriented facade for Atlas Retail BI analytics."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from retail_bi.analytics.data_access import (
    DEFAULT_WAREHOUSE_DIR,
    load_analytical_data,
    load_calendar_months,
)
from retail_bi.analytics.filters import apply_filter_criteria
from retail_bi.analytics.insights import generate_business_insights
from retail_bi.analytics.kpis import calculate_all_kpis, calculate_kpis_summary
from retail_bi.analytics.models import (
    BusinessInsightsReport,
    FilterCriteria,
    KPIResult,
)
from retail_bi.analytics.olap import (
    create_revenue_pivot,
    dice_data,
    drill_down_data,
    rollup_data,
    slice_data,
)
from retail_bi.analytics.rankings import (
    low_margin_products,
    top_products_by_profit,
    top_products_by_revenue,
    top_stores_by_profit,
    top_stores_by_revenue,
)
from retail_bi.analytics.trends import (
    monthly_revenue,
    quarterly_revenue,
    yearly_revenue,
)


class AnalyticsEngine:
    """Reusable analytics engine wrapping data loading, filtering, and all BI analyses.

    Designed as a clean integration boundary for Student 5's Streamlit dashboard:
    instantiate once from a DataFrame or DuckDB warehouse path, then call analytical
    methods with a shared ``FilterCriteria`` instance.
    """

    def __init__(
        self,
        data: pd.DataFrame,
        *,
        verified_months: Iterable[pd.Period | str] | None = None,
    ) -> None:
        self._data = data.copy()
        self._verified_months = list(verified_months) if verified_months is not None else None

    @classmethod
    def from_warehouse(
        cls,
        db_path: Path | str | None = None,
        warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
    ) -> AnalyticsEngine:
        """Load the active DuckDB star-schema snapshot and calendar coverage."""
        df = load_analytical_data(db_path=db_path, warehouse_dir=warehouse_dir)
        months = load_calendar_months(db_path=db_path, warehouse_dir=warehouse_dir)
        return cls(df, verified_months=months)

    @property
    def data(self) -> pd.DataFrame:
        """Return a defensive copy of the underlying analytical dataset."""
        return self._data.copy()

    def filter(self, criteria: FilterCriteria | None = None) -> pd.DataFrame:
        """Return the dataset filtered by ``criteria`` (or a full copy if ``None``)."""
        if criteria is None or criteria.is_empty():
            return self._data.copy()
        return apply_filter_criteria(self._data, criteria)

    def kpis(self, criteria: FilterCriteria | None = None) -> dict[str, Any]:
        """Return all nine snapshot KPIs as a plain dictionary."""
        return calculate_all_kpis(self.filter(criteria))

    def kpis_summary(self, criteria: FilterCriteria | None = None) -> KPIResult:
        """Return all nine snapshot KPIs as a typed ``KPIResult`` dataclass."""
        return calculate_kpis_summary(self.filter(criteria))

    def monthly_trends(self, criteria: FilterCriteria | None = None) -> pd.DataFrame:
        """Return continuous monthly revenue trends with MoM growth."""
        filtered = self.filter(criteria)
        return monthly_revenue(
            filtered,
            expected_start=criteria.start_date if criteria else None,
            expected_end=criteria.end_date if criteria else None,
            verified_months=self._verified_months,
        )

    def quarterly_trends(self, criteria: FilterCriteria | None = None) -> pd.DataFrame:
        """Return quarterly revenue trends with QoQ growth."""
        return quarterly_revenue(self.filter(criteria))

    def yearly_trends(self, criteria: FilterCriteria | None = None) -> pd.DataFrame:
        """Return yearly revenue trends with YoY growth."""
        return yearly_revenue(self.filter(criteria))

    def revenue_pivot(self, criteria: FilterCriteria | None = None) -> pd.DataFrame:
        """Return ``store_city`` x ``category`` revenue pivot matrix with totals."""
        return create_revenue_pivot(self.filter(criteria))

    def slice(
        self,
        dimension: str,
        value: Any,
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Run an OLAP slice on the filtered dataset."""
        return slice_data(self.filter(criteria), dimension, value)

    def dice(
        self,
        conditions: Mapping[str, Any],
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Run an OLAP dice on the filtered dataset."""
        return dice_data(self.filter(criteria), conditions)

    def rollup(
        self,
        level: str = "month",
        metric: str = "net_revenue",
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Run an OLAP roll-up on the filtered dataset."""
        return rollup_data(self.filter(criteria), level=level, metric=metric)

    def drill_down(
        self,
        hierarchy: str = "product",
        level: str | None = None,
        filters: Mapping[str, Any] | None = None,
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Run an OLAP drill-down on the filtered dataset."""
        return drill_down_data(
            self.filter(criteria),
            hierarchy=hierarchy,
            level=level,
            filters=filters,
        )

    def top_products(
        self,
        *,
        by: str = "revenue",
        n: int = 10,
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Return top products by ``"revenue"`` or ``"profit"``."""
        filtered = self.filter(criteria)
        if by == "profit":
            return top_products_by_profit(filtered, n=n)
        if by == "revenue":
            return top_products_by_revenue(filtered, n=n)
        raise ValueError(f"Unsupported ranking metric {by!r}; use 'revenue' or 'profit'.")

    def top_stores(
        self,
        *,
        by: str = "revenue",
        n: int = 10,
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Return top stores by ``"revenue"`` or ``"profit"``."""
        filtered = self.filter(criteria)
        if by == "profit":
            return top_stores_by_profit(filtered, n=n)
        if by == "revenue":
            return top_stores_by_revenue(filtered, n=n)
        raise ValueError(f"Unsupported ranking metric {by!r}; use 'revenue' or 'profit'.")

    def low_margin_products(
        self,
        *,
        threshold: float = 10.0,
        include_zero_revenue: bool = False,
        criteria: FilterCriteria | None = None,
    ) -> pd.DataFrame:
        """Return products with aggregated gross margin below ``threshold``."""
        return low_margin_products(
            self.filter(criteria),
            threshold=threshold,
            include_zero_revenue=include_zero_revenue,
        )

    def insights(
        self,
        *,
        low_margin_threshold: float = 10.0,
        criteria: FilterCriteria | None = None,
    ) -> BusinessInsightsReport:
        """Generate data-backed business insights and recommendations."""
        return generate_business_insights(
            self.filter(criteria),
            low_margin_threshold=low_margin_threshold,
            verified_months=self._verified_months,
        )
