import json

import pytest

from routing_eval.cli import DEFAULT_DATA
from routing_eval.dataset import load_tasks
from routing_eval.graders import extract_code, grade, parse_judge_reply
from routing_eval.providers import Completion

TASKS = {t.id: t for t in load_tasks(DEFAULT_DATA)}


def fenced(lang: str, body: str) -> str:
    return f"Here you go:\n```{lang}\n{body}\n```\nHope that helps."


def test_extract_code_prefers_last_block_in_language():
    text = "```bash\npip install x\n```\n```python\nx = 1\n```\n```python\nx = 2\n```"
    assert extract_code(text, "python") == "x = 2"


def test_extract_code_falls_back_to_whole_text():
    assert extract_code("SELECT 1;", "sql") == "SELECT 1;"


def test_python_tests_rejects_buggy_solution():
    buggy = "def slugify(text):\n    return text.lower().replace(' ', '-')"
    result = grade(TASKS["codegen-slugify"], fenced("python", buggy))
    assert not result.passed and result.score == 0.0
    assert "AssertionError" in result.detail["stderr"]


def test_python_tests_off_by_one_merge_fails():
    # Does not merge touching intervals.
    buggy = """
def merge_intervals(intervals):
    merged = []
    for s, e in sorted(intervals):
        if merged and s < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged
"""
    assert not grade(TASKS["codegen-merge-intervals"], fenced("python", buggy)).passed


def test_test_quality_weak_tests_get_partial_credit():
    weak = "assert is_leap_year(2024)\nassert not is_leap_year(2023)"
    result = grade(TASKS["testgen-leap-year"], fenced("python", weak))
    assert not result.passed
    assert 0 < result.score < 1


def test_test_quality_tests_that_fail_on_real_impl_score_zero():
    wrong = "assert is_leap_year(1900)"
    result = grade(TASKS["testgen-leap-year"], fenced("python", wrong))
    assert result.score == 0.0 and "correct implementation" in result.detail["error"]


def test_sql_including_cancelled_orders_fails():
    trap = """
SELECT p.name, SUM(oi.quantity * oi.unit_price) AS revenue
FROM order_items oi JOIN products p ON p.id = oi.product_id
GROUP BY p.id ORDER BY revenue DESC, p.name LIMIT 3;"""
    assert not grade(TASKS["sql-top-products-revenue"], fenced("sql", trap)).passed


def test_sql_float_day_count_equals_integer_day_count():
    # julianday difference without CAST returns 14.0 instead of 14: still correct.
    query = TASKS["sql-first-second-order-gap"].reference.replace(
        "CAST(julianday(s.order_date) - julianday(f.order_date) AS INTEGER)",
        "julianday(s.order_date) - julianday(f.order_date)")
    assert grade(TASKS["sql-first-second-order-gap"], fenced("sql", query)).passed


def test_sql_syntax_error_is_a_fail_not_a_crash():
    result = grade(TASKS["sql-customers-in-india"], fenced("sql", "SELEC name FROM"))
    assert not result.passed and "sql error" in result.detail["error"]


def test_contains_groups():
    task = TASKS["incident-oom-export"]
    assert grade(task, "The pod hit OOM while running the CSV export.").passed
    partial = grade(task, "The pod hit OOM.")
    assert not partial.passed and partial.score == 0.5


def _judge_returning(score: int):
    def judge(prompt: str) -> Completion:
        assert "<candidate_response>" in prompt and "<rubric>" in prompt
        return Completion(text=json.dumps({"score": score, "reason": "r"}), input_tokens=10,
                          output_tokens=5, latency_ms=1, stop_reason="end_turn",
                          invoked_model_id="judge")
    return judge


@pytest.mark.parametrize("score,passed,normalised", [(5, True, 1.0), (4, True, 0.75),
                                                     (3, False, 0.5), (1, False, 0.0)])
