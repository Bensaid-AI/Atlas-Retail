# Contribution log

Evidence: local Git history through `867d271`, inspected on 30 December 2026.
Roles below follow the team's stated division. Display names for Students 2-4
were confirmed by the user; Git author labels remain alongside them for traceability.
Commits show recorded authorship, not proof
of who independently wrote or personally tested every line.

| Member / Git author | Responsibility and observed contribution | Representative commits | Test evidence in repository |
|---|---|---|---|
| Student 1 - Abdellah KHOUDEN / `Abdellah` | Project structure; synthetic source generation; CSV, Excel, SQLite and HTTP extraction; source dictionary and API instructions | `fa5d158`, `0daaeef`, `7459820`, `6f9b0dd` | `tests/test_extract.py`, introduced in `0daaeef` |
| Student 2 - Noura / `Noura` | Transformation, enrichment, quarantine and quality gate; initial ETL entry points | `b5c97d1` | `tests/test_transform.py`, introduced in that commit |
| Student 3 - Youness Marjane / `diku-div` | DuckDB star schema, staged publication, warehouse dictionary and loading validation | `d530045` | `tests/test_pipeline.py`, introduced in that commit |
| Student 4 - abderrahim Bensaid / `abderrahim` | Independent analytics package, KPI formulas, filters, OLAP, rankings, monthly series and business insights | `fbe3d97` | `test_filters.py`, `test_insights.py`, `test_kpis.py`, `test_olap.py`, `test_rankings.py`, `test_trends.py` |
| Student 5 / `Younes Hammou` | Read-only dashboard database access, five pages, shared filters, charts, search, pagination and CSV export | `7c36df7` through `e64ffc5` | `scripts/test_dashboard_database.py`; `tests/test_data_quality_dashboard.py`, `test_dashboard_filter_chips.py`, `test_monthly_growth_chart.py` |

## Later integration changes and AI assistance

The following completion work was performed with Codex assistance and committed
under the configured Git author `Abdellah`. It must not be attributed to a teammate
merely because it modifies that teammate's module.

| Commit | Integration change | Verification |
|---|---|---|
| `92d6e79` | Prefect tasks and daily deployment, structured logs, isolated run outputs, process locks, published quality-report link and complete date calendar | ETL-stage, locking, orchestration and real Prefect success/rerun/failure tests; updates to extraction, pipeline and KPI integration tests |
| `0451d52` | Gross-profit trend, prior-period comparison, published quality resolution and dashboard acceptance script | `tests/test_comparison.py`, `scripts/verify_dashboard.py` |
| `6a4596d` | Repeatable clearance-product generation and isolated output option | `tests/test_generator.py` |
| `c4db59a` | Exact equivalent benchmark financial arithmetic and recorded measurements | `tests/test_benchmark.py`; 50k and 250k benchmark runs |
| `867d271` | Verified setup commands, design and evidence documentation | Checks recorded in `docs/verification.md` |

The final acceptance work after these commits is recorded separately in
`docs/acceptance.md`; it is not evidence of additional personal test runs by each
student. All members should review their changes and be able to explain the full
pipeline. The user confirmed `Noura` as Noura, `diku-div` as Youness Marjane,
and `abderrahim` as abderrahim Bensaid. Noura is recorded exactly as supplied,
without inventing a surname.

## Changes to earlier work

- Student 2 implemented the initially stubbed transformation and validation modules.
- Student 3 updated the existing ETL entry point to connect warehouse loading.
- Student 4 deleted the original `src/retail_bi/analytics.py`, which contained only
  a module description, and replaced it with the implemented `analytics/` package.
  This was replacement of a placeholder, not removal of working analytics.
- Student 5 added the dashboard and revised its own interface over several commits.
- The later integration commits modified existing extraction, loading, ETL and
  dashboard modules. The substantive transformation and analytics implementations
  remain present. The history review found no evidence that a teammate deleted an
  earlier completed feature. This is a statement about observed diffs, not intent.

Recheck attribution with `git show --stat <commit>`, `git show <commit> -- <path>`
and `git log --follow -- <path>`. Test execution results are in the verification
records; Git history alone cannot establish that a particular person ran a test.
