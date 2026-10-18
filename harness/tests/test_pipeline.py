"""End-to-end with the offline FakeProvider: run -> oracle -> report -> calibrate."""

import csv
import json

import pytest

from routing_eval.calibrate import compare, export_sample, spearman
from routing_eval.cli import DEFAULT_DATA
from routing_eval.config import ModelSpec, Setup, load_catalog, load_setups
from routing_eval.dataset import load_tasks
from routing_eval.oracle import build_oracle
from routing_eval.providers import Completion, FakeProvider
from routing_eval.report import build_report, to_markdown
from routing_eval.runner import latest_records, load_results, run_setup

TASKS = load_tasks(DEFAULT_DATA)


@pytest.fixture
def run_dir(tmp_path):
    catalog, setups = load_catalog(), load_setups()
    fake = FakeProvider(TASKS)
    for name in ("fake-cheap", "fake-strong"):
        run_setup(TASKS, setups[name], catalog, lambda _: fake, tmp_path,
                  judge_model="fake-strong", concurrency=2)
    build_oracle(tmp_path, ["fake-cheap", "fake-strong"])
    return tmp_path


def test_records_have_cost_and_grades(run_dir):
    records = load_results(run_dir / "fake-strong.jsonl")
    assert len(records) == len(TASKS)
    assert all(r["error"] is None and r["cost_usd"] > 0 for r in records)
    assert all(r["passed"] for r in records), [r["task_id"] for r in records if not r["passed"]]
    judged = [r for r in records if "judge_score" in r["grade_detail"]]
    assert judged and all(r["judge_cost_usd"] > 0 for r in judged)


def test_cheap_model_only_passes_easy_tasks(run_dir):
    records = load_results(run_dir / "fake-cheap.jsonl")
    assert {r["difficulty"] for r in records if r["passed"]} == {"easy"}


def test_oracle_picks_cheap_for_easy_and_strong_otherwise(run_dir):
    oracle = latest_records(run_dir / "oracle.jsonl")
    for task in TASKS:
        expected = "fake-cheap" if task.difficulty == "easy" else "fake-strong"
        assert oracle[task.id]["model_used"] == expected
        assert oracle[task.id]["passed"]


def test_report_savings_and_oracle_capture(run_dir):
    summaries, excluded = build_report(run_dir, ["fake-cheap", "fake-strong", "oracle"],
                                       baseline="fake-strong")
    by_name = {s.setup: s for s in summaries}
    assert excluded == 0
    assert by_name["fake-strong"].savings_vs_baseline == 0
    assert by_name["oracle"].oracle_savings_captured == pytest.approx(1.0)
    assert by_name["oracle"].pass_rate == 1.0
    assert by_name["fake-cheap"].oracle_savings_captured is None  # saved money by failing
    assert by_name["fake-cheap"].needed_stronger == 16  # fails medium + hard; strong passed them
    assert by_name["fake-strong"].needed_stronger == 0 and by_name["oracle"].needed_stronger == 0
    assert "| oracle |" in to_markdown(summaries)


def test_report_group_by_difficulty(run_dir):
    summaries, _ = build_report(run_dir, ["fake-cheap", "fake-strong", "oracle"],
                                baseline="fake-strong", group_by="difficulty")
    by_name = {s.setup: s for s in summaries}
    assert by_name["fake-cheap [easy]"].quality_delta_vs_baseline == 0
    assert by_name["fake-cheap [hard]"].pass_rate == 0


def test_run_is_resumable_and_retries_errors(tmp_path):
    catalog, setups = load_catalog(), load_setups()
    calls = []
    failed = []

    class Flaky(FakeProvider):
        def complete(self, model_id, prompt, **kw):
            calls.append(prompt)
            if not failed:
                failed.append(prompt)
                raise RuntimeError("throttled")
            return super().complete(model_id, prompt, **kw)

    tasks = [t for t in TASKS if t.grader["type"] != "llm_judge"][:3]
    provider = Flaky(tasks)
    run_setup(tasks, setups["fake-strong"], catalog, lambda _: provider, tmp_path, concurrency=1,
              quality=False)
    first = load_results(tmp_path / "fake-strong.jsonl")
    assert sum(bool(r["error"]) for r in first) == 1

    calls.clear()
    run_setup(tasks, setups["fake-strong"], catalog, lambda _: provider, tmp_path, concurrency=1,
              quality=False)
    assert len(calls) == 1  # only the failed task re-ran
    latest = latest_records(tmp_path / "fake-strong.jsonl")
    assert all(not r["error"] for r in latest.values())


