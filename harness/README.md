# routing-eval

Evaluation harness for the Intelligent Routing PoV (see [`../PLAN.md`](../PLAN.md)).
It runs setups (single models, routers) over a dataset of engineering tasks and grades every
answer. It records tokens, cost and latency. It then compares setups against the oracle: the
cheapest model that would have passed each task.

To rerun everything from baseline to router comparison, follow [`../RUNBOOK.md`](../RUNBOOK.md).

## Quick start (offline, no AWS needed)

```bash
uv sync --extra plots
uv run routing-eval validate --check-references       # dataset sane? references pass graders?
uv run pytest -q
uv run routing-eval run --setup fake-cheap --setup fake-strong --run-name dry-run --judge-model fake-strong
uv run routing-eval oracle --run-name dry-run
uv run routing-eval report --run-name dry-run --baseline fake-strong
```

## Real run on the Anthropic API

### Anthropic API key

The harness reads the key only from the `ANTHROPIC_API_KEY` environment variable. Do not put
the key in a file inside this folder. Do not commit it.

**Option A — current terminal only** (lost when the terminal closes):
```bash
export ANTHROPIC_API_KEY='sk-ant-...'
```

**Option B — every new terminal, stored in the macOS Keychain (recommended):**
```bash
# 1. Store the key in the Keychain (prompts for the key, so it isn't saved in shell history)
security add-generic-password -a "$USER" -s anthropic-api-key -w
# 2. Load it from the Keychain in every new shell
echo 'export ANTHROPIC_API_KEY="$(security find-generic-password -a "$USER" -s anthropic-api-key -w 2>/dev/null)"' >> ~/.zshrc
# 3. Apply now
source ~/.zshrc
```
To rotate the key, run `security delete-generic-password -a "$USER" -s anthropic-api-key`,
then repeat step 1.

**Option C — every new terminal, plain text in `~/.zshrc`** (fewer steps, less safe):
```bash
echo "export ANTHROPIC_API_KEY='sk-ant-...'" >> ~/.zshrc && source ~/.zshrc
```

**Check that it is set** (prints only the first characters):
```bash
echo "${ANTHROPIC_API_KEY:0:10}..."
```

### Run

```bash
uv run routing-eval run --setup api-cheap --run-name api-smoke --limit 3        # a few cents
uv run routing-eval run --setup api-cheap --setup api-mid --setup api-strong --run-name w1-api
uv run routing-eval oracle --run-name w1-api
uv run routing-eval report --run-name w1-api --baseline api-strong
uv run routing-eval report --run-name w1-api --baseline api-strong --group-by task_type
```

If the key is missing, `run` stops before it makes any call. The LLM judge also uses the
Anthropic API (`judge.model` in `config/models.yaml`).

Refusal fallbacks are not enabled, by design. A fallback makes the API re-run a declined
request on another model without reporting it. That would mix models within one setup and
corrupt the per-model measurements. A refusal is recorded as `stop_reason: refusal` and fails
grading.

## Evaluating a router (offline replay)

A router only recommends a model per task. It never answers. A baseline run already has every
task answered and graded by both the weak and the strong model. `replay` looks up the saved
answer from the model the router picked. It makes no new model calls.

```bash
uv sync --extra plots --extra routellm          # one-off: installs RouteLLM (torch, transformers)
uv run routing-eval replay --run-name w1-api --router routellm-bert --weak api-cheap --strong api-strong
uv run routing-eval replay --run-name w1-api --router random        --weak api-cheap --strong api-strong
```

The output has three parts:

1. **Accuracy**: the number of tasks where the router picked the same model as the oracle
   (the cheapest model that answered correctly).
2. **Mistakes**, split by consequence:
   - *Wasted money*: sent to the strong model when the weak one was enough (answer still right)
   - *Wrong answers*: kept on the weak model, which failed
3. **Bottom line**: % correct, total cost and mean quality (of the answers actually picked,
   over quality-scored tasks) vs always-weak, always-strong and the oracle.

The router converts its score into a pick with `score >= --threshold` (default 0.5). Results
at every threshold are saved to `summary.csv` and `cost_quality.png` in
`results/<run>/replay/<router>__<weak>__<strong>/`. Add `--curve` to print them.

