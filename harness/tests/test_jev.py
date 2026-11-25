"""Jev routers against a fake TypeSafe API (no network, no key needed)."""

import json

import pytest

from routing_eval.cli import DEFAULT_DATA
from routing_eval.dataset import load_tasks
from routing_eval.jev import JevClient, JevPicker, JevScorer, level_probabilities
from routing_eval.label_routers import make_labeller
from routing_eval.providers import ProviderConfigError
from routing_eval.routers import make_scorer

TASKS = load_tasks(DEFAULT_DATA)


class FakeApi:
    """Records each request; answers with a canned reply (or a sequence of statuses)."""

    def __init__(self, answers, statuses=(200,)):
        self.answers, self.statuses, self.requests = answers, list(statuses), []

    def __call__(self, url, headers, body, timeout):
        self.requests.append({"url": url, "headers": headers, "body": json.loads(body)})
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return status, json.dumps({"answers": self.answers}).encode()


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")


def test_needs_a_key(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY")
    with pytest.raises(ProviderConfigError, match="OPENROUTER_API_KEY or TYPESAFE_API_KEY"):
        JevClient()


def test_openrouter_key_goes_to_openrouter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    api = FakeApi({"model": {"choice": "api-cheapest"}})
    JevPicker(JevClient(fetch=api)).label(TASKS[0])
    req = api.requests[0]
    assert req["url"] == "https://openrouter.ai/api/v1/systemone"
    assert req["headers"]["Authorization"] == "Bearer or-key"
    assert req["body"]["model"] == "jev-1.13"


def test_typesafe_key_goes_to_typesafe():
    api = FakeApi({"model": {"choice": "api-cheapest"}})
    JevPicker(JevClient(fetch=api)).label(TASKS[0])
    assert api.requests[0]["url"] == "https://api.typesafe.ai/v1/systemone"


def test_picker_sends_full_prompt_and_our_models():
    from dataclasses import replace

    long_task = replace(TASKS[0], prompt="Review this diff:\n" + "x = 1\n" * 1000)
    api = FakeApi({"model": {"choice": "api-mid"}})
    picker = JevPicker(JevClient(fetch=api))
    assert picker.label(long_task) == "api-mid"
    req = api.requests[0]
    assert req["headers"]["Authorization"] == "Bearer test-key"
    assert req["body"]["state"]["messages"][-1] == {"role": "user", "text": long_task.prompt}
    assert len(long_task.prompt) > 2000   # jev-router would have cut this at 2,000 characters
    question = req["body"]["questions"]["model"]
    assert question["type"] == "choice"
    assert list(question["criteria"]) == ["api-cheapest", "api-mid", "api-strong"]


def test_picker_falls_back_to_most_likely_model():
    api = FakeApi({"model": {"probabilities": {"api-cheapest": 0.2, "api-mid": 0.1, "api-strong": 0.7}}})
    assert JevPicker(JevClient(fetch=api)).label(TASKS[0]) == "api-strong"


# Real jev-1.13 score answer (2026-10-09), shortened
# Its "score" is the weighted position on the 0..2 scale: 0*0.82 + 1*0.18 + 2*0 = 0.18.
REAL_SCORE = {"type": "score", "score": 0.18, "confidence": 0.88,
              "legend": {"0": {"name": "low"}, "1": {"name": "medium"}, "2": {"name": "high"}},
              "probabilities": {"0": 0.82, "1": 0.18, "2": 0}}


def test_scorer_uses_jevs_score_and_sends_ordered_levels():
    api = FakeApi({"difficulty": REAL_SCORE})
    scorer = JevScorer(JevClient(fetch=api))
    assert scorer.score("Write a SQL query") == pytest.approx(0.09)   # 0.18 / 2: scaled to 0-1
    question = api.requests[0]["body"]["questions"]["difficulty"]
    assert question["type"] == "score"
    assert [c["name"] for c in question["criteria"]] == ["low", "medium", "high"]


def test_scorer_falls_back_to_weighted_position():
    api = FakeApi({"difficulty": {k: v for k, v in REAL_SCORE.items() if k != "score"}})
    assert JevScorer(JevClient(fetch=api)).score("x") == pytest.approx(0.09)


@pytest.mark.parametrize("answer, expected", [
    (REAL_SCORE, 0.0),
    ({"probabilities": {"low": 0.2, "medium": 0.3, "high": 0.5}}, 0.5),
    ({"distribution": [{"option": "low", "probability": 0.7}, {"option": "high", "probability": 0.3}]}, 0.3),
    ({"choice": "high"}, 1.0),
    ({"level": "low"}, 0.0),
])
def test_level_probabilities_accepts_likely_shapes(answer, expected):
    assert level_probabilities(answer, ["low", "medium", "high"])["high"] == pytest.approx(expected)


def test_unreadable_answer_fails_loudly():
    with pytest.raises(ValueError, match="Can't read"):
        level_probabilities({"something": "else"}, ["low", "high"])


def test_retries_rate_limits_then_raises_on_other_errors(monkeypatch):
    monkeypatch.setattr("routing_eval.jev.time.sleep", lambda s: None)
    api = FakeApi({"model": {"choice": "api-cheapest"}}, statuses=[429, 503, 200])
    assert JevPicker(JevClient(fetch=api)).label(TASKS[0]) == "api-cheapest"
    assert len(api.requests) == 3
    with pytest.raises(RuntimeError, match="Jev API error 401"):
        JevPicker(JevClient(fetch=FakeApi({}, statuses=[401]))).label(TASKS[0])


def test_picker_keeps_probabilities_for_the_label_cache():
    api = FakeApi({"model": {"choice": "api-mid", "confidence": 0.8,
                             "probabilities": {"api-cheapest": 0.3, "api-mid": 0.6, "api-strong": 0.1}}})
    picker = JevPicker(JevClient(fetch=api))
    assert picker.label(TASKS[0]) == "api-mid"
    assert picker.last_extra == {"jev_probs": {"api-cheapest": 0.3, "api-mid": 0.6, "api-strong": 0.1},
                                 "jev_confidence": 0.8}


def test_neutral_variant_changes_only_the_instruction():
    cost, neutral = FakeApi({"model": {"choice": "api-mid"}}), FakeApi({"model": {"choice": "api-mid"}})
    JevPicker(JevClient(fetch=cost)).label(TASKS[0])
    picker = JevPicker(JevClient(fetch=neutral), variant="choice_neutral")
    picker.label(TASKS[0])
    a, b = cost.requests[0]["body"]["questions"]["model"], neutral.requests[0]["body"]["questions"]["model"]
    assert a["criteria"] == b["criteria"] and list(b["criteria"]) == ["api-cheapest", "api-mid", "api-strong"]
    assert a["instructions"] != b["instructions"] and "most likely to answer" in b["instructions"]
    assert picker.name == picker.cache_name == "jev-neutral"


def test_router_names_are_wired():
    assert make_labeller("jev").name == "jev"
    assert make_labeller("jev-neutral").name == "jev-neutral"
    assert make_scorer("jev-score").name == "jev-score"
