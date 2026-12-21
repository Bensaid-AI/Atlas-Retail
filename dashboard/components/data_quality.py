"""Reusable read-only ETL monitoring, data quality, and transaction explorer components.

Reads published metadata and quality artifacts without modifying the DuckDB
warehouse or triggering ETL refreshes:
- ``warehouse/current.json`` (via ``dashboard.utils.database.get_database_info`` /
  ``retail_bi.load.read_current_manifest``)
- ``data/rejected/quality_report.json`` (latest ETL run status & checks)
- ``data/processed/quality_report.json`` (last published ETL run counts)
- ``data/rejected/rejected_sales.parquet`` (optional quarantined-rows preview)
- ``st.session_state["filtered_df"]`` (globally filtered transaction lines)
"""

from __future__ import annotations

from html import escape
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.components.charts import (
    ATLAS_GRID,
    ATLAS_MUTED,
    ATLAS_NAVY,
    ATLAS_TEXT,
    TASKATI_INDIGO,
    TASKATI_ORCHID,
    TASKATI_PINK,
    _PLOT_FONT,
    _PLOTLY_CONFIG,
    _TASKATI_HOVERLABEL,
    _multi_gradient_colors,
)
from dashboard.components.kpi_cards import format_count
from dashboard.utils.database import DEFAULT_WAREHOUSE_DIR, FACT_TABLE, get_database_info
from retail_bi.analytics.exceptions import DataAccessError
from retail_bi.load import read_current_manifest

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_LATEST_QUALITY_REPORT: Path = PROJECT_ROOT / "data" / "rejected" / "quality_report.json"
DEFAULT_PUBLISHED_QUALITY_REPORT: Path = PROJECT_ROOT / "data" / "processed" / "quality_report.json"
DEFAULT_REJECTED_PARQUET: Path = PROJECT_ROOT / "data" / "rejected" / "rejected_sales.parquet"

DEFAULT_SEARCH_COLUMNS: tuple[str, ...] = (
    "line_id",
    "order_id",
    "customer_id",
    "customer_name",
    "product_id",
    "product_name",
    "store_name",
    "store_city",
    "category",
    "customer_segment",
)

TRANSACTION_DISPLAY_COLUMNS: tuple[str, ...] = (
    "date",
    "order_id",
    "line_id",
    "customer_name",
    "customer_segment",
    "product_name",
    "category",
    "store_name",
    "store_city",
    "quantity",
    "net_revenue",
    "gross_profit",
)

DEFAULT_MAX_DISPLAY_ROWS: int = 1_000
CSV_EXPORT_FILENAME: str = "atlas_retail_filtered_transactions.csv"

_RECONCILIATION_PART_KEYS: tuple[str, ...] = (
    "accepted",
    "cancelled",
    "duplicates_removed",
    "rejected",
)


