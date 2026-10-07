"""Prompt routers, evaluated offline by replay.

A router gives each prompt a score: how much it thinks the strong model is needed
(RouteLLM calls this the strong model's win rate). Prompts scoring at or above a threshold
go to the strong model, the rest to the weak one.

Replay: a baseline run already holds every task answered by both models, so a router's
result at any threshold can be rebuilt from those records with no new model calls. Scoring
the prompts once gives the router's whole cost-quality curve. Thresholds are set by target
share of prompts sent to the strong model, as RouteLLM's own calibration does.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Protocol

from .dataset import Task
from .oracle import build_oracle
from .providers import ProviderConfigError
from .runner import latest_records

ROUTELLM_ROUTERS = {"bert", "mf", "sw_ranking"}
_NEEDS_OPENAI = {"mf", "sw_ranking"}  # these embed prompts with OpenAI's API
DEFAULT_SHARES = [i / 10 for i in range(11)]


class PromptScorer(Protocol):
    name: str

    def score(self, prompt: str) -> float: ...


class RandomScorer:
    """Deterministic pseudo-random scores: the baseline any real router must beat."""

    name = "random"

    def score(self, prompt: str) -> float:
        digest = hashlib.sha256(prompt.encode()).digest()
        return int.from_bytes(digest[:8], "big") / 2**64


class RouteLLMScorer:
    """RouteLLM's pretrained routers (trained on GPT-4 vs Mixtral chat preferences)."""

    def __init__(self, router: str):
        if router not in ROUTELLM_ROUTERS:
            raise ValueError(f"Unknown RouteLLM router '{router}'. Known: {sorted(ROUTELLM_ROUTERS)}")
        if router in _NEEDS_OPENAI and not os.environ.get("OPENAI_API_KEY"):
            raise ProviderConfigError(
                f"RouteLLM '{router}' embeds every prompt with OpenAI's API: set OPENAI_API_KEY "
                "(prompts are sent to OpenAI). The local 'bert' router needs no key.")
        self.name = f"routellm-{router}"
        self._router = router

        # RouteLLM creates an OpenAI client at import time, even when only the local BERT
        # router is used. Give it a placeholder key for the import, then remove it again.
        placeholder = "OPENAI_API_KEY" not in os.environ
        if placeholder:
            os.environ["OPENAI_API_KEY"] = "unused-by-local-router"
        try:
            from routellm.controller import Controller
        finally:
            if placeholder:
                del os.environ["OPENAI_API_KEY"]
        # Model names are irrelevant here: we only use the router's score.
        self._controller = Controller(routers=[router], strong_model="strong", weak_model="weak")

    def score(self, prompt: str) -> float:
        return float(self._controller.routers[self._router].calculate_strong_win_rate(prompt))


def make_scorer(name: str) -> PromptScorer:
    if name == "random":
        return RandomScorer()
    if name.startswith("routellm-"):
        return RouteLLMScorer(name.removeprefix("routellm-"))
    raise ValueError(f"Unknown router '{name}'. Try: random, routellm-bert, routellm-mf")


def score_tasks(tasks: list[Task], scorer: PromptScorer, cache: Path) -> dict[str, dict]:
    """Score each task's prompt once; scores are cached in ``cache`` (JSONL)."""
    scores: dict[str, dict] = {}
    if cache.exists():
        scores = {r["task_id"]: r for r in map(json.loads, cache.read_text().splitlines())}
    pending = [t for t in tasks if t.id not in scores]
    if pending:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with cache.open("a") as out:
            for task in pending:
                started = time.perf_counter()
                value = scorer.score(task.prompt)
                record = {"task_id": task.id, "score": value,
                          "score_ms": (time.perf_counter() - started) * 1000}
                scores[task.id] = record
                out.write(json.dumps(record) + "\n")
    return scores


def replay(run_dir: Path, router: str, scores: dict[str, dict], weak: str, strong: str,
           shares: list[float] = DEFAULT_SHARES) -> tuple[Path, list[str]]:
    """Rebuild the router's results at each strong-model share from baseline records.

    Writes a self-contained folder (weak, strong, pair oracle, one file per share) so the
    standard report works on it. Returns the folder and the setup names in curve order.
    """
    weak_recs, strong_recs = (latest_records(run_dir / f"{s}.jsonl") for s in (weak, strong))
    usable = [tid for tid in weak_recs
              if tid in strong_recs and tid in scores
              and not weak_recs[tid].get("error") and not strong_recs[tid].get("error")]
    ranked = sorted(usable, key=lambda tid: (-scores[tid]["score"], tid))

    out_dir = run_dir / "replay" / f"{router}__{weak}__{strong}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, recs in ((weak, weak_recs), (strong, strong_recs)):
        _write(out_dir / f"{name}.jsonl", [recs[tid] for tid in ranked])
    build_oracle(out_dir, [weak, strong])

    names = []
    for share in shares:
        k = round(share * len(ranked))
        to_strong = set(ranked[:k])
        threshold = scores[ranked[k - 1]]["score"] if k else None
        name = f"{router}@{round(share * 100):03d}"
        records = []
        for tid in ranked:
            base = strong_recs[tid] if tid in to_strong else weak_recs[tid]
            records.append({**base, "setup": name,
                            "latency_ms": base["latency_ms"] + scores[tid]["score_ms"],
                            "router_score": scores[tid]["score"],
                            "router_threshold": threshold})
        _write(out_dir / f"{name}.jsonl", records)
        names.append(name)
    return out_dir, names


def _write(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
