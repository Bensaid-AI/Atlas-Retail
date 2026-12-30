"""Local Prefect orchestration; domain logic stays in pipeline/transform/load."""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from prefect import flow, task
from prefect.cache_policies import NO_CACHE
from prefect.schedules import Cron, Schedule
import requests

if TYPE_CHECKING:
    from prefect import Task
    from prefect.client.schemas.objects import TaskRun
    from prefect.states import State

from retail_bi.config import ROOT_DIR, config
from retail_bi.locking import exclusive_lock
from retail_bi.pipeline import (
    create_context, extract_stage, transform_stage, validate_stage, load_stage,
    logged_stage, record_failure,
)


def is_transient(exc: BaseException) -> bool:
    """Only connection errors, timeouts and HTTP 5xx warrant an extraction retry."""
    while exc is not None:
        if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
            return True
        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            return 500 <= exc.response.status_code < 600
        exc = exc.__cause__
    return False


def retry_transient(task: Task, task_run: TaskRun, state: State) -> bool:
    try:
        state.result()
    except Exception as exc:
        return is_transient(exc)
    return False


extract_task = task(name="extract", retries=2, retry_delay_seconds=2,
                    retry_condition_fn=retry_transient, cache_policy=NO_CACHE,
                    persist_result=False)(extract_stage)
transform_task = task(name="transform", retries=0, cache_policy=NO_CACHE,
                      persist_result=False)(transform_stage)
validate_task = task(name="validate", retries=0, cache_policy=NO_CACHE,
                     persist_result=False)(validate_stage)
load_task = task(name="load", retries=0, cache_policy=NO_CACHE,
                 persist_result=False)(load_stage)


@flow(name="atlas-retail-refresh", retries=0, log_prints=True, persist_result=False)
def retail_flow(root: str = str(ROOT_DIR), source: str | None = None,
                api_url: str = config.api_url) -> dict:
    """Run ordered tasks under one cross-process workspace lock."""
    ctx = create_context(root, source, api_url)
    with exclusive_lock(ctx.root / "warehouse/.etl.lock"):
        with logged_stage(ctx, "flow"):
            try:
                raw = extract_task(ctx)
                result, tables = transform_task(ctx, raw)
                processed = validate_task(ctx, raw, result, tables)
                return asdict(load_task(ctx, processed))
            except Exception as exc:
                record_failure(ctx, exc)
                raise


def daily_schedule() -> Schedule:
    return Cron("0 6 * * *", timezone="Africa/Casablanca")


def serve_daily(root: str = str(ROOT_DIR), source: str | None = None,
                api_url: str = config.api_url) -> None:
    """Serve supplies the local runner; no separate work-pool worker is required."""
    retail_flow.serve(name="atlas-retail-daily", schedule=daily_schedule(),
                      parameters={"root": str(Path(root).resolve()), "source": source,
                                  "api_url": api_url},
                      limit=1, global_limit=1, pause_on_shutdown=True)
