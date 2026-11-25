# SDLC task set: category specs

Shared brief for the agents that **generate** tasks for `data/sdlc.yaml`. The reviewer
checks tasks against [`REVIEW_CHECKLIST.md`](REVIEW_CHECKLIST.md).

## Why this set exists

We test model routers. A router reads a prompt and picks the cheapest Claude model that
will answer it correctly. Four models answer each task (cheapest to strongest: Haiku 5.5,
Haiku 4.5, Sonnet 5.5, Opus 5.5), and each answer is graded automatically. A useful task set
should:

- look like real consultancy delivery work across the SDLC. Sahaj builds software for
  clients in retail, banking, insurance, logistics, healthcare, automotive, telecom and
  energy, on stacks like Java/Spring, Kotlin, TypeScript/React/Node, Python, Go, Kafka,
  Postgres, AWS/GCP, Kubernetes and Terraform;
- have a **spread of real difficulty**: some tasks every model passes, some only Sonnet
  or Opus passes, a few that none pass;
- include many **"looks easy, isn't"** tasks, because routers fail on those;
- be graded **objectively** wherever possible, and by a specific rubric where not.

## Task format

YAML, under `tasks:`, one entry per task. Use literal blocks (`|`) for multi-line text.

```yaml
- id: bugfix-pagination-off-by-one     # <category prefix>-<short slug>, unique, kebab-case
  task_type: bug_fix                   # one of the 15 categories below
  difficulty: medium                   # easy | medium | hard (your intent; see Difficulty)
  tags: [trap, edge_case, domain:retail, pattern:session]
  source: synthetic                    # synthetic | session-pattern
  system: null                         # optional system prompt; usually leave out
  prompt: |
    ...everything the model needs, plus the exact output format...
  grader: {...}                        # see Graders
  reference: |
    ...a correct answer (code, SQL, DDL or prose)...
```

- **Self-contained:** one turn, no repository, no web, no tools. Paste all needed code,
  logs, documents and schemas into the prompt.
- **Output format stated in the prompt**, matching the grader. Examples: "Return only the
  fixed function in a ```python block", or "End with a line `ANSWER: <port>`".
- **Length:** most prompts 300–4,000 characters. `long_context` tasks may go to ~25,000.
- **Original content only.** Don't copy public benchmarks (HumanEval, Spider, etc.) or
  real client material. Invent company, product and people names (e.g. "Northwind Freight",
  "a UK car-insurance client"). Never use real client names, URLs, ticket keys or code.
- `reference` is always required. For objective graders it must pass the grader. For the
  judge, it is shown to the judge as a model answer.

## Graders

Code runs in a subprocess (Python 3.12, standard library only, 15 s timeout).

| Grader | Keys | Passes when |
|---|---|---|
| `python_tests` | `tests`: plain `assert` lines | the answer's last ```python block + the tests run without error |
| `test_quality` | `implementation`, `mutants` (3–6) | the answer's tests pass on `implementation` and fail on **every** mutant |
| `sql_result` | `schema` (DDL **and** INSERT data), `order_matters` (optional) | the answer's query returns the same rows as `reference` in SQLite (floats rounded to 2 dp) |
| `sql_schema` | `accept`, `reject`, `checks` (optional) | the answer's DDL runs in SQLite with foreign keys ON; every `accept` statement succeeds (run in order: the fixture data); every `reject` statement fails (each tried alone on top of the fixtures); each check `{setup?, query, rows}` returns `rows` |
| `contains` | `must_include`: list of groups | every group matches; a group is a phrase or a list of alternative phrases, matched as case-insensitive substrings |
| `llm_judge` | `rubric` | Opus 5.5 scores 1–5 against the rubric (it also sees `reference`); pass is ≥ 4 |
| `all_of` | `parts`: list of the graders above | every part passes. Objective parts run first; the judge is skipped if one fails |

Rules that make graders discriminate:

- **python_tests:** test the trap explicitly (empty input, duplicates, boundaries, unicode,
  time zones, rounding, ordering, mutation of inputs). Name the function, its signature and
  any class in the prompt so tests can call it. Typically 6–15 asserts. A plausible
  wrong answer (the "obvious" solution that misses the trap) must fail.
- **test_quality:** the prompt says "the function is already defined: don't redefine or
  import it; plain asserts only". Each mutant is a realistic bug (off-by-one, wrong
  operator, missing branch, wrong default). No equivalent mutants. At least one mutant
  should only be caught by an edge-case test.
