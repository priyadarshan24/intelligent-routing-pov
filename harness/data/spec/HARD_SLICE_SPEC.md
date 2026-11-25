# Hard slice: spec

A separate set of **20 hard tasks** in `data/sdlc_hard.yaml`, kept apart from the
realistic 99-task mix (`data/sdlc.yaml`). The realistic mix answers "how much does routing
save on typical work". The hard slice answers "can a router spot the tasks that need a
bigger model, and when is Opus worth paying for".

Everything in [`CATEGORY_SPECS.md`](CATEGORY_SPECS.md) still applies (format, graders,
grader rules, no client data, original content). This file adds what is different.

## What makes these tasks hard: size and spread, not tricks

In the 99-task baseline, Haiku 5.5 solved 83/99, including 15 of 20 tasks labelled hard.
Short prompts with clever traps don't stop it. Real delivery work is hard in a different
way. The input is **large**, and the answer depends on **connecting facts spread across
it**. Make tasks like that:

- review a large PR: 1,000-2,500 changed lines over several files, with 2-4 planted issues
  that only show up when files are read together (a caller and a callee, a migration and
  the code that reads it, a config and the code it configures);
- root cause from long logs: 5,000-30,000 lines from several services, with the cause
  early and once, red herrings, clock offsets between sources;
- check a long spec (15-40 pages of requirements) against an API or schema for conflicts,
  gaps and mismatches across sections;
- multi-file bug fix: a small codebase (5-10 Python modules, stdlib only) where the symptom
  is in one place and the cause in another. The answer returns the fixed module(s);
- backlog or architecture work from a large set of inputs (findings, constraints, team
  calendars, existing ADRs) that interact.

Every task is still a single turn and self-contained. All files, logs and documents are in
the prompt.

## Size

- Target **15,000-60,000 tokens** of input per task (roughly 60-240 KB of text). Never above
  90,000 tokens (Haiku 5.5's price doubles above 100,000).
- Generate long, realistic filler (healthy log lines, unrelated code, routine spec sections)
  **with a script** in your scratch directory. Use a fixed seed so it is reproducible. Then
  embed its output in the task. Filler must be realistic and consistent with the planted
  facts (no contradictions you didn't intend). It must not be lorem ipsum.
- Keep the YAML valid: use literal blocks (`|`) and check with `validate`.

## Graders

Same rules as the main spec, plus:

- Prefer objective checks on what a correct answer must name: file/line or function names,
  log timestamps, requirement IDs, the decision line. Use `all_of` (contains + judge) for
  reviews, incidents, requirements and backlog. Use `python_tests` for multi-file fixes.
  For those, tests import nothing, and the prompt says how to return the code. Example:
  each fixed module in its own ```python block marked with a `# file: name.py` first line,
  with the tests written against the concatenated modules. Keep it simple and state it in
  the prompt.
- Correctness rubrics fail only for missed required points or clearly false claims, never
  for padding (padding is rated in quality).

## Acceptance: measured, not guessed

A task is in the slice only if it is **measurably hard and solvable**:

1. Haiku 5.5 fails it in **at least 2 of 3** independent tries, and
2. Sonnet 5.5 or Opus 5.5 passes it at least once. If neither passes, the task or its
   grader is probably broken: inspect the answers and fix or drop it.

Label every accepted task `difficulty: hard` and tag it `slice:hard` and `long_context`
(plus trap tags as usual). Measured difficulty is computed later from the full baseline.

## Mix (20 tasks)

| Lane | Categories | Tasks |
|---|---|---|
| review | code_and_pr_review | 4 |
| incident | incident_and_logs | 4 |
| requirements | requirements_review (3), architecture_decision (1) | 4 |
| code | bug_fix (3, multi-file), refactoring (1, multi-file) | 4 |
| planning | stories_and_backlog (2), code_explanation (2, large codebase) | 4 |

Spread domains and stacks (Java, TypeScript, Go, Python, Kotlin; logs from Kubernetes,
Kafka, Postgres, nginx, cloud services). Use any language for reviews and explanations.
Use Python (stdlib) for anything graded by tests.
