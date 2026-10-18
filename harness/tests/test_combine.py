"""Combining repeat runs, the stricter judge bar, measured difficulty and the quality columns."""

import json

import pytest

from routing_eval.cli import DEFAULT_DATA, main
from routing_eval.combine import combine_runs, raise_judge_bar
from routing_eval.config import load_catalog, load_setups
from routing_eval.dataset import load_tasks
from routing_eval.oracle import build_oracle, difficulty_mix, measured_difficulties
from routing_eval.providers import FakeProvider
from routing_eval.report import build_report, to_markdown
from routing_eval.runner import latest_records, run_setup

TASKS = load_tasks(DEFAULT_DATA)


def rec(task_id, passed, *, setup="m", cost=0.01, quality=None, judge=None, error=None,
        tier="cheap", text="answer"):
    r = {"setup": setup, "task_id": task_id, "task_type": "code_review", "difficulty": "easy",
         "error": error, "passed": passed, "score": float(passed), "cost_usd": cost,
         "judge_cost_usd": 0.001, "latency_ms": 10.0, "tier_used": tier, "model_used": setup,
         "output_text": text, "grade_detail": {} if judge is None else {"judge_score": judge}}
    if quality is not None:
        r["quality"] = quality
    return r


def write(run_dir, setup, records):
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"{setup}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))


def test_combine_takes_majority_and_mean_cost(tmp_path):
    write(tmp_path / "r1", "m", [rec("t1", True, cost=0.01, quality=4.0, text="first"),
                                 rec("t2", True, quality=5.0)])
    write(tmp_path / "r2", "m", [rec("t1", False, cost=0.03, quality=2.0), rec("t2", False)])
    write(tmp_path / "r3", "m", [rec("t1", True, cost=0.02, error="boom"), rec("t2", False)])
    write(tmp_path / "r1", "oracle", [rec("t1", True)])        # derived: never combined
    write(tmp_path / "r1", "only-here", [rec("t1", True)])     # not in every run: skipped
    (tmp_path / "r1" / "summary.csv").write_text("x\n")

    written = combine_runs(tmp_path, ["r1", "r2", "r3"], "all")
    assert set(written) == {"m"}
    out = latest_records(tmp_path / "all" / "m.jsonl")
    t1, t2 = out["t1"], out["t2"]
    assert (t1["n_runs"], t1["runs"], t1["pass_rate"], t1["passed"]) == (2, ["r1", "r2"], 0.5, True)
    assert t1["cost_usd"] == pytest.approx(0.02) and t1["quality"] == pytest.approx(3.0)
    assert t1["output_text"] == "first" and t1["judge_cost_usd"] == pytest.approx(0.001)
    assert (t2["n_runs"], t2["passed"], t2["quality"]) == (3, False, 5.0)
    assert t2["pass_rate"] == pytest.approx(1 / 3)


def test_combine_refuses_to_overwrite_a_source_run(tmp_path):
    write(tmp_path / "r1", "m", [rec("t1", True)])
    with pytest.raises(ValueError, match="overwrite"):
        combine_runs(tmp_path, ["r1"], "r1")


def test_raised_judge_bar_only_fails_judged_answers_below_it():
    assert raise_judge_bar(rec("t", True, judge=4), 5)["passed"] is False
    assert raise_judge_bar(rec("t", True, judge=5), 5)["passed"] is True
    assert raise_judge_bar(rec("t", False, judge=5), 5)["passed"] is False  # can't rescue a fail
    assert raise_judge_bar(rec("t", True), 5)["passed"] is True             # objective grader
    assert raise_judge_bar(rec("t", True, judge=4), None)["passed"] is True


def test_judge_bar_on_a_single_run(tmp_path):
    write(tmp_path / "r1", "m", [rec("t1", True, judge=4), rec("t2", True, judge=5)])
    combine_runs(tmp_path, ["r1"], "bar5", judge_pass=5)
    out = latest_records(tmp_path / "bar5" / "m.jsonl")
    assert (out["t1"]["passed"], out["t2"]["passed"]) == (False, True)
    assert out["t1"]["pass_rate"] == 0.0


