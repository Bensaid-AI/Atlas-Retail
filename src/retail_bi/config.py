from dataclasses import dataclass
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]


@dataclass
class Config:
    seed: int = 41
    clearance_product_ids: tuple[str, ...] = ("P001", "P002", "P003", "P004")

    num_products: int = 100
    num_customers: int = 1000
    num_stores: int = 8
    num_orders: int = 20000
    num_sales: int = 50000

    start_date: str = "2025-01-01"
    end_date: str = "2026-11-30"

    source_dir: Path = ROOT_DIR / "data/source"
    clean_dir: Path = ROOT_DIR / "data/source/clean"
    dirty_dir: Path = ROOT_DIR / "data/source/dirty"
    raw_dir: Path = ROOT_DIR / "data/raw"

    api_url: str = "http://localhost:8000/stores.json"


config = Config()
