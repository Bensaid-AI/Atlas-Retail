# Atlas Retail BI

An academic Business Intelligence (BI) platform built in Python for ingesting heterogeneous retail data sources, enforcing data quality, building an analytical warehouse, computing KPIs, and serving interactive dashboards and orchestrated pipelines.

## Academic Context

This repository is an academic capstone project for the **Advanced Python Programming** module of a Master's programme.

## Current Project Status

> **Initialization phase only:** Only the project repository structure, package configuration, virtual environment setup, and dependency management are in place. No ETL pipelines, data models, analytics, dashboards, or orchestration workflows have been implemented yet.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.11 / 3.12 | Core programming language |
| Pandas | Data manipulation |
| NumPy | Numerical and vectorized operations |
| PyArrow | Parquet file support |
| DuckDB | Analytical data warehouse |
| Streamlit | Interactive dashboard |
| Plotly | Data visualization |
| Requests | HTTP API extraction |
| Prefect | Pipeline orchestration |
| Pytest | Automated testing |
| OpenPyXL | Excel file support |
| SQLite3 | Embedded source database (Python standard library) |
| Git | Version control |

## Repository Structure

```text
Atlas-Retail/
├── data/
│   ├── source/
│   │   ├── clean/
│   │   └── dirty/
│   ├── raw/
│   ├── processed/
│   └── rejected/
├── src/
│   └── retail_bi/
│       ├── __init__.py
│       ├── config.py
│       ├── models.py
│       ├── exceptions.py
│       ├── extract.py
│       ├── transform.py
│       ├── validate.py
│       ├── load.py
│       ├── kpis.py
│       ├── analytics.py
│       ├── pipeline.py
│       ├── orchestration.py
│       └── utils.py
├── dashboard/
│   ├── app.py
│   ├── views/
│   └── components/
├── scripts/
│   ├── generate_data.py
│   ├── serve_api.py
│   ├── run_etl.py
│   └── benchmark.py
├── tests/
│   └── fixtures/
├── warehouse/
├── logs/
├── reports/
├── docs/
├── .gitignore
├── .env.example
├── pyproject.toml
├── requirements.txt
└── README.md
```

## Prerequisites

- **Python 3.11 or 3.12** (64-bit)
- **Git**

## Environment Setup

### 1. Create a Virtual Environment

**Windows (PowerShell or Command Prompt):**

```powershell
py -3.12 -m venv .venv
```

*(If using Python 3.11 instead, run `py -3.11 -m venv .venv`.)*

**Linux / macOS:**

```bash
python3.12 -m venv .venv
```

*(Or `python3.11 -m venv .venv`.)*

### 2. Activate the Virtual Environment

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**

```cmd
.venv\Scripts\activate.bat
```

**Linux / macOS (bash/zsh):**

```bash
source .venv/bin/activate
```

### 3. Upgrade `pip` and Install Dependencies

With the virtual environment activated:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Install the Local Package in Editable Mode

```bash
python -m pip install -e .
```

## Environment Verification

With the virtual environment activated, run the following checks:

```bash
python --version
python -m pip check
python -c "import pandas, numpy, pyarrow, duckdb, streamlit, plotly, requests, prefect, pytest, openpyxl, sqlite3, retail_bi; print('All imports succeeded')"
streamlit --version
prefect version
pytest
```

*(During the initialization phase, `pytest` is expected to collect 0 items because no tests have been added yet.)*
