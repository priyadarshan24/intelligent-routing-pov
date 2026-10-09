"""Check the LLM judge against human grades.

1. ``export`` writes a CSV sample of judge-graded answers with an empty ``human_score`` column
   (the judge's score is left out so graders aren't anchored).
2. A human fills in ``human_score`` (1–5) using the same rubric.
3. ``score`` compares human and judge scores.
"""

from __future__ import annotations

import csv
import random
import statistics
from pathlib import Path

from .dataset import Task
from .graders import JUDGE_PASS_SCORE, judge_rubric
from .runner import latest_records

EXPORT_FIELDS = ["setup", "task_id", "task_type", "difficulty", "prompt", "rubric",
                 "reference", "response", "human_score"]


def export_sample(run_dir: Path, setups: list[str], tasks: list[Task], n: int, out: Path,
                  seed: int = 7) -> int:
    by_id = {t.id: t for t in tasks}
    judged = [r for s in setups for r in latest_records(run_dir / f"{s}.jsonl").values()
              if not r.get("error") and "judge_score" in r.get("grade_detail", {})]
    sample = random.Random(seed).sample(judged, min(n, len(judged)))
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EXPORT_FIELDS)
        writer.writeheader()
        for r in sample:
            task = by_id[r["task_id"]]
            writer.writerow({"setup": r["setup"], "task_id": r["task_id"],
                             "task_type": r["task_type"], "difficulty": r["difficulty"],
                             "prompt": task.prompt, "rubric": judge_rubric(task),
                             "reference": task.reference or "", "response": r["output_text"],
                             "human_score": ""})
    return len(sample)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None
    try:
        return statistics.correlation(_ranks(a), _ranks(b))
    except statistics.StatisticsError:  # one side is constant
        return None


def compare(run_dir: Path, labels: Path) -> dict:
    pairs: list[tuple[int, int]] = []
    cache: dict[str, dict] = {}
    with labels.open() as f:
        for row in csv.DictReader(f):
            if not row["human_score"].strip():
                continue
            records = cache.setdefault(row["setup"],
                                       latest_records(run_dir / f"{row['setup']}.jsonl"))
            judge = records[row["task_id"]]["grade_detail"]["judge_score"]
            pairs.append((int(row["human_score"]), int(judge)))
    if not pairs:
        raise ValueError("No human scores filled in yet")
    human, judge = [p[0] for p in pairs], [p[1] for p in pairs]
    return {
        "n": len(pairs),
        "exact_agreement": sum(h == j for h, j in pairs) / len(pairs),
        "within_one": sum(abs(h - j) <= 1 for h, j in pairs) / len(pairs),
        "pass_fail_agreement": sum((h >= JUDGE_PASS_SCORE) == (j >= JUDGE_PASS_SCORE)
                                   for h, j in pairs) / len(pairs),
        "mean_judge_minus_human": statistics.fmean(j - h for h, j in pairs),
        "spearman": spearman(human, judge),
    }
