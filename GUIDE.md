# Methodology and results guide

A walkthrough of the whole PoV: the question, how we measured it, which routers we tested
and how each works, what we found, and what it means. It links to the detailed documents and
files at every step. Status: October 2026.

**Reading order:** this guide → the top entry of [`FINDINGS.md`](FINDINGS.md) for every
number → [`RUNBOOK.md`](RUNBOOK.md) to reproduce it.

---

## 1. The question

> **How much does intelligent model routing really save on engineering work, and when
> should you use a managed router or build your own?**

A **model router** reads a request and sends it to the cheapest model that can handle it:
for example, a small model for a simple SQL query, a big one for a tricky design review.
Vendors promise large savings. We wanted to measure, on the kind of work a technology
consultancy does across the software lifecycle, two things:

1. **The potential:** if every task went to the cheapest model that gets it right, how much
   would we save, and how often is a bigger model really needed?
2. **The reality:** how close do actual routers (open-source, commercial, and simple rules
   we could build) get to that potential?

## 2. The approach in one picture

```
 Tasks ──► every model answers every task, 3 times ──► grade every answer ──► oracle
 (99 + 9)   (Haiku 5.5, Haiku 4.5, Sonnet 5.5, Opus 5.5)  (tests / SQL / judge)   (cheapest model
                                                                                 that passed)
                                    │
                                    ▼
 Each router reads the prompt and picks a model ──► reuse that model's saved, graded answer
                                                    ──► compare with the oracle
```

The trick that keeps it cheap: **routers are tested offline.** A router only *recommends* a
model; we already have that model's graded answer, so testing a router makes no new model
calls. Any router can be compared on exactly the same answers.

## 3. The tasks

**Files:** [`harness/data/sdlc.yaml`](harness/data/sdlc.yaml) (99 tasks),
[`harness/data/sdlc_hard.yaml`](harness/data/sdlc_hard.yaml) (9 hard tasks).

### 3.1 The realistic mix: 99 tasks, 15 categories

| Lifecycle phase | Categories (tasks) |
|---|---|
| Discovery | user stories and backlog (7), requirements review (7) |
| Design | architecture decisions (7), data and API design (6) |
| Build | code generation (5), bug fix (7), refactoring (6), SQL (7) |
| Test | unit test generation (7) |
| Review | code and PR review (8) |
| Operate | incidents and logs (7), DevOps and dependencies (6) |
| Knowledge | RAG Q&A (6), code explanation (6), quick facts (7) |

Each task is a single prompt with everything needed in it (code, logs, spec, schema), the
expected output format, a **grader**, and a **reference answer**. Settings are realistic and
invented: insurers, banks, retailers, energy and telecom companies, on stacks such as Java,
TypeScript, Python, Go, Kafka, Kubernetes and Terraform. Some tasks follow patterns from real
Sahaj developer sessions (PR comment triage, security-scan triage, findings → backlog), with
all specifics invented; no client material is in the dataset.

### 3.2 How the tasks were made

1. **Specs written first:** [`CATEGORY_SPECS.md`](harness/data/spec/CATEGORY_SPECS.md) (format,
   graders, difficulty, traps) and [`REVIEW_CHECKLIST.md`](harness/data/spec/REVIEW_CHECKLIST.md)
   (11 checks).
2. **Generator agents**, one per category group, wrote the tasks and had to prove each grader
   works: the reference passes, a plausible *wrong* answer fails, and a correct answer worded
   differently also passes.
