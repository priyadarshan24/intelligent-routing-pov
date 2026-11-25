"""Label routers: name the kind of request, then a policy maps that label to a model.

Unlike score routers (``routers.py``), which choose between two models, a label router can
pick any number of models: it labels each prompt with a route (here, a task type) and a
policy says which model serves that route.

The policy is learned from the baseline run without peeking: for each task, the model for
its route comes from the *other* tasks of that type (leave-one-out). The rule is "the
cheapest model that passed all of them". So a label router is judged on two things:
whether it recognises the kind of request, and whether "kind of request -> model" is a
good rule at all. The ``task-type`` router uses the true task type (a perfect labeller),
which isolates the second question and doubles as the simple DIY router.

Replay works as for score routers: the picked model's saved answer is reused, no model calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import yaml

from .config import CONFIG_DIR
from .dataset import TASK_TYPES, Task
from .oracle import build_oracle
from .providers import ProviderConfigError
from .runner import latest_records

OTHER = "other"


class Labeller(Protocol):
    name: str

    def label(self, task: Task) -> str: ...


class TaskTypeLabeller:
    """The true task type: what an app knows when each feature calls the model itself."""

    name = "task-type"

    def label(self, task: Task) -> str:
        return task.task_type


# Arch-Router's prompt, verbatim from its model card ("works best with our provided prompt").
ARCH_TASK_INSTRUCTION = """
You are a helpful assistant designed to find the best suited route.
You are provided with route description within <routes></routes> XML tags:
<routes>

{routes}

</routes>

<conversation>

{conversation}

</conversation>
"""

ARCH_FORMAT_PROMPT = """
Your task is to decide which route is best suit with user intent on the conversation in <conversation></conversation> XML tags.  Follow the instruction:
1. If the latest intent from user is irrelevant or user intent is full filled, response with other route {"route": "other"}.
2. You must analyze the route descriptions and find the best match route for user latest intent.
3. You only response the name of the route that best matches the user's request, use the exact name in the <routes></routes>.

Based on your analysis, provide your response in the following JSON formats if you decide to match any route:
{"route": "route_name"}
"""


def arch_prompt(routes: list[dict], prompt: str) -> str:
    conversation = [{"role": "user", "content": prompt}]
    return (ARCH_TASK_INSTRUCTION.format(routes=json.dumps(routes),
                                         conversation=json.dumps(conversation))
            + ARCH_FORMAT_PROMPT)


def parse_route(text: str, route_names: set[str]) -> str:
    """The route in the model's reply, or ``other`` if it is missing or unknown."""
    # The model often replies Python-style, with single quotes: {'route': 'sql_generation'}
    match = re.search(r"""["']route["']\s*:\s*["']([^"']*)["']""", text)
    route = match.group(1) if match else OTHER
    return route if route in route_names else OTHER


class ArchRouterLabeller:
    """Katanemo Arch-Router 1.5B, run locally with transformers (prompts stay on this machine)."""

    ROUTE_SETS = {"routes": "arch-router", "seed_routes": "arch-router-seed"}

    def __init__(self, config_path: Path = CONFIG_DIR / "arch_router.yaml",
                 route_set: str = "routes"):
        """``route_set``: ``routes`` (SDLC task sets) or ``seed_routes`` (the 24-task seed set)."""
        config = yaml.safe_load(config_path.read_text())
        self.model_name = config["model"]
        self.routes = [{"name": r["name"], "description": r["description"]}
                       for r in config[route_set]]
        self.route_names = {r["name"] for r in self.routes}
        # Different route descriptions give different labels, so they get their own cache.
        digest = hashlib.sha256(json.dumps(self.routes).encode()).hexdigest()[:8]
        self.name = self.ROUTE_SETS[route_set]
        self.cache_name = f"{self.name}-{digest}"
        self._model = self._tokenizer = None

    def _load(self):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        self._model = AutoModelForCausalLM.from_pretrained(self.model_name, dtype="auto").to(device)
        self._model.eval()

    def reply(self, prompt: str) -> str:
        if self._model is None:
            self._load()
        messages = [{"role": "user", "content": arch_prompt(self.routes, prompt)}]
        inputs = self._tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        ).to(self._model.device)
        # The reply is one short JSON object; greedy decoding keeps labels reproducible.
        output = self._model.generate(**inputs, max_new_tokens=32, do_sample=False)
        return self._tokenizer.decode(output[0][inputs["input_ids"].shape[1]:],
                                      skip_special_tokens=True)

    def label(self, task: Task) -> str:
        return parse_route(self.reply(task.prompt), self.route_names)


