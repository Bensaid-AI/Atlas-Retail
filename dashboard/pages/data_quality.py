"""Data Quality & Detail page for Atlas Retail BI.

Read-only governance page displaying:
1. ETL & Data Quality Overview (status, timestamps, accepted/rejected KPIs, reconciliation).
2. Quality Gate Checks (all checks and rejection-reason breakdown + optional quarantine preview).
3. Transaction Detail Explorer (globally filtered, searchable table with UTF-8-SIG CSV export).
"""

import streamlit as st
from pathlib import Path

from dashboard.components.data_quality import (
    DEFAULT_LATEST_QUALITY_REPORT,
    DEFAULT_PUBLISHED_QUALITY_REPORT,
    load_quality_report,
    load_warehouse_metadata,
    render_etl_status_cards,
    render_quality_checks_table,
    render_rejection_reasons_breakdown,
    render_transaction_explorer,
)
from dashboard.components.filters import STATE_FILTERED_DF

latest_report, latest_error = load_quality_report(DEFAULT_LATEST_QUALITY_REPORT)
manifest, warehouse_fact_count, warehouse_error = load_warehouse_metadata()
published_path = (manifest or {}).get("quality_report_path") or DEFAULT_PUBLISHED_QUALITY_REPORT
published_report, _ = load_quality_report(Path(published_path))

render_etl_status_cards(
    latest_report=latest_report,
    latest_error=latest_error,
    published_report=published_report,
    manifest=manifest,
    warehouse_fact_count=warehouse_fact_count,
    warehouse_error=warehouse_error,
)

render_quality_checks_table(
    latest_report,
    error_message=latest_error,
)
render_rejection_reasons_breakdown(latest_report)

filtered_df = st.session_state.get(STATE_FILTERED_DF)
render_transaction_explorer(filtered_df)
