"""routing-eval command line."""

from __future__ import annotations

import argparse
import json
import sys
from functools import cache
from pathlib import Path

from .config import HARNESS_ROOT, load_catalog, load_setups
from .dataset import load_tasks
from .graders import grade
from .providers import (AnthropicProvider, BedrockProvider, FakeProvider, Provider,
                        ProviderConfigError)

DEFAULT_DATA = HARNESS_ROOT / "data" / "seed.yaml"
RESULTS_DIR = HARNESS_ROOT / "results"


def _tasks(args) -> list:
    tasks = load_tasks(Path(args.data))
    if getattr(args, "task_type", None):
        tasks = [t for t in tasks if t.task_type in args.task_type]
    if getattr(args, "difficulty", None):
        tasks = [t for t in tasks if t.difficulty in args.difficulty]
    if getattr(args, "limit", None):
        tasks = tasks[: args.limit]
    return tasks


def cmd_validate(args) -> int:
    tasks = load_tasks(Path(args.data))
    counts: dict[tuple[str, str], int] = {}
    for t in tasks:
        counts[(t.task_type, t.difficulty)] = counts.get((t.task_type, t.difficulty), 0) + 1
    print(f"{len(tasks)} tasks OK")
    for (task_type, difficulty), n in sorted(counts.items()):
        print(f"  {task_type:22} {difficulty:7} {n}")
    if not args.check_references:
        return 0

    failures = 0
    for t in tasks:
        if t.grader["type"] == "llm_judge" or t.reference is None:
            continue
        result = grade(t, t.reference)
        status = "ok " if result.passed else "FAIL"
        failures += not result.passed
        print(f"  [{status}] {t.id} {result.detail if not result.passed else ''}")
    print("reference check:", "all passed" if not failures else f"{failures} failed")
    return 1 if failures else 0


def cmd_discover(args) -> int:
    import boto3

    bedrock = boto3.client("bedrock", region_name=args.region)
    print("Inference profiles (use inferenceProfileId as model_id):")
    token = None
    while True:
        page = bedrock.list_inference_profiles(**({"nextToken": token} if token else {}))
        for p in page.get("inferenceProfileSummaries", []):
            if "anthropic" in p["inferenceProfileId"] or args.all:
                print(f"  {p['inferenceProfileId']:60} {p.get('status', '')}")
        token = page.get("nextToken")
        if not token:
            break
    print("\nPrompt routers (use promptRouterArn as router_arn):")
    for r in bedrock.list_prompt_routers().get("promptRouterSummaries", []):
        models = [m["modelArn"].split("/")[-1] for m in r.get("models", [])]
        print(f"  {r['promptRouterArn']}\n    type={r.get('type')} models={models}")
    return 0


def cmd_run(args) -> int:
    from .runner import call_target, run_setup

    catalog, setups, tasks = load_catalog(), load_setups(), _tasks(args)
    unknown = [s for s in args.setup if s not in setups]
    if unknown:
        print(f"Unknown setup(s) {unknown}. Known: {sorted(setups)}", file=sys.stderr)
        return 2

    @cache
    def provider_for(name: str) -> Provider:
        if name == "bedrock":
            return BedrockProvider(region=args.region)
        if name == "anthropic":
            return AnthropicProvider()
        if name == "fake":
            return FakeProvider(load_tasks(Path(args.data)))
        raise ValueError(f"No provider '{name}' yet")

    # Fail fast (before any model call) if a provider these setups or the judge need can't start.
    judge_model = args.judge_model or catalog.judge_model
    needed = {call_target(setups[n], catalog)[0] for n in args.setup}
    if any(t.grader["type"] == "llm_judge" for t in tasks):
        needed.add(catalog[judge_model].provider)
    try:
        for name in sorted(needed):
            provider_for(name)
    except ProviderConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2

    run_dir = RESULTS_DIR / args.run_name
    for name in args.setup:
        print(f"== {name}: {len(tasks)} tasks -> {run_dir / (name + '.jsonl')}")

        def progress(record: dict) -> None:
            mark = "ERR " if record["error"] else ("pass" if record["passed"] else "fail")
            cost = record.get("cost_usd")
            print(f"  [{mark}] {record['task_id']:28} model={record.get('model_used')} "
                  f"cost={'%.5f' % cost if cost is not None else '-'}"
                  + (f" {record['error']}" if record["error"] else ""))

        run_setup(tasks, setups[name], catalog, provider_for, run_dir,
                  judge_model=judge_model, concurrency=args.concurrency,
                  on_record=progress)
    return 0


def cmd_oracle(args) -> int:
    from .oracle import build_oracle

    setups = load_setups()
    run_dir = RESULTS_DIR / args.run_name
    singles = args.setup or [n for n, s in setups.items()
                             if s.type == "single_model" and (run_dir / f"{n}.jsonl").exists()]
    path = build_oracle(run_dir, singles)
    print(f"oracle over {singles} -> {path}")
    return 0