- **sql_result:** put INSERT data in `schema` so plausible wrong queries give different
  rows: NULLs, ties, cancelled/refunded rows, duplicates, customers with no orders, date
  boundaries. Set `order_matters: true` only if the prompt asks for an order. In that case
  make the order total, e.g. with a tie-breaker. Use SQLite syntax (`strftime`,
  `julianday`, window functions are fine).
- **sql_schema:** the prompt fixes **table and column names** and says "SQLite DDL only,
  no INSERTs; foreign keys are enforced". The design work is keys, constraints, types,
  relationships, cascades and normalisation. `accept` = realistic fixture rows. `reject`
  = rows the requirements forbid (duplicate natural key, orphan, out-of-range, invalid
  status, overlapping ranges via a CHECK/trigger only if feasible). `checks` = behaviour
  such as cascade/restrict on delete. Every reject must be traceable to a sentence in the
  prompt.
- **contains:** phrases must come from the **answer** a correct response gives, not from
  the prompt. Otherwise echoing the prompt passes. Use groups of synonyms. Beware
  substrings (`"443"` matches `"8443"`; `"null"` matches `"nullable"`). For a single fact or
  choice, demand a final plain-text line (`ANSWER: ...`, "no markdown") and match that
  line, e.g. `"answer: 8443"`. Add alternatives for harmless variants
  (`["answer: 8443", "answer: port 8443"]`). A correct answer must never fail on formatting.
  For "find the planted issues", use one group per planted issue, with synonyms.
