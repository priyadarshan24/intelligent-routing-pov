"""The oracle: for each task, the cheapest single-model answer that passed.

It is the best any router could do with these models, so "% of oracle savings captured"
is the headline measure of a router. Tasks no model passed take the cheapest attempt and
count as failures.

The oracle's pick also gives each task a *measured difficulty*: the tier of the cheapest model
that passed it (or "none"). Unlike the dataset author's easy/medium/hard label, it says what
these models actually needed.
"""

from __future__ import annotations

import json
from pathlib import Path

from .runner import latest_records

ORACLE_SETUP = "oracle"
NO_MODEL_PASSED = "none"
MEASURED_TIERS = ["cheapest", "cheap", "mid", "strong", NO_MODEL_PASSED]  # display order


def measured_difficulty(oracle_record: dict) -> str:
    """Tier of the oracle's pick, or "none" if no model passed. Also works on oracle files
    written before the field existed."""
    if "measured_difficulty" in oracle_record:
        return oracle_record["measured_difficulty"]
    if not oracle_record["passed"]:
        return NO_MODEL_PASSED
    return oracle_record.get("tier_used") or "?"


def measured_difficulties(run_dir: Path) -> dict[str, str]:
    """Task id -> measured difficulty, from the run's ``oracle.jsonl``."""
    return {tid: measured_difficulty(r)
            for tid, r in latest_records(run_dir / f"{ORACLE_SETUP}.jsonl").items()}


def difficulty_mix(oracle_records: list[dict]) -> dict[str, int]:
    """Count of tasks per measured difficulty, in tier order (empty tiers left out)."""
    counts: dict[str, int] = {}
    for r in oracle_records:
        counts[measured_difficulty(r)] = counts.get(measured_difficulty(r), 0) + 1
    order = {t: i for i, t in enumerate(MEASURED_TIERS)}
    return dict(sorted(counts.items(), key=lambda kv: order.get(kv[0], len(order))))


def build_oracle(run_dir: Path, single_model_setups: list[str]) -> Path:
    per_setup = {name: latest_records(run_dir / f"{name}.jsonl") for name in single_model_setups}
    task_ids = set.intersection(*(set(r) for r in per_setup.values())) if per_setup else set()

    out_path = run_dir / f"{ORACLE_SETUP}.jsonl"
    with out_path.open("w") as out:
        for task_id in sorted(task_ids):
            attempts = [r[task_id] for r in per_setup.values()
                        if not r[task_id].get("error") and r[task_id].get("cost_usd") is not None]
            if not attempts:
                continue
            passing = [a for a in attempts if a["passed"]]
            best = min(passing or attempts, key=lambda a: a["cost_usd"])
            out.write(json.dumps({**best, "setup": ORACLE_SETUP, "oracle_source": best["setup"],
                                  "measured_difficulty": measured_difficulty(best)}) + "\n")
    return out_path
