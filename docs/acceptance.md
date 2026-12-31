# Final technical acceptance checks - 30 December 2026

Scope: remaining technical checks against the original 11-page assignment PDF.
The academic report and presentation were excluded. This record supplements the
earlier `verification.md`; it does not claim completion of the excluded deliverables.

## Requirement evidence

| Assignment | Check and measured result | Evidence |
|---|---|---|
| pp. 2, 10: fresh setup | New isolated Python 3.12.16 environment; `pip install -r requirements.txt`, `pip install -e <source-copy>` and `pip check` succeeded. Packages were independently installed from the registry/cache; no existing site-packages directory was reused. | `reports/acceptance_results.json`, including installed versions |
| p. 3: reproducible sources | Two generations of CSV, Excel, SQLite and JSON have identical data. Compared Excel/SQLite contents, not container-file metadata. Clean source: 50,000 lines, 20,000 orders, 100 products, 1,000 customers, 8 stores; period endpoints and all clean keys, ranges and order attributes passed. | `sources_and_pipeline` in acceptance JSON |
| pp. 3, 6: low-margin analysis | Default seed 41 generates four aggregate loss-making products. The analytics layer produces seven numerical insights and three recommendations on the generated dataset. | `loss_products` and `business_insights` in acceptance JSON |
| pp. 4-5: ETL and warehouse | Two full-size flows completed in the new environment. Each published 47,145 facts, four dimensions including all 699 dates, and identical financial totals. All 13 quality checks passed. | Per-run manifests and `quality` in acceptance JSON |
| pp. 4, 9: reconciliation and failure safety | 50,150 raw = 47,145 accepted + 2,505 cancelled + 100 duplicate removals + 400 rejected. Fresh-environment suite includes a real controlled Prefect failure and verifies unchanged prior publication. | Quality JSON; `tests/test_prefect_flow.py` |
| pp. 6-7: dashboard and filters | All five pages pass AppTest. Agadir + Electronics exports 4,605 rows: revenue 66,923,562.20 MAD, profit 13,187,279.20 MAD, 3,326 orders and 13,714 units. January-March 2026 yields 482 rows and revenue 6,893,224.35 MAD. All five empty states and reset pass. | `dashboard` in acceptance JSON; `scripts/verify_dashboard.py` |
| p. 7: browser CSV download | User confirmed that the CSV downloaded and opened correctly after following the manual-check guidance. The exact CSV encoder output separately passed automated reconciliation. | User confirmation; manual-check record below |
| p. 8: benchmark | Fresh-environment benchmark passes exact output equality at 50k and 250k. Three-repeat median baseline/vector times: 1.6447/0.1380 s and 8.1777/0.7074 s. Peak allocations: 0.07/5.24 MiB and 0.06/26.08 MiB. | `reports/benchmark_results.json` |
| p. 9: automation | Active cron `0 6 * * *`, Africa/Casablanca; deployment concurrency limit 1. Previously triggered deployment run confirmed Completed through the API. The assignment accepts a scheduled **or manually triggered** successful run; no overnight wait is required. | `prefect_deployment` in acceptance JSON |
| p. 9: tests | **105 passed in 37.74 seconds** in the newly installed environment. No failed or skipped cases reported. | `tests` in acceptance JSON |
| p. 10: contributions | Git-based roles, commits, test-file attribution, later modifications and AI assistance recorded. Student names supplied by the user are linked to their Git author labels. | `docs/contributions.md` |
| p. 10: source submission | Source ZIP builder includes code, configuration example, dependencies, generator, tests, docs and measured evidence. File hashes and ZIP CRCs are checked. Environments, local databases, report and presentation are excluded. | `scripts/build_submission.py` |

## Dataset choice and reproducibility

The submission uses the **current default generator**, including clearance products.
It contains source code rather than an old warehouse. Following SETUP.md generates
the matching sources and warehouse without editing paths. Expected full-population
totals are revenue **339,641,932.91 MAD**, cost **273,115,811.01 MAD** and gross
profit **66,526,121.90 MAD**. It has 18,995 accepted distinct orders and 140,945 units.

The user's original local source files and legacy warehouse were preserved. That
dashboard has different totals (revenue 343,078,631.88 MAD), so do not mix its
numbers with the default-generator acceptance results. `--legacy-pricing` is the
explicit way to reproduce the older scenario. The new benchmark uses the default
scenario; its repeated raw clean-line workload is not the validated fact population,
so benchmark totals are not warehouse totals.

The detailed local verification copy is under `tmp/remaining-checks/project/`.
Its temporary absolute paths are replaced by `<verification-workspace>` in the
portable acceptance JSON. These are evidence references, not required runtime paths.

## Completed manual browser check

The user confirmed: "the CSV downloaded and opened correctly". This closes the
download/save/open check on the user's local dashboard. It is user-observed evidence,
not an automated browser-tool pass. The user did not supply manual financial sums;
financial reconciliation is supported by the separate automated export checks.

To repeat the check:

In a normal browser, open the dashboard after ETL. Select Agadir and Electronics,
open Data Quality & Detail, and click **Export CSV (Excel)**. Confirm a file is saved.
Read it with `pd.read_csv(path, encoding='utf-8-sig', sep=';', decimal=',', skiprows=1)`.
The export includes Excel's separator directive. For the current default dataset,
expect 4,605 rows and the sums above. The preserved legacy dashboard instead yields
revenue 67,465,788.27 MAD and profit 13,729,505.27 MAD for the same filters.

The earlier browser-tool attempts were inconclusive: one approval-review attempt
reported insufficient credits and later retries had expired continuations. The
subsequent user confirmation resolves the manual download check. The user also
confirmed the remaining student display names in `docs/contributions.md`.

## Build and inspect the technical package

```cmd
python scripts/build_submission.py
```

The default output is `dist/Atlas-Retail-source.zip`. The command refuses to overwrite
an existing ZIP; use `--output dist/Atlas-Retail-source-v2.zip` for a later build.
Extract into a new folder and follow SETUP.md. No original source data, warehouse,
environment, credentials, report, presentation or `.git` history is included.

## Limits

Tests were executed on Windows with Python 3.12.16. Python 3.11 and other operating
systems were not independently retested. `tracemalloc` measures tracked allocations,
not process RSS, and timing includes tracing overhead. Runtime varies with machine
load. Local API, Prefect server and runner must remain running for refreshes.
Existing Streamlit HTML chart components emit deprecation warnings but execute with
the pinned version. No new feature implementation was required by these checks.
