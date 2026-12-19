"""Structured dataclasses and schema constants for Atlas Retail analytics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

import pandas as pd

# Logical columns exposed by the DuckDB star-schema analytical query.
ANALYTICAL_COLUMNS: tuple[str, ...] = (
    "date",
    "year",
    "quarter",
    "month",
    "day",
    "weekday",
    "line_id",
    "order_id",
    "date_id",
    "customer_id",
    "customer_name",
    "customer_segment",
    "customer_city",
    "product_id",
    "product_name",
    "category",
    "store_id",
    "store_name",
    "store_city",
    "region",
    "quantity",
    "unit_price_mad",
    "discount_rate",
    "unit_cost_mad",
    "net_revenue",
    "cost",
    "gross_profit",
)

# Minimum column groups required by individual analytical functions.
KPI_REQUIRED_COLUMNS: tuple[str, ...] = (
    "order_id",
    "customer_id",
    "quantity",
    "net_revenue",
    "cost",
)

FILTER_DATE_COLUMN = "date"
FILTER_STORE_CITY_COLUMN = "store_city"
FILTER_CATEGORY_COLUMN = "category"
FILTER_SEGMENT_COLUMN = "customer_segment"

# Monetary precision matches Student 2's ETL (centimes / 2 decimal places).
CURRENCY_CODE = "MAD"
MONETARY_DECIMALS = 2

DateLike = str | date | pd.Timestamp | None
MultiValueFilter = str | list[str] | tuple[str, ...] | set[str] | None


@dataclass(frozen=True)
class FilterCriteria:
    """Global analytical filter configuration shared across KPIs and views.

    Attributes:
        start_date: Inclusive lower date bound (YYYY-MM-DD, ``date``, or Timestamp).
        end_date: Inclusive upper date bound (YYYY-MM-DD, ``date``, or Timestamp).
        store_city: Single store city name or collection of store cities.
        category: Single product category or collection of categories.
        customer_segment: Single customer segment or collection of segments.
    """

    start_date: DateLike = None
    end_date: DateLike = None
    store_city: MultiValueFilter = None
    category: MultiValueFilter = None
    customer_segment: MultiValueFilter = None

    def is_empty(self) -> bool:
        """Return ``True`` when no filter criterion is active."""
        return all(
            val is None
            for val in (
                self.start_date,
                self.end_date,
                self.store_city,
                self.category,
                self.customer_segment,
            )
        )


@dataclass(frozen=True)
class KPIResult:
    """Snapshot KPI container for a filtered Atlas Retail dataset.

    All monetary amounts are expressed in Moroccan Dirhams (MAD).
    Rates and margins are expressed as percentages (0–100) or ``None`` when undefined.
    """

    net_revenue: float
    cogs: float
    gross_profit: float
    gross_margin: float | None
    order_count: int
    average_order_value: float | None
    units_sold: int
    active_customers: int
    repeat_purchase_rate: float | None
    currency: str = CURRENCY_CODE

    def to_dict(self) -> dict[str, Any]:
        """Convert KPI snapshot to a plain JSON-serializable dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class Insight:
    """Single data-backed business insight with supporting numerical evidence."""

    insight_id: str
    category: str
    title: str
    summary: str
    metric_name: str
    metric_value: float | int | str | None
    unit: str
    severity: str = "info"
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert insight to a plain dictionary suitable for dashboard display."""
        return asdict(self)


@dataclass(frozen=True)
class Recommendation:
    """Actionable business recommendation linked to computed insight evidence."""

    recommendation_id: str
    title: str
    action: str
    rationale: str
    priority: str
    related_insights: tuple[str, ...] = ()
    supporting_metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert recommendation to a plain dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class BusinessInsightsReport:
    """Container returned by ``generate_business_insights``."""

    status: str
    insights: tuple[Insight, ...]
    recommendations: tuple[Recommendation, ...]
    row_count: int
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full report to plain Python dicts and lists."""
        return {
            "status": self.status,
            "row_count": self.row_count,
            "insights": [item.to_dict() for item in self.insights],
            "recommendations": [item.to_dict() for item in self.recommendations],
            "notes": list(self.notes),
        }