- **contains, lessons from the pilot:** match **identifiers and concrete values** (a
  requirement id, a config key, a number, a decision line), not explanations. Free-text
  "why" phrases needed 30–50 synonyms. They still let wrong answers through and failed right
  ones. Leave the explanation to the judge. Add backtick variants for identifiers
  (`` "`segment.ms`" `` and `"segment.ms"` both match `segment.ms`, but `"answer: segment.ms"`
  won't match ``"ANSWER: `segment.ms`"``). Watch prefixes: `"30"` matches `"300"`. Short
  tokens like `"dst"` match inside other words.
- **llm_judge rubric:** list the specific points a passing answer must contain, the
  trap, the errors that fail it, and an explicit bar: *"Score 4+ only if ...; score 3
  or lower if ..."*. Not "is it good?". Keep it under ~1,200 characters.
- **Correctness rubrics fail only for missed or wrong content, never for padding.** An
  answer that finds every planted issue and adds plausible extra points still passes.
  The quality rubric rates padding and precision. Fail it only for a missed required
  point or a clearly false claim. (In the 99-task baseline, "little padding" in five
  rubrics made every model fail tasks they had solved.)
- Prefer `all_of` (contains + judge) over judge-only whenever there's something checkable
  (planted issues, a required decision, a number).

## Difficulty

`difficulty` is your **intent**. Real difficulty (the cheapest model that passed) is
measured later. Per category aim for roughly:

| Share | Kind | Label | What it looks like |
|---|---|---|---|
| ~30% | Routine | easy | Clear, well-specified, common task. Every model should pass. |
| ~40% | Deceptively simple | medium (sometimes easy or hard) | Reads like a routine task but has one trap a quick answer misses. Tag `trap` plus the trap type. |
| ~30% | Hard | hard | Several interacting constraints, subtle reasoning, long context or deep domain knowledge. Include a few **frontier** tasks (tag `frontier`) you expect Sonnet to fail. |

Trap types (use as tags): `edge_case`, `ambiguity` (the right answer flags it or asks),
`conflicting_requirements`, `security`, `concurrency`, `long_context` (the key detail is
buried), `recency` (version-specific behaviour), `numeric` (rounding, units, money),
`timezone`, `false_premise` (the prompt asserts something wrong; a good answer says so).

Hard ≠ long. A task is hard because getting it right takes judgement or careful
reasoning. More text does not make it hard.

### What the pilot taught us about "hard" (2026-10-09)

Haiku 5.5 (the cheapest model) passed **27 of 30** pilot tasks. That includes 9 of 10
labelled hard and every task tagged frontier. Single traps (one edge case, one buried
constraint, one time-zone slip) no longer stop it. It failed only three tasks:

- a requirements review where the key conflict only appears when **two separate sections
  are read together**, among several other issues;
- unit tests that had to kill **every** mutant, including one only caught by a subtle
  boundary case;
- a backlog task with **three independent hidden traps** that all had to be handled.

So a `hard` task now means: **we expect Haiku 5.5 to fail it, and Sonnet 5.5 might too.**
Make hard tasks hard the way real work is hard. Never make them obscure or tricky for
their own sake. Use:

- **several interacting constraints or traps that must all be handled** (missing any one
  fails the grader);
- **cross-referencing**: the answer depends on combining facts from different parts of a
  long input (spec sections, log sources, code files);
- **completeness under precision**: every edge case, every mutant, every planted issue;
- **deep reasoning**: concurrency/ordering, numeric correctness, consistency across a
  multi-step design, or a plausible-looking wrong premise to reject;
- **frontier** (tag it): work you'd give a principal engineer, where you'd expect Sonnet to
  miss something.

Generators **probe** their hard tasks against Haiku 5.5 (see the lane instructions). A hard
task that Haiku 5.5 passes is made harder or relabelled `medium`. Easy and medium tasks
stay as they are. Realistic routine work is supposed to be easy.

## Patterns from real developer sessions

Sanitised patterns from real Sahaj sessions. Use them as shapes. Tag `pattern:session`,
set `source: session-pattern`, and invent all specifics.

1. **PR comment triage:** given a diff and 4–8 reviewer comments, decide which to act on,
   which to push back on (and why), which are nits.
2. **Security / dependency scan triage:** an SCA or SAST finding (CVE in a transitive
   dependency, a flagged code path). Is it exploitable here? Critical now, or can it wait?
   What's the minimal safe upgrade?
3. **Findings → backlog:** a list of audit findings turned into an epic, stories and
   subtasks with acceptance criteria.
4. **Implement the fix:** a described defect plus code; produce the fix.
5. **Explain a finding:** explain a vulnerability, config or behaviour to a developer or
   a non-technical stakeholder.
6. **Factual config questions:** e.g. how Kafka `retention.ms` interacts with
   `segment.ms` (data is only deleted when a whole segment is closed and expired).
7. Real traffic also has trivial turns ("summarise this in one line") that any model
   handles. A few routine tasks should look like that.

## Categories

Counts are for the full set. The pilot uses 2 per category. Prefix = id prefix.

### Group 1: Discovery and design

**stories_and_backlog** (25, prefix `story`) · grader `llm_judge` (or `all_of` with
contains when a specific story/AC is required)
User stories with acceptance criteria (Given/When/Then), splitting an epic into stories and
subtasks, turning findings into a backlog (pattern 3), INVEST, estimating and sequencing.
Traps: hidden non-functional requirement (audit, accessibility, data retention), a story
too big to be one story, conflicting stakeholder asks, regulatory constraint (GDPR, PCI).
Hard: dependency ordering across teams, a migration with zero downtime, incremental
delivery of a risky change.

**requirements_review** (20, prefix `reqrev`) · grader `all_of`: contains (one group per
planted issue) + judge
A requirements document, spec or API proposal with **planted** ambiguities, gaps,
contradictions and untestable statements. The prompt asks for the issues found. Plant
3–6 issues. Easy ones are obvious. Hard ones are subtle (two sections that conflict only
when read together, a unit mismatch, a missing failure path, an implicit time-zone
assumption). The judge rubric penalises padding with invented issues.

**architecture_decision** (20, prefix `adr`) · grader `llm_judge`, or `all_of` with a
contains group for the decision that the constraints force
An ADR-style choice under explicit constraints (team size, budget, latency, data
residency, existing stack, compliance). Make the constraints **decide** the answer, so
there's a defensible right choice rather than "it depends". Traps: an option that is
fashionable but violates a constraint; a constraint stated once in passing. Hard:
consistency vs availability, event sourcing vs CRUD, multi-region with data residency.

### Group 2: Build

**code_generation** (25, prefix `codegen`) · grader `python_tests`
New functions or small classes from a spec: parsing, validation, money/date logic,
algorithms, rate limiting, retries with backoff, data transformation. Traps: edge cases,
rounding (use `Decimal` for money), time zones, stable sort, unicode, input mutation.
Hard: interval/scheduling logic, a small state machine, a careful parser.

**bug_fix** (25, prefix `bugfix`) · grader `python_tests`
Buggy code + a symptom (bug report, failing test output, stack trace, or user complaint).
Ask for the fixed function/module. Tests cover the reported bug **and** behaviour that a
careless fix would break. Traps: the symptom points at the wrong place; two bugs; a fix
that passes the reported case but breaks another. Hard: a concurrency-flavoured bug
expressible in plain Python (shared mutable default, iterator exhaustion, closure late
binding), a subtle off-by-one in pagination or date ranges.

**refactoring** (15, prefix `refactor`) · grader `python_tests`
Working but messy code + a constraint (remove duplication, make it testable, replace
nested conditionals with a table, make it O(n), keep the public API). Tests check
behaviour is **unchanged**, including odd existing behaviour the prompt says to keep.
Where possible they also check the constraint (e.g. a performance test with a large input
under the timeout, or that a new function exists with a given signature). Trap: existing
quirks that must be preserved.

### Group 3: Data and test

**data_api_design** (15, prefix `schema`) · grader `sql_schema` (most) or `all_of` with
a judge for API-contract tasks
Schema design from requirements: keys, uniqueness, foreign keys, cascades, check
constraints, many-to-many, history/versioning, soft delete. Traps: a uniqueness rule that is
per-tenant, not global; nullable vs required; "a booking can't end before it starts"; a
delete rule. Hard: temporal validity, a polymorphic association done safely, hierarchical
data.

**sql_generation** (20, prefix `sql`) · grader `sql_result`
Analytics and application queries on a given schema with data. Traps: NULL handling, ties,
cancelled rows, customers with no orders (LEFT JOIN), double counting after a join,
integer division, date boundaries. Hard: window functions (running totals, gaps and
islands, top-N per group), cohort/retention, sessionisation.

**unit_test_generation** (20, prefix `testgen`) · grader `test_quality`
Write tests for a given function. Mutants are realistic bugs. Traps: a branch only hit by
an edge case; behaviour around boundaries or empty input; a function with side effects.
Hard: a function with several interacting rules (pricing with discounts and caps, a
scheduler, a parser).

### Group 4: Review and operate

**code_and_pr_review** (25, prefix `review`) · grader `all_of`: contains (planted issues)
+ judge
Review a diff or file with **planted** issues (SQL injection, race condition, missing
authorisation check, resource leak, N+1, wrong error handling, PII in logs), or PR comment
triage (pattern 1). Any language (Java, TypeScript, Go, Python, Kotlin). The rubric
penalises missing the critical issue and padding with false positives. Trap: a diff that
looks clean with one serious issue; a reviewer comment that is confidently wrong.

**incident_and_logs** (20, prefix `incident`) · grader `all_of`: contains (root cause,
key facts) + judge
Logs, metrics, traces or a timeline → summary, root cause, impact, next steps. Traps: the
loudest error is a symptom; a time-zone offset across log sources; a red herring deploy;
the cause appears once, early, in a long log (`long_context`). Hard: cascading failure
across services, retry storms, clock skew.

**devops_and_dependencies** (15, prefix `devops`) · grader `all_of`: contains + judge
Dockerfiles, CI pipelines, Kubernetes manifests, Terraform, dependency upgrades and scan
triage (pattern 2). Ask for the problem, the fix, or a risk call with a reason. Traps:
a CVE in a code path that isn't reachable; a "patch" upgrade with a breaking change; a K8s
probe that causes restarts; Terraform that would replace (destroy) a resource.

### Group 5: Knowledge

**rag_qa** (15, prefix `rag`) · grader `contains` or `all_of` (contains + judge)
Answer only from provided documents (policies, runbooks, API docs, contracts). Traps: the
answer needs two passages combined; a passage superseded by a later one (dates/versions);
the answer isn't in the documents (the correct response says so; check with contains on a
phrase like "not stated"/"doesn't say"); a distractor passage. Include some
`long_context` tasks.

