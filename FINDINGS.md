# Findings — Intelligent Routing PoV

Evidence log, newest first. Each entry states where its numbers came from, so they can be
reproduced. Treat early entries as directional. The dataset is still small.

---

## 2026-11-25 — Not Diamond: the cost setting changes nothing, the slider flips to all-Haiku, and Claude 5.5 is still unsupported

**Setup.** Not Diamond pre-trained router (SDK `notdiamond` 1.7.0), on the 99 realistic tasks, with
the same stand-ins as before (Haiku 4.5, Sonnet 4.6 and Opus 4.7, mapped to the 5.5 tiers). Offline
replay on run `sdlc-100-x3-bar4`, no new Claude calls. Prompts were sent to Not Diamond; routing fees
were a few cents. Reproduce (needs `NOT_DIAMOND_API_KEY`):
`cd harness && uv run routing-eval replay --data data/sdlc.yaml --run-name sdlc-100-x3-bar4 --router notdiamond-cost`
(and `notdiamond-2`, `notdiamond-3`).

| Setting | Picks (Haiku / Sonnet / Opus) | Correct | Cost | Matched oracle |
|---|---|---|---|---|
| Default (quality first) | 0 / 35 / 64 | 96% | $4.51 | 5 |
| `cost` mode | 0 / 35 / 64 | 96% | $4.51 | 5 |
| Slider 2 (`cost_quality_tradeoff`) | 40 / 2 / 57 | 92% | $3.01 | 37 |
| Slider 3 | 98 / 1 / 0 | 86% | $0.24 | 87 |

Reference: always Haiku 86% / $0.20, always Sonnet 92% / $2.94, always Opus 95% / $5.59, oracle
97% / $1.08.

**Observations.**
1. **`cost` mode gives the same picks as the default.** All 99 picks are identical.
2. **Slider 2 matches always-Sonnet's correctness for slightly more money.** It skips Sonnet almost
   entirely, sending tasks to either Haiku or Opus. It escalated 59 tasks and caught 6 of the 11 that
   needed a bigger model. Random escalation of 59 tasks would catch about 6.6. The 5 it missed were
   2 user stories, 2 requirements reviews and the unit-test task `testgen-mask-card-pan`.
3. **Slider 3 is always-Haiku in practice.** It failed all 11 tasks that needed a bigger model.
4. **No useful middle setting**, as on the 24-task set (2026-10-08). The settings move how many tasks
   escalate, not which ones.

**Claude 5.5 support, probed 2026-11-25.** One call with `claude-haiku-5-5`, `claude-sonnet-5-5`
and `claude-opus-5-5` returned `400 – Provider claude-haiku-5-5 not recognized` (request
`c589fd85-69dc-473d`). The check stopped at the first model, so Sonnet 5.5 and Opus 5.5 were not
checked one by one. A control call with the 4.x stand-ins was accepted, so the key and request format
work. Not Diamond's routing model list (`docs.notdiamond.ai/docs/llm-models`, last updated
2026-05-22) lists no Claude 5.x model; its newest are Opus 4.7, Sonnet 4.6, Opus 4.6 and Haiku 4.5.
For the control prompt ("Convert 2026-11-25 to ISO 8601 week format") it picked Opus 4.7.

---

## 2026-11-24 — Consistency check, and results not logged before: KNN, neutral Jev wording, MF threshold, AWS and Arch-Router paper

**Consistency check.** `harness/results/per-task-routing.csv` reproduces the router table. Each
router's pass count matches its percentage (for example Not Diamond 95 of 99 = 96%). The
always-Haiku figure is 85% in the models table and 86% in the router table. Both are 85 of 99
(85.9%); the two tables aggregate differently, and the notes do not say how.

**LLMRouter KNN (realistic set, leave-one-out over 99; `results/llmrouter-knn/results.md`).**
- Quality labels, k=5: 92 of 99 (93%), $2.82, matched oracle 45. Picks Haiku / Sonnet / Opus = 42 / 33 / 24.
- Balanced labels, k=5: 87 of 99 (88%), $0.91, matched 78.
- Cheapest-pass labels, k=5: 87 of 99 (88%), $0.44, matched 83. Its picks are 92 Haiku, 7 Sonnet.
- Across k = 1, 5, 10 and cosine distance: quality labels 89–93% at $2.52–$2.82; balanced 85–88%
  at $0.26–$1.65; cheapest-pass 85–89% at $0.20–$0.90.
- Long-context set (9 tasks): stored on the 99 realistic tasks, quality labels 5/9 at $1.43; with
  leave-one-out over all 108, quality labels 7/9 at $2.17. Balanced and cheapest-pass labels 3/9 at
  $0.14 in both variants.
- Why it falls short: almost all cheapest-pass labels are Haiku, so a 5-neighbour vote returns
  Haiku. Length is not in the embedding (cut at 4,096 tokens).

