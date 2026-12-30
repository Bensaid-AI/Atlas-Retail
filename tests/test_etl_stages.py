import json

import pandas as pd
import pytest

from retail_bi.pipeline import create_context, transform_stage, validate_stage, load_stage
from retail_bi.validate import QualityGateError
from test_transform import make_inputs


def test_full_stages_and_failed_validation_preserve_snapshot(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "metadata.json").write_text("[]")
    sales, products, customers, stores = make_inputs()
    tables = dict(sales=sales.iloc[:1], products=products, customers=customers, stores=stores)
    for name, frame in tables.items():
        frame.to_parquet(raw / f"{name}.parquet")
    ctx = create_context(tmp_path)
    result, tables = transform_stage(ctx, raw)
    processed = validate_stage(ctx, raw, result, tables)
    first = load_stage(ctx, processed)
    pointer = (tmp_path / "warehouse/current.json").read_bytes()
    assert json.loads(open(first.quality_report_path).read())["published"]
    sales.to_parquet(raw / "sales.parquet")
    bad = create_context(tmp_path)
    result, tables = transform_stage(bad, raw)
    with pytest.raises(QualityGateError):
        validate_stage(bad, raw, result, tables)
    assert (tmp_path / "warehouse/current.json").read_bytes() == pointer
    assert not json.loads((bad.rejected / "quality_report.json").read_text())["published"]
