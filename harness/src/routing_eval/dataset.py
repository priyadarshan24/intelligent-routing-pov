"""Task schema, loading and validation.

A dataset is a YAML file (``tasks: [...]``) or a JSONL file (one task per line).
YAML is easier for humans writing multi-line prompts; JSONL suits imported public sets.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

TASK_TYPES = {
    "code_generation",
    "unit_test_generation",
    "code_review",
    "sql_generation",
    "user_story",
    "incident_summary",
    "rag_qa",
    "code_explanation",
}
DIFFICULTIES = {"easy", "medium", "hard"}

# grader type -> keys required in the grader block
GRADER_REQUIRED_KEYS = {
    "python_tests": {"tests"},
    "test_quality": {"implementation", "mutants"},
    "sql_result": {"schema"},
    "llm_judge": {"rubric"},
    "contains": {"must_include"},
}
# grader types that need task.reference to grade
GRADERS_NEEDING_REFERENCE = {"sql_result"}


@dataclass(frozen=True)
class Task:
    id: str
    task_type: str
    difficulty: str
    prompt: str
    grader: dict[str, Any]
    system: str | None = None
    reference: str | None = None
    source: str = "seed"
    tags: list[str] = field(default_factory=list)


class DatasetError(ValueError):
    pass


def load_tasks(path: Path) -> list[Task]:
    if path.suffix in {".yaml", ".yml"}:
        rows = yaml.safe_load(path.read_text())["tasks"]
    elif path.suffix == ".jsonl":
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    else:
        raise DatasetError(f"Unsupported dataset format: {path}")
    tasks = [Task(**row) for row in rows]
    validate(tasks)
    return tasks


def validate(tasks: list[Task]) -> None:
    problems: list[str] = []
    seen: set[str] = set()
    for t in tasks:
        if t.id in seen:
            problems.append(f"{t.id}: duplicate id")
        seen.add(t.id)
        if t.task_type not in TASK_TYPES:
            problems.append(f"{t.id}: unknown task_type '{t.task_type}'")
        if t.difficulty not in DIFFICULTIES:
            problems.append(f"{t.id}: unknown difficulty '{t.difficulty}'")
        gtype = t.grader.get("type")
        if gtype not in GRADER_REQUIRED_KEYS:
            problems.append(f"{t.id}: unknown grader type '{gtype}'")
            continue
        missing = GRADER_REQUIRED_KEYS[gtype] - t.grader.keys()
        if missing:
            problems.append(f"{t.id}: grader '{gtype}' missing {sorted(missing)}")
        if gtype in GRADERS_NEEDING_REFERENCE and not t.reference:
            problems.append(f"{t.id}: grader '{gtype}' needs a reference")
    if problems:
        raise DatasetError("Invalid dataset:\n  " + "\n  ".join(problems))
