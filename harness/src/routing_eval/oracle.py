"""The oracle: for each task, the cheapest single-model answer that passed.

It is the best any router could do with these models, so "% of oracle savings captured"
is the headline measure of a router. Tasks no model passed take the cheapest attempt and
count as failures.
"""

from __future__ import annotations

import json
from pathlib import Path

from .runner import latest_records

ORACLE_SETUP = "oracle"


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
            out.write(json.dumps({**best, "setup": ORACLE_SETUP, "oracle_source": best["setup"]})
                      + "\n")
    return out_path
