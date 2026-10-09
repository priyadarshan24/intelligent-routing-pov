# Findings — Intelligent Routing PoV

Evidence log, newest first. Each entry says where the numbers came from so they can be
reproduced. Treat early entries as directional: the dataset is still small.

---

## 2026-10-09 — OpenRouter Auto Router picks by cost tier, not by prompt

**Setup:** OpenRouter Auto (`openrouter/auto`), limited with `allowed_models` to our exact
baseline models (`anthropic/claude-haiku-4.5`, `claude-sonnet-5.5`, `claude-opus-5.5`), so no
stand-ins. It answers the prompt itself, so each request asked for 1 output token to read
the pick from the response `model`, then replayed our saved answer. Router metadata gives the
task type it classified. Prompts were sent to OpenRouter and the picked provider. Total spend
for all six settings: $0.10. Offline replay on run `w1-api`. Reproduce (needs
`OPENROUTER_API_KEY`):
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
   prompt well enough (`code:debugging`, `code:sql_database`, `content_writing`, ...), but the
   most-spent-on model is the same for every task type: Sonnet at `low` / `medium`, Opus at
   `high` and above (except SQL, which stays on Sonnet at `high`). The prompt's difficulty
   doesn't change the pick.
2. **It never picks Haiku on purpose.** The only two Haiku picks (default setting) had no task
   type: classification was unavailable and it fell back to a default. Market spend favours
   Sonnet even for routine tasks Haiku handles.
3. **"Popular" isn't "needed".** Routing by what other users spend on reproduces the market's
   default model; it can't capture the saving from sending easy tasks to a cheaper model.
   It may do more with a wider pool (other vendors), but that wasn't our question.
4. **Tier is a band, not a ceiling:** `low` excludes models cheaper than the band, which is why
   `low` picks Sonnet over Haiku.
5. **Gotcha:** OpenRouter also lists `anthropic/claude-haiku-5.5` at $0.10 / $0.50 per million
   tokens (10x cheaper than Haiku 4.5). Not in our baseline; worth adding as a cheap tier.

---

## 2026-10-09 — Jev (TypeSafe) is the first router that ranks difficulty better than random

**Setup:** TypeSafe's Jev (`jev-1.13`, called through OpenRouter's System One API, prompts
sent to OpenRouter / TypeSafe; about $0.00002 per call, under 1 cent for everything). Called
directly, not through jev-router. Two questions per prompt (`harness/config/jev.yaml`):
- `jev`: **choice** between our actual models (Haiku 4.5, Sonnet 5.5, Opus 5.5, described in
  plain English with prices), so no stand-ins.
- `jev-score`: **score**, "how demanding is this: low / medium / high?". Jev's 0–2 weighted
  position, scaled to 0–1, is the score for the two-model replay.

