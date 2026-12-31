"""Main Streamlit entry point and navigation shell for Atlas Retail BI.

Run from the project root:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# Ensure the project root and src/ package layout are importable on Streamlit Cloud.
DASHBOARD_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DASHBOARD_DIR.parent
SRC_DIR = PROJECT_ROOT / "src"
for _path in (PROJECT_ROOT, SRC_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from dashboard.components.filters import render_global_filters  # noqa: E402
from dashboard.components.layout import (  # noqa: E402
    load_styles,
    render_navbar_title,
    render_top_navbar,
)

PAGES_DIR = DASHBOARD_DIR / "pages"
LOGO_PATH = DASHBOARD_DIR / "styles" / "atlas_logo.svg"
ICON_PATH = DASHBOARD_DIR / "styles" / "atlas_icon.svg"

PAGE_SUBTITLES: dict[str, str] = {
    "executive-overview": "Sales, revenue and profitability overview.",
    "product-performance": "Product and category performance.",
    "store-performance": "Revenue and profitability by city and store.",
    "customer-analytics": "Customer segments and purchasing behaviour.",
    "data-quality": "ETL status, quality indicators and transactions.",
}


def main() -> None:
    """Configure the Streamlit app shell, branding, and multi-page navigation."""
    st.set_page_config(
        page_title="Atlas Retail",
        page_icon=str(ICON_PATH) if ICON_PATH.is_file() else ":material/analytics:",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    load_styles()

    if LOGO_PATH.is_file():
        st.logo(
            str(LOGO_PATH),
            size="large",
            icon_image=str(ICON_PATH) if ICON_PATH.is_file() else None,
        )

    navigation = st.navigation(
        {
            "Analytics": [
                st.Page(
                    PAGES_DIR / "executive_overview.py",
                    title="Executive Overview",
                    icon=":material/dashboard:",
                    url_path="executive-overview",
                    default=True,
                ),
                st.Page(
                    PAGES_DIR / "product_performance.py",
                    title="Product Performance",
                    icon=":material/inventory_2:",
                    url_path="product-performance",
                ),
                st.Page(
                    PAGES_DIR / "store_performance.py",
                    title="Store Performance",
                    icon=":material/storefront:",
                    url_path="store-performance",
                ),
                st.Page(
                    PAGES_DIR / "customer_analytics.py",
                    title="Customer Analytics",
                    icon=":material/groups:",
                    url_path="customer-analytics",
                ),
            ],
            "Data Governance": [
                st.Page(
                    PAGES_DIR / "data_quality.py",
                    title="Data Quality & Detail",
                    icon=":material/fact_check:",
                    url_path="data-quality",
                ),
            ],
        },
        position="sidebar",
    )

    render_navbar_title(
        navigation.title,
        subtitle=PAGE_SUBTITLES.get(navigation.url_path, ""),
    )
    render_top_navbar()
    render_global_filters()
    active = st.session_state.get("active_filters", {})
    if active.get("start_date") and active.get("end_date"):
        import pandas as pd
        start, end = pd.Timestamp(active["start_date"]), pd.Timestamp(active["end_date"])
        partial = " Partial boundary months are included." if start.day != 1 or not end.is_month_end else ""
        st.caption(f"Selected period: {start.date()} to {end.date()}.{partial} "
                   "AOV uses revenue and distinct orders within the same filters; "
                   "category filters may include only part of an order.")
    from dashboard.utils.database import get_database_info
    from retail_bi.analytics.exceptions import DataAccessError
    try:
        published = (get_database_info().get("manifest") or {}).get("published_at", "Unavailable")
        st.caption(f"Warehouse published (UTC): {published}")
    except DataAccessError:
        pass  # The filter bar already displays the warehouse error.
    navigation.run()


if __name__ == "__main__":
    main()
