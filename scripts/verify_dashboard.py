"""Exercise the real Streamlit app and Excel-export payload against the active warehouse."""
from datetime import date
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from streamlit.testing.v1 import AppTest
from dashboard.components.data_quality import dataframe_to_excel_csv_bytes, select_transaction_columns
from retail_bi.analytics.kpis import calculate_all_kpis


def verify() -> dict:
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "dashboard/app.py"), default_timeout=30).run()
    assert not app.exception, [e.message for e in app.exception]
    all_rows = len(app.session_state["filtered_df"])
    app.multiselect(key="atlas_filter_store_cities").set_value(["Agadir"])
    app.multiselect(key="atlas_filter_categories").set_value(["Electronics"]).run()
    frame = app.session_state["filtered_df"]
    assert not frame.empty
    assert set(frame.store_city) == {"Agadir"} and set(frame.category) == {"Electronics"}
    kpis = calculate_all_kpis(frame)
    payload = dataframe_to_excel_csv_bytes(select_transaction_columns(frame))
    exported = pd.read_csv(io.BytesIO(payload), encoding="utf-8-sig", sep=";", decimal=",", skiprows=1)
    assert len(exported) == len(frame)
    assert round(exported["Net Revenue (MAD)"].sum(), 2) == round(kpis["net_revenue"], 2)
    assert round(exported["Gross Profit (MAD)"].sum(), 2) == round(kpis["gross_profit"], 2)
    assert exported["Order ID"].nunique() == kpis["order_count"]
    assert exported["Qty"].sum() == kpis["units_sold"]
    for page in ("product_performance", "store_performance", "customer_analytics", "data_quality"):
        app.switch_page(f"pages/{page}.py").run()
        assert not app.exception, [e.message for e in app.exception]
        assert len(app.session_state["filtered_df"]) == len(frame)
    app.date_input(key="atlas_filter_start_date").set_value(date(2026, 1, 1))
    app.date_input(key="atlas_filter_end_date").set_value(date(2026, 3, 31)).run()
    changed = app.session_state["filtered_df"]
    assert 0 < len(changed) < len(frame)
    changed_kpis = calculate_all_kpis(changed)
    app.date_input(key="atlas_filter_start_date").set_value(date(2027, 1, 1))
    app.date_input(key="atlas_filter_end_date").set_value(date(2027, 1, 31)).run()
    assert app.session_state["filtered_df"].empty
    for page in ("executive_overview", "product_performance", "store_performance", "customer_analytics", "data_quality"):
        app.switch_page(f"pages/{page}.py").run()
        assert not app.exception, [e.message for e in app.exception]
    app.button(key="atlas_reset_filters_btn").click().run()
    assert len(app.session_state["filtered_df"]) == all_rows
    return {"status": "passed", "pages": 5, "agadir_electronics_rows": len(frame),
            "kpis": kpis, "date_changed_rows": len(changed), "date_changed_kpis": changed_kpis,
            "empty_pages": 5, "reset_rows": all_rows, "excel_payload_reconciles": True}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