3. **Independent reviewer agents** (who never saw the generators' reasoning) checked every task
   against the checklist (reference correct, grader fair and discriminating, difficulty
   credible, self-contained, no leaked answer, realistic, no client data, no duplicates) and
   ran the wrong-answer tests themselves.
4. **Up to two revise rounds**; anything still failing was dropped. Review notes are kept in
   `harness/data/drafts/` (`review_report.pilot.md`, `review_report.b100.md`, `*.review*.yaml`).
5. A **30-task pilot** came first; its baseline (Haiku 5.5 solved 27 of 30) changed how we
   defined "hard" before the rest were written.

### 3.3 The hard slice: 9 long-context tasks

The realistic mix turned out to be mostly within reach of the cheapest model, which leaves
too few tasks to tell whether a router can spot work that needs a bigger model. So we built a
separate slice ([`HARD_SLICE_SPEC.md`](harness/data/spec/HARD_SLICE_SPEC.md)) that is hard the
way real work is hard: **large inputs with facts spread across them** (a 21k-token multi-file
PR, 30k tokens of multi-service logs, long specs to check against an API). Inputs are
14,000–33,000 tokens; a typical realistic task is about 400.

A task was accepted only if it was **measurably** hard and solvable: Haiku 5.5 failed it in at
least 2 of 3 tries, and Sonnet or Opus passed. 13 were drafted; we stopped at the 9 accepted
when probing costs grew ($21.73).

### 3.4 "Difficulty": label vs measured

Each task has a `difficulty` label (easy / medium / hard). **That is the author's guess before
any testing, and it predicts little:** Haiku 5.5 solved 15 of the 20 tasks labelled hard. All
results use **measured difficulty** instead: the cheapest model that actually passed the task
(Haiku 5.5, Haiku 4.5, Sonnet, Opus, or none).

## 4. How answers are graded

### 4.1 Correct or not (pass / fail)

| Grader | Used for | Passes when |
|---|---|---|
| `python_tests` | code, bug fix, refactoring | the answer's code passes hidden tests that target the trap |
| `test_quality` | unit test generation | the model's tests pass on the real code and catch every planted bug ("mutant") |
| `sql_result` | SQL | the query returns the same rows as the reference on test data built to expose wrong queries |
| `sql_schema` | schema design | the DDL accepts valid rows, rejects forbidden ones, and behaves right on delete |
| `contains` | facts, required findings | the answer names each required item (a requirement ID, a config key, a decision line) |
| `llm_judge` | stories, reviews, incidents, designs, explanations | the judge scores ≥ 4 out of 5 against a task-specific rubric |
| `all_of` | most judged tasks | every part passes; cheap objective checks first, the judge only if they pass |

51 of the 99 tasks are graded fully objectively; 43 combine required-item checks with the
judge; 5 rely on the judge alone.

### 4.2 The judge

The judge is **OpenAI `gpt-6.1-sol`**, not a Claude model, so Claude answers aren't graded by
Claude (an Opus judge gave Opus a perfect 30/30 on the pilot; the OpenAI judge gave 27/30).
It sees the task, the rubric, the reference answer and the candidate answer.

A lesson along the way: five requirements-review rubrics originally failed answers for adding
plausible extra points ("padding"), so no model passed tasks they had in fact solved. Rubrics
now fail an answer only for a **missed** required point or a **clearly false** claim; padding
is penalised in quality instead.

### 4.3 Quality (1–5)

Pass/fail hides how *good* an answer is. Every answer in 13 categories (all except quick facts
and SQL, where correct *is* quality) also gets a quality score: the judge rates 3–4 named
dimensions, each 1–5, from a per-category rubric
([`quality_rubrics.yaml`](harness/config/quality_rubrics.yaml)). Examples: for an incident,
evidence, ruling out alternatives, quantified impact, actionable follow-ups; for code,
readability, idiomatic style, robustness, efficiency. Rubrics penalise padding so long answers
don't win by default.

### 4.4 Pass bars

- **Bar 4** (the default): the judge gives 4 or 5, "a senior engineer would accept it, minor
  gaps at most".
- **Bar 5** (strict): only a perfect 5 counts. Objective checks are unchanged.

Which bar is right is a client decision; we report both.

### 4.5 Can we trust the judge? (calibration)

A senior engineer scored 17 answers blind (model and judge scores hidden), mostly borderline
cases. Pass/fail agreed on **14 of 17 (82%)**. The judge was slightly stricter on correctness
(two requirements reviews it failed that the human would accept), missed one answer's internal
inconsistencies, and used only the 3–5 range for quality where the human used 1–5. So the judge
is reasonable for pass/fail, and **quality gaps between models are probably understated**.
Files: `harness/results/calibration/` (local).

## 5. Models and runs

| Setup | Model | Price per million tokens (in / out) |
|---|---|---|
| `api-cheapest` | Claude Haiku 5.5 | $0.10 / $0.50 |
| `api-cheap` | Claude Haiku 4.5 | $1 / $5 |
| `api-mid` | Claude Sonnet 5.5 | $2 / $10 |
| `api-strong` | Claude Opus 5.5 | $4 / $20 |

- All through the Anthropic API, with room for up to 32,000 output tokens (16k cut off Haiku
  5.5 mid-answer on long tasks).
- **Every task, every model, three runs.** Model answers vary: Haiku 5.5's result changed
  between runs on 21 of 99 tasks. A task counts as passed when a model passes it in **at least
  2 of 3 runs**; costs and quality are averaged.
- **Oracle:** for each task, the cheapest model that passed. It is the best any router could
  do, and the benchmark every router is compared against.

## 6. The routers we tested, and how each works

Two kinds:
- **Score routers** give each prompt a "needs the big model" score and pick between two models
  with a threshold. We used Haiku 5.5 vs Sonnet (Opus adds little on typical work).
- **Label routers** name a model (or a category that maps to one) among Haiku 5.5, Sonnet and
  Opus.

| Router | Type | How it decides | Where it runs |
|---|---|---|---|
| **Random** | score | Coin flip. The reference point: a router that doesn't beat random isn't using the prompt | local |
| **RouteLLM BERT** (LMSYS) | score, open source | A classifier trained on Chatbot Arena votes to predict whether a prompt needs the strong model | local |
| **RouteLLM MF** (LMSYS) | score, open source | Matrix factorisation over prompt embeddings (from OpenAI) and model embeddings, trained on Arena data | prompts sent to OpenAI |
| **Jev-score** (TypeSafe) | score, emerging | A decision model asked "how demanding is this: low / medium / high?"; its weighted answer is the score | prompts sent to OpenRouter |
| **Task-type rule** (our DIY) | label | Knows the task's category and sends it to the cheapest model that passed the *other* tasks of that category (leave-one-out) | local |
| **Arch-Router 1.5B** (Katanemo) | label, open source | A small LLM guesses the category from plain-English route descriptions; then the same rule | local (3 GB model) |
| **Not Diamond** | label, commercial SaaS | A trained router predicting the best model per prompt, with quality/cost modes. It doesn't know the 5.5 models yet, so older versions stand in | prompts sent to Not Diamond |
| **Jev** (TypeSafe) | label, emerging | The same decision model asked "which of these models should serve this?", given plain-English descriptions and prices of our models | prompts sent to OpenRouter |
| **OpenRouter Auto** | label, commercial | Classifies the request and picks what OpenRouter users spent most on for that kind of task in the last 7 days, within our models | prompts sent to OpenRouter |
| **AWS Bedrock Intelligent Prompt Routing** | managed | Routes within one model family | AWS |

Bedrock's router could only route Claude 3 Haiku ↔ Claude 3.5 Sonnet, not current models, so it
was ruled out early. Details of each router's first test are in the older FINDINGS entries
(7–9 October).

## 7. What we found

All numbers: three runs per task, October 2026. Full tables in [`FINDINGS.md`](FINDINGS.md).

### 7.1 The models

| Model | Realistic, bar 4 | Bar 5 | Quality | Cost per run (99 tasks) | Hard slice, bar 4 |
|---|---|---|---|---|---|
| Haiku 5.5 | 85% | 60% | 4.23 | **$0.20** | 3 / 9 |
| Haiku 4.5 | 36% | 29% | 3.20 | $0.51 | 0 / 9 |
| Sonnet 5.5 | 92% | 74% | 4.43 | $2.94 | 8 / 9 |
| Opus 5.5 | 95% | 75% | 4.38 | $5.59 | **9 / 9** |
| **Oracle** | **97%**, $1.08 | **83%**, $1.16 | | | 9 / 9, $1.49 |

**What it means:**
- **Haiku 5.5 is enough for most typical SDLC work:** 85% correct at 4% of Opus's cost, with
  quality only about 0.2 below Sonnet and Opus. Its predecessor, Haiku 4.5, is no longer worth
  using.
- **Where cheap models fall short:** judgement-heavy work (stories, reviews, requirements,
  incidents) on quality; and **long-context work**, where Haiku 5.5 drops to 30% (on two large
  code explanations it reasoned until it ran out of room and never answered).
- **Opus earns its price only on long-context work:** close to Sonnet on typical tasks, but the
  only model that passed every hard task.
- **The pass bar changes the answer:** at bar 5, Haiku 5.5 falls to 60% while Sonnet and Opus
  stay near 75%, and the oracle needs a bigger model for 22 tasks instead of 10.
- **The potential saving is real:** perfect routing gets 97% correct for $1.08, against 92% for
  $2.94 with always-Sonnet.

### 7.2 The routers

| Router | Realistic, bar 4 | Cost | Bar 5 | Hard slice | Cost |
|---|---|---|---|---|---|
| Always Haiku 5.5 | 86% | $0.20 | 60% | 33% | $0.14 |
| Always Sonnet | 92% | $2.94 | 74% | 89% | $1.94 |
| Always Opus | 95% | $5.59 | 75% | 100% | $3.03 |
| **Oracle** | **97%** | **$1.08** | **83%** | **100%** | **$1.49** |
| Random 50/50 | 91% | $1.74 | 71% | 89% | $1.50 |
| Jev | 93% | $1.84 | 68% | 89% | $1.94 |
| OpenRouter Auto | 90% | $1.50 | 66% | 78% | $1.47 |
| Task-type rule | 92% | $2.10 | 70% | 89% | $2.27 |
| Arch-Router | 91% | $2.69 | 71% | 100% | $3.03 |
| Not Diamond | 96% | $4.51 | 74% | 100% | $2.27 |
| Jev-score | 93% | $2.67 | 73% | 89% | $1.94 |
| RouteLLM BERT | 88% | $2.12 | 69% | 78% | $1.56 |
| RouteLLM MF | 86% | $0.20 | 60% | can't run (prompts too long) | – |

**What it means:**
- **On typical work, routers barely beat random.** Sending a random half of tasks to Sonnet
  gives 91% for $1.74; most routers land close to that. Jev is the best value (93%, 37% under
  always-Sonnet), but only slightly better than chance. At bar 5, no router beats always-Sonnet.
- **On hard work, they split.** Not Diamond and Arch-Router escalate everything and reach 100%,
  but at up to twice the oracle's cost. Jev never picks Opus. OpenRouter Auto sent two hard tasks
  to Haiku 5.5, and both failed.
- **No router handles both workloads:** they over-escalate easy work and under-escalate hard work.
- **Why:** neither the task's author nor a router reading the prompt can reliably tell which
  tasks need a bigger model. Our authors' "hard" labels were mostly wrong; the routers see no
  more than the authors did.
- **Practical limits for clients:**
  - OpenRouter Auto's picks **drift week to week** (on 9 October it sent almost everything to
    Sonnet, a week later mostly Haiku 5.5).
  - RouteLLM MF can't take long prompts.
  - Arch-Router mislabels long prompts.
  - Not Diamond doesn't support the newest models yet.

