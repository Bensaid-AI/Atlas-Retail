"""Unit tests for the Data Quality & Detail dashboard helpers."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.components.data_quality import (  # noqa: E402
    DEFAULT_SEARCH_COLUMNS,
    build_quality_checks_table,
    build_rejection_reasons_df,
    build_rejection_reasons_figure,
    compute_record_reconciliation,
    dataframe_to_csv_bytes,
    determine_etl_status,
    filter_transactions_by_search,
    format_iso_timestamp,
    load_json_report,
    select_transaction_columns,
)


def _sample_report(*, published: bool = True, checks: dict | None = None) -> dict:
    return {
        "run_id": "20261219_143904_044230",
        "raw": 500,
        "accepted": 470,
        "cancelled": 20,
        "duplicates_removed": 4,
        "rejected": 6,
        "rejection_reasons": {
            "date_invalide": 4,
            "quantite_invalide": 2,
        },
        "checks": (
            checks
            if checks is not None
            else {
                "colonnes_fait_completes": True,
                "reconciliation_lignes": True,
                "taux_de_rejet_acceptable": True,
                "faits_non_vides": True,
            }
        ),
        "published": published,
        "timestamp": "2026-12-19T14:53:10.800138+00:00",
    }


def test_load_json_report_success(tmp_path: Path) -> None:
    report_path = tmp_path / "quality_report.json"
    expected = _sample_report()
    report_path.write_text(json.dumps(expected), encoding="utf-8")

    data, error = load_json_report(report_path)
    assert error is None
    assert data == expected


def test_load_json_report_missing_file(tmp_path: Path) -> None:
    data, error = load_json_report(tmp_path / "does_not_exist.json")
    assert data is None
    assert error is not None
    assert "not found" in error.lower()


def test_load_json_report_malformed_json(tmp_path: Path) -> None:
    report_path = tmp_path / "bad.json"
    report_path.write_text("{not valid json", encoding="utf-8")

    data, error = load_json_report(report_path)
    assert data is None
    assert error is not None
    assert "malformed json" in error.lower()


def test_load_json_report_non_object_json(tmp_path: Path) -> None:
    report_path = tmp_path / "list.json"
    report_path.write_text("[1, 2, 3]", encoding="utf-8")

    data, error = load_json_report(report_path)
    assert data is None
    assert error is not None
    assert "object" in error.lower()


def test_determine_etl_status_pass() -> None:
    status, reason = determine_etl_status(_sample_report(published=True))
    assert status == "PASS"
    assert "4" in reason


def test_determine_etl_status_fail_when_unpublished() -> None:
    status, reason = determine_etl_status(_sample_report(published=False))
    assert status == "FAIL"
    assert "not published" in reason.lower()


def test_determine_etl_status_fail_when_check_fails() -> None:
    report = _sample_report(
        published=True,
        checks={"check_a": True, "check_b": False},
    )
    status, reason = determine_etl_status(report)
    assert status == "FAIL"
    assert "check_b" in reason


def test_determine_etl_status_unknown_when_insufficient() -> None:
    assert determine_etl_status(None)[0] == "UNKNOWN"
    assert determine_etl_status({})[0] == "UNKNOWN"
    assert determine_etl_status({"published": True})[0] == "UNKNOWN"
    assert determine_etl_status({"published": True, "checks": {}})[0] == "UNKNOWN"
    assert determine_etl_status({"published": "yes", "checks": {"a": True}})[0] == "UNKNOWN"
    assert determine_etl_status({"published": True, "checks": {"a": "ok"}})[0] == "UNKNOWN"


def test_compute_record_reconciliation_balanced_and_mismatch() -> None:
    balanced = compute_record_reconciliation(_sample_report(), warehouse_fact_count=470)
    assert balanced["accounted_total"] == 500
    assert balanced["reconciled"] is True
    assert balanced["reject_rate_pct"] == pytest.approx(1.2)
    assert balanced["warehouse_match"] is True

    mismatched_wh = compute_record_reconciliation(_sample_report(), warehouse_fact_count=469)
    assert mismatched_wh["warehouse_match"] is False

    bad_report = _sample_report()
    bad_report["raw"] = 505
    unbalanced = compute_record_reconciliation(bad_report)
    assert unbalanced["reconciled"] is False

    missing = compute_record_reconciliation(None)
    assert missing["raw"] is None
    assert missing["reconciled"] is None


def test_quality_checks_and_rejection_reasons_builders() -> None:
    report = _sample_report(
        published=False,
        checks={
            "reconciliation_lignes": True,
            "taux_de_rejet_acceptable": False,
            "faits_non_vides": True,
        },
    )
    checks_df = build_quality_checks_table(report)
    assert list(checks_df["check_name"]) == [
        "reconciliation_lignes",
        "taux_de_rejet_acceptable",
        "faits_non_vides",
    ]
    assert list(checks_df["status"]) == ["PASS", "FAIL", "PASS"]
    assert "500 accounted vs 500 raw" in checks_df.iloc[0]["detail"]
    assert "1.20%" in checks_df.iloc[1]["detail"]
    assert "470 accepted" in checks_df.iloc[2]["detail"]

    reasons_df = build_rejection_reasons_df(report)
    assert list(reasons_df["rejection_reason"]) == ["date_invalide", "quantite_invalide"]
    assert list(reasons_df["count"]) == [4, 2]
    assert reasons_df["share_pct"].sum() == pytest.approx(100.0)

    fig = build_rejection_reasons_figure(reasons_df)
    assert len(fig.data) == 1
    assert fig.layout.yaxis.categoryarray[-1] == "date_invalide"


@pytest.mark.parametrize(
    ("query", "expected_lines"),
    [
        ("L1", ["L1"]),
        ("O4", ["L5", "L6"]),
        ("C2", ["L3"]),
        ("amina benali", ["L1", "L2", "L4"]),
        ("P3", ["L3", "L6"]),
        ("usb cable", ["L2"]),
        ("atlas agadir", ["L3"]),
        ("rabat", ["L5", "L6"]),
        ("accessories", ["L2"]),
        ("premium", ["L5", "L6"]),
    ],
)
def test_filter_transactions_by_search_all_fields_case_insensitive(
    analytics_df: pd.DataFrame,
    query: str,
    expected_lines: list[str],
) -> None:
    result = filter_transactions_by_search(analytics_df, query)
    assert list(result["line_id"]) == expected_lines


def test_filter_transactions_by_search_null_safe_and_literal(analytics_df: pd.DataFrame) -> None:
    df = analytics_df.copy()
    df.loc[df.index[0], "customer_name"] = None
    df.loc[df.index[1], "product_name"] = "Cable (USB-C)+Pro"

    assert list(filter_transactions_by_search(df, "amina")["line_id"]) == ["L2", "L4"]
    assert list(filter_transactions_by_search(df, "(usb-c)+")["line_id"]) == ["L2"]


def test_filter_transactions_by_search_empty_no_match_and_non_mutating(
    analytics_df: pd.DataFrame,
) -> None:
    snapshot = analytics_df.copy(deep=True)

    empty_query = filter_transactions_by_search(analytics_df, "   ")
    assert len(empty_query) == len(analytics_df)
    assert list(empty_query["line_id"]) == list(analytics_df["line_id"])

    none_query = filter_transactions_by_search(analytics_df, None)
    assert len(none_query) == len(analytics_df)

    no_match = filter_transactions_by_search(analytics_df, "nonexistent-xyz-999")
    assert no_match.empty
    assert list(no_match.columns) == list(analytics_df.columns)

    # Confirm original DataFrame was never mutated
    pd.testing.assert_frame_equal(analytics_df, snapshot)

    # Missing search columns handled safely
    partial = analytics_df[["quantity", "net_revenue"]].copy()
    assert filter_transactions_by_search(partial, "L1").empty
    assert len(filter_transactions_by_search(partial, "")) == len(partial)
    assert filter_transactions_by_search(None, "abc").empty

    assert set(DEFAULT_SEARCH_COLUMNS).issubset(analytics_df.columns)


def test_csv_export_round_trip_and_column_order(analytics_df: pd.DataFrame) -> None:
    display_df = select_transaction_columns(analytics_df)
    csv_bytes = dataframe_to_csv_bytes(display_df)

    assert csv_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8-SIG BOM for Excel
    round_trip = pd.read_csv(io.BytesIO(csv_bytes))

    assert list(round_trip.columns) == list(display_df.columns)
    assert len(round_trip) == len(display_df)
    assert list(round_trip["line_id"]) == list(display_df["line_id"])
    assert round_trip["net_revenue"].sum() == pytest.approx(display_df["net_revenue"].sum())
    assert round_trip["gross_profit"].sum() == pytest.approx(display_df["gross_profit"].sum())


def test_csv_export_empty_dataframe(empty_analytics_df: pd.DataFrame) -> None:
    display_df = select_transaction_columns(empty_analytics_df)
    csv_bytes = dataframe_to_csv_bytes(display_df)

    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    round_trip = pd.read_csv(io.BytesIO(csv_bytes))
    assert round_trip.empty
    assert list(round_trip.columns) == list(display_df.columns)


def test_format_iso_timestamp() -> None:
    assert format_iso_timestamp("2026-12-19T14:54:57.611381+00:00") == "2026-12-19 14:54 UTC"
    assert format_iso_timestamp("2026-12-19T14:54:57Z") == "2026-12-19 14:54 UTC"
    assert format_iso_timestamp(None) == "Unavailable"
    assert format_iso_timestamp("") == "Unavailable"