def _file_signature(path: Path) -> tuple[str, int, int]:
    """Build a cache signature reflecting resolved path, mtime, and size."""
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def _as_non_bool_int(value: Any) -> int | None:
    """Return an integer when ``value`` is a real integer (excluding booleans)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def format_iso_timestamp(value: Any) -> str:
    """Format an ISO-8601 timestamp into a concise UTC label, or ``'Unavailable'``."""
    if not value or not isinstance(value, str):
        return "Unavailable"
    raw = value.strip()
    if not raw:
        return "Unavailable"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


def load_json_report(path: Path | str) -> tuple[dict[str, Any] | None, str | None]:
    """Read and validate a JSON report object without raising on file/JSON errors."""
    report_path = Path(path)
    if not report_path.exists():
        return None, f"Quality report not found at '{report_path}'."
    if not report_path.is_file():
        return None, f"Quality report path is not a file: '{report_path}'."
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, f"Malformed JSON in quality report '{report_path}': {exc.msg}."
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"Unable to read quality report '{report_path}': {exc}."
    if not isinstance(payload, dict):
        return None, f"Quality report '{report_path}' must contain a JSON object."
    return payload, None


@st.cache_data(show_spinner=False)
def _load_json_report_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
) -> tuple[dict[str, Any] | None, str | None]:
    del mtime_ns, size_bytes  # Used strictly to invalidate cache on file updates.
    return load_json_report(Path(resolved_path))


def load_quality_report(
    path: Path | str = DEFAULT_LATEST_QUALITY_REPORT,
) -> tuple[dict[str, Any] | None, str | None]:
    """Load a quality report JSON file with Streamlit caching keyed by file signature."""
    report_path = Path(path)
    if not report_path.exists() or not report_path.is_file():
        return load_json_report(report_path)
    try:
        resolved_str, mtime_ns, size_bytes = _file_signature(report_path)
    except OSError as exc:
        return None, f"Unable to inspect quality report '{report_path}': {exc}."
    return _load_json_report_cached(resolved_str, mtime_ns, size_bytes)


@st.cache_data(show_spinner=False)
def _load_parquet_cached(
    resolved_path: str,
    mtime_ns: int,
    size_bytes: int,
) -> tuple[pd.DataFrame | None, str | None]:
    del mtime_ns, size_bytes  # Used strictly to invalidate cache on file updates.
    parquet_path = Path(resolved_path)
    try:
        df = pd.read_parquet(parquet_path)
        return df, None
    except Exception as exc:  # pragma: no cover - defensive for corrupt parquet
        return None, f"Unable to read Parquet file '{parquet_path}': {exc}."


def load_rejected_records(
    path: Path | str = DEFAULT_REJECTED_PARQUET,
) -> tuple[pd.DataFrame | None, str | None]:
    """Load quarantined rejected records from Parquet with file-signature caching."""
    parquet_path = Path(path)
    if not parquet_path.exists():
        return None, f"Rejected records file not found at '{parquet_path}'."
    if not parquet_path.is_file():
        return None, f"Rejected records path is not a file: '{parquet_path}'."
    try:
        resolved_str, mtime_ns, size_bytes = _file_signature(parquet_path)
    except OSError as exc:
        return None, f"Unable to inspect rejected records file '{parquet_path}': {exc}."
    return _load_parquet_cached(resolved_str, mtime_ns, size_bytes)


def load_warehouse_metadata(
    warehouse_dir: Path | str = DEFAULT_WAREHOUSE_DIR,
) -> tuple[dict[str, Any] | None, int | None, str | None]:
    """Load active warehouse manifest and ``fact_sales`` row count read-only.

    Reuses ``dashboard.utils.database.get_database_info()`` and falls back to
    ``retail_bi.load.read_current_manifest()`` when the DuckDB file cannot be
    opened directly.

    Returns:
        Tuple ``(manifest_dict, fact_sales_row_count, error_message)``.
    """
    wh_dir = Path(warehouse_dir)
    try:
        db_info = get_database_info(warehouse_dir=wh_dir)
        manifest = db_info.get("manifest")
        row_counts = db_info.get("row_counts") or {}
        fact_count = _as_non_bool_int(row_counts.get(FACT_TABLE))
        return manifest if isinstance(manifest, dict) else None, fact_count, None
    except DataAccessError as exc:
        try:
            manifest = read_current_manifest(wh_dir)
        except (FileNotFoundError, OSError, ValueError):
            return None, None, str(exc)
        if not isinstance(manifest, dict):
            return None, None, f"Malformed warehouse manifest in '{wh_dir}'."
        table_counts = manifest.get("table_counts")
        fact_count = (
            _as_non_bool_int(table_counts.get(FACT_TABLE))
            if isinstance(table_counts, dict)
            else None
        )
        return manifest, fact_count, f"Warehouse inspection fallback used: {exc}"


def determine_etl_status(report: dict[str, Any] | None) -> tuple[str, str]:
    """Compute ETL quality status strictly from the report payload.

    Rules:
        - ``PASS``: ``published is True`` and all check entries are ``True``.
        - ``FAIL``: ``published is False`` or at least one check entry is ``False``.
        - ``UNKNOWN``: report missing, malformed, or lacking valid ``published`` /
          ``checks`` entries.
    """
    if not isinstance(report, dict):
        return "UNKNOWN", "Quality report is missing or unreadable."

    published = report.get("published")
    checks = report.get("checks")

    if not isinstance(published, bool):
        return "UNKNOWN", "Report is missing a valid boolean 'published' field."
    if not isinstance(checks, dict) or len(checks) == 0:
        if published is False:
            return "FAIL", "Report marks run as unpublished and contains no check results."
        return "UNKNOWN", "Report is missing quality check results."

    invalid_checks = [k for k, v in checks.items() if not isinstance(v, bool)]
    failed_checks = sorted(str(k) for k, v in checks.items() if v is False)

    if not published and failed_checks:
        return (
            "FAIL",
            f"Run was not published; {len(failed_checks)} check(s) failed: {', '.join(failed_checks)}.",
        )
    if not published:
        return "FAIL", "Report marks this ETL run as not published."
    if failed_checks:
        return (
            "FAIL",
            f"{len(failed_checks)} quality check(s) failed: {', '.join(failed_checks)}.",
        )
    if invalid_checks:
        return (
            "UNKNOWN",
            f"Report contains non-boolean check result(s): {', '.join(sorted(map(str, invalid_checks)))}.",
        )
    return "PASS", f"All {len(checks)} quality gate checks passed and run was published."


def compute_record_reconciliation(
    report: dict[str, Any] | None,
    *,
    warehouse_fact_count: int | None = None,
) -> dict[str, Any]:
    """Compute pipeline record reconciliation and warehouse cross-check."""
    if not isinstance(report, dict):
        return {
            "raw": None,
            "accepted": None,
            "cancelled": None,
            "duplicates_removed": None,
            "rejected": None,
            "accounted_total": None,
            "reconciled": None,
            "reject_rate_pct": None,
            "warehouse_fact_count": warehouse_fact_count,
            "warehouse_match": None,
        }

    raw = _as_non_bool_int(report.get("raw"))
    accepted = _as_non_bool_int(report.get("accepted"))
    cancelled = _as_non_bool_int(report.get("cancelled"))
    duplicates_removed = _as_non_bool_int(report.get("duplicates_removed"))
    rejected = _as_non_bool_int(report.get("rejected"))

    parts = (accepted, cancelled, duplicates_removed, rejected)
    accounted_total = sum(parts) if all(v is not None for v in parts) else None
    reconciled = (
        accounted_total == raw
        if accounted_total is not None and raw is not None
        else None
    )
    reject_rate_pct = (
        (rejected / raw) * 100.0
        if rejected is not None and raw is not None and raw > 0
        else None
    )
    warehouse_match = (
        accepted == warehouse_fact_count
        if accepted is not None and warehouse_fact_count is not None
        else None
    )

    return {
        "raw": raw,
        "accepted": accepted,
        "cancelled": cancelled,
        "duplicates_removed": duplicates_removed,
        "rejected": rejected,
        "accounted_total": accounted_total,
        "reconciled": reconciled,
        "reject_rate_pct": reject_rate_pct,
        "warehouse_fact_count": warehouse_fact_count,
        "warehouse_match": warehouse_match,
    }


def _check_detail(check_name: str, report: dict[str, Any]) -> str:
    """Return factual context derived strictly from the report payload."""
    if check_name == "taux_de_rejet_acceptable":
        raw = _as_non_bool_int(report.get("raw"))
        rejected = _as_non_bool_int(report.get("rejected"))
        if raw is not None and rejected is not None and raw > 0:
            return f"{rejected:,} / {raw:,} ({(rejected / raw) * 100.0:.2f}%)"
    elif check_name == "reconciliation_lignes":
        rec = compute_record_reconciliation(report)
        if rec["accounted_total"] is not None and rec["raw"] is not None:
            return f"{rec['accounted_total']:,} accounted vs {rec['raw']:,} raw"
    elif check_name == "faits_non_vides":
        accepted = _as_non_bool_int(report.get("accepted"))
        if accepted is not None:
            return f"{accepted:,} accepted record(s)"
    return "—"


def build_quality_checks_table(report: dict[str, Any] | None) -> pd.DataFrame:
    """Build a display-ready table of all quality gate checks from the report."""
    columns = ["check_name", "status", "passed", "detail"]
    if not isinstance(report, dict):
        return pd.DataFrame(columns=columns)
    checks = report.get("checks")
    if not isinstance(checks, dict) or not checks:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, Any]] = []
    for name, raw_result in checks.items():
        if raw_result is True:
            status = "PASS"
            passed: bool | None = True
        elif raw_result is False:
            status = "FAIL"
            passed = False
        else:
            status = "UNKNOWN"
            passed = None
        rows.append(
            {
                "check_name": str(name),
                "status": status,
                "passed": passed,
                "detail": _check_detail(str(name), report),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def build_rejection_reasons_df(report: dict[str, Any] | None) -> pd.DataFrame:
    """Build a sorted DataFrame of ``rejection_reasons`` from the quality report."""
    columns = ["rejection_reason", "count", "share_pct"]
    if not isinstance(report, dict):
        return pd.DataFrame(columns=columns)
    reasons = report.get("rejection_reasons")
    if not isinstance(reasons, dict) or not reasons:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, Any]] = []
    for reason, raw_count in reasons.items():
        count = _as_non_bool_int(raw_count)
        if count is None:
            continue
        rows.append({"rejection_reason": str(reason), "count": count})

    if not rows:
        return pd.DataFrame(columns=columns)

    df = (
        pd.DataFrame(rows)
        .sort_values(by=["count", "rejection_reason"], ascending=[False, True])
        .reset_index(drop=True)
    )
    total = int(df["count"].sum())
    df["share_pct"] = (df["count"].astype(float) / total) * 100.0 if total > 0 else 0.0
    return df[columns]


def build_rejection_reasons_figure(reasons_df: pd.DataFrame) -> go.Figure:
    """Build a horizontal Geist-monochrome Plotly bar chart for rejection reasons."""
    ordered = reasons_df.sort_values(
        by=["count", "rejection_reason"],
        ascending=[False, True],
    ).reset_index(drop=True)

    labels = ordered["rejection_reason"].astype(str).tolist()
    counts = ordered["count"].astype(int).tolist()
    shares = ordered["share_pct"].astype(float).tolist()
    colors = _multi_gradient_colors(
        len(labels),
        (TASKATI_PINK, TASKATI_ORCHID, TASKATI_INDIGO),
    )

    customdata = [
        (label, f"{count:,}", f"{share:.1f}%")
        for label, count, share in zip(labels, counts, shares, strict=True)
    ]

    chart_height = max(280, 100 + 34 * len(labels))
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=counts,
            y=labels,
            orientation="h",
            marker={"color": colors, "cornerradius": 8, "line": {"width": 0}},
            text=[f"{count:,} ({share:.1f}%)" for count, share in zip(counts, shares, strict=True)],
            textposition="outside",
            textfont={"size": 11, "color": ATLAS_MUTED},
            cliponaxis=False,
            customdata=customdata,
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Rejected Rows: <b>%{customdata[1]}</b><br>"
                "Share of Reasons: %{customdata[2]}"
                "<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        title={
            "text": (
                "<b>Rejection Reasons Breakdown</b>"
                "<br><span style='font-size:12px;color:#666666;'>"
                "Counts from the latest ETL quality report"
                "</span>"
            ),
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 16, "color": ATLAS_NAVY},
        },
        font={"family": _PLOT_FONT, "color": ATLAS_TEXT, "size": 12},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=chart_height,
        margin={"l": 24, "r": 100, "t": 68, "b": 46},
        hoverlabel=_TASKATI_HOVERLABEL,
        showlegend=False,
        xaxis={
            "title": None,
            "automargin": True,
            "rangemode": "tozero",
            "gridcolor": ATLAS_GRID,
            "gridwidth": 1,
            "zerolinecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_MUTED, "size": 11},
        },
        yaxis={
            "title": None,
            "automargin": True,
            "ticklabelstandoff": 10,
            "categoryorder": "array",
            "categoryarray": labels[::-1],
            "showgrid": False,
            "linecolor": ATLAS_GRID,
            "tickfont": {"color": ATLAS_TEXT, "size": 12},
        },
    )
    return fig


def filter_transactions_by_search(
    df: pd.DataFrame | None,
    query: str | None,
    *,
    search_columns: Sequence[str] = DEFAULT_SEARCH_COLUMNS,
) -> pd.DataFrame:
    """Filter transactions case-insensitively across relevant columns without mutation.

    - Empty or whitespace-only ``query`` returns a defensive copy of ``df``.
    - Missing search columns and null/NaN cell values are handled safely.
    - Uses literal substring matching (``regex=False``).
    """
    if df is None:
        return pd.DataFrame()

    normalized_query = (query or "").strip()
    if not normalized_query or df.empty:
        return df.copy()

    available_cols = [col for col in search_columns if col in df.columns]
    if not available_cols:
        return df.iloc[0:0].copy()

    needle = normalized_query.casefold()
    match_mask = pd.Series(False, index=df.index, dtype=bool)
    for col in available_cols:
        series_str = df[col].astype("string").str.casefold()
        match_mask |= series_str.str.contains(needle, regex=False, na=False).astype(bool)

    return df.loc[match_mask].copy()


def select_transaction_columns(
    df: pd.DataFrame,
    columns: Sequence[str] = TRANSACTION_DISPLAY_COLUMNS,
) -> pd.DataFrame:
    """Return a copy of ``df`` containing only the available display columns in order."""
    available = [col for col in columns if col in df.columns]
    if not available:
        return df.copy()
    return df[available].copy()


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialize ``df`` to UTF-8-SIG CSV bytes without the index, preserving column order."""
    return df.to_csv(index=False).encode("utf-8-sig")


