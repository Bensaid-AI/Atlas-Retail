"""Equal-length prior-period comparison using the same dimension filters."""
import pandas as pd
from typing import Any
from retail_bi.analytics.filters import apply_filters
from retail_bi.analytics.kpis import calculate_all_kpis
from retail_bi.analytics.models import DateLike, MultiValueFilter


def compare_previous_period(df: pd.DataFrame, start_date: DateLike, end_date: DateLike,
                            store_city: MultiValueFilter = None,
                            category: MultiValueFilter = None,
                            customer_segment: MultiValueFilter = None) -> dict[str, Any]:
    start, end = pd.Timestamp(start_date), pd.Timestamp(end_date)
    if start > end:
        raise ValueError("Start date is after end date")
    previous_end = start - pd.Timedelta(days=1)
    previous_start = previous_end - (end - start)
    bounds = df.attrs.get("coverage_bounds")
    lower, upper = bounds if bounds else (df.date.min(), df.date.max())
    covered = (not df.empty and previous_start >= pd.Timestamp(lower)
               and end <= pd.Timestamp(upper))
    filters = dict(store_city=store_city, category=category, customer_segment=customer_segment)
    current = calculate_all_kpis(apply_filters(df, start, end, **filters))
    previous = calculate_all_kpis(apply_filters(df, previous_start, previous_end, **filters)) if covered else None
    baseline = previous["net_revenue"] if previous else 0
    change = 100 * (current["net_revenue"] - baseline) / baseline if baseline else None
    return {"current": current, "previous": previous, "revenue_change_pct": change,
            "previous_start": previous_start.date(), "previous_end": previous_end.date(),
            "baseline_covered": covered}
