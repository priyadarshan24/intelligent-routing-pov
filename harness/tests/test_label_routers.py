"""Label routers on a fake baseline run (no network, no Arch-Router download)."""

import json

import pytest

from routing_eval.cli import DEFAULT_DATA, main
from routing_eval.config import load_catalog, load_setups
from routing_eval.dataset import load_tasks
from routing_eval.label_routers import (make_labeller, OTHER, ArchRouterLabeller, TaskTypeLabeller, arch_prompt,
                                        label_replay, label_tasks, learned_pick, parse_route)
from routing_eval.providers import FakeProvider
from routing_eval.runner import latest_records, run_setup

TASKS = load_tasks(DEFAULT_DATA)
MODELS = ["fake-cheap", "fake-strong"]


@pytest.fixture
def run_dir(tmp_path):
    catalog, setups = load_catalog(), load_setups()
    fake = FakeProvider(TASKS)
    for name in MODELS:
        run_setup(TASKS, setups[name], catalog, lambda _: fake, tmp_path,
                  judge_model="fake-strong", concurrency=2)
    return tmp_path


def labels_from(labeller, tasks=TASKS):
    return {t.id: {"task_id": t.id, "route": labeller.label(t), "label_ms": 1.0} for t in tasks}


def test_pick_is_learned_without_the_task_itself(run_dir):
    # fake-cheap passes only easy tasks. For an easy task, the other two of its type are
    # medium and hard, which fake-cheap failed: the learned pick is the strong model.
    results = {m: latest_records(run_dir / f"{m}.jsonl") for m in MODELS}
    easy = next(t for t in TASKS if t.difficulty == "easy")
    assert results["fake-cheap"][easy.id]["passed"]
    assert learned_pick(easy.task_type, easy.id, TASKS, results, MODELS) == "fake-strong"


def test_task_type_router_on_fake_models(run_dir):
    v = label_replay(run_dir, "task-type", TASKS, labels_from(TaskTypeLabeller()), MODELS)
    easy = {t.id for t in TASKS if t.difficulty == "easy"}
    assert v.label_correct == 24
    assert set(v.picks.values()) == {"fake-strong"}   # every type has a task cheap failed
    assert set(v.wasted) == easy and v.wasted_usd > 0  # cheap was enough for the easy ones
    assert v.wrong == [] and v.agree == 16
    assert all(r["passed"] for r in v.records)


def test_unknown_route_goes_to_strongest_model(run_dir):
    class Lost:
        name = "lost"

        def label(self, task):
            return OTHER

    v = label_replay(run_dir, "lost", TASKS, labels_from(Lost()), MODELS)
    assert v.label_correct == 0
    assert set(v.picks.values()) == {"fake-strong"}


def test_models_are_ordered_cheapest_first(run_dir):
    v = label_replay(run_dir, "task-type", TASKS, labels_from(TaskTypeLabeller()),
                     ["fake-strong", "fake-cheap"])
    assert v.models == MODELS


def test_labels_are_cached(tmp_path):
    calls = []

    class Counting(TaskTypeLabeller):
        def label(self, task):
            calls.append(task.id)
            return super().label(task)

    cache = tmp_path / "labels.jsonl"
    label_tasks(TASKS[:3], Counting(), cache)
    again = label_tasks(TASKS[:3], Counting(), cache)
    assert len(calls) == 3 and len(again) == 3


def test_parse_route():
    names = {"sql_generation", "user_story"}
    assert parse_route('{"route": "sql_generation"}', names) == "sql_generation"
    assert parse_route('```json\n{"route":"user_story"}\n```', names) == "user_story"
    assert parse_route("{'route': 'sql_generation'}", names) == "sql_generation"
    assert parse_route('{"route": "other"}', names) == OTHER
    assert parse_route('{"route": "made_up"}', names) == OTHER
    assert parse_route("no json here", names) == OTHER


def test_arch_prompt_has_routes_and_conversation():
    labeller = ArchRouterLabeller()   # reads the config only; the model loads on first use
    text = arch_prompt(labeller.routes, "Write a SQL query for top customers")
    assert '"name": "sql_generation"' in text
    assert json.dumps([{"role": "user", "content": "Write a SQL query for top customers"}]) in text
    assert text.rstrip().endswith('{"route": "route_name"}')
    assert labeller.route_names == {r["name"] for r in labeller.routes}


def test_arch_router_route_sets_match_the_task_sets():
    from routing_eval.config import CONFIG_DIR
    from routing_eval.dataset import load_tasks
    sdlc, seed = ArchRouterLabeller(), make_labeller("arch-router-seed")
    assert (sdlc.name, seed.name) == ("arch-router", "arch-router-seed")
    assert sdlc.cache_name != seed.cache_name
    for data, labeller in (("sdlc.yaml", sdlc), ("sdlc_hard.yaml", sdlc), ("seed.yaml", seed)):
        types = {t.task_type for t in load_tasks(CONFIG_DIR.parent / "data" / data)}
        assert types == labeller.route_names or types <= labeller.route_names
    # No route without tasks: those would fall back to the strongest model.
    sdlc_types = {t.task_type for f in ("sdlc.yaml", "sdlc_hard.yaml")
                  for t in load_tasks(CONFIG_DIR.parent / "data" / f)}
    assert sdlc.route_names == sdlc_types