class NotDiamondPicker:
    """Not Diamond's pre-trained router. Its label is the pick itself: one of our setups.

    ``tradeoff`` is Not Diamond's own setting: None (quality first, its default), "cost",
    "latency", or an int 0-10 (``cost_quality_tradeoff``: 0 = quality first, 10 = cheapest).
    """

    direct = True   # labels are model setups, not task types

    def __init__(self, tradeoff: str | int | None = None,
                 config_path: Path = CONFIG_DIR / "notdiamond.yaml"):
        key = os.environ.get("NOT_DIAMOND_API_KEY") or os.environ.get("NOTDIAMOND_API_KEY")
        if not key:
            raise ProviderConfigError(
                "Not Diamond needs NOT_DIAMOND_API_KEY (prompts are sent to Not Diamond)")
        from notdiamond import NotDiamond

        self._client = NotDiamond(api_key=key)
        self.to_setup = yaml.safe_load(config_path.read_text())["models"]
        self.tradeoff = tradeoff
        suffix = "" if tradeoff is None else f"-{tradeoff}"
        self.name = self.cache_name = f"notdiamond{suffix}"

    def label(self, task: Task) -> str:
        messages = ([{"role": "system", "content": task.system}] if task.system else []) + [
            {"role": "user", "content": task.prompt}]
        options = ({} if self.tradeoff is None
                   else {"cost_quality_tradeoff": self.tradeoff} if isinstance(self.tradeoff, int)
                   else {"tradeoff": self.tradeoff})
        result = self._client.model_router.select_model(
            messages=messages,
            llm_providers=[{"provider": "anthropic", "model": m} for m in self.to_setup],
            **options)
        # The SDK returns a list of providers, best first (its docs still show ``provider``).
        return self.to_setup[result.providers[0].model]


class OpenRouterAutoPicker:
    """OpenRouter's Auto Router, limited to our models. Its label is the model it picked.

    The router answers the prompt itself, so each request asks for one output token: enough to
    read ``model`` from the response at the cost of the prompt's input tokens. ``cost_tier``
    is OpenRouter's band (low / medium / high / xhigh / max; none behaves roughly like low).
    """

    direct = True

    def __init__(self, cost_tier: str | None = None,
                 config_path: Path = CONFIG_DIR / "openrouter_auto.yaml", fetch=None):
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ProviderConfigError(
                "OpenRouter Auto needs OPENROUTER_API_KEY (prompts are sent to OpenRouter)")
        from .jev import _urllib_fetch

        self.config = yaml.safe_load(config_path.read_text())
        self.to_setup = self.config["models"]
        self.cost_tier = cost_tier
        self.name = self.cache_name = "openrouter-auto" + (f"-{cost_tier}" if cost_tier else "")
        self._key, self._fetch = key, fetch or _urllib_fetch
        self.last_extra: dict = {}

    def label(self, task: Task) -> str:
        plugin = {"id": "auto-router", "allowed_models": list(self.to_setup)}
        if self.cost_tier:
            plugin["cost_tier"] = self.cost_tier
        messages = ([{"role": "system", "content": task.system}] if task.system else []) + [
            {"role": "user", "content": task.prompt}]
        body = json.dumps({"model": "openrouter/auto", "max_tokens": 1, "messages": messages,
                           "plugins": [plugin]}).encode()
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                   "X-OpenRouter-Metadata": "enabled"}   # adds the task type it classified
        status, raw = self._fetch(self.config["url"], headers, body, self.config["timeout_s"])
        if status != 200:
            raise RuntimeError(f"OpenRouter error {status}: {raw[:300]!r}")
        reply = json.loads(raw)
        picked = reply["model"]
        if picked not in self.to_setup:   # allowed_models ignored: don't guess, stop
            raise RuntimeError(f"OpenRouter Auto picked {picked}, outside our models")
        self.last_extra = {"or_task_type": _find_key(reply.get("openrouter_metadata"), "task_type"),
                           "or_cost_usd": (reply.get("usage") or {}).get("cost")}
        return self.to_setup[picked]