def test_llm_judge_scale(score, passed, normalised):
    result = grade(TASKS["review-sql-injection"], "answer", _judge_returning(score))
    assert (result.passed, result.score) == (passed, normalised)
    assert result.judge_completion is not None


def test_parse_judge_reply_tolerates_surrounding_text():
    assert parse_judge_reply('Sure.\n{"score": 4, "reason": "ok"}\n') == (4, "ok")


def test_parse_judge_reply_rejects_out_of_range():
    with pytest.raises(ValueError):
        parse_judge_reply('{"score": 9}')


# ---- sql_schema and all_of (SDLC set) ----

from routing_eval.dataset import DatasetError, Task, validate  # noqa: E402

GOOD_DDL = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE);
CREATE TABLE orders (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  total_cents INTEGER NOT NULL CHECK (total_cents >= 0));
"""
SCHEMA_TASK = Task(
    id="schema-orders", task_type="data_api_design", difficulty="medium", prompt="p",
    reference=GOOD_DDL,
    grader={"type": "sql_schema",
            "accept": ["INSERT INTO customers VALUES (1, 'a@x.com');",
                       "INSERT INTO orders VALUES (10, 1, 500);"],
            "reject": ["INSERT INTO customers VALUES (2, 'a@x.com');",       # duplicate email
                       "INSERT INTO orders VALUES (11, 99, 100);",           # unknown customer
                       "INSERT INTO orders VALUES (12, 1, -1);"],            # negative total
            "checks": [{"setup": "DELETE FROM customers WHERE id = 1;",
                        "query": "SELECT count(*) FROM orders", "rows": [[0]]}]})


def test_sql_schema_reference_passes():
    assert grade(SCHEMA_TASK, fenced("sql", GOOD_DDL)).passed


def test_sql_schema_missing_constraints_fail():
    weak = GOOD_DDL.replace(" UNIQUE", "").replace(" ON DELETE CASCADE", "")
    result = grade(SCHEMA_TASK, fenced("sql", weak))
    assert not result.passed
    assert result.detail == {"reject_accepted": [0], "checks_wrong": [0]}
    assert result.score == pytest.approx(4 / 6)


def test_sql_schema_bad_ddl_scores_zero():
    result = grade(SCHEMA_TASK, fenced("sql", "CREATE TABL oops;"))
    assert not result.passed and result.score == 0 and "DDL error" in result.detail["error"]


def _all_of(judge_rubric: str = "Names the trade-off.") -> Task:
    return Task(id="t", task_type="requirements_review", difficulty="easy", prompt="p",
                grader={"type": "all_of", "parts": [
                    {"type": "llm_judge", "rubric": judge_rubric},
                    {"type": "contains", "must_include": ["timezone", ["refund", "chargeback"]]}]})


def test_all_of_needs_every_part():
    answer = "The timezone is unclear and refund rules conflict."
    assert grade(_all_of(), answer, _judge_returning(5)).passed
    low = grade(_all_of(), answer, _judge_returning(3))
    assert not low.passed and low.score == pytest.approx((1 + 0.5) / 2)


def test_all_of_skips_judge_when_objective_part_fails():
    def judge(prompt):
        raise AssertionError("judge should not be called")
    result = grade(_all_of(), "Only the timezone is unclear.", judge)
    assert not result.passed and result.detail["judge_skipped"]


def test_validate_rejects_bad_all_of_part():
    bad = Task(id="b", task_type="quick_facts", difficulty="easy", prompt="p",
               grader={"type": "all_of", "parts": [{"type": "contains"}]})
    with pytest.raises(DatasetError, match="missing"):
        validate([bad])


def test_validate_requires_reference_for_sql_schema():
    with pytest.raises(DatasetError, match="needs a reference"):
        validate([Task(id="s", task_type="data_api_design", difficulty="easy", prompt="p",
                       grader={"type": "sql_schema", "accept": [], "reject": []})])