def cmd_report(args) -> int:
    from .report import build_report, plot_cost_quality, to_markdown, write_csv

    run_dir = RESULTS_DIR / args.run_name
    setups = args.setup or sorted(p.stem for p in run_dir.glob("*.jsonl"))
    summaries, excluded = build_report(run_dir, setups, args.baseline, args.group_by)
    if not summaries:
        print("No comparable results yet.")
        return 1
    print(to_markdown(summaries))
    if excluded:
        print(f"\n{excluded} task(s) excluded: not completed by every setup (errors or missing).")
    suffix = f"-by-{args.group_by}" if args.group_by else ""
    write_csv(summaries, run_dir / f"summary{suffix}.csv")
    if not args.group_by and plot_cost_quality(summaries, run_dir / "cost_quality.png"):
        print(f"chart -> {run_dir / 'cost_quality.png'}")
    return 0


def cmd_replay(args) -> int:
    from .report import build_report, plot_cost_quality, to_markdown, write_csv
    from .routers import make_scorer, replay, score_tasks

    run_dir = RESULTS_DIR / args.run_name
    try:
        scorer = make_scorer(args.router)
    except ProviderConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2
    tasks = load_tasks(Path(args.data))
    scores = score_tasks(tasks, scorer, run_dir / "router_scores" / f"{scorer.name}.jsonl")
    shares = [s / 100 for s in args.shares] if args.shares else None
    out_dir, names = replay(run_dir, scorer.name, scores, args.weak, args.strong,
                            **({"shares": shares} if shares else {}))

    summaries, excluded = build_report(out_dir, [args.weak, *names, args.strong, "oracle"],
                                       baseline=args.strong)
    print(f"Router {scorer.name}: {args.weak} (weak) vs {args.strong} (strong), "
          f"no new model calls. Row '@030' = 30% of prompts sent to the strong model.\n")
    print(to_markdown(summaries))
    held = [s for s in summaries if s.setup in names and s.oracle_savings_captured is not None
            and s.savings_vs_baseline and s.savings_vs_baseline > 0]
    if held:
        best = max(held, key=lambda s: s.savings_vs_baseline)
        print(f"\nBest point with quality held (within 2 pts of {args.strong}): {best.setup} "
              f"saves {best.savings_vs_baseline:.0%}, captures {best.oracle_savings_captured:.0%} "
              f"of the oracle's savings.")
    else:
        print(f"\nNo point saves money while keeping quality within 2 pts of {args.strong}.")
    if excluded:
        print(f"{excluded} task(s) excluded (errors or missing).")
    write_csv(summaries, out_dir / "summary.csv")
    if plot_cost_quality(summaries, out_dir / "cost_quality.png"):
        print(f"chart -> {out_dir / 'cost_quality.png'}")
    return 0


def cmd_calibrate(args) -> int:
    from .calibrate import compare, export_sample

    run_dir = RESULTS_DIR / args.run_name
    if args.action == "export":
        setups = args.setup or sorted(p.stem for p in run_dir.glob("*.jsonl") if p.stem != "oracle")
        n = export_sample(run_dir, setups, load_tasks(Path(args.data)), args.n, Path(args.file))
        print(f"wrote {n} rows to {args.file}; fill in human_score (1-5), then run "
              f"`routing-eval calibrate score --run-name {args.run_name} --file {args.file}`")
    else:
        print(json.dumps(compare(run_dir, Path(args.file)), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="routing-eval")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_data(p):
        p.add_argument("--data", default=str(DEFAULT_DATA), help="dataset .yaml or .jsonl")

    p = sub.add_parser("validate", help="validate a dataset")
    add_data(p)
    p.add_argument("--check-references", action="store_true",
                   help="run objective graders on each task's reference answer")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("discover", help="list Bedrock inference profiles and prompt routers")
    p.add_argument("--region")
    p.add_argument("--all", action="store_true", help="include non-Anthropic profiles")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("run", help="run setups over the dataset (resumable)")
    add_data(p)
    p.add_argument("--setup", action="append", required=True)
    p.add_argument("--run-name", required=True)
    p.add_argument("--task-type", action="append")
    p.add_argument("--difficulty", action="append")
    p.add_argument("--limit", type=int)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--region")
    p.add_argument("--judge-model", help="override the judge model from models.yaml")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("oracle", help="build the oracle from single-model results")
    p.add_argument("--run-name", required=True)
    p.add_argument("--setup", action="append", help="single-model setups (default: all present)")
    p.set_defaults(func=cmd_oracle)

    p = sub.add_parser("report", help="compare setups in a run")
    p.add_argument("--run-name", required=True)
    p.add_argument("--setup", action="append", help="setups to compare (default: all present)")
    p.add_argument("--baseline", default="always-strong")
    p.add_argument("--group-by", choices=["task_type", "difficulty"])
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("replay", help="evaluate a router offline from a baseline run")
    add_data(p)
    p.add_argument("--run-name", required=True, help="baseline run with weak and strong results")
    p.add_argument("--router", required=True, help="random | routellm-bert | routellm-mf")
    p.add_argument("--weak", required=True, help="weak single-model setup, e.g. api-cheap")
    p.add_argument("--strong", required=True, help="strong single-model setup, e.g. api-strong")
    p.add_argument("--shares", type=int, nargs="+",
                   help="%% of prompts sent to the strong model (default 0 10 ... 100)")
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("calibrate", help="check the LLM judge against human grades")
    p.add_argument("action", choices=["export", "score"])
    add_data(p)
    p.add_argument("--run-name", required=True)
    p.add_argument("--setup", action="append")
    p.add_argument("--n", type=int, default=50)
    p.add_argument("--file", default="judge_calibration.csv")
    p.set_defaults(func=cmd_calibrate)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