### 7.3 The decision, in plain terms

- **For typical delivery work:** default to the cheapest strong model (today Haiku 5.5). It gets
  about 85% right for pennies. A router that escalates some tasks adds a few points of
  correctness at roughly 10× the cost; random escalation does almost as well.
- **For long-context work** (large PRs, long logs, long specs): use Sonnet or Opus. That is where
  the cheap model breaks and where Opus earns its price.
- **Managed vs build your own:** no off-the-shelf router captured the oracle's saving. Our simple
  task-type rule did about as well as the managed routers, and it is predictable and free. A rule
  that also uses input size looks promising given the hard-slice results, but it is not tested
  yet. The real gap, knowing which tasks are hard, is unsolved by everyone.

## 8. Caveats

- **Claude bias:** Claude agents wrote and reviewed the tasks, and Claude models answer them.
  Objective graders, an OpenAI judge and the human calibration limit this, but don't remove it.
- **Small samples:** 99 + 9 tasks and 17 calibration answers. Treat the numbers as strong
  directions with error bars, not precise rates.
- **Hard-slice selection:** tasks were kept only if Haiku 5.5 failed them, so its 30% there is
  biased low by design. Sonnet and Opus results are unaffected.
- **Single-turn tasks:** real sessions are multi-turn, with tools and large cached contexts.
- **A moving target:** model prices and capabilities, and routers like OpenRouter Auto, change
  monthly. "Difficulty" is relative to today's models.

