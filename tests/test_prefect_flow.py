"""Real Prefect execution against isolated sources, HTTP endpoint and warehouse."""
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
import sqlite3
from threading import Thread

from prefect.testing.utilities import prefect_test_harness

from retail_bi.orchestration import retail_flow
from test_transform import make_inputs


def test_prefect_success_rerun_and_controlled_failure(tmp_path):
    source = tmp_path / "source"
    clean, dirty = source / "clean", source / "dirty"
    clean.mkdir(parents=True)
    dirty.mkdir()
    sales, products, customers, stores = make_inputs()
    sales.iloc[:1].to_csv(dirty / "sales.csv", index=False)
    products.to_excel(clean / "products.xlsx", index=False)
    with sqlite3.connect(clean / "customers.sqlite") as con:
        customers.to_sql("customers", con, index=False)
    stores.to_json(clean / "stores.json", orient="records")
    server = HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(clean)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    kwargs = dict(root=str(tmp_path / "output"), source=str(source),
                  api_url=f"http://127.0.0.1:{server.server_port}/stores.json")
    try:
        with prefect_test_harness(server_startup_timeout=60):
            first = retail_flow(**kwargs)
            second = retail_flow(**kwargs)
            assert first["table_counts"] == second["table_counts"]
            assert first["total_net_revenue"] == second["total_net_revenue"] == 27.0
            pointer = tmp_path / "output/warehouse/current.json"
            before = pointer.read_bytes()
            sales.to_csv(dirty / "sales.csv", index=False)
            failure = retail_flow(**kwargs, return_state=True)
            assert failure.is_failed()
            assert pointer.read_bytes() == before
            report = json.loads((tmp_path / "output/data/rejected/quality_report.json").read_text())
            assert report["error_type"] == "QualityGateError"
            assert report["published"] is False
            logs = list((tmp_path / "output/logs").glob("*.jsonl"))
            assert len(logs) == 3
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
