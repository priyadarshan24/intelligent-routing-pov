# Runbook: from baseline to router comparison

Step-by-step instructions for re-running the whole experiment on a fresh machine. For what
each command and report column means, see [`harness/README.md`](harness/README.md). For
results so far, see [`FINDINGS.md`](FINDINGS.md).

**The idea in one line:** answer every task once with each model (the paid part), then test
routers offline by replaying those saved answers (free, or close to it).

```
Step 3  baseline run    every task × Haiku, Sonnet, Opus   → paid, about $2
Step 4  oracle          cheapest model that passed, per task → free
Step 5  report          cost / quality per model             → free
Step 6  replay routers  router picks a model; reuse the saved answer → free (MF: < 1 cent)
Step 7  record results  dated entry in FINDINGS.md
```

---

## 1. One-off setup

```bash
# Python tooling (skip if you already have uv)
curl -LsSf https://astral.sh/uv/install.sh | sh

git clone git@github.com:sahajsoft/intelligent-routing-pov.git
cd intelligent-routing-pov/harness

uv sync --extra plots --extra routellm --extra arch --extra notdiamond   # Python 3.12 from .python-version
uv run pytest -q                                      # expect: 74 passed (offline, no keys)
uv run routing-eval validate --check-references   # dataset sane? reference answers pass?
```

The `routellm` and `arch` extras install torch and transformers (large). Leave them out if
you only need the baseline (Steps 3–5).

## 2. API keys (environment variables only)

Keys are read **only** from environment variables. Never put them in a file in this repo,
and never paste them into chat or a ticket.

| Variable | Needed for | Where it goes |
|---|---|---|
| `ANTHROPIC_API_KEY` | Baseline run and the LLM judge (Step 3) | Anthropic API |
| `OPENAI_API_KEY` | Only the RouteLLM MF router (Step 6) | OpenAI embeddings: **task prompts are sent to OpenAI** |
| `NOT_DIAMOND_API_KEY` | Only the Not Diamond router (Step 6) | Not Diamond: **task prompts are sent to Not Diamond** |
| `OPENROUTER_API_KEY` (or `TYPESAFE_API_KEY`) | Only the Jev routers (Step 6) | Jev via OpenRouter (or TypeSafe directly): **task prompts are sent there** |

Set them in your shell profile (or a secrets manager that exports them), then open a new
terminal:

```bash
export ANTHROPIC_API_KEY='sk-ant-...'
export OPENAI_API_KEY='sk-proj-...'       # optional, MF router only
export NOT_DIAMOND_API_KEY='...'          # optional, Not Diamond router only
export OPENROUTER_API_KEY='sk-or-...'     # optional, Jev routers (or TYPESAFE_API_KEY)
```

Check they're set without printing them:

```bash
echo "anthropic len=${#ANTHROPIC_API_KEY}  openai len=${#OPENAI_API_KEY}"
```

To check the OpenAI key itself is valid (a free call; `200` means OK):

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://api.openai.com/v1/models -H "Authorization: Bearer $OPENAI_API_KEY"
```

Both accounts need **billing credit**. A valid key with no credit fails with
`429 ... credit_balance_exhausted`.

## 3. Baseline run (paid)

Answer all 24 tasks with Haiku, Sonnet and Opus, and grade every answer.

```bash
# Smoke test first: 3 tasks, one model, a few cents
uv run routing-eval run --setup api-cheap --run-name smoke --limit 3

# Full baseline: about $1.45 for answers + about $0.70 for the judge
uv run routing-eval run --setup api-cheap --setup api-mid --setup api-strong --run-name w1-api
```

- If a key is missing, `run` stops before making any call.
- Runs are **resumable**: re-running the same command skips finished tasks and retries
  errors. Use a new `--run-name` for a fresh run.
- Output: `results/w1-api/api-cheap.jsonl`, `api-mid.jsonl` and `api-strong.jsonl`, one line
  per task with the answer, grade, tokens, cost and latency. `results/` is git-ignored.

| Setup | Model |
|---|---|
| `api-cheap` | Claude Haiku 4.5 |
| `api-mid` | Claude Sonnet 5.5 |
| `api-strong` | Claude Opus 5.5 |

## 4. Oracle (free)

For each task, the oracle picks the cheapest model whose answer passed. It is the "perfect
router" that every real router is compared against.

```bash
uv run routing-eval oracle --run-name w1-api
```

## 5. Report (free)

```bash
uv run routing-eval report --run-name w1-api --baseline api-strong
uv run routing-eval report --run-name w1-api --baseline api-strong --group-by task_type
uv run routing-eval report --run-name w1-api --baseline api-strong --group-by difficulty
```

Writes `summary.csv` and `cost_quality.png` to `results/w1-api/`.

**Sanity check.** The October 2026 run gave the numbers below. Expect similar, not identical,
results (model answers vary between runs):

| Setup | Correct | Cost |
|---|---|---|
| Haiku only | 62% | $0.084 |
| Sonnet only | 88% | $0.464 |
| Opus only | 96% | $0.906 |
| Oracle | 100% | $0.296 |

## 6. Test routers (replay)

A router only **recommends** a model for each task. Replay looks up the saved answer from
the recommended model, so **no Claude calls are made**. There are two kinds of router:

| Kind | Picks between | Routers |
|---|---|---|
| **Score routers** | Two models (`--weak`, `--strong`) | `random`, `routellm-bert`, `routellm-mf`, `jev-score` |
| **Label routers** | Any number (`--models`, default Haiku, Sonnet, Opus) | `task-type`, `arch-router`, `notdiamond`, `jev`, `openrouter-auto` |

### 6a. Score routers (two models)

Each gives a prompt a score for "needs the strong model"; a score of `--threshold` (default
0.5) or more goes to the strong model.

```bash
# Reference point: any real router must beat random
uv run routing-eval replay --run-name w1-api --router random        --weak api-cheap --strong api-strong