## 9. Where the files are

| What | Where |
|---|---|
| Tasks | `harness/data/sdlc.yaml`, `harness/data/sdlc_hard.yaml` |
| Task specs and review checklist | `harness/data/spec/` |
| Review trail | `harness/data/drafts/` (reports and `*.review*.yaml`) |
| Models, prices, judge | `harness/config/models.yaml`, `setups.yaml` |
| Quality rubrics | `harness/config/quality_rubrics.yaml` |
| Router settings | `harness/config/jev.yaml`, `notdiamond.yaml`, `openrouter_auto.yaml`, `arch_router.yaml` |
| **Local results** (git-ignored, on the machine that ran them) | `harness/results/` |
| Every answer and grade, per run | `results/sdlc-100/`, `sdlc-100-r2/`, `sdlc-100-r3/`; `hard-r1..r3/` |
| Three runs combined (headline numbers) | `results/sdlc-100-x3-bar4/`, `-bar5/`; `hard-x3-bar4/`, `-bar5/` |
| Oracle and measured difficulty | `oracle.jsonl` in each folder |
| Each router's pick per task | `results/<run>/replay/<router>__<models>/picks.csv` |
| Side-by-side model answers | `results/sdlc-pilot/compare-*.md` |
| Judge calibration | `results/calibration/` |

## 10. What's next

See [`TODO.md`](TODO.md): tighten the judge where it disagrees with the human; train a router on
our own measured results (with a train/test split); test a simple "size + task type" rule; an
effort sweep (the same model at lower effort as an alternative to routing); and multi-turn,
agentic scenarios.
