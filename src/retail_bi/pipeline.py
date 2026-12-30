"""Reusable ETL stages; every attempt keeps its own outputs and JSONL log."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Iterator
from uuid import uuid4

import pandas as pd

from retail_bi.config import ROOT_DIR, config
from retail_bi.extract import extract_all
from retail_bi.load import SnapshotManifest, _atomic_write_json, build_dim_date, load_and_publish
from retail_bi.transform import TransformResult, normalize, transform
from retail_bi.validate import enforce_quality_gate, quality_checks


@dataclass(frozen=True)
class RunContext:
    root: Path
    source: Path
    api_url: str
    run_id: str

    @property
    def processed(self) -> Path:
        return self.root / "data/processed" / self.run_id

    @property
    def rejected(self) -> Path:
        return self.root / "data/rejected" / self.run_id


def create_context(root: str | Path = ROOT_DIR, source: str | Path | None = None,
                   api_url: str = config.api_url) -> RunContext:
    root = Path(root).resolve()
    source = Path(source).resolve() if source else root / "data/source"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + uuid4().hex[:12]
    return RunContext(root, source, api_url, run_id)


def log_event(ctx: RunContext, stage: str, status: str, **fields: object) -> None:
    log = ctx.root / "logs" / f"{ctx.run_id}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    event = {"run_id": ctx.run_id, "timestamp": datetime.now(timezone.utc).isoformat(),
             "stage": stage, "status": status, **fields}
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, default=str) + "\n")


@contextmanager
def logged_stage(ctx: RunContext, name: str) -> Iterator[None]:
    start = time.perf_counter()
    log_event(ctx, name, "running")
    try:
        yield
    except Exception as exc:
        log_event(ctx, name, "failed", duration_seconds=time.perf_counter() - start,
                  exception_type=type(exc).__name__, exception=str(exc))
        raise
    else:
        log_event(ctx, name, "completed", duration_seconds=time.perf_counter() - start)


def extract_stage(ctx: RunContext) -> Path:
    settings = replace(config, source_dir=ctx.source, clean_dir=ctx.source / "clean",
                       dirty_dir=ctx.source / "dirty", raw_dir=ctx.root / "data/raw",
                       api_url=ctx.api_url)
    with logged_stage(ctx, "extract"):
        raw = extract_all(settings)
        metadata = json.loads((raw / "metadata.json").read_text(encoding="utf-8"))
        log_event(ctx, "extract", "counts", raw_run_id=raw.name,
                  row_counts={m["source_name"]: m["row_count"] for m in metadata})
        return raw


def transform_stage(ctx: RunContext, raw: Path) -> tuple[TransformResult, dict[str, pd.DataFrame]]:
    with logged_stage(ctx, "transform"):
        if raw.name.endswith("_pending") or not (raw / "metadata.json").is_file():
            raise ValueError(f"Incomplete raw snapshot: {raw}")
        tables = {n: pd.read_parquet(raw / f"{n}.parquet")
                  for n in ("sales", "products", "customers", "stores")}
        result = transform(**tables)
        log_event(ctx, "transform", "counts", **result.report)
        return result, tables


def validate_stage(ctx: RunContext, raw: Path, result: TransformResult,
                   tables: dict[str, pd.DataFrame]) -> Path:
    with logged_stage(ctx, "validate"):
        dims = {n: normalize(tables[n]) for n in ("products", "customers", "stores")}
        checks = quality_checks(result.fact_sales, result.report, **dims)
        report = {"run_id": ctx.run_id, "raw_run_id": raw.name, **result.report,
                  "checks": checks, "published": False,
                  "timestamp": datetime.now(timezone.utc).isoformat(),
                  "rejected_path": str(ctx.rejected / "rejected_sales.parquet")}
        ctx.rejected.mkdir(parents=True, exist_ok=False)
        result.rejected.to_parquet(ctx.rejected / "rejected_sales.parquet", index=False)
        result.duplicates.to_parquet(ctx.rejected / "duplicate_sales.parquet", index=False)
        _atomic_write_json(ctx.rejected / "quality_report.json", report)
        _atomic_write_json(ctx.root / "data/rejected/quality_report.json", report)
        enforce_quality_gate(checks)
        ctx.processed.mkdir(parents=True, exist_ok=False)
        outputs = {"fact_sales": result.fact_sales, "cancelled_sales": result.cancelled,
                   "dim_date": build_dim_date(result.fact_sales),
                   **{f"dim_{n[:-1]}": frame for n, frame in dims.items()}}
        for name, frame in outputs.items():
            frame.to_parquet(ctx.processed / f"{name}.parquet", index=False)
        _atomic_write_json(ctx.processed / "quality_report.json", report)
        return ctx.processed


def load_stage(ctx: RunContext, processed: Path) -> SnapshotManifest:
    with logged_stage(ctx, "load"):
        report_path = processed / "quality_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        enforce_quality_gate(report["checks"])
        report["published"] = True
        # Invisible to readers until the warehouse manifest is atomically promoted.
        _atomic_write_json(report_path, report)
        try:
            manifest = load_and_publish(processed, ctx.root / "warehouse", ctx.run_id)
        except Exception:
            report["published"] = False
            _atomic_write_json(report_path, report)
            raise
        _atomic_write_json(ctx.root / "data/rejected/quality_report.json", report)
        log_event(ctx, "load", "counts", row_counts=manifest.table_counts)
        return manifest


def record_failure(ctx: RunContext, exc: Exception) -> None:
    """Record extraction/schema/load errors as well as quality-gate failures."""
    report_path = ctx.rejected / "quality_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {
        "run_id": ctx.run_id, "checks": {},
    }
    report.update(published=False, timestamp=datetime.now(timezone.utc).isoformat(),
                  error_type=type(exc).__name__, error=str(exc))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(report_path, report)
    _atomic_write_json(ctx.root / "data/rejected/quality_report.json", report)
