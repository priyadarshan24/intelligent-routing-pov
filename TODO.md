# TODO — Intelligent Routing PoV

Next actions, in priority order. Findings live in [FINDINGS.md](FINDINGS.md); the overall
plan in [PLAN.md](PLAN.md).

## Now (finish Week 1)

- [ ] **`compare` command: one leaderboard for all routers** (~half a day). Read the routers
      to run from a config file (`config/compare.yaml`: each router, model pair or model list,
      and settings such as Not Diamond's tradeoff), run every replay, and print one table:
      correct %, cost, pick accuracy vs oracle, wasted money, wrong answers, AUC where there
      is a score. Write it as CSV and as markdown ready to paste into FINDINGS.md. Today this
      is ~15 separate commands plus copying numbers by hand.
- [ ] **Train/test split** (~half a day). Fixed, stratified split (by task type and difficulty,
      saved to a file so it never changes between runs). Trained routers (LLMRouter, Not
      Diamond custom) learn on the train part only; every router, including pre-trained ones,
      is scored on the same test part so the leaderboard is fair.
- Order: build `compare` + split while the dataset is small → Jev → grow the dataset → new
  baseline → one `compare` run for the full leaderboard. The bottleneck is writing tasks
  (prompt, grader, reference passing `validate`), not the tooling.
- [ ] **Calibrate the judge** — check the AI judge grades like a human
  1. `cd harness && uv run routing-eval calibrate export --run-name w1-api --n 15 --file judge_calibration.csv`
  2. Score each row 1–5 in the `human_score` column using the rubric column
  3. `uv run routing-eval calibrate score --run-name w1-api --file judge_calibration.csv`
  4. Pass/fail agreement ≥ 80% → trust the judge; otherwise tighten rubrics and re-run
- [ ] **Grow the dataset to 300–500 tasks**
  - Prioritise where models differ most: user stories, code review, incident summaries
  - Add sanitised internal prompts (no client code, data or names)
  - Add public slices for code tasks (e.g. BigCodeBench)
  - Every SQL task needs trap data; every objective task needs a reference that passes
    `routing-eval validate --check-references`
- [ ] **Re-run the baseline on the larger dataset** (`api-cheap`, `api-mid`, `api-strong`),
      then `oracle` and `report`; update FINDINGS.md
- [ ] **Decide judge cost strategy** for 500 tasks (judge was ~47% of answer cost): sample
      judged tasks, or use a cheaper judge after calibration
- [ ] **Fix AWS billing** (account admin): `INVALID_PAYMENT_INSTRUMENT` on Bedrock Claude

## Next (Week 2)

- [ ] **Effort sweep**: Opus 5.5 and Sonnet 5.5 at low / medium / high effort as an
      alternative to routing (hypotheses 3 and 4); also run Opus at high to check the
      "always-strong" baseline isn't handicapped by its medium default
- [ ] **Routers to compare against the oracle** (final list and rationale: [ROUTERS.md](ROUTERS.md))
  - Tier 1: Sahaj DIY (task type), LLMRouter (trained on our data), Not Diamond,
    Arch-Router (check licence)
  - Tier 2: Azure Foundry Model Router, OpenRouter Auto, RouteLLM pretrained
  - [x] RouteLLM BERT (local) via `replay`: worse than random on our tasks (FINDINGS.md)
  - [x] RouteLLM MF router (prompts go to OpenAI): no better than BERT, AUC 0.40 (FINDINGS.md)
  - [ ] RouteLLM SW-ranking: skipped, fails to load with current `datasets`
  - [x] Arch-Router 1.5B: 24/24 labels right; task-type rule 79% correct, below Sonnet-only (FINDINGS.md)
  - [x] Sahaj DIY task-type rule (`--router task-type`): same 79% / $0.368
  - [x] Not Diamond pre-trained (stand-in versions Sonnet 4.6 / Opus 4.7): no setting beats always-Sonnet (FINDINGS.md)
  - [ ] Not Diamond custom router trained on our results (needs the 300–500-task dataset + train/test split)
  - [x] **Jev (TypeSafe AI)** via OpenRouter: score AUC 0.65 (first above random); at 80% to
        Sonnet, 96% correct at $0.447 vs always-Sonnet 88% at $0.463. Choice question weaker
        (71%). Re-check on the larger dataset (FINDINGS.md)
  - [x] OpenRouter Auto Router: a cost-tier switch among our models (Sonnet at low/medium, Opus
        at high+), never Haiku by choice (FINDINGS.md)
  - [ ] Add Claude Haiku 5.5 (on OpenRouter at $0.10 / $0.50 per million tokens) to the
        baseline as a cheaper tier, and re-run the oracle
  - [ ] Label routers with difficulty-aware routes (e.g. "complex SQL with window functions" → Sonnet)
  - [ ] Re-run RouteLLM replays on the larger dataset, and for Haiku vs Sonnet
  - Non-router alternatives: effort sweep, Anthropic advisor tool, prompt caching
- [ ] Optional: IPR routing quality on a supported family (Nova Lite ↔ Nova Pro)
- [ ] Consider 2–3 samples per task for tighter numbers

## Later (Weeks 3–4)

- [ ] Agentic workflow scenario (ticket → code change → tests): one strong model vs router
      per call vs per-step routing; add caching and effort on top
- [ ] PoV write-up with decision framework; package harness as the client assessment offering
