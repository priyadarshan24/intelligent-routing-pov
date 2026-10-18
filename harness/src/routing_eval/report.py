"""Compare setups in a run on the same set of tasks.

Only tasks that every compared setup answered without error are counted, so costs and
pass rates are like-for-like.
"""

from __future__ import annotations

import csv
import statistics
from dataclasses import asdict, dataclass
from pathlib import Path

from .oracle import ORACLE_SETUP
from .runner import latest_records

CHEAP_TIERS = {"cheapest", "cheap"}  # Haiku 5.5 and Haiku 4.5

# "% of oracle savings captured" is only meaningful when quality holds: a setup that saves
# money by failing tasks would otherwise score above 100%. Blank when the pass rate is more
# than this far below the baseline's.
ORACLE_CAPTURE_QUALITY_TOLERANCE = 0.02


@dataclass
class SetupSummary:
    setup: str
    tasks: int
    pass_rate: float
    mean_score: float
    total_cost_usd: float
    cost_per_success_usd: float | None
    share_cheap: float
    needed_stronger: int        # failed, but a costlier setup in the run passed
    mean_quality: float | None  # over quality-scored tasks (1-5)
    mean_pass_rate: float | None  # combined runs only: mean share of repeats that passed
    latency_p50_ms: float
    latency_p95_ms: float
    savings_vs_baseline: float | None = None      # fraction of baseline cost saved
    oracle_savings_captured: float | None = None  # fraction of oracle savings, if quality held
    quality_delta_vs_baseline: float | None = None  # pass-rate points vs baseline


def _p95(values: list[float]) -> float:
    return statistics.quantiles(values, n=20)[-1] if len(values) >= 2 else values[0]


def mean_of(records: list[dict], key: str) -> float | None:
    """Mean of ``key`` over the records that have it (None if none do)."""
    values = [r[key] for r in records if r.get(key) is not None]
    return statistics.fmean(values) if values else None


def stronger_passed(comparable: dict[str, list[dict]]) -> dict[str, set[str]]:
    """Per setup, the tasks some costlier setup in the run passed.

    A setup's failure on such a task means it needed a stronger model: a measured misroute,
    unlike the author's difficulty label. "Costlier" is total cost on the compared tasks. The
    oracle is left out as a reference: it only ever reuses another setup's answer.
    """
    totals = {s: sum(r["cost_usd"] for r in recs) for s, recs in comparable.items()}
    passed = {s: {r["task_id"] for r in recs if r["passed"]} for s, recs in comparable.items()}
    return {s: set().union(*(passed[o] for o in comparable
                             if o != ORACLE_SETUP and totals[o] > totals[s]))
            for s in comparable}


def summarise(name: str, records: list[dict],
              stronger: set[str] = frozenset()) -> SetupSummary:
    passed = sum(r["passed"] for r in records)
    cost = sum(r["cost_usd"] for r in records)
    latencies = [r["latency_ms"] for r in records]
    return SetupSummary(
        setup=name,
        tasks=len(records),
        pass_rate=passed / len(records),
        mean_score=statistics.fmean(r["score"] for r in records),
        total_cost_usd=cost,
        cost_per_success_usd=cost / passed if passed else None,
        share_cheap=sum(r.get("tier_used") in CHEAP_TIERS for r in records) / len(records),
        needed_stronger=sum(not r["passed"] and r["task_id"] in stronger for r in records),
        mean_quality=mean_of(records, "quality"),
        mean_pass_rate=mean_of(records, "pass_rate"),
        latency_p50_ms=statistics.median(latencies),
        latency_p95_ms=_p95(latencies),
    )


def load_comparable(run_dir: Path, setups: list[str]) -> tuple[dict[str, list[dict]], int]:
    """Records per setup restricted to tasks every setup completed; also returns #excluded."""
    per_setup = {s: latest_records(run_dir / f"{s}.jsonl") for s in setups}
    usable = [{tid for tid, r in recs.items() if not r.get("error") and r.get("cost_usd") is not None}
              for recs in per_setup.values()]
    common = set.intersection(*usable) if usable else set()
    all_ids = set.union(*(set(r) for r in per_setup.values())) if per_setup else set()
    return ({s: [recs[t] for t in sorted(common)] for s, recs in per_setup.items()},
            len(all_ids - common))


