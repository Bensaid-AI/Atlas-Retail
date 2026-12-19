"""Atlas Retail BI analytics package (Student 4: KPIs & Business Analytics).

Independent of Streamlit and Plotly. Consumes the DuckDB star schema or
Pandas DataFrames and exposes a stable public API for Student 5's dashboard.
"""

from retail_bi.analytics.data_access import (
    WarehouseConnection,
    iter_analytical_chunks,
    load_analytical_data,
    load_calendar_months,
    resolve_warehouse_path,
)
from retail_bi.analytics.engine import AnalyticsEngine
from retail_bi.analytics.exceptions import (
    AnalyticsError,
    DataAccessError,
    InsufficientDataError,
    InvalidFilterError,
    SchemaValidationError,
)
from retail_bi.analytics.filters import apply_filter_criteria, apply_filters
from retail_bi.analytics.insights import generate_business_insights
from retail_bi.analytics.kpis import (
    calculate_active_customers,
    calculate_all_kpis,
    calculate_average_order_value,
    calculate_cogs,
    calculate_gross_margin,
    calculate_gross_profit,
    calculate_kpis_summary,
    calculate_monthly_growth,
    calculate_net_revenue,
    calculate_order_count,
    calculate_repeat_purchase_rate,
    calculate_units_sold,
)
from retail_bi.analytics.models import (
    ANALYTICAL_COLUMNS,
    BusinessInsightsReport,
    FilterCriteria,
    Insight,
    KPI_REQUIRED_COLUMNS,
    KPIResult,
    Recommendation,
)
from retail_bi.analytics.olap import (
    PRODUCT_HIERARCHY,
    TIME_HIERARCHY,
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
from retail_bi.analytics.utils import iter_dataframe_chunks, measure_time

__all__ = [
    # Exceptions
    "AnalyticsError",
    "DataAccessError",
    "InsufficientDataError",
    "InvalidFilterError",
    "SchemaValidationError",
    # Models & constants
    "ANALYTICAL_COLUMNS",
    "KPI_REQUIRED_COLUMNS",
    "PRODUCT_HIERARCHY",
    "TIME_HIERARCHY",
    "BusinessInsightsReport",
    "FilterCriteria",
    "Insight",
    "KPIResult",
    "Recommendation",
    # Engine & data access
    "AnalyticsEngine",
    "WarehouseConnection",
    "iter_analytical_chunks",
    "iter_dataframe_chunks",
    "load_analytical_data",
    "load_calendar_months",
    "measure_time",
    "resolve_warehouse_path",
    # Filters
    "apply_filter_criteria",
    "apply_filters",
    # KPIs
    "calculate_active_customers",
    "calculate_all_kpis",
    "calculate_average_order_value",
    "calculate_cogs",
    "calculate_gross_margin",
    "calculate_gross_profit",
    "calculate_kpis_summary",
    "calculate_monthly_growth",
    "calculate_net_revenue",
    "calculate_order_count",
    "calculate_repeat_purchase_rate",
    "calculate_units_sold",
    # OLAP
    "create_revenue_pivot",
    "dice_data",
    "drill_down_data",
    "rollup_data",
    "slice_data",
    # Rankings & margins
    "low_margin_products",
    "top_products_by_profit",
    "top_products_by_revenue",
    "top_stores_by_profit",
    "top_stores_by_revenue",
    # Trends
    "monthly_revenue",
    "quarterly_revenue",
    "yearly_revenue",
    # Insights
    "generate_business_insights",
]