# RouteLLM BERT: runs locally, downloads ~400 MB once, prompts stay on this machine
uv run routing-eval replay --run-name w1-api --router routellm-bert --weak api-cheap --strong api-strong

# RouteLLM MF: needs OPENAI_API_KEY with credit; sends prompts to OpenAI (< 1 cent)
uv run routing-eval replay --run-name w1-api --router routellm-mf   --weak api-cheap --strong api-strong

# Jev score: "how demanding is this: low / medium / high?"; P(high) is the score.
# Needs OPENROUTER_API_KEY (or TYPESAFE_API_KEY); sends prompts to OpenRouter / TypeSafe
uv run routing-eval replay --run-name w1-api --router jev-score     --weak api-cheap --strong api-strong
```

Repeat each command with `--strong api-mid` to test Haiku vs Sonnet. Optional flags:
`--threshold 0.3` (lower sends more tasks to the strong model) and `--curve` (results at
every threshold).

### 6b. Label routers (any number of models)

Each names the task type, then sends the task to the cheapest model that passed all the
*other* tasks of that type (leave-one-out, so no task learns from its own result).

```bash
# Sahaj DIY rule: uses the true task type (a perfect labeller). Free, instant
uv run routing-eval replay --run-name w1-api --router task-type

# Arch-Router 1.5B: guesses the task type from the prompt. Runs locally, downloads ~3 GB once
uv run routing-eval replay --run-name w1-api --router arch-router
```

- Arch-Router needs the `arch` extra (Step 1). The first prompt takes about 10 s while the
  model loads; after that about 0.2 s per prompt on an Apple-silicon Mac.
- Routes and their plain-English descriptions are in `config/arch_router.yaml`. Editing a
  description re-labels on the next run.
- **Licence:** Arch-Router uses the Katanemo Community License (DigitalOcean). Commercial use
  needs a separate licence (section 4): check before using it beyond internal evaluation.

**Not Diamond** (commercial SaaS) picks the model itself. Needs `NOT_DIAMOND_API_KEY`, the
`notdiamond` extra, and sends every prompt to Not Diamond (under 1 cent per run):

```bash
uv run routing-eval replay --run-name w1-api --router notdiamond         # quality first (its default)
uv run routing-eval replay --run-name w1-api --router notdiamond-cost    # its "cost" mode
uv run routing-eval replay --run-name w1-api --router notdiamond-2       # slider 0 (quality) .. 10 (cheapest)
```

It doesn't support Sonnet 5.5 / Opus 5.5 yet, so it picks between Haiku 4.5, Sonnet 4.6 and
Opus 4.7, mapped to our tiers in `config/notdiamond.yaml`. Update that file when it adds
newer models.

**Jev** (TypeSafe AI) picks the model itself from plain-English descriptions of our three
models, so there are no stand-ins. Needs `OPENROUTER_API_KEY` (billed to your OpenRouter
balance) or `TYPESAFE_API_KEY`; sends every prompt to OpenRouter / TypeSafe:

```bash
uv run routing-eval replay --run-name w1-api --router jev
```

Model descriptions, the "how demanding" levels and the instructions are in `config/jev.yaml`.
The call goes straight to Jev's API (no jev-router / LiteLLM needed) with the full prompt.

**OpenRouter Auto** answers the prompt itself, so the harness asks for a 1-token answer to read
its pick, then replays our saved answer. Same `OPENROUTER_API_KEY` as Jev; about $0.02 per run
of 24 prompts:

```bash
uv run routing-eval replay --run-name w1-api --router openrouter-auto          # its default
uv run routing-eval replay --run-name w1-api --router openrouter-auto-high     # cost tier: low | medium | high | xhigh | max
```

Allowed models (our exact baseline models) are in `config/openrouter_auto.yaml`. The task type
OpenRouter classified is saved with each label in `results/<run>/router_labels/`.

### Reading the output

0. **Labels** (label routers only): how often the guessed task type was right.
1. **Accuracy**: on how many tasks the router picked the same model as the oracle.
2. **Mistakes**:
   - *Wasted money*: picked a pricier model than needed (answer still right).
   - *Wrong answers*: the picked model failed.
3. **Bottom line**: % correct and cost, compared with each single model and the oracle.

### Where results go

| What | Where |
|---|---|
| Replay output | `results/w1-api/replay/<router>__<models>/` (`summary.csv` and `cost_quality.png` for score routers; `picks.csv` for label routers) |
| Cached scores and labels | `results/w1-api/router_scores/`, `results/w1-api/router_labels/` |

Re-running a replay reuses the cache, so it costs nothing. Delete the router's cache file to
score or label again.

### Sanity check (October 2026)

| Router | Models | Pick accuracy | Correct | Cost |
|---|---|---|---|---|
| random | Haiku / Opus | 46% | 79% | $0.562 |
| RouteLLM BERT | Haiku / Opus | 33% | 79% | $0.567 |
| RouteLLM MF (0.5 default) | Haiku / Opus | 62% (sends everything to Haiku) | 62% | $0.084 |
| task-type | Haiku / Sonnet / Opus | 46% | 79% | $0.368 |
| Arch-Router (24/24 labels right) | Haiku / Sonnet / Opus | 46% | 79% | $0.368 |
| Not Diamond (default) | Haiku / Sonnet 4.6 / Opus 4.7, mapped to ours | 17% | 88% | $0.722 |
| Not Diamond, slider 2 | same | 38% | 71% | $0.288 |
| Jev score (0.5 threshold) | Haiku / Sonnet | 58% | 75% | $0.358 |
| Jev score, 80% to Sonnet | Haiku / Sonnet | | 96% | $0.447 |
| Jev choice | Haiku / Sonnet / Opus | 58% | 71% | $0.350 |
| OpenRouter Auto (default) | Haiku / Sonnet / Opus | 38% | 83% | $0.441 |
| OpenRouter Auto `high` | Haiku / Sonnet / Opus | 4% | 96% | $0.896 |

## 7. Record the results

Add a dated entry at the top of [`FINDINGS.md`](FINDINGS.md): router, models, pick accuracy,
wasted money, wrong answers, and bottom line vs the oracle, plus the command to reproduce it. Tick off or add items in
[`TODO.md`](TODO.md).

---

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `Cannot start: ... ANTHROPIC_API_KEY` | Key not set in this shell | Step 2; open a new terminal |
| `Cannot start: RouteLLM 'mf' ... set OPENAI_API_KEY` | OpenAI key not set | Step 2 |
| `401 Incorrect API key provided` | Key truncated when pasted, or revoked | Copy it again with the copy button; check its length (`sk-proj-` keys are about 164 characters) |
| `429 ... credit_balance_exhausted` | OpenAI account has no credit | Add credit in OpenAI billing settings |
| `routellm-sw_ranking`: `features can't be aligned ... large_string` | Bug between RouteLLM's downloaded Arena data and current `datasets` | Not supported for now; use `routellm-mf` |
| Arch-Router: labels all `other`, 0% matched | Reply not parsed (it uses single quotes), or a stale cache | Delete `results/<run>/router_labels/arch-router-*.jsonl` and re-run |
| Not Diamond `400 Provider ... not recognized` | Model name it doesn't support, or wrong spelling (`claude-sonnet-4.6` uses a dot) | Check its supported-models page; update `config/notdiamond.yaml` |
| `Cannot start: Not Diamond needs NOT_DIAMOND_API_KEY` | Key not set in this shell | Step 2 |
| `Cannot start: Jev needs OPENROUTER_API_KEY or TYPESAFE_API_KEY` | Key not set in this shell | Step 2 |
| `OpenRouter Auto picked ..., outside our models` | `allowed_models` not applied (e.g. wrong plugin id or model ID) | Check the IDs in `config/openrouter_auto.yaml` against openrouter.ai/models |
| `Can't read level probabilities from Jev answer` | Jev's reply format differs from what the parser expects | Share the printed answer; adjust `level_probabilities` in `src/routing_eval/jev.py` |
| `Cannot start: router 'random' picks between two models` | Score router run without a model pair | Add `--weak` and `--strong` |
| Torch or transformers fail to install | Wrong Python version | Keep Python 3.12 (`.python-version`); run `uv sync` again |
| Bedrock `INVALID_PAYMENT_INSTRUMENT` | AWS Marketplace billing on the account | Use the `api-*` setups (Anthropic API) instead |

## What it costs

| Step | Cost |
|---|---|
| 1, 4, 5, 7 | Free |
| 3: smoke test | A few cents |
| 3: full baseline (24 tasks × 3 models + judge) | About $2.15 |
| 6: random, BERT, task-type, Arch-Router | Free |
| 6: MF | Under 1 cent (OpenAI embeddings) |
| 6: Not Diamond | Under 1 cent per run ($0.05 per million tokens routed) |
| 6: Jev | Input tokens only; each reply reports its cost (see the `typesafe/jev-1.13` page on OpenRouter) |
| 6: OpenRouter Auto | About $0.01–0.03 per setting (prompt input tokens + 1 output token) |

Costs grow roughly in line with the number of tasks. A 300-task dataset would be about $27
for the baseline.