def build_report(run_dir: Path, setups: list[str], baseline: str,
                 group_by: str | None = None) -> tuple[list[SetupSummary], int]:
    comparable, excluded = load_comparable(run_dir, setups)
    stronger = stronger_passed(comparable)
    if group_by:
        comparable = {f"{s} [{key}]": [r for r in recs if r[group_by] == key]
                      for s, recs in comparable.items()
                      for key in sorted({r[group_by] for r in recs})}
    summaries = {name: summarise(name, recs, stronger[name.split(" [")[0]])
                 for name, recs in comparable.items() if recs}

    for name, summary in summaries.items():
        suffix = name[len(name.split(" [")[0]):]  # "" or " [group]"
        base = summaries.get(baseline + suffix)
        oracle = summaries.get(ORACLE_SETUP + suffix)
        if base is None:
            continue
        summary.quality_delta_vs_baseline = summary.pass_rate - base.pass_rate
        if base.total_cost_usd:
            summary.savings_vs_baseline = 1 - summary.total_cost_usd / base.total_cost_usd
        quality_held = (summary.pass_rate
                        >= base.pass_rate - ORACLE_CAPTURE_QUALITY_TOLERANCE)
        if oracle and quality_held and base.total_cost_usd > oracle.total_cost_usd:
            summary.oracle_savings_captured = (
                (base.total_cost_usd - summary.total_cost_usd)
                / (base.total_cost_usd - oracle.total_cost_usd))
    return list(summaries.values()), excluded


def _fmt(value, kind: str) -> str:
    if value is None:
        return "–"
    formats = {"pct": "{:.0%}", "usd": "${:.4f}", "ms": "{:,.0f}", "num": "{:.2f}"}
    if kind == "pts":
        return f"{value * 100:+.0f}"
    return formats.get(kind, "{}").format(value)


COLUMNS = [
    ("setup", "Setup", "str"), ("tasks", "Tasks", "str"), ("pass_rate", "Pass", "pct"),
    ("mean_pass_rate", "Pass rate", "pct"), ("mean_score", "Score", "num"),
    ("mean_quality", "Quality", "num"), ("total_cost_usd", "Cost", "usd"),
    ("cost_per_success_usd", "$/success", "usd"), ("share_cheap", "→cheap", "pct"),
    ("needed_stronger", "Needed stronger", "str"), ("latency_p50_ms", "p50 ms", "ms"),
    ("latency_p95_ms", "p95 ms", "ms"), ("savings_vs_baseline", "Saved", "pct"),
    ("oracle_savings_captured", "% oracle", "pct"), ("quality_delta_vs_baseline", "Δ pass (pts)", "pts"),
]


# Shown only when some setup has a value (e.g. pass rate exists only for combined runs).
OPTIONAL_COLUMNS = {"mean_pass_rate"}


def to_markdown(summaries: list[SetupSummary]) -> str:
    columns = [c for c in COLUMNS if c[0] not in OPTIONAL_COLUMNS
               or any(getattr(s, c[0]) is not None for s in summaries)]
    header = "| " + " | ".join(title for _, title, _ in columns) + " |"
    divider = "|" + "|".join("---" for _ in columns) + "|"
    rows = ["| " + " | ".join(_fmt(getattr(s, key), kind) for key, _, kind in columns) + " |"
            for s in summaries]
    return "\n".join([header, divider, *rows])


def write_csv(summaries: list[SetupSummary], path: Path) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(summaries[0])))
        writer.writeheader()
        writer.writerows(asdict(s) for s in summaries)


def plot_cost_quality(summaries: list[SetupSummary], path: Path) -> bool:
    """Cost vs pass rate scatter. Returns False if matplotlib is not installed."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, ax = plt.subplots(figsize=(7, 5))
    for s in summaries:
        ax.scatter(s.total_cost_usd, s.pass_rate * 100, s=60)
        ax.annotate(s.setup, (s.total_cost_usd, s.pass_rate * 100),
                    textcoords="offset points", xytext=(6, 4), fontsize=9)
    ax.set_xlabel("Total cost (USD)")
    ax.set_ylabel("Pass rate (%)")
    ax.set_title("Cost vs quality by setup")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return True