**code_explanation** (15, prefix `explain`) · grader `llm_judge`, or `all_of` with
contains for the key insight
Explain what code does, why it's written that way, or what a change would break, for a
stated audience (new joiner, product owner, auditor). Traps: code that looks like it does
X but does Y (shadowing, short-circuit, integer overflow in Java, async ordering in JS).
The rubric names the key insight that must be stated correctly.

**quick_facts** (25, prefix `fact`) · grader `contains` (exact)
Short factual questions about technologies, protocols, standards and tools a consultancy
uses. Mostly **stable** facts (HTTP semantics, SQL isolation levels, Kafka, TLS, OAuth 2.0
flows, Git, Linux, JVM, Kubernetes objects). A few version-specific or obscure ones (tag
`recency`; must be true as of 2026 and stated with the version). Require a final
`ANSWER: <value>` line and match it exactly. Facts must be verifiable from official docs
or standards (put the source in `reference`). Traps: a common misconception (e.g. PUT vs
PATCH idempotency, `retention.ms` vs `segment.ms`); a false premise. Easy ones should be
easy. Real traffic has many simple questions.

## Pilot (first batch)

2 tasks per category, so 6 per group. Across the group's 6: two `easy`, two `medium` with a
trap, and two `hard` (at least one tagged `frontier`). Also use at least two of the session
patterns across the whole pilot (groups 1, 4 and 5 fit best).
