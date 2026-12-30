from abc import ABC, abstractmethod

import pandas as pd
from pathlib import Path
from typing import Iterator
import sqlite3
from contextlib import closing
import requests
import time
import json
from datetime import datetime, timezone
from retail_bi.utils import timer

from retail_bi.config import Config, config

from retail_bi.exceptions import ExtractionError


class Extractor(ABC):

    @abstractmethod
    def extract(self) -> pd.DataFrame:
        pass


class CSVExtractor(Extractor):


    def __init__(self, path: Path):
        self.path = path

    def extract(self) -> pd.DataFrame:
        try:
            return pd.read_csv(self.path)

        except (OSError, ValueError) as error:
            raise ExtractionError(
                f"Cannot read CSV: {self.path}"
            ) from error

    def extract_chunks(
        self, chunk_size: int = 10000
    ) -> Iterator[pd.DataFrame]:

        try:
            with pd.read_csv(
                self.path, chunksize=chunk_size
            ) as reader:
                for chunk in reader:
                    yield chunk

        except (OSError, ValueError) as error:
            raise ExtractionError(
                f"Cannot read CSV: {self.path}"
            ) from error


class ExcelExtractor(Extractor):

    def __init__(self, path: Path):
        self.path = path

    def extract(self) -> pd.DataFrame:
        try:
            return pd.read_excel(self.path)

        except (OSError, ValueError) as error:
            raise ExtractionError(
                f"Cannot read Excel: {self.path}"
            ) from error


class SQLiteExtractor(Extractor):

    def __init__(self, path: Path):
        self.path = path

    def extract(self) -> pd.DataFrame:
        try:
            if not self.path.exists():
                raise FileNotFoundError(self.path)

            with closing(sqlite3.connect(self.path)) as connection:
                return pd.read_sql("SELECT * FROM customers", connection)

        except (OSError, sqlite3.Error, pd.errors.DatabaseError) as error:
            raise ExtractionError(
                f"Cannot read SQLite: {self.path}"
            ) from error


class HTTPExtractor(Extractor):

    def __init__(self, url: str):
        self.url = url

    def extract(self) -> pd.DataFrame:

        for attempt in range(3):
            try:
                response = requests.get(self.url, timeout=10)
                response.raise_for_status()

                return pd.DataFrame(response.json())

            except (requests.ConnectionError, requests.Timeout) as error:
                if attempt == 2:
                    raise ExtractionError(
                        f"Cannot connect to API: {self.url}"
                    ) from error

                time.sleep(2)

            except (requests.RequestException, ValueError) as error:
                raise ExtractionError(
                    f"Cannot read API: {self.url}"
                ) from error


def check_columns(
    df: pd.DataFrame, source: str
) -> None:

    required_columns = {
        "sales": [
            "line_id", "order_id", "order_date",
            "product_id", "customer_id", "store_id",
            "quantity", "unit_price_mad",
            "discount_rate", "status"
        ],
        "products": [
            "product_id", "product_name",
            "category", "unit_cost_mad"
        ],
        "customers": [
            "customer_id", "customer_name",
            "segment", "city"
        ],
        "stores": [
            "store_id", "store_name",
            "city", "region"
        ]
    }

    missing = set(required_columns[source]) - set(df.columns)

    if missing:
        raise ExtractionError(
            f"{source}: Missing columns {missing}"
        )

@timer
def extract_all(settings: Config | None = None) -> Path:
    settings = settings or config
    timestamp = datetime.now(timezone.utc)

    run_id = timestamp.strftime("%Y%m%d_%H%M%S_%f")

    raw_folder = settings.raw_dir / f"{run_id}_pending"

    raw_folder.mkdir(parents=True, exist_ok=False)

    extractors = {
        "sales": CSVExtractor(settings.dirty_dir / "sales.csv"),
        "products": ExcelExtractor(settings.clean_dir / "products.xlsx"),
        "customers": SQLiteExtractor(
            settings.clean_dir / "customers.sqlite"
        ),
        "stores": HTTPExtractor(settings.api_url)
    }

    metadata = []

    for name, extractor in extractors.items():

        df = extractor.extract()
        check_columns(df, name)

        df.to_parquet(
            raw_folder / f"{name}.parquet",
            index=False
        )

        metadata.append({
            "source_name": name,
            "run_id": run_id,
            "extraction_timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "row_count": len(df)
        })

        print(f"{name}: {len(df)} rows extracted.")

    with open(
        raw_folder / "metadata.json", "w", encoding="utf-8"
    ) as file:
        json.dump(metadata, file, indent=4)

    final_folder = settings.raw_dir / run_id

    raw_folder.rename(final_folder)

    print(f"Extraction completed: {final_folder}")

    return final_folder
