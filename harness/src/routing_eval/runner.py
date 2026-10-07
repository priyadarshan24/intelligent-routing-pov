"""Run a setup over a dataset and append one JSON record per task to results/<run>/<setup>.jsonl.

Runs are resumable: tasks that already have a non-error record are skipped.
"""

from __future__ import annotations

import json
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .config import Catalog, ModelSpec, Setup
from .dataset import Task
from .graders import grade
from .providers import Completion, Provider

ProviderFor = Callable[[str], Provider]  # provider name -> Provider


def load_results(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def call_target(setup: Setup, catalog: Catalog) -> tuple[str, str]:
    """Return (provider name, model id to send) for a setup."""
    if setup.type == "single_model":
        spec = catalog[setup.model]
        return spec.provider, spec.model_id
    if setup.type == "bedrock_router":
        return "bedrock", setup.router_arn
    raise ValueError(f"Unsupported setup type '{setup.type}' for setup '{setup.name}'")


def _model_used(setup: Setup, catalog: Catalog, provider_name: str,
                completion: Completion) -> ModelSpec | None:
    if setup.type == "single_model":
        return catalog[setup.model]
    return catalog.resolve(completion.invoked_model_id, provider=provider_name)


def run_task(task: Task, setup: Setup, catalog: Catalog, provider_for: ProviderFor,
             judge_model: str) -> dict:
    provider_name, model_id = call_target(setup, catalog)
    record: dict = {
        "setup": setup.name,
        "task_id": task.id,
        "task_type": task.task_type,
        "difficulty": task.difficulty,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "error": None,
    }
    try:
        completion = provider_for(provider_name).complete(
            model_id, task.prompt, system=task.system, max_tokens=setup.max_tokens,
            additional_fields=setup.additional_fields or None)
        used = _model_used(setup, catalog, provider_name, completion)
        record.update(_completion_fields(completion))
        record["model_used"] = used.key if used else None
        record["tier_used"] = used.tier if used else None
        record["cost_usd"] = (used.cost(completion.input_tokens, completion.output_tokens,
                                        completion.cache_read_tokens,
                                        completion.cache_write_tokens) if used else None)
        if used is None:
            record["warning"] = f"unpriced model {completion.invoked_model_id}"

        judge_spec = catalog[judge_model]

        def judge(prompt: str) -> Completion:
            return provider_for(judge_spec.provider).complete(judge_spec.model_id, prompt,
                                                              max_tokens=4000)

        result = grade(task, completion.text, judge)
        record.update(score=result.score, passed=result.passed, grade_detail=result.detail)
        if result.judge_completion:
            jc = result.judge_completion
            record["judge_model"] = judge_model
            record["judge_cost_usd"] = judge_spec.cost(jc.input_tokens, jc.output_tokens)
    except Exception as exc:  # recorded and retried on the next run
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc(limit=5)
    return record


def _completion_fields(c: Completion) -> dict:
    fields = asdict(c)
    fields["output_text"] = fields.pop("text")
    return fields


def run_setup(tasks: list[Task], setup: Setup, catalog: Catalog, provider_for: ProviderFor,
              out_dir: Path, *, judge_model: str | None = None, concurrency: int = 4,
              on_record: Callable[[dict], None] | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{setup.name}.jsonl"
    done = {r["task_id"] for r in load_results(out_path) if not r.get("error")}
    pending = [t for t in tasks if t.id not in done]
    lock = threading.Lock()

    with ThreadPoolExecutor(max_workers=concurrency) as pool, out_path.open("a") as out:
        futures = [pool.submit(run_task, t, setup, catalog, provider_for,
                               judge_model or catalog.judge_model) for t in pending]
        for future in as_completed(futures):
            record = future.result()
            with lock:
                out.write(json.dumps(record) + "\n")
                out.flush()
            if on_record:
                on_record(record)
    return out_path


def latest_records(path: Path) -> dict[str, dict]:
    """Latest record per task (a successful retry supersedes an earlier error)."""
    latest: dict[str, dict] = {}
    for record in load_results(path):
        previous = latest.get(record["task_id"])
        if previous is None or previous.get("error") or not record.get("error"):
            latest[record["task_id"]] = record
    return latest
