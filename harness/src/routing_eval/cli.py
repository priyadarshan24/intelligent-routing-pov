"""routing-eval command line."""

from __future__ import annotations

import argparse
import json
import sys
from functools import cache
from dataclasses import replace
from pathlib import Path

from .config import HARNESS_ROOT, load_catalog, load_setups
from .dataset import grader_parts, load_tasks, uses_judge
from .graders import grade
from .providers import (AnthropicProvider, BedrockProvider, FakeProvider, OpenAIProvider, Provider,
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
        # Objective parts only (the judge isn't called here); all_of checks each of them.
        parts = [p for p in grader_parts(t.grader) if p["type"] != "llm_judge"]
        if not parts or t.reference is None:
            continue
        result = grade(replace(t, grader={"type": "all_of", "parts": parts}), t.reference)
        status = "ok " if result.passed else "FAIL"
        failures += not result.passed
        print(f"  [{status}] {t.id} {result.detail if not result.passed else ''}")
    print("reference check:", "all passed" if not failures else f"{failures} failed")
    return 1 if failures else 0


def cmd_check_answer(args) -> int:
    """Grade one answer for one task with its objective grader(s); no model or judge calls.
    For dataset authors: prove a plausible wrong answer fails and the reference passes."""
    task = next((t for t in load_tasks(Path(args.data)) if t.id == args.task), None)
    if task is None:
        print(f"no task '{args.task}' in {args.data}", file=sys.stderr)
        return 2
    parts = [p for p in grader_parts(task.grader) if p["type"] != "llm_judge"]
    if not parts:
        print(f"{task.id}: judge-only grader, nothing objective to check", file=sys.stderr)
        return 2
    answer = sys.stdin.read() if args.answer == "-" else Path(args.answer).read_text()
    result = grade(replace(task, grader={"type": "all_of", "parts": parts}), answer)
    print(json.dumps({"task": task.id, "passed": result.passed, "score": round(result.score, 3),
                      "detail": result.detail}, indent=2, default=str))
    return 0 if result.passed else 1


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


def _provider_factory(args):
    @cache
    def provider_for(name: str) -> Provider:
        if name == "bedrock":
            return BedrockProvider(region=getattr(args, "region", None))
        if name == "anthropic":
            return AnthropicProvider()
        if name == "openai":
            return OpenAIProvider()
        if name == "fake":
            return FakeProvider(load_tasks(Path(args.data)))
        raise ValueError(f"No provider '{name}' yet")
    return provider_for


def _needs_judge(tasks, args) -> bool:
    from .graders import quality_dims
    return any(uses_judge(t.grader) for t in tasks) or (
        not args.no_quality and any(quality_dims(t.task_type) for t in tasks))


def _providers_start(names, provider_for) -> bool:
    try:
        for name in sorted(names):
            provider_for(name)
    except ProviderConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return False
    return True


def _progress(record: dict) -> None:
    mark = "ERR " if record["error"] else ("pass" if record["passed"] else "fail")
    quality = f" q={record['quality']:.2f}" if record.get("quality") is not None else ""
    print(f"  [{mark}] {record['task_id']:36}{quality}"
          + (f" {record['error']}" if record["error"] else ""))


def cmd_rejudge(args) -> int:
    """Re-grade a run's saved answers with the current (or given) judge, into a new run."""
    from .runner import rejudge_setup

    catalog, tasks = load_catalog(), _tasks(args)
    src_dir, out_dir = RESULTS_DIR / args.run_name, RESULTS_DIR / args.out_run
    setups = args.setup or sorted(p.stem for p in src_dir.glob("*.jsonl") if p.stem != "oracle")
    judge_model = args.judge_model or catalog.judge_model
    provider_for = _provider_factory(args)
    if not _providers_start({catalog[judge_model].provider}, provider_for):
        return 2
    for name in setups:
        print(f"== {name}: re-grading {src_dir / (name + '.jsonl')} with {judge_model} "
              f"-> {out_dir / (name + '.jsonl')}")
        rejudge_setup(tasks, src_dir / f"{name}.jsonl", out_dir, catalog, provider_for,
                      judge_model, concurrency=args.concurrency, quality=not args.no_quality,
                      on_record=_progress)
    return 0


def cmd_run(args) -> int:
    from .runner import call_target, run_setup

    catalog, setups, tasks = load_catalog(), load_setups(), _tasks(args)
    unknown = [s for s in args.setup if s not in setups]
    if unknown:
        print(f"Unknown setup(s) {unknown}. Known: {sorted(setups)}", file=sys.stderr)
        return 2

    provider_for = _provider_factory(args)

    # Fail fast (before any model call) if a provider these setups or the judge need can't start.
    judge_model = args.judge_model or catalog.judge_model
    needed = {call_target(setups[n], catalog)[0] for n in args.setup}
    if _needs_judge(tasks, args):
        needed.add(catalog[judge_model].provider)
    if not _providers_start(needed, provider_for):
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
                  quality=not args.no_quality,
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


def cmd_combine(args) -> int:
    from .combine import combine_runs
    from .runner import load_results

    task_ids = {t.id for t in load_tasks(Path(args.data))} if args.data else None
    try:
        written = combine_runs(RESULTS_DIR, args.runs, args.out, args.judge_pass, task_ids)
    except ValueError as exc:
        print(f"Cannot combine: {exc}", file=sys.stderr)
        return 2
    if not written:
        print("No setup is present in every run.", file=sys.stderr)
        return 1
    bar = f", judge pass bar {args.judge_pass:g}" if args.judge_pass is not None else ""
    print(f"combined {args.runs}{bar} -> {RESULTS_DIR / args.out}")
    for setup, path in written.items():
        records = load_results(path)
        print(f"  {setup:16} {len(records):3d} tasks, "
              f"{sum(r['passed'] for r in records):3d} passed (majority)")
    print(f"next: routing-eval oracle --run-name {args.out}")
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
    from .label_routers import make_labeller
    from .report import build_report, plot_cost_quality, summarise, to_markdown, write_csv
    from .routers import make_scorer, replay, score_tasks, verdict

    run_dir = RESULTS_DIR / args.run_name
    try:
        labeller = make_labeller(args.router)
    except ProviderConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2
    if labeller is not None:
        return _label_replay(args, run_dir, labeller)
    if not (args.weak and args.strong):
        print(f"Cannot start: router '{args.router}' picks between two models: "
              "give --weak and --strong", file=sys.stderr)
        return 2
    try:
        scorer = make_scorer(args.router)
    except ProviderConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2
    tasks = load_tasks(Path(args.data))
    scores = score_tasks(tasks, scorer, run_dir / "router_scores" / f"{scorer.name}.jsonl")
    rp = replay(run_dir, scorer.name, scores, args.weak, args.strong)
    name = f"{scorer.name}@t{args.threshold:.2f}"
    v = verdict(rp, name, args.threshold)

    def model(setup: str) -> str:
        return load_catalog()[load_setups()[setup].model].model_id

    weak_s, strong_s, oracle_s, router_s = (
        summarise(n, recs) for n, recs in (
            (args.weak, [rp.weak[t] for t in rp.ranked]),
            (args.strong, [rp.strong[t] for t in rp.ranked]),
            ("oracle", [rp.oracle[t] for t in rp.ranked]),
            (name, v.records)))

    print(f"Router: {scorer.name}   weak = {model(args.weak)}, strong = {model(args.strong)}")
    print(f"Rule: score >= {v.threshold:.2f} -> strong model ({v.sent_to_strong}/{v.tasks} tasks). "
          f"Answers reused from run '{args.run_name}': no new model calls.\n")
    print(f"1. Accuracy: picked the same model as the oracle on {v.agree}/{v.tasks} tasks "
          f"({v.agree / v.tasks:.0%}).")
    print("   (Oracle = cheapest model that answered correctly.)\n")
    print("2. Mistakes")
    print(f"   - Wasted money (sent to strong, weak was enough): {len(v.wasted):2d} tasks, "
          f"+${v.wasted_usd:.3f}, answers still correct")
    print(f"   - Wrong answers (kept on weak, weak failed):       {len(v.wrong):2d} tasks"
          + (f": {', '.join(v.wrong)}" if v.wrong else ""))
    _bottom_line([(f"Always weak ({args.weak})", weak_s), (f"**Router** ({scorer.name})", router_s),
                  (f"Always strong ({args.strong})", strong_s), ("Oracle (perfect picks)", oracle_s)])

    summaries, _ = build_report(rp.out_dir, [args.weak, *rp.curve, args.strong, "oracle"],
                                baseline=args.strong)
    write_csv(summaries, rp.out_dir / "summary.csv")
    plot_cost_quality(summaries, rp.out_dir / "cost_quality.png")
    print(f"\nEvery threshold (cost-quality curve): {rp.out_dir / 'summary.csv'}"
          + ("" if args.curve else "  (add --curve to print it)"))
    if args.curve:
        print("\n" + to_markdown(summaries))
    return 0


def _bottom_line(rows: list) -> None:
    """Correct / Cost / Quality per (label, SetupSummary). Quality is the mean over the
    quality-scored tasks of the answers actually picked."""
    print("\n3. Bottom line\n")
    print("| | Correct | Cost | Quality |\n|---|---|---|---|")
    for label, sm in rows:
        quality = "–" if sm.mean_quality is None else f"{sm.mean_quality:.2f}"
        print(f"| {label} | {sm.pass_rate:.0%} | ${sm.total_cost_usd:.3f} | {quality} |")


def _label_replay(args, run_dir: Path, labeller) -> int:
    from .label_routers import label_replay, label_tasks
    from .oracle import difficulty_mix
    from .report import summarise

    tasks = load_tasks(Path(args.data))
    cache_name = getattr(labeller, "cache_name", labeller.name)
    labels = label_tasks(tasks, labeller, run_dir / "router_labels" / f"{cache_name}.jsonl")
    direct = getattr(labeller, "direct", False)
    v = label_replay(run_dir, labeller.name, tasks, labels, args.models, direct=direct)
    n = len(v.task_ids)
    catalog, setups = load_catalog(), load_setups()

    def model(setup: str) -> str:
        return catalog[setups[setup].model].model_id

    print(f"Router: {labeller.name}   models (cheapest first): "
          + ", ".join(f"{m} = {model(m)}" for m in v.models))
    rule = ("the router picks the model itself" if direct else
            "label each prompt with a task type; send it to the cheapest model that passed "
            "all the other tasks of that type (leave-one-out)")
    print(f"Rule: {rule}. Answers reused from run '{args.run_name}': no new model calls.")
    mix = difficulty_mix([v.oracle[t] for t in v.task_ids])
    print("Measured difficulty (tier of the cheapest model that passed): "
          + ", ".join(f"{tier} {c}" for tier, c in mix.items()) + "\n")
    counts = {m: sum(p == m for p in v.picks.values()) for m in v.models}
    if direct:
        print("0. Picks: " + ", ".join(f"{m} {c}" for m, c in counts.items()) + "\n")
    else:
        print(f"0. Labels: matched the true task type on {v.label_correct}/{n} tasks "
              f"({v.label_correct / n:.0%}). Picks: "
              + ", ".join(f"{m} {c}" for m, c in counts.items()) + "\n")
    print(f"1. Accuracy: picked the same model as the oracle on {v.agree}/{n} tasks "
          f"({v.agree / n:.0%}).")
    print("   (Oracle = cheapest model that answered correctly.)\n")
    print("2. Mistakes")
    print(f"   - Wasted money (pricier model than needed): {len(v.wasted):2d} tasks, "
          f"+${v.wasted_usd:.3f}, answers still correct")
    print(f"   - Wrong answers (picked model failed):      {len(v.wrong):2d} tasks"
          + (f": {', '.join(v.wrong)}" if v.wrong else ""))
    if v.unsolved:
        print(f"   - No model passed (not counted):            {len(v.unsolved):2d} tasks")
    rows = [(f"Always {m}", summarise(m, v.single[m])) for m in v.models]
    rows.insert(1, (f"**Router** ({labeller.name})", summarise(labeller.name, v.records)))
    rows.append(("Oracle (perfect picks)", summarise("oracle", [v.oracle[t] for t in v.task_ids])))
    _bottom_line(rows)

    picks_csv = v.out_dir / "picks.csv"
    with picks_csv.open("w") as out:
        out.write("task_id,true_type,route,picked,oracle,picked_passed\n")
        by_id = {t.id: t for t in tasks}
        for tid in v.task_ids:
            picked = next(r for r in v.records if r["task_id"] == tid)
            out.write(f"{tid},{by_id[tid].task_type},{v.labels[tid]['route']},{v.picks[tid]},"
                      f"{v.oracle[tid]['oracle_source']},{picked['passed']}\n")
    print(f"\nPer-task labels and picks: {picks_csv}")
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

    p = sub.add_parser("rejudge", help="re-grade a run's saved answers (no answering-model "
                                         "calls) with the judge, adding quality scores")
    add_data(p)
    p.add_argument("--run-name", required=True, help="run with the saved answers")
    p.add_argument("--out-run", required=True, help="new run name for the re-graded records")
    p.add_argument("--setup", action="append", help="default: every setup in the run")
    p.add_argument("--judge-model", help="override the judge model from models.yaml")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--no-quality", action="store_true", help="correctness only")
    p.set_defaults(func=cmd_rejudge)

    p = sub.add_parser("check-answer",
                       help="grade one answer with a task's objective grader(s), no API calls")
    add_data(p)
    p.add_argument("--task", required=True, help="task id")
    p.add_argument("--answer", required=True, help="file with the answer, or - for stdin")
    p.set_defaults(func=cmd_check_answer)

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
    p.add_argument("--no-quality", action="store_true",
                   help="skip quality scores (correctness only; fewer judge calls)")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("oracle", help="build the oracle from single-model results")
    p.add_argument("--run-name", required=True)
    p.add_argument("--setup", action="append", help="single-model setups (default: all present)")
    p.set_defaults(func=cmd_oracle)

    p = sub.add_parser("combine", help="combine repeat runs (majority pass, mean cost) and/or "
                                         "raise the judge pass bar, into a new run")
    p.add_argument("--runs", nargs="+", required=True, help="source runs of the same setups")
    p.add_argument("--out", required=True, help="name of the new combined run")
    p.add_argument("--judge-pass", type=float,
                   help="stricter judge pass bar (e.g. 5): judged answers below it count as failed")
    p.add_argument("--data", help="dataset: keep only its tasks (default: every task in the runs)")
    p.set_defaults(func=cmd_combine)

    p = sub.add_parser("report", help="compare setups in a run")
    p.add_argument("--run-name", required=True)
    p.add_argument("--setup", action="append", help="setups to compare (default: all present)")
    p.add_argument("--baseline", default="always-strong")
    p.add_argument("--group-by", choices=["task_type", "difficulty"])
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("replay", help="evaluate a router offline from a baseline run")
    add_data(p)
    p.add_argument("--run-name", required=True, help="baseline run with the models' results")
    p.add_argument("--router", required=True,
                   help="two models: random | routellm-bert | routellm-mf | jev-score; "
                        "any number of models: task-type | arch-router | arch-router-seed (24-task seed set) | jev | jev-neutral | notdiamond"
                        "[-cost|-latency|-0..10] | openrouter-auto[-low|-medium|-high|-xhigh|-max]")
    p.add_argument("--weak", help="two-model routers: weak setup, e.g. api-cheapest")
    p.add_argument("--strong", help="two-model routers: strong setup, e.g. api-strong")
    p.add_argument("--models", nargs="+", default=["api-cheapest", "api-mid", "api-strong"],
                   help="label routers: setups to pick from (default: api-cheapest api-mid api-strong)")
    p.add_argument("--threshold", type=float, default=0.5,
                   help="score >= threshold -> strong model (default 0.5)")
    p.add_argument("--curve", action="store_true",
                   help="also print results at every strong-model share (0%%..100%%)")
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
