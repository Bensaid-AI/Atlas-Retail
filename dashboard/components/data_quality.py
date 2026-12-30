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
from dashboard.components.rich_chart import render_rich_chart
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
    if parquet_path == DEFAULT_REJECTED_PARQUET:
        latest, _ = load_json_report(DEFAULT_LATEST_QUALITY_REPORT)
        if latest and latest.get("rejected_path"):
            parquet_path = Path(latest["rejected_path"])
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
                f"<span style='font-size:15px;color:{TASKATI_INDIGO};'><b>%{{customdata[0]}}</b></span><br>"
                "<span style='font-size:8px;color:#E6E8F0;'>──────────────────────</span><br>"
                "<span style='font-size:11px;color:#666666;'>Rejected Rows: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[1]}</b></span><br>"
                "<span style='font-size:11px;color:#666666;'>Share of Reasons: </span>"
                "<span style='font-size:11px;color:#1E2235;'><b>%{customdata[2]}</b></span>"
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

    if status == "PASS":
        status_badge_svg = (
            '<div class="atlas-kpi-badge" style="background:#ECFDF3;border-color:#ABEFC6;">'
            '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24" '
            'fill="none" stroke="#067647" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.8-5"/></svg></div>'
        )
        status_val_color = "#067647"
    elif status == "FAIL":
        status_badge_svg = (
            '<div class="atlas-kpi-badge" style="background:#FEF2F2;border-color:#FECACA;">'
            '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24" '
            'fill="none" stroke="#B42318" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg></div>'
        )
        status_val_color = "#B42318"
    else:
        status_badge_svg = (
            '<div class="atlas-kpi-badge" style="background:#FFFBEB;border-color:#FDE68A;">'
            '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24" '
            'fill="none" stroke="#B45309" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/></svg></div>'
        )
        status_val_color = "#B45309"

    accepted_badge_svg = (
        '<div class="atlas-kpi-badge" style="background:#F4F2FA;border-color:#DDD6F3;">'
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
        'fill="none" stroke="#5B50A3" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/>'
        '<path d="M3 12a9 3 0 0 0 18 0"/></svg></div>'
    )
    alert_badge_svg = (
        '<div class="atlas-kpi-badge" style="background:#FFF1F2;border-color:#FECDD3;">'
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
        'fill="none" stroke="#E11D48" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M12 9v4"/><path d="M12 17h.01"/>'
        '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/>'
        '</svg></div>'
    )
    clock_badge_svg = (
        '<div class="atlas-kpi-badge" style="background:#EEF2FF;border-color:#C7D2FE;">'
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
        'fill="none" stroke="#4F6EF7" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></div>'
    )

    cards_html = "".join(
        [
            (
                f'<div class="atlas-kpi-card">{status_badge_svg}'
                '<div class="atlas-kpi-body">'
                '<span class="atlas-kpi-label">ETL Quality Status</span>'
                f'<span class="atlas-kpi-value" style="color:{status_val_color};">{escape(status)}</span>'
                '<span class="atlas-kpi-subtitle">Based on latest quality report</span>'
                '</div></div>'
            ),
            (
                f'<div class="atlas-kpi-card">{accepted_badge_svg}'
                '<div class="atlas-kpi-body">'
                '<span class="atlas-kpi-label">Accepted Records</span>'
                f'<span class="atlas-kpi-value">{escape(accepted_str)}</span>'
                '<span class="atlas-kpi-subtitle">Validated completed sales</span>'
                '</div></div>'
            ),
            (
                f'<div class="atlas-kpi-card">{alert_badge_svg}'
                '<div class="atlas-kpi-body">'
                '<span class="atlas-kpi-label">Rejected Records</span>'
                f'<span class="atlas-kpi-value">{escape(rejected_str)}</span>'
                f'<span class="atlas-kpi-subtitle">{escape(rejected_subtitle)}</span>'
                '</div></div>'
            ),
            (
                f'<div class="atlas-kpi-card">{clock_badge_svg}'
                '<div class="atlas-kpi-body">'
                '<span class="atlas-kpi-label">Last Published (UTC)</span>'
                f'<span class="atlas-kpi-value" style="font-size:1.12rem;">{escape(published_at_label)}</span>'
                '<span class="atlas-kpi-subtitle">From warehouse/current.json</span>'
                '</div></div>'
            ),
        ]
    )
    st.markdown(
        f'<div class="atlas-kpi-section"><div class="atlas-kpi-grid atlas-kpi-grid--4">{cards_html}</div></div>',
        unsafe_allow_html=True,
    )

    if status == "FAIL":
        st.error(f"ETL Quality Status: **FAIL** — {status_reason}")
    elif status == "UNKNOWN":
        st.warning(f"ETL Quality Status: **UNKNOWN** — {status_reason}")

    # Cross-check accepted count vs active warehouse fact_sales row count
    if reconciliation["warehouse_match"] is False:
        st.warning(
            f"Count mismatch: quality report records "
            f"**{format_count(reconciliation['accepted'])}** accepted rows, while "
            f"active warehouse `fact_sales` contains "
            f"**{format_count(reconciliation['warehouse_fact_count'])}** rows."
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
    with st.container(border=True, key="atlas_card_dq_reconciliation", gap="small"):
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

        rec_df = pd.DataFrame(
            [
                {"Category": "Raw records", "Count": format_count(raw), "Share of Raw": "100.00%" if raw else "N/A"},
                {"Category": "Accepted records", "Count": format_count(accepted), "Share of Raw": _share_str(accepted)},
                {"Category": "Cancelled records", "Count": format_count(cancelled), "Share of Raw": _share_str(cancelled)},
                {"Category": "Duplicates removed", "Count": format_count(duplicates_removed), "Share of Raw": _share_str(duplicates_removed)},
                {"Category": "Rejected records", "Count": format_count(rejected), "Share of Raw": _share_str(rejected)},
                {"Category": "Accounted total (A + C + D + R)", "Count": format_count(accounted), "Share of Raw": _share_str(accounted)},
            ]
        )
        styled_rec = (
            rec_df.style
            .set_properties(subset=["Count", "Share of Raw"], **{"color": "#666666"})
            .set_properties(subset=["Category"], **{"color": TASKATI_INDIGO})
            .set_properties(
                subset=pd.IndexSlice[[len(rec_df) - 1], :],
                **{"background-color": "#F5F3FA", "color": "#1E2235"},
            )
        )
        row_px = 44
        st.dataframe(
            styled_rec,
            width="stretch",
            height=42 + row_px * len(rec_df),
            row_height=row_px,
            hide_index=True,
            column_config={
                "Category": st.column_config.TextColumn("CATEGORY", alignment="left"),
                "Count": st.column_config.TextColumn("COUNT", alignment="center"),
                "Share of Raw": st.column_config.TextColumn("SHARE OF RAW", alignment="center"),
            },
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

    with st.container(border=True, key="atlas_card_dq_checks", gap="small"):
        st.markdown("**Quality Gate Checks**")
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

        def _status_style(val: object) -> str:
            text = str(val).upper()
            if text == "PASS":
                return "background-color: #ECFDF3; color: #067647;"
            if text == "FAIL":
                return "background-color: #FEF2F2; color: #B42318;"
            return "background-color: #FFFBEB; color: #B45309;"

        styled_checks = (
            display_df.style
            .set_properties(subset=["Report Detail"], **{"color": "#666666"})
            .set_properties(subset=["Check Name"], **{"color": TASKATI_INDIGO})
            .map(_status_style, subset=["Status"])
        )
        row_px = 42
        st.dataframe(
            styled_checks,
            width="stretch",
            height=42 + row_px * len(display_df),
            row_height=row_px,
            hide_index=True,
            column_config={
                "Check Name": st.column_config.TextColumn("CHECK NAME", alignment="left"),
                "Status": st.column_config.TextColumn("STATUS", alignment="center"),
                "Report Detail": st.column_config.TextColumn("REPORT DETAIL", alignment="center"),
            },
        )

    return checks_df


def render_rejection_reasons_breakdown(
    report: dict[str, Any] | None,
    *,
    rejected_parquet_path: Path | str = DEFAULT_REJECTED_PARQUET,
) -> pd.DataFrame:
    """Render Section 2B: full-width rejection reasons chart and optional Parquet preview."""
    reasons_df = build_rejection_reasons_df(report)

    with st.container(border=True, key="atlas_card_dq_rejection_reasons", gap="small"):
        if reasons_df.empty:
            st.info("No rejection reason breakdown available in the latest quality report.")
        else:
            ordered = reasons_df.sort_values(
                by=["count", "rejection_reason"],
                ascending=[False, True],
            ).reset_index(drop=True)
            total_rejected = int(ordered["count"].sum())
            colors = _multi_gradient_colors(
                len(ordered),
                (TASKATI_PINK, TASKATI_ORCHID, TASKATI_INDIGO),
            )
            items = []
            for idx, row in ordered.iterrows():
                reason = str(row["rejection_reason"])
                cnt = int(row["count"])
                share = float(row["share_pct"])
                items.append(
                    {
                        "label": reason,
                        "x": cnt,
                        "color": colors[idx],
                        "text": f"{cnt:,} ({share:.1f}%)",
                        "card": {
                            "icon": "alert",
                            "header": reason,
                            "badge": "Quarantined",
                            "badgeColor": "#E11D48",
                            "label": "Rejected Rows",
                            "value": f"{cnt:,}",
                            "unit": "rows",
                            "pill": f"{share:.1f}%",
                            "pillTone": "down",
                            "pillLabel": "of Rejections",
                            "rows": [
                                {"icon": "alert", "label": "Total Rejected", "value": f"{total_rejected:,}"},
                                {
                                    "symbol": "%",
                                    "label": "Share",
                                    "value": f"{share:.1f}%",
                                    "barPct": max(0.0, min(100.0, share)),
                                    "barColor": colors[idx],
                                },
                            ],
                        },
                    }
                )
            render_rich_chart(
                {
                    "type": "hbar",
                    "title": "Rejection Reasons Breakdown",
                    "subtitle": "Counts from the latest ETL quality report • Quarantined rows excluded from warehouse",
                    "items": items,
                },
                height=max(290, 100 + 36 * len(ordered)),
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




def dataframe_to_excel_csv_bytes(frame: pd.DataFrame) -> bytes:
    """Encode the exact Excel CSV served by the transaction download button."""
    excel_df = frame.copy()
    for col in ("net_revenue", "gross_profit"):
        if col in excel_df.columns:
            excel_df[col] = pd.to_numeric(excel_df[col], errors="coerce").round(2)
    excel_df = excel_df.rename(
        columns={
            "date": "Date",
            "order_id": "Order ID",
            "line_id": "Line ID",
            "customer_name": "Customer",
            "customer_segment": "Segment",
            "product_name": "Product",
            "category": "Category",
            "store_name": "Store",
            "store_city": "Store City",
            "quantity": "Qty",
            "net_revenue": "Net Revenue (MAD)",
            "gross_profit": "Gross Profit (MAD)",
        }
    )
    return (
        "sep=;\r\n" + excel_df.to_csv(index=False, sep=";", decimal=",")
    ).encode("utf-8-sig")

def render_transaction_explorer(
    df: pd.DataFrame | None,
    *,
    max_display_rows: int = DEFAULT_MAX_DISPLAY_ROWS,
) -> pd.DataFrame:
    """Render Section 3: searchable transaction detail table and CSV export."""
    if df is None:
        with st.container(border=True, key="atlas_card_dq_transactions_nodata"):
            st.info("Transaction data is currently unavailable. Check the warehouse connection.")
        return pd.DataFrame()

    with st.container(border=True, key="atlas_card_dq_transactions", gap="small"):
        st.markdown("**Transaction Detail Explorer**")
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

        excel_csv_bytes = dataframe_to_excel_csv_bytes(export_df)

        with export_col:
            st.download_button(
                label="Export CSV (Excel)",
                data=excel_csv_bytes,
                file_name=CSV_EXPORT_FILENAME,
                mime="text/csv",
                disabled=export_df.empty,
                width="stretch",
                icon=":material/download:",
                help="Download all matching filtered transactions formatted for Excel (separate columns, rounded decimals).",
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

        page_size = 10
        total_pages = max(1, (total_matching + page_size - 1) // page_size)
        page_key = "atlas_dq_tx_page"
        scope_key = "atlas_dq_tx_page_scope"
        current_scope = ((search_query or "").strip(), total_matching)
        if st.session_state.get(scope_key) != current_scope:
            st.session_state[scope_key] = current_scope
            st.session_state[page_key] = 1

        current_page = int(st.session_state.get(page_key, 1))
        current_page = min(max(current_page, 1), total_pages)
        st.session_state[page_key] = current_page

        start_idx = (current_page - 1) * page_size
        end_idx = min(start_idx + page_size, total_matching)
        display_df = export_df.iloc[start_idx:end_idx].copy()

        column_config: dict[str, Any] = {
            "date": st.column_config.DateColumn("DATE", format="YYYY-MM-DD", alignment="left"),
            "order_id": st.column_config.TextColumn("ORDER ID", alignment="center"),
            "line_id": st.column_config.TextColumn("LINE ID", alignment="center"),
            "customer_name": st.column_config.TextColumn("CUSTOMER", alignment="center"),
            "customer_segment": st.column_config.TextColumn("SEGMENT", alignment="center"),
            "product_name": st.column_config.TextColumn("PRODUCT", alignment="center"),
            "category": st.column_config.TextColumn("CATEGORY", alignment="center"),
            "store_name": st.column_config.TextColumn("STORE", alignment="center"),
            "store_city": st.column_config.TextColumn("STORE CITY", alignment="center"),
            "quantity": st.column_config.NumberColumn("QTY", format="%d", alignment="center"),
            "net_revenue": st.column_config.NumberColumn("NET REVENUE", format="%.2f MAD", alignment="center"),
            "gross_profit": st.column_config.NumberColumn("GROSS PROFIT", format="%.2f MAD", alignment="center"),
        }

        styled_tx: pd.DataFrame | object = display_df
        if not display_df.empty and "order_id" in display_df.columns:
            body_cols = [c for c in display_df.columns if c not in ("order_id", "date")]
            styler = display_df.style.set_properties(subset=["order_id"], **{"color": TASKATI_INDIGO})
            if body_cols:
                styler = styler.set_properties(subset=body_cols, **{"color": "#666666"})
            styled_tx = styler

        row_px = 44
        st.dataframe(
            styled_tx,
            width="stretch",
            height=42 + row_px * max(len(display_df), 1),
            row_height=row_px,
            hide_index=True,
            column_config=column_config,
        )

        with st.container(
            key="atlas_dq_tx_pagination",
            horizontal=True,
            wrap=False,
            horizontal_alignment="distribute",
            vertical_alignment="center",
            gap="small",
        ):
            st.caption(
                f"Showing **{start_idx + 1:,}–{end_idx:,}** of **{total_matching:,}** "
                f"matching transaction(s) ({total_available:,} after global filters)"
            )
            if total_pages > 1:
                if total_pages <= 5:
                    page_items: list[int | None] = list(range(1, total_pages + 1))
                elif current_page <= 3:
                    page_items = [1, 2, 3, None, total_pages]
                elif current_page >= total_pages - 2:
                    page_items = [1, None, total_pages - 2, total_pages - 1, total_pages]
                else:
                    page_items = [
                        1,
                        None,
                        current_page - 1,
                        current_page,
                        current_page + 1,
                        None,
                        total_pages,
                    ]

                with st.container(
                    key="atlas_dq_tx_page_controls",
                    horizontal=True,
                    wrap=False,
                    horizontal_alignment="right",
                    vertical_alignment="center",
                    gap="xxsmall",
                ):
                    st.button(
                        "Previous",
                        key="atlas_dq_tx_prev_btn",
                        type="tertiary",
                        icon=":material/chevron_left:",
                        icon_position="left",
                        disabled=current_page <= 1,
                        on_click=st.session_state.__setitem__,
                        args=(page_key, current_page - 1),
                    )
                    for idx, item in enumerate(page_items):
                        if item is None:
                            st.markdown(
                                "<span class='atlas-pagination-ellipsis'>&hellip;</span>",
                                unsafe_allow_html=True,
                            )
                        else:
                            is_active = item == current_page
                            st.button(
                                str(item),
                                key=f"atlas_dq_tx_page_btn_{idx}_{item}",
                                type="secondary" if is_active else "tertiary",
                                on_click=st.session_state.__setitem__,
                                args=(page_key, item),
                            )
                    st.button(
                        "Next",
                        key="atlas_dq_tx_next_btn",
                        type="tertiary",
                        icon=":material/chevron_right:",
                        icon_position="right",
                        disabled=current_page >= total_pages,
                        on_click=st.session_state.__setitem__,
                        args=(page_key, current_page + 1),
                    )

    del max_display_rows
    return export_df
