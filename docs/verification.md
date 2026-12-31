# Technical verification - 30 December 2026

Scope: application code, source generation, ETL, warehouse, analytics, dashboard,
automation and reproducibility. No academic report or presentation edits.

Follow-up: [acceptance.md](acceptance.md) records the later independent dependency
installation, fresh-environment test run and default-generator verification.
The benchmark JSON now contains that later run; timings below are historical.

## Verified results

| Check | Result |
|---|---|
| Python / dependency consistency | Project `.venv` runs Python 3.12.16; `python -m pip check` passes |
| Automated suite | **105 passed** (23.10 s); includes real Prefect success/rerun/failure and process-lock exclusion |
| Dashboard acceptance | All five pages execute; Agadir + Electronics, date change, empty results and reset pass |
| Excel-export payload | Revenue, gross profit, distinct orders and units reconcile with the same filtered KPIs |
| Original full-size input | 50,150 raw = 47,145 accepted + 2,505 cancelled + 100 duplicates + 400 rejected |
| Clean source copy reproduction | New source generation, editable package installation, ETL, analytics and dashboard acceptance pass |
| Daily deployment | `atlas-retail-refresh/atlas-retail-daily`; 06:00 Africa/Casablanca; global concurrency limit 1 |
| Benchmark | Exact output equality at 50k and 250k; median 3.8663/0.3374 s and 19.1287/1.5291 s (baseline/vectorized) |
| New clearance scenario | Four loss-making products; 47,145 accepted lines; revenue 339,641,932.91 MAD; gross profit 66,526,121.90 MAD |

Original full-size flow: `20261230_133513_6511c607b66d` under
`tmp/fullsize-verification/`. Fresh-copy flow: `20261230_174409_bb214bdffc4c`
under `tmp/fresh-verification/project/`. Clearance-scenario flow:
`20261230_184534_298c3b340c5e` under `tmp/completion-verification/`.
These temporary directories are local evidence, not submission dependencies.

The original published warehouse (`20261224_195229_759583`) and original source
files were preserved. New default generation includes clearance products P001-P004,
so its financial totals intentionally differ. Use `--legacy-pricing` to reproduce
the original price scenario. ETL never regenerates or overwrites source inputs.

## Measurement and verification limits

- The repaired environment uses the available bundled Python 3.12 interpreter.
  A separate fresh-source virtual environment reused the installed third-party
  packages; downloading/reinstalling all dependencies from the internet was not tested.
- Benchmark input was the preserved original source dataset. Peak memory is
  `tracemalloc` tracked allocation, not process RSS. Runtime includes tracing overhead.
- Live browser observation confirmed Agadir/Electronics cards and 4,605 matching
  transaction rows. The browser tool could not retrieve the download. The exact
  Excel CSV encoder used by the button was subsequently verified through the
  Streamlit application acceptance script; browser download-manager completion
  was subsequently confirmed by the user: the CSV downloaded and opened correctly.
  See `acceptance.md` for the distinction between user observation and automated checks.
- Source API, Prefect server and served runner must stay running for daily refresh.
  This is not an operating-system startup service. The schedule follows Casablanca
  local time, including timezone changes.
- Dashboard currently emits deprecation warnings for existing HTML iframe chart
  components. They still execute with the pinned Streamlit version; replacing the
  component API was outside this completion change.

## Repeat the checks

Follow SETUP.md. Run `python -m pytest -q`,
`python scripts/verify_dashboard.py`, and `python scripts/benchmark.py`.
Use `run_etl.py --root <scratch-folder> --source <source-folder>` for failure-safe
isolated trials. Tests never intentionally corrupt the active warehouse.

A manually triggered run of the registered deployment also reached Completed:
Prefect flow run 17ab008e-4d01-493f-8692-1ba983ad83cb, with isolated outputs under
tmp/deployment-verification/.
