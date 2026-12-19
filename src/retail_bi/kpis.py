"""Compatibility re-export of KPI calculations implemented in ``retail_bi.analytics.kpis``."""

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

__all__ = [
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
]