| Router | Notes |
|---|---|
| `random` | Reference point. Any real router must beat it |
| `routellm-bert` | RouteLLM's BERT classifier. Runs locally (downloads ~400 MB once). Prompts stay on this machine |
| `routellm-mf` | RouteLLM's matrix-factorisation router. Needs `OPENAI_API_KEY` and sends every prompt to OpenAI for embeddings. Its scores are low (max 0.37 on our tasks), so use `--curve` instead of the 0.5 default |
| `routellm-sw_ranking` | Fails to load with current `datasets`. Not supported for now |
| `jev-score` | TypeSafe's Jev rates "how demanding: low / medium / high?". P(high) is the score. Needs `OPENROUTER_API_KEY` or `TYPESAFE_API_KEY`. Sends every prompt to OpenRouter / TypeSafe. Levels in `config/jev.yaml` |

**Label routers** pick from any number of models (`--models`, default `api-cheap api-mid
api-strong`). They name the task type, then send the task to the cheapest model that passed
all the other tasks of that type. This is leave-one-out, so no task learns from its own
result. The output adds a line on label accuracy and the tasks' measured-difficulty mix (tier
of the cheapest model that passed). Per-task labels and picks go to `picks.csv`.

| Router | Notes |
|---|---|
| `task-type` | The true task type (a perfect labeller). This is the DIY rule |
| `jev` | TypeSafe's Jev picks among our models from their descriptions in `config/jev.yaml` (no stand-ins). Needs `OPENROUTER_API_KEY` or `TYPESAFE_API_KEY`. Sends every prompt to OpenRouter / TypeSafe |
| `openrouter-auto[-low\|-medium\|-high\|-xhigh\|-max]` | OpenRouter's Auto Router, limited to our models in `config/openrouter_auto.yaml` (suffix = cost tier). Asks for 1 output token to read the pick. Needs `OPENROUTER_API_KEY`. Sends every prompt to OpenRouter |
| `notdiamond[-cost\|-latency\|-0..10]` | Not Diamond's pre-trained router picks the model itself (suffix = its tradeoff setting). Needs `NOT_DIAMOND_API_KEY` and `uv sync --extra notdiamond`. Sends every prompt to Not Diamond. Model mapping in `config/notdiamond.yaml` |
| `arch-router` | Katanemo Arch-Router 1.5B guesses the type from the prompt. Routes in `config/arch_router.yaml`. Needs `uv sync --extra arch`. Downloads ~3 GB once and runs locally. The licence requires a commercial agreement for commercial use |

Prompt scores are cached in `results/<run>/router_scores/`. The router's scoring time is added
to each answer's latency.

## Real run on Amazon Bedrock

1. **AWS credentials** in the default boto3 chain (`AWS_PROFILE`, SSO, env vars). The AWS CLI
   is not needed.
2. **Model access** for Claude Haiku / Sonnet / Opus in your Bedrock region.
3. **Find IDs**: `uv run routing-eval discover --region us-east-1`
   - put inference-profile IDs into `config/models.yaml` (`model_id`, marked TODO)
   - put a prompt-router ARN into `config/setups.yaml` (`bedrock-ipr-default.router_arn`)
4. **Prices**: replace the placeholder prices in `config/models.yaml` with Bedrock regional
   pricing and update `prices_checked`.
5. Run a smoke test on a few tasks, then the full set:

```bash
uv run routing-eval run --setup always-cheap --run-name smoke --limit 3 --region us-east-1
uv run routing-eval run --setup always-cheap --setup always-mid --setup always-strong \
    --setup bedrock-ipr-default --run-name w1-baseline --region us-east-1
uv run routing-eval oracle --run-name w1-baseline
uv run routing-eval report --run-name w1-baseline
uv run routing-eval report --run-name w1-baseline --group-by task_type
```

Runs are resumable. Rerunning the same command skips tasks that already succeeded and retries
those that errored.

## Commands

