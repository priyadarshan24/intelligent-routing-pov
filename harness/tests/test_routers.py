"""Router replay on a fake baseline run (no network, no RouteLLM download)."""

import pytest

from routing_eval.cli import DEFAULT_DATA
from routing_eval.config import load_catalog, load_setups
from routing_eval.dataset import load_tasks
from routing_eval.providers import FakeProvider, ProviderConfigError
from routing_eval.report import build_report
from routing_eval.routers import RandomScorer, RouteLLMScorer, replay, score_tasks
from routing_eval.runner import load_results, run_setup

TASKS = load_tasks(DEFAULT_DATA)


@pytest.fixture
def run_dir(tmp_path):
    catalog, setups = load_catalog(), load_setups()
    fake = FakeProvider(TASKS)
    for name in ("fake-cheap", "fake-strong"):
        run_setup(TASKS, setups[name], catalog, lambda _: fake, tmp_path,
                  judge_model="fake-strong", concurrency=2)
    return tmp_path


def difficulty_scores():
    """A 'perfect' router for the fake models: hard and medium need the strong model."""
    rank = {"easy": 0.1, "medium": 0.6, "hard": 0.9}
    return {t.id: {"task_id": t.id, "score": rank[t.difficulty], "score_ms": 2.0} for t in TASKS}


def test_share_zero_is_all_weak_and_hundred_is_all_strong(run_dir):
    out, names = replay(run_dir, "r", difficulty_scores(), "fake-cheap", "fake-strong")
    assert names[0] == "r@000" and names[-1] == "r@100"
    assert {r["model_used"] for r in load_results(out / "r@000.jsonl")} == {"fake-cheap"}
    assert {r["model_used"] for r in load_results(out / "r@100.jsonl")} == {"fake-strong"}


def test_highest_scores_go_to_the_strong_model(run_dir):
    out, _ = replay(run_dir, "r", difficulty_scores(), "fake-cheap", "fake-strong",
                    shares=[16 / 24])
    records = load_results(out / "r@067.jsonl")
    for r in records:
        expected = "fake-cheap" if r["difficulty"] == "easy" else "fake-strong"
        assert r["model_used"] == expected
    assert all(r["router_threshold"] == 0.6 for r in records)


def test_router_latency_is_added(run_dir):
    out, _ = replay(run_dir, "r", difficulty_scores(), "fake-cheap", "fake-strong", shares=[0])
    weak = {r["task_id"]: r for r in load_results(out / "fake-cheap.jsonl")}
    for r in load_results(out / "r@000.jsonl"):
        assert r["latency_ms"] == pytest.approx(weak[r["task_id"]]["latency_ms"] + 2.0)


def test_perfect_router_captures_all_oracle_savings(run_dir):
    out, names = replay(run_dir, "r", difficulty_scores(), "fake-cheap", "fake-strong",
                        shares=[16 / 24])
    summaries, _ = build_report(out, ["fake-cheap", *names, "fake-strong", "oracle"],
                                baseline="fake-strong")
    point = next(s for s in summaries if s.setup == names[0])
    assert point.pass_rate == 1.0
    assert point.oracle_savings_captured == pytest.approx(1.0)


def test_scores_are_cached(tmp_path):
    calls = []

    class Counting(RandomScorer):
        def score(self, prompt):
            calls.append(prompt)
            return super().score(prompt)

    cache = tmp_path / "scores.jsonl"
    first = score_tasks(TASKS[:3], Counting(), cache)
    again = score_tasks(TASKS[:3], Counting(), cache)
    assert len(calls) == 3 and first.keys() == again.keys()


def test_random_scorer_is_deterministic_and_in_range():
    s = RandomScorer()
    assert s.score("abc") == s.score("abc")
    assert 0 <= s.score("abc") < 1


def test_routellm_embedding_routers_need_openai_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ProviderConfigError, match="OPENAI_API_KEY"):
        RouteLLMScorer("mf")
