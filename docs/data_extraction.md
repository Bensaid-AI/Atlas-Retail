# Atlas Retail — Data Generation and Extraction

## Objective

Generate reproducible synthetic retail data and extract it from four heterogeneous sources into raw Parquet snapshots.

## Dataset configuration

| Parameter | Value |
|---|---|
| Random seed | 41 |
| Clearance scenario | P001, P002, P003, P004 priced at 98% of cost before discounts |
| Clean sales lines | 50,000 |
| Dirty sales lines | 50,150 |
| Orders | 20,000 |
| Products | 100 |
| Customers | 1,000 |
| Stores | 8 |
| Start date | 2025-01-01 |
| End date | 2026-11-30 |
| Currency | MAD |

## Data sources

- CSV: sales transactions.
- Excel: product information.
- SQLite: customer information.
- REST API: store information.

## Generation strategy

Data is generated using Python with a fixed random seed.

Stores, products and customers are generated before sales to ensure valid references.

Sales generation includes seasonal variation, category-specific demand, discounts and cancelled orders.

A separate dirty dataset contains intentional anomalies. The original clean dataset is preserved.

## Injected anomalies

| Anomaly | Injection count |
|---|---:|
| Missing dates | 50 |
| Invalid quantities | 50 |
| Unknown products | 50 |
| Unknown customers | 50 |
| Unknown stores | 50 |
| Invalid discounts | 50 |
| Conflicting IDs | 50 |
| Exact duplicates | 100 |
| Total | 450 |

Injection counts are not necessarily equal to rejected row counts.

## Execution

Generate the source data:

```bash
python scripts/generate_data.py
```

Start the local API in a separate terminal:

```bash
python scripts/serve_api.py
```

Run extraction:

```bash
python scripts/run_extraction.py
```

Execute extraction tests:

```bash
python -m pytest tests/test_extract.py -v
```

The API must be running during extraction and integration tests.

## Extraction architecture

An abstract Extractor class defines a common interface.

Four concrete classes implement this interface:

- CSVExtractor
- ExcelExtractor
- SQLiteExtractor
- HTTPExtractor

Each extractor returns a Pandas DataFrame.

The extract_all() function combines the four extractors, checks required columns and saves timestamped Parquet snapshots with extraction metadata.

## Output

Each successful extraction produces:

- sales.parquet
- products.parquet
- customers.parquet
- stores.parquet
- metadata.json

The files are stored inside a unique run directory under data/raw/.

Directories ending in _pending represent incomplete extractions and must not be used.

## Python concepts used

- Object-oriented programming
- Abstraction and inheritance
- Polymorphism
- Dataclasses
- Type hints
- Dictionaries and lists
- Generators
- Custom exceptions
- Context managers
- Decorators

## Limitations

The dataset uses simplified synthetic purchasing behavior.

The complete extraction currently loads each source into memory. A separate chunked CSV generator is available for larger datasets.

The local HTTP server is intended for academic use only.

Failed extractions may leave incomplete directories marked with the _pending suffix.
