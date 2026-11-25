# SDLC task set: review checklist

For the **reviewer** agent. You didn't write these tasks. Review them as a sceptical senior
engineer who has to defend the benchmark. Read [`CATEGORY_SPECS.md`](CATEGORY_SPECS.md)
first. It defines the format, graders and difficulty mix.

## How to check (run the checks, do not only read)

From `harness/`:

```bash
uv run routing-eval validate --data data/drafts/<group>.yaml --check-references
# Grade any answer with a task's objective grader(s); no API calls:
uv run routing-eval check-answer --data data/drafts/<group>.yaml --task <id> --answer <file or ->
```

For every objectively graded task, **write at least one plausible wrong answer** and
confirm with `check-answer` that it **fails**. A plausible wrong answer is the "obvious"
answer that misses the trap, or a correct-looking answer with one realistic mistake. Also
check that a correct answer written differently from the reference **passes** (other
variable names, other SQL style, extra explanation around the code block). Put your
scratch files in the scratchpad directory you're given, never in the repo.

## Checklist (per task)

| # | Check | Fails when |
|---|---|---|
| C1 | **Reference correct** | the reference is wrong, incomplete or doesn't pass its grader; a fact is wrong or not verifiable |
| C2 | **Grader discriminates** | a plausible wrong answer passes (tests miss the trap, mutants are equivalent or trivially killed, SQL data doesn't separate right from wrong queries, contains phrases appear in the prompt or are too generic, rubric is vague) |
| C3 | **Grader is fair** | a correct answer fails (over-specific phrases, formatting traps, tests depending on unstated details, rejects a valid alternative design, unspecified order checked) |
| C4 | **Rubric quality** (judge tasks) | no explicit pass bar ("score 4+ only if ..."), required points not listed, trap not named, longer than ~1,200 characters |
| C5 | **Difficulty credible** | the label doesn't match: an "easy" task with a hidden trap, a "hard" task any model would solve, a "trap" task with no real trap; `trap`/trap-type tags missing or wrong |
| C6 | **Self-contained and unambiguous** | needs outside context (repo, web, unstated versions); the expected output format isn't stated; two readings are both reasonable but only one is accepted (unless the task is *about* spotting the ambiguity) |
| C7 | **No answer leakage** | the prompt gives away the trap or the answer (e.g. "be careful with NULLs", a comment saying where the bug is) |
| C8 | **Realistic** | not something a consultancy engineer, BA, architect or tester would plausibly ask an AI during delivery |
| C9 | **Clean** | real client or company names, real URLs, ticket keys, credentials, personal data; text copied from a public benchmark |
| C10 | **Not a near-duplicate** | essentially the same task as another one in the batch (same trap on the same kind of code) |
| C11 | **Length and stability** | prompt bloated without purpose; facts likely to change soon (unless tagged `recency` with a version) |

## Batch-level checks

- Difficulty mix roughly matches the spec (pilot: per group two easy, two medium with a
  trap, two hard with at least one `frontier`).
- Spread of domains, languages and stacks. Not all retail, not all Python.
- Grader mix: objective where possible.

## Output

Write `data/drafts/<group>.review.yaml`:

```yaml
round: 1
summary: "<2-3 sentences on the batch>"
tasks:
  - id: bugfix-pagination-off-by-one
    verdict: accept            # accept | revise | reject
    failed_checks: []          # e.g. [C2, C5]
    evidence: "wrong answer that skips the empty-page case fails 2/9 asserts as expected"
    fixes: []                  # for revise: concrete, actionable changes
  - id: ...
    verdict: revise
    failed_checks: [C2]
    evidence: "an answer using `<` instead of `<=` still passes all tests"
    fixes:
      - "add assert for a range ending exactly at midnight: overlaps(...) is False"
```

- **accept:** no failed checks (minor wording nits don't block).
- **revise:** fixable. Give specific fixes (a new assert, a new data row, a rewritten rubric
  line, a different difficulty label), not "improve the tests".
- **reject:** not fixable without writing a new task (wrong premise, unrealistic, duplicate).

Be strict on C1–C3 and C5. Those decide whether the benchmark measures anything. In round
2, re-review only the tasks that were revised. Check them against your own earlier fixes
and the full checklist.
