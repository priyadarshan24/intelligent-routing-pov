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
    # seed set (data/tasks.yaml)
    "code_generation",
    "unit_test_generation",
    "code_review",
    "sql_generation",
    "user_story",
    "incident_summary",
    "rag_qa",
    "code_explanation",
    # SDLC set (data/sdlc.yaml): the 15 categories in data/spec/CATEGORY_SPECS.md
    "stories_and_backlog",
    "requirements_review",
    "architecture_decision",
    "data_api_design",
    "bug_fix",
    "refactoring",
    "code_and_pr_review",
    "incident_and_logs",
    "devops_and_dependencies",
    "quick_facts",
}
DIFFICULTIES = {"easy", "medium", "hard"}

# grader type -> keys required in the grader block
GRADER_REQUIRED_KEYS = {
    "python_tests": {"tests"},
    "test_quality": {"implementation", "mutants"},
    "sql_result": {"schema"},
    "llm_judge": {"rubric"},
    "contains": {"must_include"},
    "sql_schema": {"accept", "reject"},
    "all_of": {"parts"},  # every part must pass, e.g. contains (planted issues) + llm_judge
}
# grader types that need task.reference to grade (or, for sql_schema, to self-check)
GRADERS_NEEDING_REFERENCE = {"sql_result", "sql_schema"}


def grader_parts(grader: dict[str, Any]) -> list[dict[str, Any]]:
    """The simple graders inside a grader: its parts for ``all_of``, else itself."""
    return list(grader["parts"]) if grader.get("type") == "all_of" else [grader]


def uses_judge(grader: dict[str, Any]) -> bool:
    return any(part.get("type") == "llm_judge" for part in grader_parts(grader))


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
            continue
        for part in grader_parts(t.grader) if gtype == "all_of" else []:
            ptype = part.get("type")
            if ptype not in GRADER_REQUIRED_KEYS or ptype == "all_of":
                problems.append(f"{t.id}: all_of has unknown or nested part '{ptype}'")
            elif GRADER_REQUIRED_KEYS[ptype] - part.keys():
                problems.append(f"{t.id}: all_of part '{ptype}' missing "
                                f"{sorted(GRADER_REQUIRED_KEYS[ptype] - part.keys())}")
        needs_ref = {p.get("type") for p in grader_parts(t.grader)} & GRADERS_NEEDING_REFERENCE
        if needs_ref and not t.reference:
            problems.append(f"{t.id}: grader '{gtype}' needs a reference")
    if problems:
        raise DatasetError("Invalid dataset:\n  " + "\n  ".join(problems))
