"""CLI script for benchmarking Atlas Retail data processing.

Compares a baseline row-wise Python loop against a vectorized Pandas/NumPy
transformation on the same sales dataset (50,000 and 250,000 rows).
Measures median wall-clock runtime and peak traced memory over 3 runs.

Usage:
    python scripts/benchmark.py
"""

from __future__ import annotations

import json
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SALES = ROOT / "data/source/clean/sales.csv"
SOURCE_PRODUCTS = ROOT / "data/source/clean/products.xlsx"
OUTPUT = ROOT / "reports/benchmark_results.json"

SIZES = [50_000, 250_000]
REPEATS = 3


def make_dataset(n_rows: int, sales: pd.DataFrame) -> pd.DataFrame:
    """Build a dataset of exactly n_rows by repeating the clean sales sample."""
    if n_rows <= len(sales):
        return sales.head(n_rows).copy()
    full_repeats, remainder = divmod(n_rows, len(sales))
    frames = [sales] * full_repeats
    if remainder:
        frames.append(sales.head(remainder))
    combined = pd.concat(frames, ignore_index=True)
    # Unique line IDs so the workload matches a real fact table.
    combined["line_id"] = [f"L{i:07d}" for i in range(len(combined))]
    return combined


def baseline_transform(df: pd.DataFrame, products: pd.DataFrame) -> tuple[float, float, float]:
    """Naive row-wise Python loop (typical baseline implementation)."""
    cost_by_product = dict(zip(products["product_id"], products["unit_cost_mad"]))
    total_net = total_cost = total_profit = 0
    for row in df.itertuples(index=False):
        if row.status != "completed":
            continue
        qty = int(row.quantity)
        unit_cost = float(cost_by_product.get(row.product_id, 0.0))
        price_c = round(float(row.unit_price_mad) * 100)
        cost_c = round(unit_cost * 100)
        discount_bp = round(float(row.discount_rate) * 10_000)
        net = (qty * price_c * (10_000 - discount_bp) + 5_000) // 10_000
        cost = qty * cost_c
        profit = net - cost
        total_net += net
        total_cost += cost
        total_profit += profit
    return total_net / 100, total_cost / 100, total_profit / 100


def vectorized_transform(df: pd.DataFrame, products: pd.DataFrame) -> tuple[float, float, float]:
    """Vectorized Pandas/NumPy implementation of the same business rules."""
    mask = df["status"].to_numpy() == "completed"
    frame = df.loc[mask]
    cost_map = products.set_index("product_id")["unit_cost_mad"]
    qty = frame["quantity"].to_numpy(dtype=np.int64)
    price = frame["unit_price_mad"].to_numpy(dtype=np.float64)
    discount = frame["discount_rate"].to_numpy(dtype=np.float64)
    unit_cost = frame["product_id"].map(cost_map).to_numpy(dtype=np.float64)

    price_c = np.rint(price * 100).astype(np.int64)
    cost_c = np.rint(unit_cost * 100).astype(np.int64)
    discount_bp = np.rint(discount * 10_000).astype(np.int64)
    net = (qty * price_c * (10_000 - discount_bp) + 5_000) // 10_000
    cost = qty * cost_c
    profit = net - cost
    return int(net.sum()) / 100, int(cost.sum()) / 100, int(profit.sum()) / 100


def measure(func, df: pd.DataFrame, products: pd.DataFrame) -> dict:
    """Measure median runtime (s) and peak traced memory (MiB) over REPEATS runs."""
    times: list[float] = []
    peaks: list[int] = []
    result = None
    for _ in range(REPEATS):
        tracemalloc.start()
        start = time.perf_counter()
        result = func(df, products)
        elapsed = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        times.append(elapsed)
        peaks.append(peak)
    return {
        "runtime_seconds": round(statistics.median(times), 4),
        "runtime_runs_seconds": [round(t, 4) for t in times],
        "peak_memory_mib": round(max(peaks) / (1024 * 1024), 2),
        "result": [round(v, 2) for v in result],
    }


def main() -> None:
    if not SOURCE_SALES.exists() or not SOURCE_PRODUCTS.exists():
        sys.exit("Source data not found. Run scripts/generate_data.py first.")

    sales = pd.read_csv(SOURCE_SALES)
    products = pd.read_excel(SOURCE_PRODUCTS)

    results: dict = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "repeats": REPEATS,
            "metric": "median wall-clock runtime; peak memory via tracemalloc",
        },
        "workload": "Completed-line net_revenue, cost and gross_profit computation with product cost lookup (excludes I/O).",
        "cases": [],
    }

    for size in SIZES:
        dataset = make_dataset(size, sales)
        for method_name, func in (
            ("Baseline (row-wise Python loop)", baseline_transform),
            ("Vectorized (Pandas/NumPy)", vectorized_transform),
        ):
            metrics = measure(func, dataset, products)
            case = {"dataset_rows": size, "method": method_name, **metrics}
            results["cases"].append(case)
            print(
                f"{size:>7,} rows | {method_name:<32} | "
                f"{metrics['runtime_seconds']:7.4f} s | "
                f"{metrics['peak_memory_mib']:7.2f} MiB peak"
            )

    baseline_50 = next(c for c in results["cases"] if c["dataset_rows"] == 50_000 and c["method"].startswith("Baseline"))
    vector_50 = next(c for c in results["cases"] if c["dataset_rows"] == 50_000 and c["method"].startswith("Vectorized"))
    baseline_250 = next(c for c in results["cases"] if c["dataset_rows"] == 250_000 and c["method"].startswith("Baseline"))
    vector_250 = next(c for c in results["cases"] if c["dataset_rows"] == 250_000 and c["method"].startswith("Vectorized"))

    results["speedup"] = {
        "50k": round(baseline_50["runtime_seconds"] / vector_50["runtime_seconds"], 1),
        "250k": round(baseline_250["runtime_seconds"] / vector_250["runtime_seconds"], 1),
    }
    def close(a: list[float], b: list[float]) -> bool:
        return a == b

    results["results_match"] = close(
        results["cases"][0]["result"], results["cases"][1]["result"]
    ) and close(results["cases"][2]["result"], results["cases"][3]["result"])
    results["result_note"] = (
        "Exact totals: integer centimes, discounts in basis points, half-up line rounding; "
        "same arithmetic as retail_bi.transform. Memory is traced allocations, not process RSS."
    )
    if not results["results_match"]:
        raise AssertionError("Benchmark outputs differ; performance results are invalid")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSpeedup: {results['speedup']['50k']}x (50K), {results['speedup']['250k']}x (250K)")
    print(f"Results identical across methods: {results['results_match']}")
    print(f"Saved: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