def test_router_setup_costs_the_model_the_router_picked(tmp_path):
    catalog = load_catalog()
    router = Setup(name="router", type="bedrock_router",
                   router_arn="arn:aws:bedrock:us-east-1:123:default-prompt-router/anthropic.claude:1")

    class FakeRouter:
        def complete(self, model_id, prompt, **kw):
            assert model_id == router.router_arn
            return Completion(text="```python\nimport re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')\n```",
                              input_tokens=1000, output_tokens=100, latency_ms=5,
                              stop_reason="end_turn",
                              invoked_model_id="arn:aws:bedrock:us-east-1:123:inference-profile/"
                                               "us.anthropic.claude-haiku-4-5-20251001-v1:0")

    task = next(t for t in TASKS if t.id == "codegen-slugify")
    run_setup([task], router, catalog, lambda _: FakeRouter(), tmp_path, quality=False)
    record = load_results(tmp_path / "router.jsonl")[0]
    assert record["model_used"] == "claude-haiku-4-5"
    assert record["tier_used"] == "cheap"
    assert record["cost_usd"] == pytest.approx((1000 * 1.0 + 100 * 5.0) / 1e6)
    assert record["passed"]


def test_resolve_prefers_longest_model_id():
    catalog = load_catalog()
    catalog.models["claude-sonnet-5"] = ModelSpec("claude-sonnet-5", "bedrock",
                                                  "us.anthropic.claude-sonnet-5", "mid", 2, 10)
    arn = "arn:aws:bedrock:us-east-1:1:inference-profile/us.anthropic.claude-sonnet-5-5"
    assert catalog.resolve(arn).key == "claude-sonnet-5-5"


def test_model_cost_includes_cache_tokens():
    spec = ModelSpec("m", "fake", "m", "cheap", 1.0, 5.0, cache_read_per_mtok=0.1,
                     cache_write_per_mtok=1.25)
    assert spec.cost(1_000_000, 0, 1_000_000, 1_000_000) == pytest.approx(2.35)


def test_calibration_round_trip(run_dir, tmp_path):
    labels = tmp_path / "labels.csv"
    n = export_sample(run_dir, ["fake-cheap", "fake-strong"], TASKS, 10, labels)
    assert n == 10
    rows = list(csv.DictReader(labels.open()))
    assert "judge_score" not in rows[0]  # graders are not shown the judge's score
    for row in rows:  # human agrees with the judge
        judge = latest_records(run_dir / f"{row['setup']}.jsonl")[row["task_id"]]
        row["human_score"] = judge["grade_detail"]["judge_score"]
    with labels.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    result = compare(run_dir, labels)
    assert result["n"] == 10 and result["exact_agreement"] == 1.0


def test_spearman_handles_ties_and_constants():
    assert spearman([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
    assert spearman([1, 2, 2, 3], [3, 2, 2, 1]) == pytest.approx(-1.0)
    assert spearman([3, 3, 3], [1, 2, 3]) is None


def test_quality_scored_in_the_same_judge_call_or_separately(tmp_path):
    from routing_eval.runner import judge_answer
    catalog = load_catalog()
    judged = next(t for t in TASKS if t.task_type == "code_review")      # llm_judge task
    coded = next(t for t in TASKS if t.task_type == "code_generation")   # python_tests task
    sql = next(t for t in TASKS if t.task_type == "sql_generation")      # no quality rubric
    prompts = []

    class Judge(FakeProvider):
        def complete(self, model_id, prompt, **kw):
            prompts.append(prompt)
            return super().complete(model_id, prompt, **kw)

    judge = Judge(TASKS)
    for task, calls in [(judged, 1), (coded, 1), (sql, 0)]:
        prompts.clear()
        fields = judge_answer(task, task.reference or "answer", catalog, lambda _: judge,
                              "fake-strong")
        assert len(prompts) == calls
        assert ("quality" in fields) == (calls == 1)
    assert set(judge_answer(coded, "x", catalog, lambda _: judge, "fake-strong")["quality_dims"]) \
        == {"readability", "idiomatic", "robustness", "efficiency"}


def test_rejudge_keeps_answers_and_regrades(tmp_path):
    from routing_eval.runner import rejudge_setup
    catalog, setups = load_catalog(), load_setups()
    tasks = TASKS[:4]
    fake = FakeProvider(tasks)
    run_setup(tasks, setups["fake-strong"], catalog, lambda _: fake, tmp_path / "a",
              judge_model="fake-strong", quality=False)
    rejudge_setup(tasks, tmp_path / "a" / "fake-strong.jsonl", tmp_path / "b", catalog,
                  lambda _: fake, "fake-strong")
    before = latest_records(tmp_path / "a" / "fake-strong.jsonl")
    after = latest_records(tmp_path / "b" / "fake-strong.jsonl")
    assert set(after) == set(before)
    for tid, r in after.items():
        assert r["output_text"] == before[tid]["output_text"]
        assert r["cost_usd"] == before[tid]["cost_usd"]
        assert r["passed"] == before[tid]["passed"]
    assert any("quality" in r for r in after.values())