def test_measured_difficulty_is_the_oracle_tier(tmp_path):
    write(tmp_path, "cheap", [rec("easy", True, setup="cheap", cost=0.01),
                              rec("hard", False, setup="cheap", cost=0.01),
                              rec("nobody", False, setup="cheap", cost=0.01)])
    write(tmp_path, "strong", [rec("easy", True, setup="strong", cost=0.1, tier="strong"),
                               rec("hard", True, setup="strong", cost=0.1, tier="strong"),
                               rec("nobody", False, setup="strong", cost=0.1, tier="strong")])
    build_oracle(tmp_path, ["cheap", "strong"])
    oracle = latest_records(tmp_path / "oracle.jsonl")
    assert oracle["hard"]["measured_difficulty"] == "strong"
    assert measured_difficulties(tmp_path) == {"easy": "cheap", "hard": "strong", "nobody": "none"}
    assert list(difficulty_mix(oracle.values()).items()) == [("cheap", 1), ("strong", 1),
                                                              ("none", 1)]
    old = {k: v for k, v in oracle["hard"].items() if k != "measured_difficulty"}
    assert difficulty_mix([old]) == {"strong": 1}   # oracle files from before the field


def test_report_needed_stronger_quality_and_pass_rate(tmp_path):
    write(tmp_path, "cheap", [rec("a", True, setup="cheap", quality=3.0),
                              rec("b", False, setup="cheap", quality=1.0),
                              rec("c", False, setup="cheap")])
    write(tmp_path, "strong", [rec("a", True, setup="strong", cost=0.1, quality=5.0),
                               rec("b", True, setup="strong", cost=0.1, quality=4.0),
                               rec("c", False, setup="strong", cost=0.1)])
    summaries, _ = build_report(tmp_path, ["cheap", "strong"], baseline="strong")
    by = {s.setup: s for s in summaries}
    assert by["cheap"].needed_stronger == 1          # b: strong passed it; c: nobody did
    assert by["strong"].needed_stronger == 0
    assert by["cheap"].mean_quality == pytest.approx(2.0)
    assert by["cheap"].mean_pass_rate is None
    table = to_markdown(summaries)
    assert "| Quality |" in table and "Needed stronger" in table and "Pass rate" not in table

    combine_runs(tmp_path.parent, [tmp_path.name], "combined")
    summaries, _ = build_report(tmp_path.parent / "combined", ["cheap", "strong"], "strong")
    assert {s.setup: s.mean_pass_rate for s in summaries}["cheap"] == pytest.approx(1 / 3)
    assert "| Pass rate |" in to_markdown(summaries)


@pytest.fixture
def fake_run(tmp_path):
    catalog, setups = load_catalog(), load_setups()
    fake = FakeProvider(TASKS)
    run_dir = tmp_path / "base"
    for name in ("fake-cheap", "fake-strong"):
        run_setup(TASKS, setups[name], catalog, lambda _: fake, run_dir,
                  judge_model="fake-strong", concurrency=2)
    return run_dir


def test_combine_cli_then_oracle_and_report(fake_run, monkeypatch, capsys):
    monkeypatch.setattr("routing_eval.cli.RESULTS_DIR", fake_run.parent)
    assert main(["combine", "--runs", "base", "base", "--out", "twice", "--judge-pass", "5"]) == 0
    assert main(["oracle", "--run-name", "twice", "--setup", "fake-cheap",
                 "--setup", "fake-strong"]) == 0
    assert main(["report", "--run-name", "twice", "--baseline", "fake-strong"]) == 0
    out = capsys.readouterr().out
    assert "fake-cheap" in out and "| Pass rate |" in out
    rec_ = latest_records(fake_run.parent / "twice" / "fake-strong.jsonl")[TASKS[0].id]
    assert rec_["runs"] == ["base", "base"] and rec_["n_runs"] == 2


def test_replay_bottom_lines_show_quality_and_difficulty_mix(fake_run, monkeypatch, capsys):
    monkeypatch.setattr("routing_eval.cli.RESULTS_DIR", fake_run.parent)
    assert main(["replay", "--run-name", "base", "--router", "task-type",
                 "--models", "fake-cheap", "fake-strong"]) == 0
    out = capsys.readouterr().out
    assert "| | Correct | Cost | Quality |" in out
    assert "Measured difficulty (tier of the cheapest model that passed): cheap 8, strong 16" in out
    assert main(["replay", "--run-name", "base", "--router", "random",
                 "--weak", "fake-cheap", "--strong", "fake-strong"]) == 0
    assert "| | Correct | Cost | Quality |" in capsys.readouterr().out
