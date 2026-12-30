from dataclasses import replace
import pandas as pd
from scripts import generate_data as generator


def test_generation_is_repeatable_and_includes_loss_products(tmp_path, monkeypatch):
    cfg = replace(generator.config, source_dir=tmp_path, clean_dir=tmp_path / "clean",
                  dirty_dir=tmp_path / "dirty")
    monkeypatch.setattr(generator, "config", cfg)
    generator.generate_stores()
    generator.generate_products()
    generator.generate_customers()
    generator.generate_sales()
    path = cfg.clean_dir / "sales.csv"
    first = path.read_bytes()
    generator.generate_sales()
    assert path.read_bytes() == first
    sales = pd.read_csv(path)
    products = pd.read_excel(cfg.clean_dir / "products.xlsx")
    selected = sales[sales.status.eq("completed") & sales.product_id.isin(cfg.clearance_product_ids)]
    selected = selected.merge(products, on="product_id", validate="many_to_one")
    assert set(selected.product_id) == set(cfg.clearance_product_ids)
    assert (selected.unit_price_mad < selected.unit_cost_mad).all()
    assert len(sales) == 50000 and sales.order_id.nunique() == 20000
