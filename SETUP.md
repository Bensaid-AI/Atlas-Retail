# Atlas Retail setup (Windows)

Run these commands from the project root in **Command Prompt (CMD)**.
Use a separate terminal for each long-running service. No paid service or Prefect
Cloud account is needed.

## 1. Install

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip install -e .
python -m pip check
python --version
```

Python 3.11 is also supported (`py -3.11`). If the launcher reports no installed
Python, install Python 3.11/3.12 first. A virtual environment copied from another
machine may reference a missing interpreter; recreate it with a valid interpreter.
In PowerShell activate with `.\.venv\Scripts\Activate.ps1`, or invoke
`.\.venv\Scripts\python.exe` directly without activation.

## 2. Generate sources (fresh checkout)

```cmd
python scripts/generate_data.py
```

This writes `data/source/clean/` and `data/source/dirty/` using seed 41.
It replaces generated source files; do not rerun it on evidence you need to preserve.
New generation includes four designated clearance products sold below cost.
To preserve existing sources, generate separately with
`python scripts/generate_data.py --output tmp\new-source`, then use
`run_etl.py --root tmp\new-run --source tmp\new-source`. The stores JSON and
product dimensions are unchanged for the same seed; for other seeds serve the
matching clean directory with Python's HTTP server and pass `--api-url`.
`--legacy-pricing` reproduces the original sources without clearance products.
Expect 50,000 clean and 50,150 dirty sales lines, 20,000 orders, 100 products,
1,000 customers and 8 stores. The anomaly manifest is under `data/source/dirty/`.

## 3. Start the source API (terminal A)

```cmd
.venv\Scripts\activate.bat
python scripts/serve_api.py
```

Keep it running. Endpoint: http://127.0.0.1:8000/stores.json

## 4. Start the local Prefect server (terminal B)

```cmd
.venv\Scripts\activate.bat
set PREFECT_HOME=%CD%\.prefect
set PREFECT_SERVER_ANALYTICS_ENABLED=false
python -m prefect server start --host 127.0.0.1 --port 4200
```

Keep it running. UI: http://127.0.0.1:4200

## 5. Run a full refresh (terminal C)

```cmd
.venv\Scripts\activate.bat
set PREFECT_HOME=%CD%\.prefect
set PREFECT_SERVER_ANALYTICS_ENABLED=false
set PREFECT_API_URL=http://127.0.0.1:4200/api
python scripts/run_etl.py
python scripts/run_analytics.py
```

The four Prefect tasks run in order. Inspect the Prefect UI and `logs/*.jsonl`.
Successful outputs:

- `data/raw/<extraction_id>/`: immutable sources + extraction metadata.
- `data/processed/<run_id>/`: cleaned tables and quality report.
- `data/rejected/<run_id>/`: rejected/duplicate lines and quality report.
- `data/rejected/quality_report.json`: latest attempt status (including failures).
- `warehouse/atlas_retail_<run_id>.duckdb`: immutable validated snapshot.
- `warehouse/current.json`: atomic pointer, totals and published quality-report path.

Existing flat processed files are retained for backward compatibility; new full
refreshes use per-run directories. Read the active manifest rather than choosing a
processed directory by modification time. Run IDs already used for warehouse
snapshots are rejected instead of overwriting evidence.

To verify using existing sources without publishing to the main warehouse:

```cmd
python scripts/run_etl.py --root tmp\etl-check --source data\source
```

`--source` points to a folder containing `clean/` and `dirty/`; `--api-url` overrides
the stores endpoint. All outputs and logs go under `--root`.

For individual stages, `python scripts/run_extraction.py` extracts only.
`python scripts/run_transform.py` transforms/validates the latest complete raw
snapshot and prints its new processed directory; it does not publish a warehouse.
Prefer `run_etl.py` for the complete coordinated refresh.

## 6. Tests and benchmark (terminal C)

```cmd
python -m pytest -q
python scripts/benchmark.py
```

The extraction tests need generated source files, but start their own HTTP server.
The Prefect integration test starts a temporary local server/database and uses
isolated fixtures; it does not damage the main warehouse. If the OS temporary
folder is inaccessible, use a new directory with `--basetemp=tmp\pytest-check`.
Create its parent first with `if not exist tmp mkdir tmp`.
Never point `--basetemp` at a directory containing valuable files: pytest clears it.

The benchmark runs three repeats for each method and size and writes
`reports/benchmark_results.json`. It fails if baseline and vectorized totals differ.
It measures the financial calculation only, with source loading outside the timer.

## 7. Dashboard (terminal D)

```cmd
.venv\Scripts\activate.bat
python -m streamlit run dashboard/app.py --server.address 127.0.0.1 --server.port 8501
```

Open http://127.0.0.1:8501 after a successful ETL. In terminal C run:

```cmd
python scripts/verify_dashboard.py
```

This checks all five pages, Agadir + Electronics, revenue/profit/order/unit
reconciliation with the Excel CSV payload, date changes, empty results and reset.
For a browser demonstration, repeat these selections, download the transactions,
and sum their `Net Revenue (MAD)` column. Compare 2026-01-01 to 2026-03-31, then
select a date range in 2027 to show the empty state. Use Reset to restore all data.

## 8. Daily scheduling (terminal C)

With the API and Prefect server running:

```cmd
python scripts/run_etl.py --serve
```

The deployment is `atlas-retail-refresh/atlas-retail-daily`, scheduled at **06:00
Africa/Casablanca**, with runner and deployment concurrency limits of one.
`serve` provides the local execution runner; no separate worker command is needed.
Leave this terminal running. In another configured terminal, trigger it manually:

```cmd
python -m prefect deployment run atlas-retail-refresh/atlas-retail-daily
```

Stopping the served runner with Ctrl+C pauses the schedule. Restart it with the
same command. Rebooting does not automatically restart these local processes.

Prefect scheduling reference: https://www.prefect.io/docs/v3/api-ref/cli/flow

## 9. Technical submission (report and presentation excluded)

```cmd
python scripts/build_submission.py
```

This writes `dist/Atlas-Retail-source.zip`, verifies file hashes and ZIP integrity,
and excludes virtual environments, local datasets/databases, temporary files,
the academic report and presentation. It refuses to overwrite an existing archive;
use `--output dist/Atlas-Retail-source-v2.zip` for another build.

Extract the archive into a new directory and follow this runbook from step 1.
The generator recreates the default clearance-product scenario; no existing
warehouse is needed. See `docs/acceptance.md` for verified default-scenario totals
and `docs/contributions.md` for commit and test attribution.
