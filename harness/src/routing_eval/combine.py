"""Combine repeat runs of the same setups into one run, so one lucky or unlucky answer
doesn't decide whether a model "can" do a task.

Per setup and task the combined record says how often the model passed (``pass_rate``) and
counts it as passed on a majority (2 of 3). Cost is the mean: the expected cost of one call.
The result is an ordinary run directory, so ``oracle``, ``report`` and ``replay`` work on it
unchanged.

``judge_pass`` re-reads the saved judge scores with a stricter pass bar (e.g. 5 instead of 4)
without any new judge calls; it works on a single run too.
"""

from __future__ import annotations

import json
from pathlib import Path

from .oracle import ORACLE_SETUP
from .report import mean_of
from .runner import latest_records

MAJORITY = 0.5


def setup_names(run_dir: Path) -> set[str]:
    """Per-setup result files in a run (the oracle is derived, so it is not a setup)."""
    return {p.stem for p in run_dir.glob("*.jsonl") if p.stem != ORACLE_SETUP}


def raise_judge_bar(record: dict, judge_pass: float | None) -> dict:
    """The record with ``passed`` re-decided at a stricter judge bar. Objective-only records
    (no judge score) keep their result; a raised bar can only turn passes into failures."""
    score = (record.get("grade_detail") or {}).get("judge_score")
    if judge_pass is None or score is None:
        return record
    return {**record, "passed": bool(record["passed"]) and score >= judge_pass}


def combine_records(records: list[dict], runs: list[str]) -> dict:
    """One record from one task's answers across runs (errors already removed)."""
    pass_rate = sum(bool(r["passed"]) for r in records) / len(records)
    combined = {**records[0], "passed": pass_rate >= MAJORITY, "pass_rate": pass_rate,
                "n_runs": len(records), "runs": runs,
                "cost_usd": mean_of(records, "cost_usd"),
                "judge_cost_usd": mean_of(records, "judge_cost_usd")}
    quality = mean_of(records, "quality")
    if quality is not None:
        combined["quality"] = quality
    if combined["judge_cost_usd"] is None:
        combined.pop("judge_cost_usd")
    return combined


def combine_runs(results_dir: Path, runs: list[str], out: str, judge_pass: float | None = None,
                 task_ids: set[str] | None = None) -> dict[str, Path]:
    """Write ``results_dir/out/<setup>.jsonl`` for every setup present in all ``runs``."""
    if out in runs:
        raise ValueError(f"--out '{out}' would overwrite one of the source runs")
    run_dirs = [results_dir / r for r in runs]
    missing = [str(d) for d in run_dirs if not d.is_dir()]
    if missing:
        raise ValueError(f"no such run(s): {missing}")
    setups = set.intersection(*(setup_names(d) for d in run_dirs))
    out_dir = results_dir / out
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for setup in sorted(setups):
        per_run = [latest_records(d / f"{setup}.jsonl") for d in run_dirs]
        ids = set().union(*per_run)
        if task_ids is not None:
            ids &= task_ids
        lines = []
        for tid in sorted(ids):
            ok = [(name, raise_judge_bar(recs[tid], judge_pass))
                  for name, recs in zip(runs, per_run)
                  if tid in recs and not recs[tid].get("error")]
            if ok:
                lines.append(json.dumps(combine_records([r for _, r in ok],
                                                        [name for name, _ in ok])))
        path = out_dir / f"{setup}.jsonl"
        path.write_text("".join(line + "\n" for line in lines))
        written[setup] = path
    return written
