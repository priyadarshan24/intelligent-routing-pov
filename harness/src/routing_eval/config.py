"""Model catalog and setup definitions loaded from config/*.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

HARNESS_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = HARNESS_ROOT / "config"
_REGION_PREFIXES = ("us.", "eu.", "apac.", "global.")


@dataclass(frozen=True)
class ModelSpec:
    key: str
    provider: str
    model_id: str
    tier: str
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float = 0.0
    cache_write_per_mtok: float = 0.0

    def cost(self, input_tokens: int, output_tokens: int,
             cache_read_tokens: int = 0, cache_write_tokens: int = 0) -> float:
        return (input_tokens * self.input_per_mtok
                + output_tokens * self.output_per_mtok
                + cache_read_tokens * self.cache_read_per_mtok
                + cache_write_tokens * self.cache_write_per_mtok) / 1_000_000


@dataclass(frozen=True)
class Setup:
    name: str
    type: str  # single_model | bedrock_router
    model: str | None = None
    router_arn: str | None = None
    # Room for models that reason before answering; 16k cut off Haiku 5.5 on long tasks
    # (sdlc-pilot, 2026-10-09). Costs nothing unless used.
    max_tokens: int = 32000
    additional_fields: dict[str, Any] = field(default_factory=dict)


class Catalog:
    def __init__(self, models: dict[str, ModelSpec], judge_model: str):
        self.models = models
        self.judge_model = judge_model

    def __getitem__(self, key: str) -> ModelSpec:
        if key not in self.models:
            raise KeyError(f"Unknown model '{key}'. Known: {sorted(self.models)}")
        return self.models[key]

    def resolve(self, invoked_model_id: str, provider: str | None = None) -> ModelSpec | None:
        """Map a model id reported by a router (often a full ARN) back to a catalog entry.

        Only entries of ``provider`` are considered (the same model is priced differently
        per provider). Longest match wins, so "claude-sonnet-5-5" is not mistaken for
        "claude-sonnet-5".
        """
        best: ModelSpec | None = None
        best_len = 0
        for spec in self.models.values():
            if provider and spec.provider != provider:
                continue
            bare = spec.model_id
            for prefix in _REGION_PREFIXES:
                bare = bare.removeprefix(prefix)
            if bare in invoked_model_id and len(bare) > best_len:
                best, best_len = spec, len(bare)
        return best


def load_catalog(path: Path = CONFIG_DIR / "models.yaml") -> Catalog:
    raw = yaml.safe_load(path.read_text())
    models = {key: ModelSpec(key=key, **spec) for key, spec in raw["models"].items()}
    return Catalog(models, judge_model=raw["judge"]["model"])


def load_setups(path: Path = CONFIG_DIR / "setups.yaml") -> dict[str, Setup]:
    raw = yaml.safe_load(path.read_text())
    return {name: Setup(name=name, **spec) for name, spec in raw["setups"].items()}