**Jev with a neutral instruction (hard set, `results/hard-x3-bar4-jev2`).** The cost-aware
instruction picked Sonnet for all 9 tasks (89%, $1.94). The neutral instruction ("choose the model
most likely to answer correctly; cost is secondary") picked Opus for 8 tasks and Sonnet for 1, and
passed 9 of 9. Cost was $2.86 as recorded in the earlier run and $2.84 recomputed from token counts.
Always-Opus was $3.03 and the oracle $1.49. This is 9 tasks; treat it as a direction. The wording
moved the whole set together. It did not single out the tasks that need Opus.

**RouteLLM threshold sweep (realistic set; our own count, `results/sdlc-100-x3-bar4/router_scores/`).**
Pass counts use the majority-of-3 pass flags. Costs were not recomputed.

| Threshold | Tasks sent to Sonnet | Passed |
|---|---|---|
| MF 0.5 (our setting) | 0 | 85 |
| MF 0.30 | 7 | 85 |
| MF 0.188 | 38 | 85 |
| MF 0.116 (RouteLLM's calibration for 50% strong-model traffic) | 84 | 89 |
| MF 0.10 | 90 | 89 |
| BERT 0.5 | 71 | 87 |
| BERT 0.30 or lower | 99 | 91 |

The 0.116 value comes from RouteLLM's calibration tool output, reported in search results. The
RouteLLM README gives 0.11593 in one place and 0.1881 in another. Check it in the repo before quoting.

**AWS Bedrock prompt routing, rechecked November 2026.** The current prompt-routing page lists five
models: Amazon Nova Lite and Nova Pro, Meta Llama 3.1 8B and 70B, and Llama 3.3 70B. No Anthropic
Claude model is listed, and routing stays within one model family. The doc-history page was read
partly from a summary and shows no entry adding a Claude model to routing. The page's CLI example
uses a Claude Sonnet 4.5 identifier that is not in its table. Our October probe still applies: the
default router accepted only Claude 3 Haiku and 3.5 Sonnet, and custom routers rejected Haiku 4.5 and
Sonnet 5.5.

**Arch-Router paper (arXiv 2506.16655, v1, read November 2026).** The paper says it "curated a set of
43k samples". The samples are LLM-generated: route policies, then synthetic dialogues checked by an
LLM. Training is not described as using human preference votes or Arena data. Arena data (LMSYS-1M) is
used only for evaluation. The base model is Qwen2.5-1.5B, chosen from models under 2B on a validation
split. The paper has no software-engineering benchmark, only one 11-turn coding case study in its
appendix. The paper does not state the base model's context length in the sections read. Its own
counts do not agree: 43k samples against 5,194 conversations in a summarised table (unverified).
Sections 6.3 onward were read from a summary.

**Context limits, checked.** Arch-Router's local config gives `max_position_embeddings` of 32,768.
Three of the nine hard prompts exceed it: 64,684, 60,266 and 41,717 tokens. Longformer, used by the KNN
router, has a 4,096-token limit in its model card.

**Still open.** The KNN router's code is not in the repository. `harness/src` and `harness/scripts`
contain no KNN code, and only its outputs are in `results/llmrouter-knn/`. The numbers above cannot be
reproduced from the repo until that code is committed. RouteLLM BERT's input limit is unconfirmed: sources give 512 and 8,192. The three-way
Jev-score result (0.4 and 0.7 thresholds, 94% at $4.77) has no saved replay in the repo, so it is not
logged here. Find its output or re-run it before quoting.

---

## 2026-11-22 — Arch-Router re-run with the correct routes; its labels follow the route descriptions, not our category names

**Setup.**
- The Arch-Router config used for the 2026-10-25 entry offered 23 routes: the 15 SDLC task types
  plus 8 types from the original 24-task seed set (`code_review`, `user_story`,
  `incident_summary` and others). The SDLC sets have no tasks of the seed types. A seed route has
  no examples for the leave-one-out rule, so a task labelled with one went to Opus.
- Fix: `harness/config/arch_router.yaml` now holds the 15 SDLC routes under `routes` and the
  seed routes under `seed_routes` (router `arch-router-seed`, for run `w1-api`). Route
  descriptions are unchanged. The old replays are kept as `*.23-routes-backup` in the run
  folders.
- Local model, no API calls. Reproduce:
  `cd harness && uv run routing-eval replay --data data/sdlc.yaml --run-name sdlc-100-x3-bar4 --router arch-router`
  (and `--data data/sdlc_hard.yaml --run-name hard-x3-bar4`).

**Results.**

| | Realistic, 23 routes | Realistic, 15 routes | Hard, 23 routes | Hard, 15 routes |
|---|---|---|---|---|
| Labels matching the task type | 63/99 | 72/99 | 2/9 | 2/9 |
| Picked the oracle's model | 52 | 64 | 1 | 3 |
| Correct (judge ≥ 4) | 91% | 91% | 100% | 89% |
| Cost | $2.69 | $2.09 | $3.03 | $2.38 |
| Correct (judge = 5) | 71% | 71% | – | – |

- Picks with 15 routes, Haiku 5.5 / Sonnet / Opus: realistic 62 / 26 / 11, hard 1 / 2 / 6.
- On the realistic set, Arch-Router is now close to the task-type rule, which has perfect labels
  (92% at $2.10).
- On the hard set it still sends 6 of 9 tasks to Opus. This comes from our setup: on the hard
  set the route → model rule learns only from the other 8 hard tasks, so a route with no hard
  example, and `other`, fall back to Opus. The task-type rule has the same limit there.

**Learning: the labels follow the route descriptions, and our categories overlap.**
- Of the 27 realistic tasks labelled differently from their category, 24 still passed and 3
  failed. Most of the 27 are boundary cases between categories, not misreadings of the prompt.
- Example: `adr-emar-event-sourcing-review` (category `architecture_decision`) was labelled
  `code_and_pr_review`. The prompt gives a draft ADR and 14 review comments and asks, for each
  comment, ACT, PUSH BACK or NIT. Our `code_and_pr_review` description reads "Reviewing a code
  change or pull request, or deciding which review comments to act on". The
  `architecture_decision` description reads "Choosing between architecture options under
  constraints and recording the decision and its trade-offs". The task asks for the first, so
  the label matches the description we wrote. The category was set from the subject matter
  (an ADR); the description describes the action asked for.
- Similar cases: schema tasks that ask for DDL labelled `sql_generation`; a stuck rollout and a
  security-scan triage labelled `incident_and_logs`; document Q&A over policies labelled
  `requirements_review`; 5 of 7 fact questions, written as engineering scenarios, labelled by
  their scenario (incident, bug fix, DevOps).
- Implications:
  - Label accuracy measures the route descriptions as much as the classifier. 72/99 is a lower
    bound on how well Arch-Router reads prompts.
  - A team using Arch-Router has to write descriptions that separate kinds of work by the
    action asked for, not by topic, and test them on its own prompts. Tightening our
    descriptions would raise our score, but would tune them to this task set.
  - In Arch-Router's intended design, a person writes the route → model table. Our learned
    leave-one-out table is our own addition, used so that Arch-Router and the task-type rule
    differ only in how the label is obtained.

---

## 2026-10-25 — 99-task SDLC set: Haiku 5.5 handles most work; routers barely beat random, except on long-context work

**Setup.**
- **Dataset:** `harness/data/sdlc.yaml`, 99 single-turn tasks across 15 SDLC categories.
  - Category agents generated the tasks. Separate reviewer agents checked them against
    `data/spec/REVIEW_CHECKLIST.md`, with up to 2 revise rounds. Hard tasks were probed on
    Haiku 5.5.
  - 51 tasks are fully objective (tests, SQL, schema checks). 43 use phrase checks plus the
    judge. 5 are judge-only.
- **Hard slice:** `harness/data/sdlc_hard.yaml`, 9 long-context tasks with 18,754–70,425 tokens of
  input each, as counted by Claude's API. (Earlier text said 14–33k; that was an estimate
  from characters ÷ 4.)
  - A task was accepted only if Haiku 5.5 failed at least 2 of 3 probes and Sonnet or Opus
    passed.
- **Models:** Haiku 5.5 (`api-cheapest`, $0.10 / $0.50 per million tokens), Haiku 4.5, Sonnet
  5.5 and Opus 5.5, all via the Anthropic API with `max_tokens` 32k.
- **Judge:** OpenAI `gpt-6.1-sol`, so Claude answers are not graded by a Claude model.
  - It also gives every answer a 1–5 quality score from per-category rubrics
    (`config/quality_rubrics.yaml`).
- **Runs:** every set was run 3 times.
  - A task counts as passed when a model passes it in at least 2 of the 3 runs.
  - "Bar 4" is the normal pass mark (judge ≥ 4). "Bar 5" requires a perfect judge score.

Reproduce:
```bash
cd harness
uv run routing-eval run --data data/sdlc.yaml --setup api-cheapest --setup api-cheap \
  --setup api-mid --setup api-strong --run-name sdlc-100      # and -r2, -r3
uv run routing-eval combine --data data/sdlc.yaml --runs sdlc-100 sdlc-100-r2 sdlc-100-r3 \
  --out sdlc-100-x3-bar4                                       # add --judge-pass 5 for bar 5
uv run routing-eval oracle --run-name sdlc-100-x3-bar4
uv run routing-eval replay --data data/sdlc.yaml --run-name sdlc-100-x3-bar4 --router jev
```

**Spend:**
- 99-task runs: $11.70 for the first, $23.13 for the two repeats.
- Hard slice: $21.73 for the probes during generation, $23.95 for its 3-run baseline.
- Judge calibration re-grades: under $1.
- Router calls: under $1.

### Models: realistic mix (99 tasks, 3 runs)

| Model | Correct, bar 4 | Correct, bar 5 | Quality (1–5) | Cost per run |
|---|---|---|---|---|
| Haiku 5.5 | 85% | 60% | 4.23 | $0.20 |
| Haiku 4.5 | 36% | 29% | 3.20 | $0.51 |
| Sonnet 5.5 | 92% | 74% | 4.43 | $2.94 |
| Opus 5.5 | 95% | 75% | 4.38 | $5.59 |
| **Oracle** (cheapest model that passes) | **97%**, $1.08 | **83%**, $1.16 | | |

Measured difficulty (cheapest model that passed), compared with the author's label:

| Pass bar | Haiku 5.5 | Haiku 4.5 | Sonnet | Opus | None |
|---|---|---|---|---|---|
| Bar 4 | 84 | 2 | 8 | 2 | 3 |
| Bar 5 | 58 | 3 | 17 | 5 | 16 |

Of the 20 tasks the authors labelled `hard`, Haiku 5.5 solved 15 in the single-run baseline.

### Models: hard slice (9 long-context tasks, 3 runs)

| Model | Correct, bar 4 | Correct, bar 5 | Quality | Cost per run |
|---|---|---|---|---|
| Haiku 5.5 | 3 / 9 (30% pass rate) | 3 / 9 | 3.09 | $0.14 |
| Haiku 4.5 | 0 / 9 | 0 / 9 | 1.73 | $0.51 |
| Sonnet 5.5 | 8 / 9 | 5 / 9 | 3.80 | $1.94 |
| Opus 5.5 | **9 / 9** | **7 / 9** | 3.86 | $3.03 |
| **Oracle** | 9 / 9, $1.49 (3 Haiku 5.5, 5 Sonnet, 1 Opus) | 7 / 9, $1.16 (3 / 2 / 2 Opus) | | |

### Routers (replayed on the 3-run results; no new model calls)

| Router | Realistic, bar 4 | Cost | Realistic, bar 5 | Hard slice, bar 4 | Cost |
|---|---|---|---|---|---|
| Always Haiku 5.5 | 86% | $0.20 | 60% | 33% | $0.14 |
| Always Sonnet 5.5 | 92% | $2.94 | 74% | 89% | $1.94 |
| Always Opus 5.5 | 95% | $5.59 | 75% | 100% | $3.03 |
| **Oracle** | **97%** | **$1.08** | **83%** | **100%** | **$1.49** |
| Jev (picks the model) | 93% | $1.84 | 68% | 89% (all Sonnet) | $1.94 |
| OpenRouter Auto | 90% | $1.50 | 66% | 78% | $1.47 |
| Task-type rule | 92% | $2.10 | 70% | 89% | $2.27 |
| Arch-Router 1.5B (superseded, see 2026-11-22: 91% / $2.09 / 71% / 89% / $2.38) | 91% | $2.69 | 71% | 100% (all Opus) | $3.03 |
| Not Diamond | 96% | $4.51 | 74% | **100%** | $2.27 |
| Jev-score (Haiku 5.5 or Sonnet, 50% threshold) | 93% | $2.67 | 73% | 89% | $1.94 |
| Random (50/50 Haiku 5.5 / Sonnet) | 91% | $1.74 | 71% | 89% | $1.50 |
| RouteLLM BERT | 88% | $2.12 | 69% | 78% | $1.56 |
| RouteLLM MF | 86% | $0.20 | 60% | fails: embeddings reject inputs over 8,192 tokens | – |

### Observations

1. **Haiku 5.5 as default on typical work.** It is 85% correct at 4% of Opus's cost. Its
   quality is about 0.2 points below Sonnet and Opus. Haiku 4.5 (36%) is no longer worth
   using.
2. **Opus beats Sonnet only on long-context work.**
   - On the realistic mix they are close (95% vs 92%).
   - On the hard slice Opus is the only model that passes every task. It leads 7 to 5 at
     bar 5.
3. **Cheap models fail on long inputs.**
   - Haiku 5.5 drops from 85% to 30% on the hard slice.
   - On two large code explanations it reasoned until it hit the 32k limit in all 3 runs and
     never answered.
   - Multi-file *code* tasks did not stop it. The generators could not produce a code task
     that Haiku 5.5 failed.
4. **The pass bar is a client decision, and it changes the result.**
   - Requiring a perfect judge score cuts Haiku 5.5 from 85% to 60%. Sonnet and Opus drop
     only to about 75%.
   - The oracle then needs Sonnet or Opus for 22 tasks instead of 10.
5. **On typical work, routers barely beat random.**
   - Random 50/50 routing gets 91% for $1.74. Most routers land close to it.
   - Jev gives the best value: 93% for $1.84, 37% under always-Sonnet. The gap to random is
     small.
   - At bar 5, no router beats always-Sonnet.
6. **On the hard slice, most routers escalate.**
   - Not Diamond matches the oracle's correctness at 50% more cost.
   - Jev never picks Opus.
   - OpenRouter Auto sends two hard tasks to Haiku 5.5. One fails (`explain-ev-charging-session-billing`);
     the other passes (corrected 2026-11-25). Its second miss is a Sonnet pick on a task that needed Opus.
   - No single router handles both workloads. Routers over-escalate easy work and
     under-escalate hard work.
7. **Author-assigned difficulty does not predict which model is needed.**
   - Haiku 5.5 solved 15 of the 20 tasks labelled hard.
   - The tasks that need Sonnet are spread across easy, medium and hard labels.
   - If task writers cannot tell from the prompt, a router reading the prompt has the same
     problem.
8. **One run per task overstates certainty.**
   - Haiku 5.5's result changes between runs on 21 of 99 tasks.
   - Sonnet is the most consistent. It passes 85 tasks every time.
   - Report pass rates, not single runs.
9. **OpenRouter Auto changes week to week.**
   - It follows what OpenRouter users spent on over the last 7 days.
   - The same kinds of task went to Sonnet on 9 October and mostly to Haiku 5.5 on 16 October.
   - Its cost and quality are therefore hard to predict.
10. **Practical limits:**
    - RouteLLM MF cannot take prompts over 8,192 tokens, so it produced no scores on the hard
      slice (all 9 prompts rejected).
      - Cause: MF embeds each prompt with OpenAI `text-embedding-3-small`
        (`routellm/routers/matrix_factorization/model.py`). That model accepts at most 8,192
        tokens per input. The cap is per model and is not raised by account tier.
        `text-embedding-3-large` has the same cap.
      - MF's weights were trained on that model's 1,536-dimension vectors. A different embedding
        model with a longer limit would need MF to be retrained.
      - Workarounds not tested: truncate to the first ~8k tokens, or average chunk embeddings.
        Both change how RouteLLM was designed to be used.
    - Arch-Router mislabelled 7 of the 9 long prompts (unchanged with the corrected routes,
      2026-11-22).
    - Not Diamond does not know the 5.5 models, so it used older stand-ins.

### Judge calibration (17 answers scored blind by a senior engineer)

The calibration sheet was built from the realistic baseline. It was weighted towards
borderline judge scores (3 and 4). Model names were hidden.

| Measure | Result |
|---|---|
| Pass/fail agreement (≥ 4) | **14 / 17 (82%)** |
| Correctness score | exact 7 / 17, within one point 14 / 17; judge 0.3 points stricter on average |
| Quality score | judge 0.3 points more generous; correlation 0.67 |
| Range used for quality | human 1–5, judge only 3–5 |

- **Two of the three disagreements are requirements reviews.** The judge failed them and the
  human would accept them. The judge is still too strict in that category. This holds even
  after the rubric fix of 2026-10-18 (`8bc0f6e`), which stopped failing answers for padding.
- **The third is an incident summary the judge passed.** The human found internal
  inconsistencies in it.
- **The judge compresses quality to 3–5.** Quality gaps between models (e.g. Haiku 4.5 vs
  the rest) are likely understated.
- **The sample is small** (true agreement plausibly 60–95%). This shows the judge is
  reasonable, not that it is precise.

### Caveats

- Claude models answer the tasks, and Claude agents wrote and reviewed them. Objective
  graders, an OpenAI judge and the human calibration limit that bias but do not remove it.
- **The hard slice has only 9 tasks.**
- Hard-slice acceptance used Haiku 5.5's own failures, so its 30% pass rate is biased low by
  selection. The Sonnet and Opus results are not affected.
- All tasks are single-turn. Real sessions are multi-turn with large cached contexts.

### Next

- Loosen the remaining requirements-review rubrics. Anchor the quality scale with examples
  of weak answers.
- Then re-judge (cents) and extend the calibration to 30 answers.
- KNN on our own measured labels is done (2026-11-24, leave-one-out). A held-out split would be a
  stricter test.
- Calibrate thresholds on our own tasks (MF, BERT) and log the costs for each threshold.
- Test long, multi-turn coding sessions. This is untested, and the context limits matter most there.

---

## 2026-10-09 — OpenRouter Auto Router picks by cost tier, not by prompt

**Setup:** OpenRouter Auto (`openrouter/auto`), limited with `allowed_models` to our exact
baseline models (`anthropic/claude-haiku-4.5`, `claude-sonnet-5.5`, `claude-opus-5.5`), so no
stand-ins. It answers the prompt itself. Each request asked for 1 output token, read the pick
from the response `model`, then replayed our saved answer. Router metadata gives the task type
it classified. Prompts were sent to OpenRouter and the picked provider. Total spend for all
six settings: $0.10. Offline replay on run `w1-api`. Reproduce (needs `OPENROUTER_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router openrouter-auto`

| Setting | Picks (Haiku / Sonnet / Opus) | Matches oracle | Correct | Cost |
|---|---|---|---|---|
| default (no tier) | 2 / 22 / 0 | 9 / 24 | 83% | $0.441 |
| `low`, `medium` | 0 / 24 / 0 | 9 / 24 | 88% | $0.463 (= always Sonnet) |
| `high` | 0 / 3 / 21 | 1 / 24 | 96% | $0.896 |
| `xhigh`, `max` | 0 / 0 / 24 | 0 / 24 | 96% | $0.906 (= always Opus) |

Reference: always Haiku 62% / $0.084, oracle 100% / $0.296.

### Observations

1. **Among our three models it is a tier switch, not a per-prompt router.** It classifies each
   prompt adequately (`code:debugging`, `code:sql_database`, `content_writing`, ...). The
   most-spent-on model is the same for every task type: Sonnet at `low` / `medium`, Opus at
   `high` and above. The exception is SQL, which stays on Sonnet at `high`. Prompt difficulty
   does not change the pick.
2. **It never picks Haiku by design.** The only two Haiku picks (default setting) had no task
   type. Classification was unavailable and it fell back to a default. Market spend favours
   Sonnet even for routine tasks Haiku handles.
3. **"Popular" is not "needed".** Routing by what other users spend on reproduces the market's
   default model. It cannot capture the saving from sending easy tasks to a cheaper model.
   It may do more with a wider pool (other vendors), but that was not our question.
4. **Tier is a band, not a ceiling.** `low` excludes models cheaper than the band. This is why
   `low` picks Sonnet over Haiku.
5. **Gotcha:** OpenRouter also lists `anthropic/claude-haiku-5.5` at $0.10 / $0.50 per million
   tokens (10x cheaper than Haiku 4.5). It is not in our baseline. Worth adding as a cheap tier.

---

## 2026-10-09 — Jev (TypeSafe) is the first router that ranks difficulty better than random

**Setup:** TypeSafe's Jev (`jev-1.13`), called through OpenRouter's System One API. Prompts
were sent to OpenRouter / TypeSafe. Cost was about $0.00002 per call, under 1 cent for
everything. Called directly, not through jev-router. Two questions per prompt
(`harness/config/jev.yaml`):
- `jev`: **choice** between our actual models (Haiku 4.5, Sonnet 5.5, Opus 5.5, described in
  plain English with prices), so no stand-ins.
- `jev-score`: **score**, "how demanding is this: low / medium / high?". Jev's 0–2 weighted
  position, scaled to 0–1, is the score for the two-model replay.

Offline replay on run `w1-api`, no new Claude calls. Reproduce (needs `OPENROUTER_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router jev-score --weak api-cheap --strong api-mid`

**Ranking (AUC; 0.5 = random, 1.0 = perfect):** Jev 0.65, RouteLLM MF 0.40, BERT 0.36.
The random router itself scores 0.36 on these 24 tasks, so differences of this size are
within noise. Re-check on the larger dataset.

**Haiku vs Sonnet, by share of tasks sent to Sonnet (most demanding first):**

| Share to Sonnet | Correct | Cost |
|---|---|---|
| 0% (always Haiku) | 62% | $0.084 |
| 50% | 83% | $0.408 |
| 70% | 88% | $0.426 |
| **80%** | **96%** | **$0.447** |
| 100% (always Sonnet) | 88% | $0.463 |
| Oracle | 100% | $0.296 |

**Haiku vs Opus:** at 80% to Opus, 96% correct at $0.864 vs always-Opus 96% at $0.906 (5%
cheaper at equal quality). Random at 70–90% to Opus: 79–88% correct.

**Choice question (`jev`, picks across all three):** Haiku 17, Sonnet 7, Opus 0. 71% correct at
$0.350. Matched the oracle on 14/24. 3 wasted, 7 wrong answers. Below always-Sonnet.

### Observations

1. **Scoring difficulty beats picking a model.** Asked "how demanding?", the same model gives
   a usable ranking. Asked "which model?", it leans cheap and gets 7 answers wrong. Use the
   score with a threshold you set, not its pick.
2. **The best point beats always-Sonnet, partly by chance.** Keeping the 5 least demanding
   tasks on Haiku gives 96% vs Sonnet's 88%, because Haiku passed tasks Sonnet failed. The
   saving is only $0.016. The quality gain comes from the model mix, not routing.
3. **Its misses match other routers' misses.** A password-reset user story, an SQL-injection
   review and a merge-intervals function all look routine, but Haiku failed them.
4. **The default threshold (0.5) is too low for Sonnet-level quality** (75% correct). The useful
   setting was "send 70–80% to the stronger model", which saves little. On these 24 tasks,
   Jev helps avoid quality loss more than it cuts cost.
5. **Gotchas:** score questions take `criteria` as an ordered *list*; choice questions take a
   mapping. `score` is the 0..n-1 weighted position, not 0–1. Jev is also available through
   OpenRouter with no TypeSafe account (`typesafe/jev-1.13`, input tokens billed only).
6. Maturity: launched September 2026. File under "emerging" in the PoV.

---

## 2026-10-08 — Not Diamond (commercial router) doesn't beat "always Sonnet"

**Setup:** Not Diamond pre-trained router (SDK `notdiamond` 1.7.0), asked to pick between
Claude Haiku 4.5, Sonnet 4.6 and Opus 4.7. It does not support Sonnet 5.5 or Opus 5.5 yet.
Its Sonnet 4.6 and Opus 4.7 picks are mapped to our Sonnet 5.5 and Opus 5.5 answers
(`harness/config/notdiamond.yaml`). This tests its judgement of prompt difficulty using the
same tiers. Prompts were sent to Not Diamond (well under 1 cent in routing fees for all
runs). Offline replay on run `w1-api`, no new Claude calls. Reproduce (needs
`NOT_DIAMOND_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router notdiamond`

**Headline:** at its default (quality first), Not Diamond never picks Haiku. 14 tasks go to
Opus and 10 to Sonnet. Result: **88% correct at $0.722**. This equals always-Sonnet's
correctness (88% at $0.463) for 56% more money. It matched the oracle's pick on only 4/24
tasks. 17 tasks went to a pricier model than needed. Its `cost` mode gives almost the same
result.

**Cost/quality slider** (`cost_quality_tradeoff`: 0 = quality first, 10 = always cheapest):

| Setting | Picks (Haiku / Sonnet / Opus) | Matches oracle | Correct | Cost |
|---|---|---|---|---|
| default, 0, 1, `cost` | 0–1 / 10 / 13–14 | 4–5 / 24 | 88% | $0.72 |
| 2 | 15 / 1 / 8 | 9 / 24 | 71% | $0.288 |
| 3 | 23 / 1 / 0 | 16 / 24 | 67% | $0.104 |
| 5, 7, 9 | 24 / 0 / 0 | 15 / 24 | 62% | $0.084 |

Reference: always Haiku 62% / $0.084, always Sonnet 88% / $0.463, always Opus 96% / $0.906,
oracle 100% / $0.296.

### Observations

1. **No setting beats always-Sonnet.** The slider jumps from "almost never Haiku" (1) to
   "almost always Haiku" (3). There is no useful middle setting on our tasks.
2. **Its escalations do not line up with need.** At setting 2 it sends 7 tasks to Opus that
   Haiku solved, and keeps 7 tasks that needed Sonnet on Haiku. It moves tasks, but not the
   right ones. The RouteLLM routers show the same pattern. A generic router trained on
   general traffic does not know which engineering tasks are hard.
3. **Commercial routers trail the newest models.** Not Diamond's Claude list ends at Sonnet 4.6
   and Opus 4.7 (checked 2026-10-08). Bedrock IPR shows the same lag. Its custom router can
   train on any model, including ours, from our own evaluation data. That is the fair
   "trained on your data" test once the dataset is 300–500 tasks.
4. **Gotchas:** model names mix styles (`claude-haiku-4-5-20251001` but `claude-sonnet-4.6`,
   `claude-opus-4.7`). The SDK response has `providers` (a list), not `provider` as in the
   docs.
5. Not Diamond also sells an early-preview "pre-trained router for coding agents". Not tested.

---

## 2026-10-08 — Arch-Router labels every task correctly; "task type → model" is the weak part

**Setup:** Katanemo Arch-Router 1.5B, run locally (Apple GPU, prompts stay on the machine),
with 8 routes, one per task type, described in plain English (`harness/config/arch_router.yaml`).
Each label maps to a model by a rule learned without seeing the task: the cheapest of Haiku /
Sonnet / Opus that passed all the *other* tasks of that type (leave-one-out). Offline replay
on run `w1-api`, no new Claude calls. Reproduce:
`cd harness && uv run routing-eval replay --run-name w1-api --router arch-router`
(`--router task-type` gives the same rule with the true task type, i.e. a perfect labeller.)

**Headline:** Arch-Router matched the true task type on **24/24 prompts** (median 0.2 s per
prompt). Its result therefore equals the perfect-labeller rule: **79% correct at $0.368**.
That is worse than always using Sonnet (88% at $0.463). Pick accuracy vs the oracle: 11/24
(46%). Mistakes: 8 tasks sent to a pricier model than needed (+$0.11) and 5 wrong answers.

| Setup | Correct | Cost |
|---|---|---|
| Always Haiku | 62% | $0.084 |
| Arch-Router (= task-type rule) | 79% | $0.368 |
| Always Sonnet | 88% | $0.463 |
| Always Opus | 96% | $0.906 |
| Oracle | 100% | $0.296 |

### Observations

1. **Recognising the task type is easy. Routing does not fail there.** A 1.5B model labels
   clean, single-turn engineering prompts perfectly. A keyword rule would probably do as well
   on these prompts. Arch-Router's value is on messy, multi-turn traffic (not tested here).
2. **Task type alone does not predict which model is needed.** Difficulty varies within a type.
   The two easy SQL tasks pass on Haiku, so the rule sends the hard SQL task to Haiku too,
   and it fails. The rule was perfect only where all tasks of a type behave alike (user
   stories → Sonnet, RAG Q&A and unit tests → Haiku).
3. **Leave-one-out with 3 tasks per type is strict** (each rule learned from 2 examples). This
   understates a policy learned from more data. Re-run on the 300–500-task dataset.
4. **Licence:** Katanemo Community License (DigitalOcean). Free use, but commercial use needs
   a separate licence (section 4). Accepted for this internal PoV. A client deployment would
   need the commercial licence.
5. **Gotcha:** Arch-Router replies Python-style (`{'route': 'sql_generation'}`, single
   quotes), unlike the JSON shown in its model card. Parse both.

---

## 2026-10-08 — RouteLLM's best router (matrix factorisation) does no better than BERT

**Setup:** RouteLLM 0.2.0 MF router (`routellm/mf_gpt4_augmented`, the best router in the
RouteLLM paper). It embeds each prompt with OpenAI `text-embedding-3-small`, so the task
prompts were sent to OpenAI (cost well under 1 cent). Offline replay on run `w1-api`, no new
Claude calls. Reproduce (needs `OPENAI_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router routellm-mf --weak api-cheap --strong api-strong`

**Headline:** at the default threshold (score ≥ 0.5 → strong model) MF sends every task to
Haiku, because all 24 scores fall between 0.08 and 0.37. Accuracy vs the oracle is 15/24
(62%), only because Haiku was the right pick on 15 tasks. It makes 0 wasted-money mistakes
and 9 wrong answers, so it is identical to "always Haiku" (62% correct, $0.084). The same holds
for Haiku vs Sonnet and Haiku vs Opus.

**Ranking quality (independent of the threshold):** MF ranks prompts worse than random:
**AUC 0.40** (BERT 0.36; 0.5 = random, 1.0 = perfect). As with BERT, the three user stories
that Haiku failed get the lowest scores of all 24 tasks. Easy code tasks that Haiku passed
get the highest.

| % of prompts to Opus | MF pass / cost | BERT pass / cost | Random pass / cost |
|---|---|---|---|
| 30% | 67% / $0.318 | 75% / $0.190 | 71% / $0.210 |
| 50% | 75% / $0.516 | 75% / $0.297 | 75% / $0.535 |
| 70% | 83% / $0.592 | 79% / $0.567 | 79% / $0.688 |
| 90% | 88% / $0.686 | 88% / $0.744 | 88% / $0.824 |

Pair oracle (Haiku/Opus): 100% at $0.556. No share gets MF within 2 points of Opus-only (96%).

### Observations

1. **The default threshold is unusable.** MF's scores are compressed (max 0.37), so 0.5 means
   "never escalate". RouteLLM expects the threshold to be calibrated per workload (pick the
   share of traffic for the strong model). That is extra work and needs labelled data anyway.
2. **Both pretrained RouteLLM routers fail the same way.** They learned "code looks hard, prose
   looks easy" from chat data. On engineering work it is often the reverse: user stories,
   reviews and incident write-ups need the stronger model. This supports H2: generic routers
   need training on your own tasks, which is LLMRouter's job.
3. **Data handling:** MF and SW send every prompt to OpenAI for embeddings. That is a
   client-data question even though the cost is negligible.
4. **SW-ranking router not run.** It fails to load with current `datasets` (RouteLLM's two
   Arena datasets store text as different string types). It is RouteLLM's older method and
   ranked below MF in their paper, so it was skipped.
5. Small sample (24 tasks, 9 that need a stronger model). Treat as directional.

---

## 2026-10-07 — RouteLLM (pretrained BERT router) does not transfer to engineering tasks

**Setup:** RouteLLM 0.2.0, local BERT router (`routellm/bert_gpt4_augmented`, trained on
GPT-4 vs Mixtral chat preferences). Routes Haiku 4.5 (weak) vs Opus 5.5 (strong). Evaluated
by offline replay on run `w1-api`. No new model calls. Every threshold is rebuilt from the
baseline answers. Reproduce:
`cd harness && uv run routing-eval replay --run-name w1-api --router routellm-bert --weak api-cheap --strong api-strong`

**Headline (score ≥ 0.5 → Opus):** RouteLLM picked the same model as the oracle on **8/24
tasks (33%)**. Random picks scored 11/24 (46%). Mistakes: 12 tasks sent to Opus when Haiku was
enough (+$0.29, answers still right) and 4 wrong answers kept on Haiku (three of them user
stories). Result: 79% correct at $0.567, vs the oracle's 100% at $0.556.

**Reference points (same two models):** Haiku only 62% pass / $0.084. Opus only 96% / $0.906.
Pair oracle 100% / $0.556 (saves 39%, sends 62% of tasks to Haiku).

| % of prompts to Opus | RouteLLM-BERT pass / cost | Random router pass / cost |
|---|---|---|
| 30% | 75% / $0.190 | 71% / $0.210 |
| 50% | 75% / $0.297 | 75% / $0.535 |
| 70% | 79% / $0.567 | 79% / $0.688 |
| 90% | 88% / $0.744 | 88% / $0.824 |

### Observations

1. **No threshold keeps quality within 2 points of Opus while saving money.** Sending 90% of
   prompts to Opus still loses 8 points.
2. **It ranks prompts backwards for our workload.** Probability that a task Haiku failed scores
   higher than a task Haiku passed: **AUC 0.36** (0.5 = random, 1.0 = perfect). It scores code
   tasks as "needs strong model", but Haiku passed them. It scores user stories as easy, but
   Haiku failed 3/3, and they score lowest of all. This is consistent with its training on
   general chat, where code looks hard and prose looks easy.
3. **It is cheaper than random at equal pass rates** (e.g. 50% share: same 75% pass, $0.30 vs
   $0.53). The reason is that the prompts it sends to Opus are short code tasks, which are
   cheap anyway. This does not indicate good routing.
4. **Overhead is negligible:** median 33 ms per prompt on a laptop CPU, no external calls.

5. **Haiku vs Sonnet gives the same result.** RouteLLM routes between two models only, so it
   was also replayed with Sonnet 5.5 as the strong model. This pair matters most: the full
   3-model oracle never needs Opus, so the Haiku/Sonnet oracle equals it (100% / $0.296).
   RouteLLM-BERT: 75% correct at $0.306. Random: 75% at $0.320. Accuracy vs oracle again 8/24.
6. **RouteLLM's score ignores which models it routes between.** It scores the prompt only, so
   its picks were identical for Haiku/Opus and Haiku/Sonnet. It cannot account for Sonnet
   already being good enough. Three-model routing needs routers built for it (LLMRouter,
   Not Diamond, OpenRouter, Azure).

**Implication:** an off-the-shelf router trained on chat preferences can be worse than random
on engineering work. This supports training on your own task outcomes (LLMRouter, Not Diamond
custom) or routing by task type. Caveat: 24 tasks, 9 Haiku failures. Recheck on the larger
dataset. Not yet tested: RouteLLM's recommended MF router (needs OpenAI embeddings).

---

## 2026-10-07 — First baseline on the Anthropic API (run `w1-api`)

**Setup:** 24 seed tasks (8 task types × easy/medium/hard), each answered once by Claude
Haiku 4.5, Sonnet 5.5 and Opus 5.5 via the Anthropic API (default effort per model).
Anthropic first-party list prices. Judge: Opus 5.5 (not yet calibrated).
Reproduce: `cd harness && uv run routing-eval report --run-name w1-api --baseline api-strong`

**Run health:** 72/72 calls succeeded, no truncated answers (all `end_turn`).
Answer cost $1.45 total. Judge cost $0.68.

### Headline

| Setup | Pass | Cost (24 tasks) | vs always-Opus |
|---|---|---|---|
| Haiku 4.5 only | 62% | $0.084 | 91% cheaper, −33 pts quality |
| Sonnet 5.5 only | 88% | $0.464 | 49% cheaper, −8 pts |
| Opus 5.5 only | 96% | $0.906 | baseline |
| **Oracle (perfect routing)** | **100%** | **$0.296** | **67% cheaper, +4 pts** |

The oracle sends 62% of tasks (15/24) to Haiku, 38% to Sonnet, none to Opus.

### Observations

1. **Haiku fails on open-ended writing, not code.** Haiku pass counts by task type:
   test generation 3/3, RAG Q&A 3/3, code generation 2/3, SQL 2/3, incident summary 2/3,
   code explanation 2/3, code review 1/3, user stories 0/3. This suggests routing by task type.
2. **Human difficulty labels do not predict model difficulty.** Haiku passed 62% of "hard"
   tasks but only 50% of "medium". Routing on apparent complexity would misroute.
3. **Stronger models sometimes fail by doing more than asked.** On `testgen-semver-compare`,
   Sonnet and Opus wrote larger test suites that each contained one wrong expectation (e.g.
   Opus expected `"1.0.0-a-b" < "1.0.0-a.b"`; SemVer says the opposite). Haiku's simpler suite
   was correct. On `testgen-leap-year`, Sonnet asserted 10000 is not a leap year (it is).
4. **Cost is driven by output length.** Sonnet/Opus write 3–5× more tokens than Haiku.
   Slowest answer: Sonnet on `story-erasure-vs-retention`, 172 s / 10,209 output tokens.
   Sonnet (default effort high) sometimes wrote more than Opus 5.5 (default effort medium).
5. **Bad misroutes:** Haiku failed 3 of 8 hard tasks (`sql-first-second-order-gap`,
   `review-async-transfer`, `story-erasure-vs-retention`).

### Grader checks

- The strong-model test-generation failures were inspected. The failing asserts are wrong,
  so failing them is correct.
- The judge caught real errors: a wrong worked example in Sonnet's `explain-word-count`, and
  Haiku's SQL-injection fix using `with sqlite3.connect(...)`, which does not close the
  connection in Python.

### Caveats

- 24 tasks, single sample each: one task moves a pass rate ~4 points.
- 13/24 tasks are judge-graded and the judge is not yet calibrated against humans.
- "Always-strong" ran Opus 5.5 at its default medium effort.
- Judge cost is ~47% of answer cost. It needs sampling or a cheaper judge at 500 tasks.

---

## 2026-10-07 — Bedrock Intelligent Prompt Routing cannot route current Claude models

- **Default Anthropic router** (`default-prompt-router/anthropic.claude:1`) routes only
  Claude 3 Haiku ↔ Claude 3.5 Sonnet. Every request failed: "This model version has reached
  the end of its life" (smoke run: 3/3 errors).
- **Custom routers** with Haiku 4.5 + Sonnet 5.5, or Haiku 4.5 + Sonnet 4.5, were rejected:
  "Prompt routing is not supported for the specified model identifier" (both foundation-model
  and inference-profile ARNs tried).
- **Control:** the identical request with Nova Lite + Nova Pro was accepted (router created,
  then deleted). The rejection is about the models, not the request.
- AWS docs list only Claude 3 Haiku, 3.5 Haiku, 3.5 Sonnet and 3.5 Sonnet v2 as supported.
- Evidence script: `harness/scripts/probe_prompt_router.py` (rerun to check for changes).

**Implication:** Bedrock IPR is not usable today for current Claude workloads. Managed
routing lags model releases. Routing must come from third-party or DIY routers.

## 2026-10-07 — Bedrock access blocked by billing

Claude calls on Bedrock fail with `AccessDeniedException: INVALID_PAYMENT_INSTRUMENT` (AWS
Marketplace subscription cannot complete; account <AWS_ACCOUNT_ID>, us-east-1). Baselines moved to
the Anthropic API until the account's payment method is fixed.