def _find_key(node, key: str):
    """First value under ``key`` anywhere in nested dicts/lists (None if absent)."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            found = _find_key(item, key)
            if found is not None:
                return found
    return None


def make_labeller(name: str) -> Labeller | None:
    """A label router by name, or None if ``name`` is a score router.

    Not Diamond: ``notdiamond`` (quality first), ``notdiamond-cost``, ``notdiamond-latency``,
    or ``notdiamond-0`` .. ``notdiamond-10`` (cost/quality blend, 10 = cheapest).
    """
    if name == "task-type":
        return TaskTypeLabeller()
    if name == "arch-router":
        return ArchRouterLabeller()
    if name == "arch-router-seed":
        return ArchRouterLabeller(route_set="seed_routes")
    if name in ("jev", "jev-neutral"):
        from .jev import JevPicker
        return JevPicker(variant="choice" if name == "jev" else "choice_neutral")
    if name == "openrouter-auto":
        return OpenRouterAutoPicker()
    if name.startswith("openrouter-auto-"):
        return OpenRouterAutoPicker(name.removeprefix("openrouter-auto-"))
    if name == "notdiamond":
        return NotDiamondPicker()
    if name.startswith("notdiamond-"):
        tradeoff = name.removeprefix("notdiamond-")
        return NotDiamondPicker(int(tradeoff) if tradeoff.isdigit() else tradeoff)
    return None


def label_tasks(tasks: list[Task], labeller: Labeller, cache: Path) -> dict[str, dict]:
    """Label each task once; labels are cached in ``cache`` (JSONL)."""
    labels: dict[str, dict] = {}
    if cache.exists():
        labels = {r["task_id"]: r for r in map(json.loads, cache.read_text().splitlines())}
    pending = [t for t in tasks if t.id not in labels]
    if pending:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with cache.open("a") as out:
            for task in pending:
                started = time.perf_counter()
                route = labeller.label(task)
                record = {"task_id": task.id, "route": route,
                          "label_ms": (time.perf_counter() - started) * 1000,
                          **getattr(labeller, "last_extra", {})}
                labels[task.id] = record
                out.write(json.dumps(record) + "\n")
    return labels


def learned_pick(route: str, task_id: str, tasks: list[Task], results: dict[str, dict],
                 models: list[str]) -> str:
    """Model for ``route``, learned from the other tasks of that type (leave-one-out).

    ``models`` are ordered cheapest first. The pick is the cheapest model that passed every other
    task of this type, else the one that passed most. Unknown routes go to the strongest.
    """
    others = [t.id for t in tasks if t.task_type == route and t.id != task_id]
    if route not in TASK_TYPES or not others:
        return models[-1]
    passes = {m: sum(bool(results[m][tid]["passed"]) for tid in others) for m in models}
    for m in models:
        if passes[m] == len(others):
            return m
    return max(models, key=lambda m: passes[m])  # ties: the first (cheapest) wins


@dataclass
class LabelVerdict:
    """How a label router's picks compare with the oracle's (any number of models)."""

    out_dir: Path
    models: list[str]
    task_ids: list[str]
    labels: dict[str, dict]
    picks: dict[str, str]              # task id -> picked model setup
    oracle: dict[str, dict]
    label_correct: int                 # route == true task type
    agree: int                         # picked the oracle's model
    wasted: list[str]                  # picked a pricier model than needed, answer still right
    wasted_usd: float
    wrong: list[str]                   # picked model failed, a cheaper or other one passed
    unsolved: list[str]                # no model passed: not the router's fault
    records: list[dict]                # the router's answers, for the bottom-line numbers
    single: dict[str, list[dict]]      # each model's answers on the same tasks


def label_replay(run_dir: Path, router: str, tasks: list[Task], labels: dict[str, dict],
                 models: list[str], direct: bool = False) -> LabelVerdict:
    """Pick a model per task from its label and compare with the oracle over ``models``.

    ``direct``: the label already is the model setup (routers that pick a model themselves).
    """
    results = {m: latest_records(run_dir / f"{m}.jsonl") for m in models}
    # Cheapest first, by what each model actually cost on this run.
    models = sorted(models, key=lambda m: sum(r.get("cost_usd") or 0 for r in results[m].values()))
    task_ids = [t.id for t in tasks if t.id in labels
                and all(t.id in results[m] and not results[m][t.id].get("error") for m in models)]
    usable = [t for t in tasks if t.id in set(task_ids)]

    out_dir = run_dir / "replay" / f"{router}__{'__'.join(models)}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for m in models:
        _write(out_dir / f"{m}.jsonl", [results[m][tid] for tid in task_ids])
    oracle = latest_records(build_oracle(out_dir, models))

    picks = {t.id: labels[t.id]["route"] if direct
             else learned_pick(labels[t.id]["route"], t.id, usable, results, models)
             for t in usable}
    label_correct = sum(labels[t.id]["route"] == t.task_type for t in usable)
    agree, wasted, wrong, unsolved, wasted_usd, records = 0, [], [], [], 0.0, []
    for tid in task_ids:
        picked, best = results[picks[tid]][tid], oracle[tid]
        if picks[tid] == best["oracle_source"]:
            agree += 1
        elif not best["passed"]:
            unsolved.append(tid)
        elif picked["passed"]:
            wasted.append(tid)
            wasted_usd += picked["cost_usd"] - best["cost_usd"]
        else:
            wrong.append(tid)
        records.append({**picked, "setup": router, "router_route": labels[tid]["route"],
                        "latency_ms": picked["latency_ms"] + labels[tid]["label_ms"]})
    _write(out_dir / f"{router}.jsonl", records)
    single = {m: [results[m][tid] for tid in task_ids] for m in models}
    return LabelVerdict(out_dir, models, task_ids, labels, picks, oracle, label_correct,
                        agree, wasted, wasted_usd, wrong, unsolved, records, single)


def _write(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
