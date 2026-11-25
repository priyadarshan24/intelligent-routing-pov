"""Jev (TypeSafe AI): typed questions about a request, answered with probabilities.

Reached via OpenRouter (``OPENROUTER_API_KEY``) or TypeSafe (``TYPESAFE_API_KEY``); both
take the same System One request.

One HTTP call per prompt, the same API jev-router uses, but called directly: the full prompt
is sent (jev-router cuts messages to 2,000 characters, which matters for long real-world
prompts such as large diffs; the seed tasks are all shorter) and the probabilities are kept.

- ``jev``: a choice question, "which model?", over our setups (see ``label_routers``).
- ``jev-score``: a score question, "how demanding?"; Jev's 0-1 position on that scale is a
  score for the two-model replay (see ``routers``).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

import yaml

from .config import CONFIG_DIR
from .dataset import Task
from .providers import ProviderConfigError

# (url, headers, body, timeout) -> (status, body)
Fetch = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]
RETRY_STATUSES = {429, 500, 502, 503, 504}


def _urllib_fetch(url: str, headers: dict[str, str], body: bytes,
                  timeout_s: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class JevClient:
    def __init__(self, config_path: Path = CONFIG_DIR / "jev.yaml", fetch: Fetch | None = None,
                 retries: int = 4):
        self.config = yaml.safe_load(config_path.read_text())
        if os.environ.get("OPENROUTER_API_KEY"):
            self.via, self._key = "openrouter", os.environ["OPENROUTER_API_KEY"]
        elif os.environ.get("TYPESAFE_API_KEY"):
            self.via, self._key = "typesafe", os.environ["TYPESAFE_API_KEY"]
        else:
            raise ProviderConfigError(
                "Jev needs OPENROUTER_API_KEY or TYPESAFE_API_KEY "
                "(prompts are sent to OpenRouter / TypeSafe)")
        self.url = self.config["urls"][self.via]
        self._fetch = fetch or _urllib_fetch
        self._retries = retries

    def ask(self, messages: list[dict[str, str]], questions: dict[str, dict]) -> dict[str, Any]:
        """Answers keyed by question name. Raises on an API error (no silent fallback)."""
        body = json.dumps({
            "model": self.config["model"],
            "state": {"messages": messages,
                      "signals": {"image_input": False, "tools": False,
                                  "message_count": len(messages)}},
            "questions": questions,
        }).encode()
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        for attempt in range(self._retries + 1):
            status, raw = self._fetch(self.url, headers, body, self.config["timeout_s"])
            if status == 200:
                return json.loads(raw)["answers"]
            if status not in RETRY_STATUSES or attempt == self._retries:
                raise RuntimeError(f"Jev API error {status}: {raw[:300]!r}")
            time.sleep(2 ** attempt)
        raise AssertionError("unreachable")


def jev_messages(prompt: str, system: str | None = None) -> list[dict[str, str]]:
    return ([{"role": "system", "text": system}] if system else []) + [
        {"role": "user", "text": prompt}]


def level_probabilities(answer: dict[str, Any], levels: list[str]) -> dict[str, float]:
    """Probability per option/level from a choice or score answer.

    Seen from jev-1.13 (2026-10-09): choice answers key ``probabilities`` by option name;
    score answers key them by position ("0", "1", ...) with a ``legend`` naming each one.
    Other likely shapes are accepted too; a single answer counts as certain.
    """
    legend = answer.get("legend")
    if isinstance(legend, dict) and isinstance(answer.get("probabilities"), dict):
        names = {pos: (v.get("name") if isinstance(v, dict) else v) for pos, v in legend.items()}
        probs = {names.get(pos): float(p) for pos, p in answer["probabilities"].items()}
        if any(level in probs for level in levels):
            return {level: probs.get(level, 0.0) for level in levels}
    for key in ("probabilities", "distribution", "scores"):
        dist = answer.get(key)
        if isinstance(dist, dict) and any(level in dist for level in levels):
            return {level: float(dist.get(level, 0.0)) for level in levels}
        if isinstance(dist, list) and dist and isinstance(dist[0], dict):
            pairs = {d.get("option") or d.get("level") or d.get("label"):
                     d.get("probability", d.get("p")) for d in dist}
            if any(level in pairs for level in levels):
                return {level: float(pairs.get(level) or 0.0) for level in levels}
    for key in ("choice", "level", "score"):
        if answer.get(key) in levels:
            return {level: float(level == answer[key]) for level in levels}
    raise ValueError(f"Can't read level probabilities from Jev answer: {answer!r}")


class JevScorer:
    """``jev-score``: how demanding is the prompt?

    The score is Jev's own ``score`` scaled to 0-1. Jev returns the probability-weighted
    position on the scale (0 = first level ... n-1 = last; 0-2 for low/medium/high), so for
    three levels the score is P(high) + P(medium) / 2. It ranks prompts more finely than
    P(high) alone, which is often exactly 0.
    """

    name = "jev-score"

    def __init__(self, client: JevClient | None = None):
        self._client = client or JevClient()
        spec = self._client.config["score"]
        self.levels = list(spec["levels"])
        # Score questions take an ordered list of levels (choice questions take a mapping).
        self._question = {"difficulty": {
            "type": "score", "instructions": spec["instructions"],
            "criteria": [{"name": k, "description": v} for k, v in spec["levels"].items()]}}

    def score(self, prompt: str) -> float:
        answer = self._client.ask(jev_messages(prompt), self._question)["difficulty"]
        top = len(self.levels) - 1
        if isinstance(answer.get("score"), (int, float)):
            return float(answer["score"]) / top
        probs = level_probabilities(answer, self.levels)   # fallback: same weighting
        return sum(i * probs[lv] for i, lv in enumerate(self.levels)) / top


class JevPicker:
    """``jev``: Jev picks the model itself, among our setups (label router, direct).

    ``variant`` names the config section with the question: ``choice`` (cost-aware wording,
    router ``jev``) or ``choice_neutral`` (correctness-first wording, router ``jev-neutral``).
    Both offer the same models with the same descriptions; only the instruction differs.
    Jev's probability for each model is kept in ``last_extra`` and saved with the label.
    """

    direct = True
    VARIANTS = {"choice": "jev", "choice_neutral": "jev-neutral"}

    def __init__(self, client: JevClient | None = None, variant: str = "choice"):
        self._client = client or JevClient()
        spec = self._client.config[variant]
        self.name = self.cache_name = self.VARIANTS[variant]
        self.models = list(spec["models"])
        self._question = {"model": {"type": "choice", "instructions": spec["instructions"],
                                    "criteria": spec["models"]}}
        self.last_extra: dict = {}

    def label(self, task: Task) -> str:
        answer = self._client.ask(jev_messages(task.prompt, task.system), self._question)["model"]
        probs = level_probabilities(answer, self.models)
        self.last_extra = {"jev_probs": {m: round(p, 4) for m, p in probs.items()},
                           "jev_confidence": answer.get("confidence")}
        return answer["choice"] if answer.get("choice") in self.models else max(probs, key=probs.get)
