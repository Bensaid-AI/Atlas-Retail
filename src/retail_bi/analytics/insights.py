"""Data-backed business insight and recommendation generation for Atlas Retail BI."""

from __future__ import annotations

from collections.abc import Iterable
import logging

import pandas as pd

from retail_bi.analytics.kpis import calculate_kpis_summary
from retail_bi.analytics.models import (
    BusinessInsightsReport,
    Insight,
    Recommendation,
)
from retail_bi.analytics.rankings import (
    low_margin_products,
    top_stores_by_profit,
    top_stores_by_revenue,
)
from retail_bi.analytics.trends import monthly_revenue
from retail_bi.analytics.utils import (
    measure_time,
    prepare_financial_frame,
    safe_divide,
)

logger = logging.getLogger(__name__)


def _category_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Aggregate revenue, cost, profit, and margin at the product-category level."""
    agg_spec: dict[str, tuple[str, str]] = {"net_revenue": ("net_revenue", "sum")}
    if "gross_profit" in frame.columns:
        agg_spec["gross_profit"] = ("gross_profit", "sum")
    if "cost" in frame.columns:
        agg_spec["cost"] = ("cost", "sum")

    grouped = frame.groupby("category", as_index=False, dropna=False).agg(**agg_spec)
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
    return grouped


@measure_time
def generate_business_insights(
    df: pd.DataFrame,
    *,
    low_margin_threshold: float = 10.0,
    verified_months: Iterable[pd.Period | str] | None = None,
) -> BusinessInsightsReport:
    """Generate structured numerical insights and actionable recommendations.

    All statements are derived strictly from the input DataFrame without fabricated
    conclusions. Gracefully returns ``status="insufficient_data"`` when input data
    is empty or lacks valid observations.

    Args:
        df: Analytical Pandas DataFrame (filtered or full warehouse dataset).
        low_margin_threshold: Margin % cutoff for flagging low-margin products.
        verified_months: Optional complete calendar months forwarded to ``monthly_revenue``.

    Returns:
        ``BusinessInsightsReport`` containing ``insights`` (at least 5 when full
        star-schema data is provided) and ``recommendations`` (at least 2).
    """
    required = ("order_id", "customer_id", "quantity", "net_revenue", "cost")
    frame = prepare_financial_frame(df, required, context="generate_business_insights")

    if frame.empty:
        return BusinessInsightsReport(
            status="insufficient_data",
            insights=(),
            recommendations=(),
            row_count=0,
            notes=("No valid completed sales records match the current selection.",),
        )

    kpis = calculate_kpis_summary(frame)
    insights: list[Insight] = []
    recommendations: list[Recommendation] = []
    notes: list[str] = []

    if kpis.net_revenue == 0.0:
        notes.append("Total net revenue is 0.00 MAD; margin-based ratios are undefined.")

    # 1 & 2. Category performance insights (highest revenue + lowest gross margin).
    if "category" in frame.columns:
        cat_df = _category_summary(frame)
        if not cat_df.empty:
            top_cat = cat_df.sort_values(["net_revenue", "category"], ascending=[False, True]).iloc[0]
            share_pct = safe_divide(top_cat["net_revenue"], kpis.net_revenue, scale=100.0)
            insights.append(
                Insight(
                    insight_id="top_revenue_category",
                    category="revenue",
                    title="Highest-Revenue Product Category",
                    summary=(
                        f"{top_cat['category']} generated {top_cat['net_revenue']:,.2f} MAD"
                        + (
                            f" ({share_pct:.1f}% of total net revenue)."
                            if share_pct is not None
                            else "."
                        )
                    ),
                    metric_name="net_revenue",
                    metric_value=round(float(top_cat["net_revenue"]), 2),
                    unit="MAD",
                    severity="positive",
                    evidence={
                        "category": str(top_cat["category"]),
                        "net_revenue": round(float(top_cat["net_revenue"]), 2),
                        "revenue_share_pct": round(share_pct, 2) if share_pct is not None else None,
                    },
                )
            )

            valid_cat_margins = cat_df.dropna(subset=["gross_margin_pct"])
            if not valid_cat_margins.empty:
                low_cat = valid_cat_margins.sort_values(
                    ["gross_margin_pct", "category"], ascending=[True, True]
                ).iloc[0]
                low_margin_val = float(low_cat["gross_margin_pct"])
                insights.append(
                    Insight(
                        insight_id="lowest_margin_category",
                        category="profitability",
                        title="Lowest Gross-Margin Category",
                        summary=(
                            f"{low_cat['category']} posted the lowest gross margin at "
                            f"{low_margin_val:.2f}% "
                            f"({low_cat['gross_profit']:,.2f} MAD profit on "
                            f"{low_cat['net_revenue']:,.2f} MAD revenue)."
                        ),
                        metric_name="gross_margin_pct",
                        metric_value=round(low_margin_val, 2),
                        unit="%",
                        severity="warning" if low_margin_val < low_margin_threshold else "info",
                        evidence={
                            "category": str(low_cat["category"]),
                            "net_revenue": round(float(low_cat["net_revenue"]), 2),
                            "gross_profit": round(float(low_cat["gross_profit"]), 2),
                            "gross_margin_pct": round(low_margin_val, 2),
                        },
                    )
                )
    else:
        notes.append("Column 'category' is absent; category insights were skipped.")

    # 3 & 6. Store performance insights (best-performing + weakest gross profit).
    if {"store_id", "store_name"}.issubset(frame.columns):
        stores_rev = top_stores_by_revenue(frame, n=max(int(frame["store_id"].nunique()), 1))
        if not stores_rev.empty:
            best_store = stores_rev.iloc[0]
            best_share = safe_divide(best_store["net_revenue"], kpis.net_revenue, scale=100.0)
            insights.append(
                Insight(
                    insight_id="best_performing_store",
                    category="stores",
                    title="Best-Performing Store by Revenue",
                    summary=(
                        f"{best_store['store_name']} ({best_store['store_id']}) led with "
                        f"{best_store['net_revenue']:,.2f} MAD in net revenue and "
                        f"{best_store['gross_profit']:,.2f} MAD in gross profit"
                        + (f" ({best_share:.1f}% share)." if best_share is not None else ".")
                    ),
                    metric_name="net_revenue",
                    metric_value=round(float(best_store["net_revenue"]), 2),
                    unit="MAD",
                    severity="positive",
                    evidence={
                        "store_id": str(best_store["store_id"]),
                        "store_name": str(best_store["store_name"]),
                        "net_revenue": round(float(best_store["net_revenue"]), 2),
                        "gross_profit": round(float(best_store["gross_profit"]), 2),
                        "gross_margin_pct": (
                            round(float(best_store["gross_margin_pct"]), 2)
                            if pd.notna(best_store["gross_margin_pct"])
                            else None
                        ),
                    },
                )
            )

        stores_profit = top_stores_by_profit(frame, n=max(int(frame["store_id"].nunique()), 1))
        if len(stores_profit) >= 2:
            weak_store = stores_profit.sort_values(
                ["gross_profit", "store_id"], ascending=[True, True]
            ).iloc[0]
            top_profit_store = stores_profit.iloc[0]
            profit_gap = float(top_profit_store["gross_profit"]) - float(weak_store["gross_profit"])
            insights.append(
                Insight(
                    insight_id="weakest_profit_store",
                    category="stores",
                    title="Weakest Gross-Profit Store",
                    summary=(
                        f"{weak_store['store_name']} ({weak_store['store_id']}) recorded the "
                        f"lowest gross profit at {weak_store['gross_profit']:,.2f} MAD "
                        f"({profit_gap:,.2f} MAD behind {top_profit_store['store_name']})."
                    ),
                    metric_name="gross_profit",
                    metric_value=round(float(weak_store["gross_profit"]), 2),
                    unit="MAD",
                    severity="warning" if float(weak_store["gross_profit"]) <= 0 else "info",
                    evidence={
                        "store_id": str(weak_store["store_id"]),
                        "store_name": str(weak_store["store_name"]),
                        "net_revenue": round(float(weak_store["net_revenue"]), 2),
                        "gross_profit": round(float(weak_store["gross_profit"]), 2),
                        "gap_to_leader_mad": round(profit_gap, 2),
                    },
                )
            )
    else:
        notes.append("Store columns are absent; store insights were skipped.")

    # 4. Highest revenue calendar month.
    if "date" in frame.columns:
        trends_df = monthly_revenue(frame, verified_months=verified_months)
        observed_months = trends_df.loc[trends_df["data_status"] == "observed"]
        if not observed_months.empty:
            peak_row = observed_months.sort_values(
                ["net_revenue", "year_month"], ascending=[False, True]
            ).iloc[0]
            growth_val = peak_row["monthly_growth_pct"]
            growth_note = (
                f" ({growth_val:+.1f}% MoM)" if pd.notna(growth_val) else ""
            )
            insights.append(
                Insight(
                    insight_id="highest_revenue_month",
                    category="trends",
                    title="Highest-Revenue Month",
                    summary=(
                        f"{peak_row['year_month']} was the peak revenue month with "
                        f"{peak_row['net_revenue']:,.2f} MAD{growth_note}."
                    ),
                    metric_name="net_revenue",
                    metric_value=round(float(peak_row["net_revenue"]), 2),
                    unit="MAD",
                    severity="positive",
                    evidence={
                        "year_month": str(peak_row["year_month"]),
                        "net_revenue": round(float(peak_row["net_revenue"]), 2),
                        "monthly_growth_pct": (
                            round(float(growth_val), 2) if pd.notna(growth_val) else None
                        ),
                    },
                )
            )
    else:
        notes.append("Column 'date' is absent; monthly peak insight was skipped.")

    # 5. High-revenue / low-margin products.
    high_rev_low_margin = pd.DataFrame()
    if {"product_id", "product_name"}.issubset(frame.columns):
        all_low = low_margin_products(frame, threshold=low_margin_threshold)
        prod_revs = frame.groupby("product_id", as_index=True)["net_revenue"].sum()
        median_prod_rev = float(prod_revs.median()) if not prod_revs.empty else 0.0
        high_rev_low_margin = all_low.loc[all_low["net_revenue"] >= median_prod_rev].sort_values(
            ["net_revenue", "gross_margin_pct"], ascending=[False, True]
        )
        if not high_rev_low_margin.empty:
            lead = high_rev_low_margin.iloc[0]
            exposed_rev = float(high_rev_low_margin["net_revenue"].sum())
            insights.append(
                Insight(
                    insight_id="high_revenue_low_margin_products",
                    category="profitability",
                    title="High-Revenue Low-Margin Products",
                    summary=(
                        f"{len(high_rev_low_margin)} above-median-revenue product(s) fall below "
                        f"the {low_margin_threshold:.1f}% margin threshold "
                        f"({exposed_rev:,.2f} MAD total revenue). "
                        f"Largest exposure: {lead['product_name']} "
                        f"({lead['net_revenue']:,.2f} MAD at {lead['gross_margin_pct']:.2f}% margin)."
                    ),
                    metric_name="exposed_revenue_mad",
                    metric_value=round(exposed_rev, 2),
                    unit="MAD",
                    severity="warning",
                    evidence={
                        "count": int(len(high_rev_low_margin)),
                        "threshold_pct": float(low_margin_threshold),
                        "median_product_revenue": round(median_prod_rev, 2),
                        "top_exposed_product": str(lead["product_name"]),
                        "top_exposed_margin_pct": round(float(lead["gross_margin_pct"]), 2),
                        "exposed_revenue_mad": round(exposed_rev, 2),
                    },
                )
            )
        else:
            insights.append(
                Insight(
                    insight_id="low_margin_exposure_summary",
                    category="profitability",
                    title="Low-Margin Product Exposure",
                    summary=(
                        f"{len(all_low)} product(s) fall below the {low_margin_threshold:.1f}% "
                        f"gross-margin threshold; none exceed median product revenue "
                        f"({median_prod_rev:,.2f} MAD)."
                    ),
                    metric_name="low_margin_product_count",
                    metric_value=int(len(all_low)),
                    unit="products",
                    severity="info" if all_low.empty else "warning",
                    evidence={
                        "count": int(len(all_low)),
                        "threshold_pct": float(low_margin_threshold),
                        "median_product_revenue": round(median_prod_rev, 2),
                    },
                )
            )
    else:
        notes.append("Product columns are absent; low-margin product insight was skipped.")

    # 7. Customer repeat purchase rate insight.
    if kpis.repeat_purchase_rate is not None:
        repeat_count = int(
            (frame.groupby("customer_id")["order_id"].nunique() >= 2).sum()
        )
        insights.append(
            Insight(
                insight_id="repeat_purchase_rate",
                category="customers",
                title="Customer Repeat Purchase Rate",
                summary=(
                    f"{kpis.repeat_purchase_rate:.2f}% of active customers "
                    f"({repeat_count} of {kpis.active_customers}) placed at least two "
                    "distinct completed orders."
                ),
                metric_name="repeat_purchase_rate",
                metric_value=round(kpis.repeat_purchase_rate, 2),
                unit="%",
                severity="positive" if kpis.repeat_purchase_rate >= 30.0 else "info",
                evidence={
                    "repeat_customers": repeat_count,
                    "active_customers": kpis.active_customers,
                    "repeat_purchase_rate": round(kpis.repeat_purchase_rate, 2),
                },
            )
        )

    # Actionable recommendations strictly linked to the computed insights.
    insight_ids = {ins.insight_id for ins in insights}

    if "high_revenue_low_margin_products" in insight_ids:
        lead = high_rev_low_margin.iloc[0]
        recommendations.append(
            Recommendation(
                recommendation_id="review_low_margin_pricing",
                title="Reprice or Cap Discounts on High-Revenue Low-Margin SKUs",
                action=(
                    f"Audit unit cost, selling price, and discount limits for "
                    f"{lead['product_name']} and the other {len(high_rev_low_margin) - 1} "
                    f"flagged high-revenue product(s) below {low_margin_threshold:.1f}% margin."
                ),
                rationale=(
                    f"{float(high_rev_low_margin['net_revenue'].sum()):,.2f} MAD in revenue "
                    f"is currently sold below {low_margin_threshold:.1f}% gross margin, limiting "
                    "profit conversion."
                ),
                priority="high",
                related_insights=("high_revenue_low_margin_products",),
                supporting_metrics={
                    "exposed_revenue_mad": round(float(high_rev_low_margin["net_revenue"].sum()), 2),
                    "threshold_pct": float(low_margin_threshold),
                },
            )
        )
    elif "lowest_margin_category" in insight_ids:
        low_ins = next(i for i in insights if i.insight_id == "lowest_margin_category")
        recommendations.append(
            Recommendation(
                recommendation_id="optimize_lowest_margin_category",
                title="Review Margin Mix in Lowest-Margin Category",
                action=(
                    f"Review supplier costs and promotional discounts within "
                    f"{low_ins.evidence['category']} and bundle with higher-margin items."
                ),
                rationale=(
                    f"{low_ins.evidence['category']} recorded a {low_ins.metric_value:.2f}% "
                    "gross margin, the lowest among active categories."
                ),
                priority="medium",
                related_insights=("lowest_margin_category",),
                supporting_metrics=low_ins.evidence,
            )
        )

    if "weakest_profit_store" in insight_ids and "best_performing_store" in insight_ids:
        weak_ins = next(i for i in insights if i.insight_id == "weakest_profit_store")
        best_ins = next(i for i in insights if i.insight_id == "best_performing_store")
        recommendations.append(
            Recommendation(
                recommendation_id="close_store_profit_gap",
                title="Investigate Store Profit Gap and Replicate Top-Branch Practices",
                action=(
                    f"Benchmark product assortment, discounting, and footfall conversion at "
                    f"{weak_ins.evidence['store_name']} against {best_ins.evidence['store_name']}."
                ),
                rationale=(
                    f"{weak_ins.evidence['store_name']} trailed in gross profit by "
                    f"{weak_ins.evidence['gap_to_leader_mad']:,.2f} MAD."
                ),
                priority="high" if weak_ins.metric_value <= 0 else "medium",
                related_insights=("weakest_profit_store", "best_performing_store"),
                supporting_metrics={
                    "weak_store": weak_ins.evidence["store_name"],
                    "best_store": best_ins.evidence["store_name"],
                    "gap_to_leader_mad": weak_ins.evidence["gap_to_leader_mad"],
                },
            )
        )

    if "repeat_purchase_rate" in insight_ids and len(recommendations) < 3:
        rep_ins = next(i for i in insights if i.insight_id == "repeat_purchase_rate")
        rep_rate = float(rep_ins.metric_value)
        recommendations.append(
            Recommendation(
                recommendation_id="strengthen_customer_retention",
                title=(
                    "Launch Targeted Retention Campaign"
                    if rep_rate < 40.0
                    else "Scale Loyalty Rewards for Repeat Buyers"
                ),
                action=(
                    "Target one-time customers with follow-up offers on complementary products."
                    if rep_rate < 40.0
                    else "Introduce tiered loyalty perks to sustain repeat order frequency."
                ),
                rationale=(
                    f"Current repeat purchase rate is {rep_rate:.2f}% "
                    f"({rep_ins.evidence['repeat_customers']} of "
                    f"{rep_ins.evidence['active_customers']} active customers)."
                ),
                priority="medium",
                related_insights=("repeat_purchase_rate",),
                supporting_metrics=rep_ins.evidence,
            )
        )

    status = "ok" if len(insights) >= 5 else "partial"
    return BusinessInsightsReport(
        status=status,
        insights=tuple(insights),
        recommendations=tuple(recommendations),
        row_count=len(frame),
        notes=tuple(notes),
    )