Offline replay on run `w1-api`, no new Claude calls. Reproduce (needs `OPENROUTER_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router jev-score --weak api-cheap --strong api-mid`

**Ranking (AUC; 0.5 = random, 1.0 = perfect):** Jev **0.65**, RouteLLM MF 0.40, BERT 0.36.
Caution: the random router itself scores 0.36 on these 24 tasks, so differences of this size
are within noise. Re-check on the larger dataset.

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
$0.350; matched the oracle on 14/24; 3 wasted, 7 wrong answers. Below always-Sonnet.

### Observations

1. **Scoring difficulty beats picking a model.** The same model, asked "how demanding?", gives
   a usable ranking; asked "which model?", it leans cheap and gets 7 answers wrong. Use the
   score with a threshold you set, not its pick.
2. **The best point beats always-Sonnet, but by luck as much as skill.** Keeping the 5 least
   demanding tasks on Haiku gives 96% vs Sonnet's 88%, because Haiku passed tasks Sonnet
   failed. The saving is only $0.016; the quality gain is the model mix, not routing.
3. **Its misses are the same kind as everyone's:** a password-reset user story, an SQL-injection
   review and a merge-intervals function all look routine but Haiku failed them.
4. **The default threshold (0.5) is too low for Sonnet-level quality** (75% correct). The useful
   setting was "send 70–80% to the stronger model", which saves little. On these 24 tasks,
   Jev helps avoid quality loss more than it cuts cost.
5. **Gotchas:** score questions take `criteria` as an ordered *list* (choice questions take a
   mapping); `score` is the 0..n-1 weighted position, not 0–1; Jev is also available through
   OpenRouter with no TypeSafe account (`typesafe/jev-1.13`, input tokens billed only).
6. Maturity: launched September 2026; file under "emerging" in the PoV.

---

## 2026-10-08 — Not Diamond (commercial router) doesn't beat "always Sonnet"

**Setup:** Not Diamond pre-trained router (SDK `notdiamond` 1.7.0), asked to pick between
Claude Haiku 4.5, Sonnet 4.6 and Opus 4.7. It doesn't support Sonnet 5.5 or Opus 5.5 yet, so
its Sonnet 4.6 and Opus 4.7 picks are mapped to our Sonnet 5.5 and Opus 5.5 answers
(`harness/config/notdiamond.yaml`). This tests its judgement of how hard a prompt is, using
the same tiers. Prompts were sent to Not Diamond (well under 1 cent in routing fees for all
runs). Offline replay on run `w1-api`, no new Claude calls. Reproduce (needs
`NOT_DIAMOND_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router notdiamond`

**Headline:** at its default (quality first), Not Diamond **never picks Haiku**: 14 tasks go
to Opus and 10 to Sonnet. Result: **88% correct at $0.722**, the same correctness as
always-Sonnet (88% at $0.463) for 56% more money. It matched the oracle's pick on only
4/24 tasks; 17 tasks went to a pricier model than needed. Its `cost` mode is almost
identical.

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
   "almost always Haiku" (3) with no useful middle ground on our tasks.
2. **Its escalations don't line up with need.** At setting 2 it sends 7 tasks to Opus that
   Haiku solved, while keeping 7 tasks that needed Sonnet on Haiku: it moves tasks, but not
   the right ones. Same pattern as the RouteLLM routers: a generic router trained on general
   traffic doesn't know which engineering tasks are hard.
3. **Commercial routers trail the newest models.** Not Diamond's Claude list ends at Sonnet 4.6
   and Opus 4.7 (checked 2026-10-08), the same lag seen with Bedrock IPR. Its custom router can
   train on any model, including ours, from our own evaluation data: the fair "trained on
   your data" test once the dataset is 300–500 tasks.
4. **Gotchas:** model names mix styles (`claude-haiku-4-5-20251001` but `claude-sonnet-4.6`,
   `claude-opus-4.7`); the SDK response has `providers` (a list), not `provider` as in the docs.
5. Not Diamond also sells an early-preview "pre-trained router for coding agents"; not tested.

---

## 2026-10-08 — Arch-Router labels every task correctly; "task type → model" is the weak part

**Setup:** Katanemo Arch-Router 1.5B, run locally (Apple GPU, prompts stay on the machine),
with 8 routes, one per task type, described in plain English (`harness/config/arch_router.yaml`).
Each label maps to a model by a rule learned without peeking: the cheapest of Haiku / Sonnet
/ Opus that passed all the *other* tasks of that type (leave-one-out). Offline replay on run
`w1-api`, no new Claude calls. Reproduce:
`cd harness && uv run routing-eval replay --run-name w1-api --router arch-router`
(`--router task-type` gives the same rule with the true task type: a perfect labeller.)

**Headline:** Arch-Router matched the true task type on **24/24 prompts** (median 0.2 s per
prompt), so its result equals the perfect-labeller rule: **79% correct at $0.368**. That is
worse than always using Sonnet (88% at $0.463). Pick accuracy vs the oracle: 11/24 (46%).
Mistakes: 8 tasks sent to a pricier model than needed (+$0.11) and 5 wrong answers.

| Setup | Correct | Cost |
|---|---|---|
| Always Haiku | 62% | $0.084 |
| Arch-Router (= task-type rule) | 79% | $0.368 |
| Always Sonnet | 88% | $0.463 |
| Always Opus | 96% | $0.906 |
| Oracle | 100% | $0.296 |

### Observations

1. **Recognising the kind of task is easy; that is not where routing fails.** A 1.5B model
   labels clean, single-turn engineering prompts perfectly. A keyword rule would probably do as
   well on these prompts; Arch-Router's value is messy, multi-turn traffic (not tested here).
2. **Task type alone doesn't predict which model is needed.** Difficulty varies within a type:
   the two easy SQL tasks pass on Haiku, so the rule sends the hard SQL task to Haiku too,
   and it fails. The rule was perfect only where all tasks of a type behave alike (user
   stories → Sonnet, RAG Q&A and unit tests → Haiku).
3. **Leave-one-out with 3 tasks per type is harsh** (each rule learned from 2 examples), so
   this understates a policy learned from more data. Re-run on the 300–500-task dataset.
4. **Licence:** Katanemo Community License (DigitalOcean). Free use, but commercial use needs
   a separate licence (section 4). Accepted for this internal PoV; a client deployment would
   need the commercial licence.
5. **Gotcha:** Arch-Router replies Python-style (`{'route': 'sql_generation'}`, single
   quotes), unlike the JSON shown in its model card; parse both.

---

## 2026-10-08 — RouteLLM's best router (matrix factorisation) does no better than BERT

**Setup:** RouteLLM 0.2.0 MF router (`routellm/mf_gpt4_augmented`, the best router in the
RouteLLM paper). It embeds each prompt with OpenAI `text-embedding-3-small`, so the task
prompts were sent to OpenAI (cost well under 1 cent). Offline replay on run `w1-api`, no new
Claude calls. Reproduce (needs `OPENAI_API_KEY`):
`cd harness && uv run routing-eval replay --run-name w1-api --router routellm-mf --weak api-cheap --strong api-strong`

**Headline:** at the default threshold (score ≥ 0.5 → strong model) MF sends **every task to
Haiku**, because all 24 scores fall between 0.08 and 0.37. Accuracy vs the oracle is 15/24
(62%), but only because Haiku was the right pick on 15 tasks. It makes 0 wasted-money mistakes
and 9 wrong answers, so it is identical to "always Haiku" (62% correct, $0.084). The same holds
for Haiku vs Sonnet and Haiku vs Opus.

**Ranking quality (does not depend on the threshold):** MF ranks prompts worse than random:
**AUC 0.40** (BERT 0.36; 0.5 = random, 1.0 = perfect). As with BERT, the three user stories
that Haiku failed get the **lowest** scores of all 24 tasks, while easy code tasks Haiku aced
get the highest.

| % of prompts to Opus | MF pass / cost | BERT pass / cost | Random pass / cost |
|---|---|---|---|
| 30% | 67% / $0.318 | 75% / $0.190 | 71% / $0.210 |
| 50% | 75% / $0.516 | 75% / $0.297 | 75% / $0.535 |
| 70% | 83% / $0.592 | 79% / $0.567 | 79% / $0.688 |
| 90% | 88% / $0.686 | 88% / $0.744 | 88% / $0.824 |

Pair oracle (Haiku/Opus): 100% at $0.556. No share gets MF within 2 points of Opus-only (96%).

### Observations

1. **The out-of-the-box threshold is unusable.** MF's scores are compressed (max 0.37), so
   0.5 means "never escalate". RouteLLM expects the threshold to be calibrated per workload
   (pick the share of traffic you want on the strong model), which is extra work and needs
   labelled data anyway.
2. **Both pretrained RouteLLM routers fail the same way.** They learned "code looks hard, prose
   looks easy" from chat data; on engineering work it is often the reverse (user stories,
   reviews and incident write-ups need the stronger model). This supports H2: generic routers
   need training on your own tasks, which is LLMRouter's job.
3. **Data handling:** MF and SW send every prompt to OpenAI for embeddings. That is a
   client-data question even though the cost is negligible.
4. **SW-ranking router not run:** it fails to load with current `datasets` (RouteLLM's two
   Arena datasets store text as different string types). It is RouteLLM's older method and
   ranked below MF in their paper, so it was skipped.
5. Small sample (24 tasks, 9 that need a stronger model): treat as directional.

---

## 2026-10-07 — RouteLLM (pretrained BERT router) does not transfer to engineering tasks

**Setup:** RouteLLM 0.2.0, local BERT router (`routellm/bert_gpt4_augmented`, trained on
GPT-4 vs Mixtral chat preferences). Routes Haiku 4.5 (weak) vs Opus 5.5 (strong). Evaluated
by offline replay on run `w1-api`: no new model calls; every threshold rebuilt from the
baseline answers. Reproduce:
`cd harness && uv run routing-eval replay --run-name w1-api --router routellm-bert --weak api-cheap --strong api-strong`

**Headline (score ≥ 0.5 → Opus):** RouteLLM picked the same model as the oracle on **8/24
tasks (33%)**; random picks scored 11/24 (46%). Mistakes: 12 tasks sent to Opus when Haiku was
enough (+$0.29, answers still right) and 4 wrong answers kept on Haiku (three of them user
stories). Bottom line: 79% correct at $0.567, vs the oracle's 100% at $0.556.

**Reference points (same two models):** Haiku only 62% pass / $0.084; Opus only 96% / $0.906;
pair oracle 100% / $0.556 (saves 39%, sends 62% of tasks to Haiku).

| % of prompts to Opus | RouteLLM-BERT pass / cost | Random router pass / cost |
|---|---|---|
| 30% | 75% / $0.190 | 71% / $0.210 |
| 50% | 75% / $0.297 | 75% / $0.535 |
| 70% | 79% / $0.567 | 79% / $0.688 |
| 90% | 88% / $0.744 | 88% / $0.824 |

### Observations

1. **No threshold keeps quality within 2 points of Opus while saving money.** Even sending
   90% of prompts to Opus loses 8 points.
2. **It ranks prompts backwards for our workload.** Probability that a task Haiku failed scores
   higher than a task Haiku passed: **AUC 0.36** (0.5 = random, 1.0 = perfect). It scores code
   tasks as "needs strong model" (Haiku aced them) and user stories as easy (Haiku failed
   3/3: they score lowest of all). Consistent with its training on general chat, where code
   looks hard and prose looks easy.
3. **It is cheaper than random at equal pass rates** (e.g. 50% share: same 75% pass, $0.30 vs
   $0.53), because the prompts it sends to Opus are short code tasks that are cheap anyway.
   That is not a sign of good routing.
4. **Overhead is negligible:** median 33 ms per prompt on a laptop CPU, no external calls.

5. **Haiku vs Sonnet gives the same verdict.** RouteLLM routes between two models only, so it
   was also replayed with Sonnet 5.5 as the strong model. This pair matters most: the full
   3-model oracle never needs Opus, so the Haiku/Sonnet oracle equals it (100% / $0.296).
   RouteLLM-BERT: 75% correct at $0.306; random: 75% at $0.320. Accuracy vs oracle again 8/24.
6. **RouteLLM's score ignores which models it routes between.** It scores the prompt only, so
   its picks were identical for Haiku/Opus and Haiku/Sonnet; it can't account for Sonnet
   already being good enough. Three-model routing needs routers built for it (LLMRouter,
   Not Diamond, OpenRouter, Azure).

**Implication:** an off-the-shelf router trained on chat preferences can be worse than random
on engineering work. Supports training on your own task outcomes (LLMRouter, Not Diamond
custom) or routing by task type. Caveat: 24 tasks, 9 Haiku failures; recheck on the larger
dataset. Not yet tested: RouteLLM's recommended MF router (needs OpenAI embeddings).

---

## 2026-10-07 — First baseline on the Anthropic API (run `w1-api`)

**Setup:** 24 seed tasks (8 task types × easy/medium/hard), each answered once by Claude
Haiku 4.5, Sonnet 5.5 and Opus 5.5 via the Anthropic API (default effort per model).
Anthropic first-party list prices. Judge: Opus 5.5 (not yet calibrated).
Reproduce: `cd harness && uv run routing-eval report --run-name w1-api --baseline api-strong`

**Run health:** 72/72 calls succeeded, no truncated answers (all `end_turn`).
Answer cost $1.45 total; judge cost $0.68.

### Headline

| Setup | Pass | Cost (24 tasks) | vs always-Opus |
|---|---|---|---|
| Haiku 4.5 only | 62% | $0.084 | 91% cheaper, −33 pts quality |
| Sonnet 5.5 only | 88% | $0.464 | 49% cheaper, −8 pts |
| Opus 5.5 only | 96% | $0.906 | baseline |
| **Oracle (perfect routing)** | **100%** | **$0.296** | **67% cheaper, +4 pts** |

The oracle sends 62% of tasks (15/24) to Haiku, 38% to Sonnet, none to Opus.

### Observations

1. **Haiku's weak spot is open-ended writing, not code.** Haiku pass counts by task type:
   test generation 3/3, RAG Q&A 3/3, code generation 2/3, SQL 2/3, incident summary 2/3,
   code explanation 2/3, code review 1/3, user stories 0/3. Suggests routing by task type.
2. **Human difficulty labels don't predict model difficulty.** Haiku passed 62% of "hard"
   tasks but only 50% of "medium". Routing on apparent complexity would misroute.
3. **Stronger models sometimes fail by overreaching.** On `testgen-semver-compare`, Sonnet
   and Opus wrote larger test suites that each contained one wrong expectation (e.g. Opus
   expected `"1.0.0-a-b" < "1.0.0-a.b"`; SemVer says the opposite); Haiku's simpler suite was
   correct. On `testgen-leap-year`, Sonnet asserted 10000 is not a leap year (it is).
4. **Cost is driven by output length.** Sonnet/Opus write 3–5× more tokens than Haiku.
   Slowest answer: Sonnet on `story-erasure-vs-retention`, 172 s / 10,209 output tokens.
   Sonnet (default effort high) sometimes out-wrote Opus 5.5 (default effort medium).
5. **Bad misroutes:** Haiku failed 3 of 8 hard tasks (`sql-first-second-order-gap`,
   `review-async-transfer`, `story-erasure-vs-retention`).

### Grader checks

- The strong-model test-generation failures were inspected: the failing asserts are genuinely
  wrong, so failing them is correct.
- The judge caught real errors: a wrong worked example in Sonnet's `explain-word-count`, and
  Haiku's SQL-injection fix using `with sqlite3.connect(...)`, which does not close the
  connection in Python.

### Caveats

- 24 tasks, single sample each: one task moves a pass rate ~4 points.
- 13/24 tasks are judge-graded and the judge is not yet calibrated against humans.
- "Always-strong" ran Opus 5.5 at its default medium effort.
- Judge cost is ~47% of answer cost; needs sampling or a cheaper judge at 500 tasks.

---

## 2026-10-07 — Bedrock Intelligent Prompt Routing cannot route current Claude models

- **Default Anthropic router** (`default-prompt-router/anthropic.claude:1`) routes only
  Claude 3 Haiku ↔ Claude 3.5 Sonnet. Every request failed: "This model version has reached
  the end of its life" (smoke run: 3/3 errors).
- **Custom routers** with Haiku 4.5 + Sonnet 5.5, or Haiku 4.5 + Sonnet 4.5, were rejected:
  "Prompt routing is not supported for the specified model identifier" (both foundation-model
  and inference-profile ARNs tried).
- **Control:** the identical request with Nova Lite + Nova Pro was accepted (router created,
  then deleted), so the rejection is about the models, not the request.
- AWS docs list only Claude 3 Haiku, 3.5 Haiku, 3.5 Sonnet and 3.5 Sonnet v2 as supported.
- Evidence script: `harness/scripts/probe_prompt_router.py` (rerun to check for changes).

**Implication:** for current Claude workloads, Bedrock IPR is not usable today; managed
routing lags model releases. Routing must come from third-party or DIY routers.

## 2026-10-07 — Bedrock access blocked by billing

Claude calls on Bedrock fail with `AccessDeniedException: INVALID_PAYMENT_INSTRUMENT` (AWS
Marketplace subscription can't complete; account <AWS_ACCOUNT_ID>, us-east-1). Baselines moved to
the Anthropic API until the account's payment method is fixed.