| Command | What it does |
|---|---|
| `validate [--check-references]` | Schema check; optionally runs objective graders on each reference answer |
| `discover --region R` | Lists Bedrock inference profiles and prompt routers |
| `run --setup S ... --run-name N` | Runs setups → `results/N/<setup>.jsonl`. Filters: `--task-type`, `--difficulty`, `--limit` |
| `oracle --run-name N` | Builds `oracle.jsonl` from the single-model results in the run; each task gets `measured_difficulty` (tier of the cheapest passing model, or `none`) |
| `combine --runs R1 [R2 ...] --out N [--judge-pass 5] [--data D]` | Repeat runs → one run `results/N/`: passed = majority of runs (`pass_rate`, `n_runs`, `runs` added), cost and quality = means. `--judge-pass` re-reads saved judge scores at a stricter bar (works on one run). Then `oracle`, `report`, `replay` as usual |
| `report --run-name N [--baseline always-strong] [--group-by task_type\|difficulty]` | Comparison table, `summary.csv`, `cost_quality.png` |
| `replay --run-name N --router R --weak W --strong S [--threshold T] [--curve]` | Evaluate a two-model router offline: accuracy vs oracle, mistakes, bottom line (no model calls) |
| `replay --run-name N --router task-type\|arch-router [--models A B C]` | Evaluate a label router across any number of models |
| `calibrate export\|score --run-name N --file F` | Judge calibration: export a sample for human grading, then compare |

## Report columns

| Column | Meaning |
|---|---|
| Pass / Score | Pass rate; mean normalised score (0–1) |
| Pass rate | Combined runs only: mean share of repeats that passed (Pass counts a majority) |
| Quality | Mean quality (1–5) over quality-scored tasks (not quick_facts / sql_generation) |
| Cost, $/success | Total answer cost (judge cost excluded); cost per passed task |
| →cheap | Share of tasks answered by a `tier: cheap` model |
| Needed stronger | Tasks this setup failed that a costlier setup in the run passed (measured, not the author's difficulty label) |
| p50 / p95 ms | Wall-clock latency measured by the harness (includes router overhead) |
| Saved | Cost saved vs the baseline setup |
| % oracle | Share of the oracle's savings this setup achieved; blank if its pass rate is more than 2 points below the baseline's |
| Δ pass (pts) | Pass-rate change vs the baseline |

Only tasks that every compared setup completed without error are counted.

## Dataset

`data/seed.yaml` has 24 synthetic tasks: 8 task types × easy / medium / hard. Graders:

| Grader | Used for | How it decides |
|---|---|---|
| `python_tests` | code generation | answer code + hidden asserts must run with exit code 0 |
| `test_quality` | unit-test generation | model's tests must pass on the real code and fail on each mutant |
| `sql_result` | SQL | query result must equal the reference query's result (SQLite) |
| `contains` | simple extraction | each group of phrases must have at least one match |
| `llm_judge` | reviews, stories, summaries, explanations | judge model scores 1–5 against a rubric; pass ≥ 4 |

To add tasks, copy an existing entry. Prefer objective graders. Write a precise rubric for
judged tasks. Run `validate --check-references`. **Sanitise internal prompts**: no client
code, data or names. Large public sets can go in JSONL (`--data path.jsonl`).

## Judge calibration

```bash
uv run routing-eval calibrate export --run-name w1-baseline --n 50 --file judge_calibration.csv
# a human fills in human_score (1–5) using the rubric column; judge scores are hidden
uv run routing-eval calibrate score --run-name w1-baseline --file judge_calibration.csv
```

Check pass/fail agreement and the mean bias (judge − human). If agreement is below about 80%,
tighten the rubrics before trusting judged results.

## Caveats

- Model output is executed in a subprocess with a timeout. This is not a security sandbox.
- Bedrock model IDs and router ARNs in `config/` are placeholders until checked with `discover`.
- Thinking tokens are billed as output tokens and are included in cost. Only text blocks are graded.
- The judge (Opus 5.5 by default) may favour its own model family. Calibrate it.

## Layout

```
config/models.yaml   model IDs, tiers, prices, judge model
config/setups.yaml   what we compare
data/seed.yaml       tasks
src/routing_eval/    config, dataset, providers (Bedrock, Anthropic API, fake), graders, runner, oracle, report, routers (two-model replay), label_routers (task-type, Arch-Router, Not Diamond), jev, calibrate, cli
scripts/             one-off probes (e.g. which models Bedrock prompt routers accept)
tests/               offline tests (FakeProvider)
results/<run>/       per-setup JSONL records, summary.csv, cost_quality.png
```
