# Runbook: from baseline to router comparison

These steps rerun the full experiment on a new machine. [`harness/README.md`](harness/README.md)
explains each command and report column. [`FINDINGS.md`](FINDINGS.md) holds the results so far.

**Method:** answer every task with each model three times. This is the paid part. Then test
routers offline by replaying the saved answers. This is free or nearly free.

```
Step 3  baseline runs   every task × 4 models, 3 runs, graded by the judge → paid
Step 4  combine         3 runs → pass rates; optional stricter pass bar     → free
Step 5  oracle          cheapest model that passed, per task                → free
Step 6  report          correctness / quality / cost per model              → free
Step 7  replay routers  router picks a model; reuse the saved answer        → free or cents
Step 8  record results  dated entry in FINDINGS.md
```

**Datasets** (all in `harness/data/`):

| File | Tasks | Use |
|---|---|---|
| `sdlc.yaml` | 99, 15 SDLC categories | **Realistic mix**: how much routing saves on typical work |
| `sdlc_hard.yaml` | 9, long context (18,754–70,425 input tokens each, as counted by Claude's API) | **Hard slice**: tasks that need a bigger model |
| `seed.yaml` | 24, the first seed set | Early results only; the default when `--data` is omitted |

Always pass `--data` for the SDLC sets.

---

## 1. One-off setup

```bash
# Python tooling (skip if you already have uv)
curl -LsSf https://astral.sh/uv/install.sh | sh

git clone https://github.com/priyadarshan24/intelligent-routing-pov.git
cd intelligent-routing-pov/harness

uv sync --extra plots --extra routellm --extra arch --extra notdiamond   # Python 3.12 from .python-version
uv run pytest -q                                                        # expect: 94 passed (offline, no keys)
uv run routing-eval validate --data data/sdlc.yaml --check-references   # reference answers pass their graders?
```

The `routellm` and `arch` extras install torch and transformers, which are large. Omit them if
you need only the baseline (Steps 3–6).

## 2. API keys (environment variables only)

The harness reads keys only from environment variables. Do not put them in a file in this
repo. Do not paste them into chat or a ticket.

| Variable | Needed for | Where it goes |
|---|---|---|
| `ANTHROPIC_API_KEY` | Baseline runs (Step 3) | Anthropic API |
| `OPENAI_API_KEY` | The judge (Step 3, and `rejudge`), and the RouteLLM MF router | OpenAI. Task prompts and answers are sent to OpenAI |
| `NOT_DIAMOND_API_KEY` | Only the Not Diamond router | Not Diamond. Task prompts are sent there |
| `OPENROUTER_API_KEY` (or `TYPESAFE_API_KEY`) | Only the Jev and OpenRouter Auto routers | OpenRouter (or TypeSafe). Task prompts are sent there |

```bash
export ANTHROPIC_API_KEY='sk-ant-...'
export OPENAI_API_KEY='sk-proj-...'
export NOT_DIAMOND_API_KEY='...'          # optional
export OPENROUTER_API_KEY='sk-or-...'     # optional
echo "anthropic len=${#ANTHROPIC_API_KEY}  openai len=${#OPENAI_API_KEY}"   # check without printing
```

Every account needs billing credit. Without credit, OpenAI fails with
`429 ... credit_balance_exhausted`. OpenRouter without purchased credit (free tier) fails
part-way with `402 ... in_flight_budget_exhausted`. Check the OpenRouter balance first:

```bash
curl -s https://openrouter.ai/api/v1/credits -H "Authorization: Bearer $OPENROUTER_API_KEY"
```

## 3. Baseline runs (paid)

Answer every task with the four models and grade every answer. The judge is OpenAI
`gpt-6.1-sol` (`config/models.yaml`), so Claude does not grade Claude answers. The judge also
rates each answer's quality (1–5) with the category rubric in `config/quality_rubrics.yaml`.

| Setup | Model | Price per million tokens (in / out) |
|---|---|---|
| `api-cheapest` | Claude Haiku 5.5 | $0.10 / $0.50 |
| `api-cheap` | Claude Haiku 4.5 | $1 / $5 |
| `api-mid` | Claude Sonnet 5.5 | $2 / $10 |
| `api-strong` | Claude Opus 5.5 | $4 / $20 |

```bash
S="--setup api-cheapest --setup api-cheap --setup api-mid --setup api-strong"

# Smoke test first: 2 tasks, one model, under a cent
uv run routing-eval run --data data/sdlc.yaml --setup api-cheapest --run-name smoke --limit 2

# Realistic mix, three runs (about $11-12 each, answers + judge)
for r in sdlc-100 sdlc-100-r2 sdlc-100-r3; do
  uv run routing-eval run --data data/sdlc.yaml ${=S} --run-name $r --concurrency 6
done

# Hard slice, three runs (about $8 each; long prompts)
for r in hard-r1 hard-r2 hard-r3; do
  uv run routing-eval run --data data/sdlc_hard.yaml ${=S} --run-name $r --concurrency 4
done
```

(`${=S}` splits the variable into words in zsh. In bash, write `$S`.)

- If a key is missing, `run` stops before it makes any call.
- Runs are resumable. Rerunning the same command skips finished tasks and retries errors (for
  example, API timeouts). Use a new `--run-name` for a fresh run.
- `max_tokens` is 32,000 (`config.py`). Some models reason at length on long tasks, and 16k
  cut Haiku 5.5 off. Anthropic calls are streamed.
- `--no-quality` skips the quality rating. This reduces judge calls.
- Output: `results/<run>/<setup>.jsonl`, one line per task with the answer, grade, quality,
  tokens, cost and latency. `results/` is git-ignored.

## 4. Combine the runs (free)

A single run is noisy. Haiku 5.5's result changes between runs on about a fifth of tasks.
`combine` merges the three runs into one run directory. A task passes if it passed in at least
2 of 3 runs. The directory records the pass rate, mean quality and mean cost per call:

```bash
uv run routing-eval combine --data data/sdlc.yaml --runs sdlc-100 sdlc-100-r2 sdlc-100-r3 \
  --out sdlc-100-x3-bar4

# Stricter pass bar: the judge must give 5/5 (objective checks unchanged)
uv run routing-eval combine --data data/sdlc.yaml --runs sdlc-100 sdlc-100-r2 sdlc-100-r3 \
  --out sdlc-100-x3-bar5 --judge-pass 5
```

Do the same for the hard slice (`--data data/sdlc_hard.yaml --runs hard-r1 hard-r2 hard-r3 --out
hard-x3-bar4`). `--judge-pass` also works on a single run. All later steps treat a combined run
the same as a plain one.

## 5. Oracle (free)

For each task, the oracle picks the cheapest model whose answer passed. This is the "perfect
router" that every real router is compared against. Oracle records also carry
`measured_difficulty`, the tier of that model (`cheapest`, `cheap`, `mid`, `strong`, or
`none`). Use measured difficulty, not the `difficulty` label in the dataset. The label is the
task author's guess and predicts little.

```bash
uv run routing-eval oracle --run-name sdlc-100-x3-bar4
```

## 6. Report (free)

```bash
uv run routing-eval report --run-name sdlc-100-x3-bar4 --baseline api-strong
uv run routing-eval report --run-name sdlc-100-x3-bar4 --baseline api-strong --group-by task_type
```

Columns include Pass, Pass rate (combined runs), Quality, Cost, and Needed stronger (tasks
this model failed that a pricier model passed). The command writes `summary.csv` and
`cost_quality.png` to the run directory.

**Sanity check** (October 2026, three runs; expect similar, not identical, numbers):

| Setup | Realistic, bar 4 | Bar 5 | Quality | Cost per run | Hard slice, bar 4 |
|---|---|---|---|---|---|
| Haiku 5.5 | 85% | 60% | 4.23 | $0.20 | 3 / 9 |
| Haiku 4.5 | 36% | 29% | 3.20 | $0.51 | 0 / 9 |
| Sonnet 5.5 | 92% | 74% | 4.43 | $2.94 | 8 / 9 |
| Opus 5.5 | 95% | 75% | 4.38 | $5.59 | 9 / 9 |
| Oracle | 97%, $1.08 | 83%, $1.16 | | | 9 / 9, $1.49 |

## 7. Test routers (replay)

A router only recommends a model for each task. Replay looks up the saved answer from the
recommended model, so it makes no Claude calls. Each replay prints accuracy against the
oracle, the two kinds of mistake, and a bottom line with correctness, cost and quality.

| Kind | Picks between | Routers |
|---|---|---|
| **Score routers** | Two models (`--weak`, `--strong`) | `random`, `routellm-bert`, `routellm-mf`, `jev-score` |
| **Label routers** | Any number (`--models`, default `api-cheapest api-mid api-strong`) | `task-type`, `arch-router`, `notdiamond`, `jev`, `openrouter-auto` |

Haiku 4.5 is left out of router comparisons because Haiku 5.5 is cheaper and better.

### 7a. Score routers (two models)

Each router gives a prompt a score for "needs the strong model". A score of `--threshold`
(default 0.5) or more goes to the strong model. The useful pair is Haiku 5.5 vs Sonnet. Opus
adds little on the realistic mix.

```bash
R="--data data/sdlc.yaml --run-name sdlc-100-x3-bar4 --weak api-cheapest --strong api-mid --curve"
uv run routing-eval replay ${=R} --router random          # reference: any real router must beat this
uv run routing-eval replay ${=R} --router routellm-bert   # local, ~400 MB download once
uv run routing-eval replay ${=R} --router routellm-mf     # OpenAI embeddings (< 1 cent); fails on prompts over 8,192 tokens
uv run routing-eval replay ${=R} --router jev-score       # OpenRouter / TypeSafe
```

`--curve` prints results at every share of tasks sent to the strong model (0%..100%).

### 7b. Label routers (any number of models)

```bash
R="--data data/sdlc.yaml --run-name sdlc-100-x3-bar4"
uv run routing-eval replay ${=R} --router task-type        # true task type → cheapest model that passed the other tasks of that type
uv run routing-eval replay ${=R} --router arch-router      # guesses the task type; local, ~3 GB download once
uv run routing-eval replay ${=R} --router notdiamond       # SaaS; also notdiamond-cost, notdiamond-0..10
uv run routing-eval replay ${=R} --router jev              # picks among our models from plain-English descriptions
uv run routing-eval replay ${=R} --router jev-neutral      # same, but asks for the model most likely to be correct (cost secondary)
uv run routing-eval replay ${=R} --router arch-router-seed # Arch-Router with the 8 seed routes (for the 24-task seed set)
uv run routing-eval replay ${=R} --router openrouter-auto  # also -low | -medium | -high | -xhigh | -max
```

- **LLMRouter KNN** (results in `results/llmrouter-knn/`, 2026-11-24): its code is not yet in this
  repository, so these runs cannot be repeated from this runbook. Commit the code before relying on it.
- **Arch-Router** needs the `arch` extra. Routes are in `config/arch_router.yaml`. Licence:
  Katanemo Community License. Commercial use needs a separate licence.
- **Not Diamond** does not know the 5.5 models yet. It picks among Haiku 4.5, Sonnet 4.6 and
  Opus 4.7, mapped to our tiers in `config/notdiamond.yaml`. Haiku 4.5 stands in for Haiku 5.5.
- **Jev**: model descriptions and prices are in `config/jev.yaml`.
- **OpenRouter Auto** routes by what OpenRouter users spent on in the last 7 days. Its picks
  change from week to week. Run all tasks in one session and record the date.

### Reusing router picks across runs

Routers see only the prompt, so their picks do not depend on the run. Picks are cached per run
directory in `router_labels/` and `router_scores/`. To replay a combined run without paying for
picks again, copy the caches from the first run:

```bash
for d in sdlc-100-x3-bar4 sdlc-100-x3-bar5; do
  mkdir -p results/$d/router_labels results/$d/router_scores
  cp results/sdlc-100/router_labels/*.jsonl results/$d/router_labels/
  cp results/sdlc-100/router_scores/*.jsonl results/$d/router_scores/
done
```

Delete a router's cache file to pick again.

### Where results go

| What | Where |
|---|---|
| Replay output | `results/<run>/replay/<router>__<models>/` (`picks.csv` for label routers) |
| Cached scores and labels | `results/<run>/router_scores/`, `results/<run>/router_labels/` |

## 8. Record the results

Add a dated entry at the top of [`FINDINGS.md`](FINDINGS.md). Include the setup, the commands
to reproduce it, the spend, and the bottom lines against the oracle. Tick off or add items in
[`TODO.md`](TODO.md).

---

## Other tasks

### Change the judge or a rubric, then re-grade (cents, no new answers)

`rejudge` re-grades a run's saved answers with the current judge and rubrics and writes a new
run. Objective graders re-run for free. Only judge calls cost money:

```bash
uv run routing-eval rejudge --data data/sdlc.yaml --run-name sdlc-100 --out-run sdlc-100-v2
```

To re-grade only some tasks, copy them into a scratch YAML and pass that file as `--data`.

### Check the judge against a human

Export a blind sample and score it by hand (correctness and quality, 1–5). Compare the hand
scores with the judge's hidden scores. The October 2026 calibration (17 answers) agreed on
pass/fail 82% of the time. See FINDINGS.

```bash
uv run routing-eval calibrate export --data data/sdlc.yaml --run-name sdlc-100 --n 24 --file results/calibration.csv
uv run routing-eval calibrate score  --data data/sdlc.yaml --run-name sdlc-100 --file results/calibration.csv
```

### Add or edit tasks

Tasks follow `data/spec/CATEGORY_SPECS.md` (format, graders, difficulty). They are reviewed
against `data/spec/REVIEW_CHECKLIST.md`. The hard slice also follows
`data/spec/HARD_SLICE_SPEC.md`. Before adding a task, prove its grader works:

```bash
uv run routing-eval validate --data data/sdlc.yaml --check-references
# A plausible wrong answer must FAIL, a correct one written differently must PASS (no API calls):
uv run routing-eval check-answer --data data/sdlc.yaml --task <id> --answer wrong.md
```

Probe hard tasks on the cheapest model three times before accepting them. One try is noisy.
Budget for the probes. Long prompts are expensive: the hard slice's probes cost $21.73.

---

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `Cannot start: ... ANTHROPIC_API_KEY` / `OPENAI_API_KEY is not set` | Key not set in this shell | See Step 2. Open a new terminal |
| `401 Incorrect API key provided` | Key truncated when pasted, or revoked | Copy it again. Check its length (`sk-proj-` keys are about 164 characters) |
| `429 ... credit_balance_exhausted` | OpenAI account has no credit | Add credit in OpenAI billing settings |
| OpenRouter `402 ... in_flight_budget_exhausted` | No purchased credit (free tier) or balance too low | Buy credit. Re-run (cached picks are kept) |
| `ReadTimeout` / `TimeoutError` in a few records | Slow API response | Re-run the same command. Only errors are retried |
| `stop_reason: max_tokens` with an empty answer | The model reasoned until the token limit | Expected occasionally on long tasks. Counts as a fail. Report it separately |
| `routing-eval replay: error: the following arguments are required` | Shell did not split a variable holding flags (zsh) | Use `${=R}` in zsh, or write the flags out |
| `routellm-mf`: `maximum input length is 8192 tokens` | OpenAI embeddings do not accept long prompts | MF cannot route the hard slice. Record it as a limitation |
| `routellm-sw_ranking`: `features can't be aligned ... large_string` | Bug between RouteLLM's Arena data and current `datasets` | Not supported. Use `routellm-mf` |
| Arch-Router: labels all `other`, 0% matched | Reply not parsed, or a stale cache | Delete `results/<run>/router_labels/arch-router-*.jsonl` and re-run |
| Not Diamond `400 Provider ... not recognized` | Unsupported model, or wrong spelling (`claude-sonnet-4.6` uses a dot) | Update `config/notdiamond.yaml` |
| `OpenRouter Auto picked ..., outside our models` | `allowed_models` not applied | Check the IDs in `config/openrouter_auto.yaml` against openrouter.ai/models |
| `Can't read level probabilities from Jev answer` | Jev's reply format changed | Adjust `level_probabilities` in `src/routing_eval/jev.py` |
| `Cannot start: router 'random' picks between two models` | Score router without a model pair | Add `--weak` and `--strong` |
| Torch or transformers fail to install | Wrong Python version | Keep Python 3.12. Run `uv sync` again |

## What it costs

October 2026 prices. Costs scale roughly with the number of tasks and with prompt length.

| Step | Cost |
|---|---|
| 1, 4, 5, 6, 8 | Free |
| 3: realistic mix, one run (99 tasks × 4 models + judge) | About $11–12 (answers about $9, judge about $2.40) |
| 3: realistic mix, three runs | About $35 |
| 3: hard slice, three runs (9 long tasks × 4 models + judge) | About $24 |
| `rejudge` of a 99-task run (4 models) | About $2–3 (judge only) |
| 7: random, BERT, task-type, Arch-Router | Free |
| 7: MF, Not Diamond, Jev, OpenRouter Auto | Cents per run (prompt input tokens only) |
