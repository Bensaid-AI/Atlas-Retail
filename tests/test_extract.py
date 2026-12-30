import pandas as pd
import pytest

from retail_bi.config import config
from retail_bi.extract import (
    CSVExtractor,
    ExcelExtractor,
    SQLiteExtractor,
    HTTPExtractor,
    check_columns
)
from retail_bi.exceptions import ExtractionError


def test_csv():
    extractor = CSVExtractor(config.dirty_dir / "sales.csv")

    df = extractor.extract()

    assert len(df) == 50150
    assert len(df.columns) == 10


def test_csv_chunks():
    extractor = CSVExtractor(config.dirty_dir / "sales.csv")

    total = sum(
        len(chunk)
        for chunk in extractor.extract_chunks()
    )

    assert total == 50150


def test_excel():
    extractor = ExcelExtractor(config.clean_dir / "products.xlsx")

    df = extractor.extract()

    assert len(df) == 100
    assert df["product_id"].is_unique


def test_sqlite():
    extractor = SQLiteExtractor(
        config.clean_dir / "customers.sqlite"
    )

    df = extractor.extract()

    assert len(df) == 1000
    assert df["customer_id"].is_unique


def test_http():
    from functools import partial
    from http.server import HTTPServer, SimpleHTTPRequestHandler
    from threading import Thread
    server = HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler,
                                               directory=str(config.clean_dir)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        df = HTTPExtractor(f"http://127.0.0.1:{server.server_port}/stores.json").extract()
        assert len(df) == 8
        assert df["store_id"].is_unique
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_missing_file():
    extractor = CSVExtractor(
        config.clean_dir / "nonexistent.csv"
    )

    with pytest.raises(ExtractionError):
        extractor.extract()


def test_missing_columns():
    df = pd.DataFrame({"line_id": ["L001"]})

    with pytest.raises(ExtractionError):
        check_columns(df, "sales")
