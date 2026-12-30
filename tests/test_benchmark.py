"""Financial equivalence must hold before comparing performance."""
import pandas as pd

from scripts.benchmark import baseline_transform, vectorized_transform


def test_half_cent_rounds_up_and_cancelled_is_excluded():
    sales = pd.DataFrame({
        "product_id": ["P1", "P1"], "quantity": [1, 100],
        "unit_price_mad": [0.05, 99.99], "discount_rate": [0.1, 0.0],
        "status": ["completed", "cancelled"],
    })
    products = pd.DataFrame({"product_id": ["P1"], "unit_cost_mad": [0.02]})
    assert baseline_transform(sales, products) == (0.05, 0.02, 0.03)
    assert vectorized_transform(sales, products) == (0.05, 0.02, 0.03)
