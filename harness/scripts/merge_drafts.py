"""Merge reviewer-accepted draft tasks into the SDLC dataset and write the review report.

Usage (from harness/):
    uv run python scripts/merge_drafts.py VERDICTS.json [--out data/sdlc.yaml]

VERDICTS.json is a list of {"group", "file", "verdicts": {task_id: "accept" | "dropped (...)"},
"reviews": [{"round", "summary"}]} entries, as returned by the generation workflow. Only
tasks whose verdict is "accept" are merged; existing tasks in --out are kept (ids must stay
unique), so batches can be merged one after another.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import yaml

from routing_eval.dataset import Task, validate


class _Literal(str):
    pass


def _literal(dumper, value):
    return dumper.represent_scalar("tag:yaml.org,2002:str", value,
                                   style="|" if "\n" in value else None)


yaml.add_representer(_Literal, _literal)


def _lit(obj):
    """Multi-line strings as | blocks, so the dataset stays readable."""
    if isinstance(obj, str):
        return _Literal(obj)
    if isinstance(obj, list):
        return [_lit(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _lit(v) for k, v in obj.items()}
    return obj


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("verdicts")
    ap.add_argument("--out", default="data/sdlc.yaml")
    ap.add_argument("--report", default="data/drafts/review_report.md")
    args = ap.parse_args()

    groups = json.loads(Path(args.verdicts).read_text())
    out = Path(args.out)
    merged = yaml.safe_load(out.read_text())["tasks"] if out.exists() else []
    lines = ["# Review report", ""]
    for g in groups:
        rows = {t["id"]: t for t in yaml.safe_load(Path(g["file"]).read_text())["tasks"]}
        accepted = [i for i, v in g["verdicts"].items() if v == "accept" and i in rows]
        merged += [rows[i] for i in accepted]
        dropped = {i: v for i, v in g["verdicts"].items() if v != "accept"}
        lines += [f"## {g['group']}", "",
                  f"Accepted {len(accepted)}, dropped {len(dropped)}.", ""]
        lines += [f"- Round {r['round']}: {r['summary']}" for r in g.get("reviews", [])]
        lines += [f"- Dropped `{i}`: {v}" for i, v in dropped.items()] + [""]

    validate([Task(**row) for row in merged])
    out.write_text(yaml.dump({"tasks": _lit(merged)}, sort_keys=False, allow_unicode=True,
                             width=100))
    mix = collections.Counter((t["task_type"], t["difficulty"]) for t in merged)
    lines += ["## Dataset now", "", f"{len(merged)} tasks in `{out}`.", "",
              "| Category | easy | medium | hard |", "|---|---|---|---|"]
    for cat in sorted({c for c, _ in mix}):
        lines.append(f"| {cat} | " + " | ".join(str(mix[(cat, d)]) for d in
                                                ("easy", "medium", "hard")) + " |")
    Path(args.report).write_text("\n".join(lines) + "\n")
    print(f"{len(merged)} tasks in {out}; report in {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