def render_etl_status_cards(
    *,
    latest_report: dict[str, Any] | None,
    latest_error: str | None,
    published_report: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    warehouse_fact_count: int | None,
    warehouse_error: str | None,
) -> dict[str, Any]:
    """Render Section 1: ETL & Data Quality Overview cards and record reconciliation."""
    st.markdown(
        '<p class="atlas-section-heading">ETL &amp; Data Quality Overview</p>',
        unsafe_allow_html=True,
    )

    st.caption(
        "Pipeline-level metrics describe the latest ETL execution and active DuckDB "
        "warehouse snapshot. They are independent of the dashboard's global analytical filters."
    )

    if latest_error:
        st.warning(f"Latest quality report issue: {latest_error}")
    if warehouse_error:
        st.warning(f"Warehouse metadata notice: {warehouse_error}")

    status, status_reason = determine_etl_status(latest_report)
    count_source = latest_report if latest_report is not None else published_report
    reconciliation = compute_record_reconciliation(
        count_source,
        warehouse_fact_count=warehouse_fact_count,
    )

    published_at_raw = manifest.get("published_at") if isinstance(manifest, dict) else None
    published_at_label = format_iso_timestamp(published_at_raw)
    report_ts_label = format_iso_timestamp(
        count_source.get("timestamp") if isinstance(count_source, dict) else None
    )

    accepted_str = format_count(reconciliation["accepted"])
    rejected_str = format_count(reconciliation["rejected"])
    reject_rate = reconciliation["reject_rate_pct"]
    rejected_subtitle = (
        f"{reject_rate:.2f}% of raw records"
        if reject_rate is not None
        else "From latest quality report"
    )

    cards = [
        ("ETL Quality Status", status, "Based on latest quality report", True, "1.45rem"),
        ("Accepted Records", accepted_str, "Validated completed sales", False, "1.45rem"),
        ("Rejected Records", rejected_str, rejected_subtitle, False, "1.45rem"),
        ("Last Published (UTC)", published_at_label, "From warehouse/current.json", False, "1.08rem"),
    ]
    card_cols = st.columns(4, gap="medium")
    for col, (label, value, subtitle, is_featured, val_size) in zip(card_cols, cards, strict=True):
        card_class = "atlas-kpi-card atlas-kpi-card--featured" if is_featured else "atlas-kpi-card"
        with col:
            st.markdown(
                f'<div class="{card_class}" style="min-height:108px;">'
                f'<div class="atlas-kpi-body">'
                f'<span class="atlas-kpi-label">{escape(label)}</span>'
                f'<span class="atlas-kpi-value" style="font-size:{val_size};">{escape(value)}</span>'
                f'<span class="atlas-kpi-subtitle">{escape(subtitle)}</span>'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if status == "FAIL":
        st.error(f"ETL Quality Status: **FAIL** — {status_reason}")
    elif status == "UNKNOWN":
        st.warning(f"ETL Quality Status: **UNKNOWN** — {status_reason}")
    else:
        st.info(f"ETL Quality Status: **PASS** — {status_reason}")

    # Cross-check accepted count vs active warehouse fact_sales row count
    if reconciliation["warehouse_match"] is False:
        st.warning(
            f"Count mismatch: quality report records "
            f"**{format_count(reconciliation['accepted'])}** accepted rows, while "
            f"active warehouse `fact_sales` contains "
            f"**{format_count(reconciliation['warehouse_fact_count'])}** rows."
        )
    elif reconciliation["warehouse_match"] is True:
        st.caption(
            f"Warehouse cross-check: `fact_sales` contains "
            f"{format_count(reconciliation['warehouse_fact_count'])} rows "
            f"(matches quality report accepted count)."
        )

    # Display manifest and report metadata independently (run IDs may legitimately differ)
    manifest_run_id = manifest.get("run_id") if isinstance(manifest, dict) else None
    report_run_id = count_source.get("run_id") if isinstance(count_source, dict) else None
    meta_parts = []
    if manifest_run_id:
        meta_parts.append(f"Warehouse snapshot run ID: `{manifest_run_id}` ({published_at_label})")
    if report_run_id:
        meta_parts.append(f"Quality report run ID: `{report_run_id}` ({report_ts_label})")
    if meta_parts:
        st.caption(" · ".join(meta_parts))

    # Full record reconciliation table
    with st.container(border=True, key="atlas_card_dq_reconciliation"):
        st.markdown("**Pipeline Record Reconciliation**")
        raw = reconciliation["raw"]
        accepted = reconciliation["accepted"]
        cancelled = reconciliation["cancelled"]
        duplicates_removed = reconciliation["duplicates_removed"]
        rejected = reconciliation["rejected"]
        accounted = reconciliation["accounted_total"]

        def _share_str(val: int | None) -> str:
            if val is None or raw is None or raw == 0:
                return "N/A"
            return f"{(val / raw) * 100.0:.2f}%"

        rec_rows = [
            {"Category": "Raw records", "Count": format_count(raw), "Share of Raw": "100.00%" if raw else "N/A"},
            {"Category": "Accepted records", "Count": format_count(accepted), "Share of Raw": _share_str(accepted)},
            {"Category": "Cancelled records", "Count": format_count(cancelled), "Share of Raw": _share_str(cancelled)},
            {"Category": "Duplicates removed", "Count": format_count(duplicates_removed), "Share of Raw": _share_str(duplicates_removed)},
            {"Category": "Rejected records", "Count": format_count(rejected), "Share of Raw": _share_str(rejected)},
            {"Category": "Accounted total (A + C + D + R)", "Count": format_count(accounted), "Share of Raw": _share_str(accounted)},
        ]
        st.dataframe(
            pd.DataFrame(rec_rows),
            width="stretch",
            hide_index=True,
        )
        if reconciliation["reconciled"] is True:
            st.caption(
                f"Reconciled: {accepted:,} + {cancelled:,} + "
                f"{duplicates_removed:,} + {rejected:,} = {raw:,}."
            )
        elif reconciliation["reconciled"] is False:
            st.warning(
                f"Record reconciliation mismatch: accounted total ({format_count(accounted)}) "
                f"does not equal raw count ({format_count(raw)})."
            )

    return reconciliation


def render_quality_checks_table(
    report: dict[str, Any] | None,
    *,
    error_message: str | None = None,
) -> pd.DataFrame:
    """Render Section 2A: all quality gate checks from the latest report."""
    st.markdown(
        '<p class="atlas-section-heading">Quality Gate Checks</p>',
        unsafe_allow_html=True,
    )

    if error_message:
        with st.container(border=True, key="atlas_card_dq_checks_error"):
            st.error(f"Unable to display quality checks: {error_message}")
        return pd.DataFrame(columns=["check_name", "status", "passed", "detail"])

    checks_df = build_quality_checks_table(report)
    if checks_df.empty:
        with st.container(border=True, key="atlas_card_dq_checks_empty"):
            st.warning("No quality gate check results were found in the latest quality report.")
        return checks_df

    failed_count = int((checks_df["status"] == "FAIL").sum())
    passed_count = int((checks_df["status"] == "PASS").sum())
    total_count = len(checks_df)

    with st.container(border=True, key="atlas_card_dq_checks"):
        if failed_count > 0:
            st.error(
                f"**{failed_count} of {total_count}** quality gate checks failed "
                f"({passed_count} passed)."
            )
        else:
            st.caption(f"{passed_count} of {total_count} quality gate checks passed.")

        display_df = checks_df[["check_name", "status", "detail"]].rename(
            columns={
                "check_name": "Check Name",
                "status": "Status",
                "detail": "Report Detail",
            }
        )
        st.dataframe(
            display_df,
            width="stretch",
            hide_index=True,
        )

    return checks_df


def render_rejection_reasons_breakdown(
    report: dict[str, Any] | None,
    *,
    rejected_parquet_path: Path | str = DEFAULT_REJECTED_PARQUET,
) -> pd.DataFrame:
    """Render Section 2B: rejection reasons chart, table, and optional Parquet preview."""
    reasons_df = build_rejection_reasons_df(report)

    with st.container(border=True, key="atlas_card_dq_rejection_reasons"):
        if reasons_df.empty:
            st.info("No rejection reason breakdown available in the latest quality report.")
        else:
            chart_col, table_col = st.columns([3, 2], gap="large")
            with chart_col:
                fig = build_rejection_reasons_figure(reasons_df)
                st.plotly_chart(fig, width="stretch", theme=None, config=_PLOTLY_CONFIG)
            with table_col:
                st.markdown("**Rejection Reason Counts**")
                summary_df = reasons_df.rename(
                    columns={
                        "rejection_reason": "Reason",
                        "count": "Rows",
                        "share_pct": "Share (%)",
                    }
                )
                st.dataframe(
                    summary_df,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "Rows": st.column_config.NumberColumn(format="%d"),
                        "Share (%)": st.column_config.NumberColumn(format="%.1f%%"),
                    },
                )

    with st.expander("Preview quarantined rejected records (read-only Parquet)"):
        rejected_df, err = load_rejected_records(rejected_parquet_path)
        if err:
            st.warning(err)
        elif rejected_df is None or rejected_df.empty:
            st.info("No rejected records found in the quarantine file.")
        else:
            preview_limit = min(len(rejected_df), 100)
            st.caption(
                f"Showing {preview_limit:,} of {len(rejected_df):,} quarantined record(s) "
                "from `data/rejected/rejected_sales.parquet` (not loaded into DuckDB)."
            )
            st.dataframe(rejected_df.head(preview_limit), width="stretch", hide_index=True)

    return reasons_df