def test_arch_router_labels_from_its_reply(monkeypatch):
    labeller = ArchRouterLabeller()
    monkeypatch.setattr(labeller, "reply", lambda prompt: '{"route": "rag_qa"}')
    assert labeller.label(TASKS[0]) == "rag_qa"


def test_replay_cli_for_label_router(run_dir, monkeypatch, capsys):
    monkeypatch.setattr("routing_eval.cli.RESULTS_DIR", run_dir.parent)
    code = main(["replay", "--run-name", run_dir.name, "--router", "task-type",
                 "--models", *MODELS])
    out = capsys.readouterr().out
    assert code == 0
    assert "matched the true task type on 24/24" in out
    assert "picked the same model as the oracle on 16/24" in out
    assert (run_dir / "replay" / "task-type__fake-cheap__fake-strong" / "picks.csv").exists()


def test_two_model_router_still_needs_weak_and_strong(run_dir, monkeypatch, capsys):
    monkeypatch.setattr("routing_eval.cli.RESULTS_DIR", run_dir.parent)
    assert main(["replay", "--run-name", run_dir.name, "--router", "random"]) == 2
    assert "--weak and --strong" in capsys.readouterr().err


def test_notdiamond_needs_a_key(monkeypatch):
    from routing_eval.label_routers import NotDiamondPicker
    from routing_eval.providers import ProviderConfigError

    monkeypatch.delenv("NOT_DIAMOND_API_KEY", raising=False)
    monkeypatch.delenv("NOTDIAMOND_API_KEY", raising=False)
    with pytest.raises(ProviderConfigError, match="NOT_DIAMOND_API_KEY"):
        NotDiamondPicker()


def test_notdiamond_pick_maps_to_our_setup_and_sends_the_options(monkeypatch):
    pytest.importorskip("notdiamond")
    from types import SimpleNamespace

    from routing_eval.label_routers import NotDiamondPicker, make_labeller

    monkeypatch.setenv("NOT_DIAMOND_API_KEY", "test-key")
    sent = {}

    def select_model(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(providers=[SimpleNamespace(model="claude-sonnet-4.6")])

    picker = make_labeller("notdiamond-5")
    assert isinstance(picker, NotDiamondPicker) and picker.name == "notdiamond-5"
    monkeypatch.setattr(picker, "_client",
                        SimpleNamespace(model_router=SimpleNamespace(select_model=select_model)))
    task = next(t for t in TASKS if t.system) if any(t.system for t in TASKS) else TASKS[0]
    assert picker.label(task) == "api-mid"
    assert sent["cost_quality_tradeoff"] == 5 and "tradeoff" not in sent
    assert sent["messages"][-1] == {"role": "user", "content": task.prompt}
    assert {p["model"] for p in sent["llm_providers"]} == {
        "claude-haiku-4-5-20251001", "claude-sonnet-4.6", "claude-opus-4.7"}
    assert make_labeller("notdiamond-cost").tradeoff == "cost"
    assert make_labeller("notdiamond").tradeoff is None


def test_direct_picks_are_used_as_is(run_dir):
    labels = {t.id: {"task_id": t.id, "route": "fake-cheap", "label_ms": 1.0} for t in TASKS}
    v = label_replay(run_dir, "picker", TASKS, labels, MODELS, direct=True)
    easy = {t.id for t in TASKS if t.difficulty == "easy"}
    assert set(v.picks.values()) == {"fake-cheap"}
    assert v.agree == len(easy) and len(v.wrong) == 24 - len(easy)


def test_openrouter_auto_reads_pick_with_one_token(monkeypatch):
    from routing_eval.label_routers import OpenRouterAutoPicker, make_labeller

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    sent = []

    def fetch(url, headers, body, timeout):
        sent.append({"url": url, "headers": headers, "body": json.loads(body)})
        reply = {"model": "anthropic/claude-opus-5.5", "usage": {"cost": 0.0001},
                 "openrouter_metadata": {"pipeline": [{"stage": "router",
                                                       "data": {"task_type": "code:debugging"}}]}}
        return 200, json.dumps(reply).encode()

    picker = OpenRouterAutoPicker("high", fetch=fetch)
    assert picker.label(TASKS[0]) == "api-strong"
    body = sent[0]["body"]
    assert body["model"] == "openrouter/auto" and body["max_tokens"] == 1
    assert body["plugins"] == [{"id": "auto-router", "cost_tier": "high", "allowed_models": [
        "anthropic/claude-haiku-5.5", "anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5"]}]
    assert sent[0]["headers"]["X-OpenRouter-Metadata"] == "enabled"
    assert picker.last_extra == {"or_task_type": "code:debugging", "or_cost_usd": 0.0001}
    assert make_labeller("openrouter-auto").cost_tier is None
    assert make_labeller("openrouter-auto-max").name == "openrouter-auto-max"


def test_openrouter_auto_stops_on_a_model_outside_ours(monkeypatch):
    from routing_eval.label_routers import OpenRouterAutoPicker

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    picker = OpenRouterAutoPicker(fetch=lambda *a: (200, b'{"model": "openai/gpt-5.1"}'))
    with pytest.raises(RuntimeError, match="outside our models"):
        picker.label(TASKS[0])


def test_extra_fields_are_cached_with_labels(tmp_path):
    class WithExtra(TaskTypeLabeller):
        last_extra = {"note": "x"}

    labels = label_tasks(TASKS[:1], WithExtra(), tmp_path / "l.jsonl")
    assert labels[TASKS[0].id]["note"] == "x"
