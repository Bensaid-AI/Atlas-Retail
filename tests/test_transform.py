import pandas as pd
import pytest

from retail_bi.transform import transform
from retail_bi.validate import (QualityGateError, ValidationError, enforce_quality_gate,
                                quality_checks, save_quality_report)


def make_inputs():
    line = dict(line_id="L1", order_id="O1", order_date="2025-03-01", product_id="P1",
                customer_id="C1", store_id="S1", quantity=3, unit_price_mad=10.0,
                discount_rate=0.1, status="completed")
    sales = pd.DataFrame([
        line,
        line,                                                  # doublon exact
        {**line, "line_id": "L2", "order_id": "O2", "quantity": -1},
        {**line, "line_id": "L3", "order_id": "O3", "status": "cancelled"},
        {**line, "line_id": "L4", "order_id": "O4"},           # conflit
        {**line, "line_id": "L4", "order_id": "O4", "quantity": 5},
    ])
    products = pd.DataFrame([{"product_id": "P1", "product_name": "Desk",
                              "category": "furniture ", "unit_cost_mad": 6.0}])
    customers = pd.DataFrame([{"customer_id": "C1", "customer_name": "Customer 1",
                               "segment": "VIP", "city": "Agadir"}])
    stores = pd.DataFrame([{"store_id": "S1", "store_name": "Atlas 1",
                            "city": "Agadir", "region": "Souss-Massa"}])
    return sales, products, customers, stores


def test_counts_are_exclusive():
    report = transform(*make_inputs()).report
    assert (report["accepted"], report["cancelled"],
            report["duplicates_removed"], report["rejected"]) == (1, 1, 1, 3)


def test_amounts():
    row = transform(*make_inputs()).fact_sales.iloc[0]
    assert (row.net_revenue, row.cost, row.gross_profit) == (27.0, 18.0, 9.0)


def test_missing_column_stops():
    sales, products, customers, stores = make_inputs()
    with pytest.raises(ValidationError):
        transform(sales.drop(columns="status"), products, customers, stores)


def test_high_rejection_rate_blocks_publication():
    sales, products, customers, stores = make_inputs()
    result = transform(sales, products, customers, stores)
    checks = quality_checks(result.fact_sales, result.report, products, customers, stores)
    assert not checks["taux_de_rejet_acceptable"]
    assert checks["coherence_financiere"]


def test_gate_blocks_on_failed_check():
    with pytest.raises(QualityGateError):
        enforce_quality_gate({"a": True, "b": False})
    enforce_quality_gate({"a": True})  # ne lève rien


def test_report_is_saved(tmp_path):
    import json
    path = save_quality_report({"raw": 1}, tmp_path / "sub" / "report.json")
    assert json.loads(path.read_text(encoding="utf-8")) == {"raw": 1}


def test_column_names_are_normalized():
    from retail_bi.transform import clean_name
    assert clean_name(" Unit Price-MAD ") == "unit_price_mad"
    assert clean_name("Catégorie") == "categorie"


def test_fact_has_exact_columns_and_passes_all_checks():
    from retail_bi.validate import FACT_COLUMNS
    sales, products, customers, stores = make_inputs()
    result = transform(sales, products, customers, stores)
    assert list(result.fact_sales.columns) == FACT_COLUMNS
    checks = quality_checks(result.fact_sales, result.report, products, customers, stores)
    assert {k for k, v in checks.items() if not v} == {"taux_de_rejet_acceptable"}
    assert checks["cout_unitaire_conserve"] and checks["types_explicites"]