def render_transaction_explorer(
    df: pd.DataFrame | None,
    *,
    max_display_rows: int = DEFAULT_MAX_DISPLAY_ROWS,
) -> pd.DataFrame:
    """Render Section 3: searchable transaction detail table and CSV export."""
    st.markdown(
        '<p class="atlas-section-heading">Transaction Detail Explorer</p>',
        unsafe_allow_html=True,
    )

    if df is None:
        with st.container(border=True, key="atlas_card_dq_transactions_nodata"):
            st.info("Transaction data is currently unavailable. Check the warehouse connection.")
        return pd.DataFrame()

    with st.container(border=True, key="atlas_card_dq_transactions"):
        controls_col, export_col = st.columns([4, 1], vertical_alignment="bottom")
        with controls_col:
            search_query = st.text_input(
                "Search transactions",
                key="atlas_dq_transaction_search",
                placeholder="Search by order ID, line ID, customer, product, store, city, category, or segment...",
                help=(
                    "Case-insensitive search applied on top of active global filters across "
                    + ", ".join(DEFAULT_SEARCH_COLUMNS)
                    + "."
                ),
            )

        searched_df = filter_transactions_by_search(df, search_query)
        export_df = select_transaction_columns(searched_df)
        csv_bytes = dataframe_to_csv_bytes(export_df)

        with export_col:
            st.download_button(
                label="Export CSV",
                data=csv_bytes,
                file_name=CSV_EXPORT_FILENAME,
                mime="text/csv",
                disabled=export_df.empty,
                width="stretch",
                icon=":material/download:",
                help="Download all matching filtered transactions as UTF-8 CSV.",
            )

        total_matching = len(export_df)
        total_available = len(df)
        if df.empty:
            st.info(
                "No transactions match the active global filters. "
                "Adjust or reset the global filters to view records."
            )
            return export_df

        if total_matching == 0:
            st.info(
                f"No transactions matched your search query (`{search_query.strip()}`) "
                f"within the {total_available:,} globally filtered row(s)."
            )
            return export_df

        if total_matching > max_display_rows:
            st.caption(
                f"Showing first **{max_display_rows:,}** of **{total_matching:,}** matching "
                f"transaction(s) ({total_available:,} after global filters). "
                f"CSV export includes all **{total_matching:,}** matching row(s)."
            )
            display_df = export_df.head(max_display_rows)
        else:
            st.caption(
                f"Showing **{total_matching:,}** of **{total_available:,}** "
                "globally filtered transaction(s)."
            )
            display_df = export_df

        column_config: dict[str, Any] = {
            "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD"),
            "order_id": st.column_config.TextColumn("Order ID"),
            "line_id": st.column_config.TextColumn("Line ID"),
            "customer_name": st.column_config.TextColumn("Customer"),
            "customer_segment": st.column_config.TextColumn("Segment"),
            "product_name": st.column_config.TextColumn("Product"),
            "category": st.column_config.TextColumn("Category"),
            "store_name": st.column_config.TextColumn("Store"),
            "store_city": st.column_config.TextColumn("Store City"),
            "quantity": st.column_config.NumberColumn("Qty", format="%d"),
            "net_revenue": st.column_config.NumberColumn("Net Revenue (MAD)", format="%.2f MAD"),
            "gross_profit": st.column_config.NumberColumn("Gross Profit (MAD)", format="%.2f MAD"),
        }

        st.dataframe(
            display_df,
            width="stretch",
            hide_index=True,
            column_config=column_config,
        )

    return export_df
