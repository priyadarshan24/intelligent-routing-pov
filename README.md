# Intelligent model routing for engineering workloads

A Sahaj Intelligent Engineering point of view (PoV), backed by hands-on experiments:

> **How much does intelligent model routing really save on engineering work, and when
> should you use a managed router or build your own?**

A model router sends each request to the cheapest model that can handle it, for example
Claude Haiku for a simple SQL query and Sonnet or Opus for a tricky code review. Vendors
promise large savings. This project measures what routing actually saves on Sahaj-style
delivery tasks (code and test generation, code review, SQL, user stories, incident
summaries, RAG Q&A), compares the main routers on the same tasks, and turns that evidence
into a decision framework for clients.

## How it works

1. **Baseline:** every task is answered once by each model (Haiku 4.5, Sonnet 5.5, Opus 5.5)
   and graded automatically (tests, SQL results, or an LLM judge).
2. **Oracle:** for each task, the cheapest model that answered correctly. This is the most
   any router could save.
3. **Routers, tested offline:** each router recommends a model per task. The harness reuses
   the saved answer from that model, so testing a router makes no new model calls. A router
   is scored on how often it picks the oracle's model, what its mistakes cost (wasted money
   or wrong answers), and its overall correctness and cost.

## Results so far

24 tasks, October 2026. Small sample: treat as directional. Details in
[`FINDINGS.md`](FINDINGS.md).

| Setup | Correct | Cost |
|---|---|---|
| Always Haiku | 62% | $0.084 |
| Always Sonnet | 88% | $0.463 |
| Always Opus | 96% | $0.906 |
| **Oracle (perfect routing)** | **100%** | **$0.296** (67% less than Opus) |

| Router | Result |
|---|---|
| AWS Bedrock Intelligent Prompt Routing | Can't route current Claude models |
| RouteLLM BERT / MF (pretrained) | Rank prompts worse than random on engineering tasks |
| Task-type rule / Arch-Router 1.5B | Arch-Router labels 24/24 task types right, but "task type → model" only reaches 79% correct, below Sonnet-only |
| Not Diamond (commercial) | Default mode: Sonnet-level correctness (88%) at 56% more cost than always-Sonnet; no setting beats always-Sonnet |
| OpenRouter Auto | Limited to our models, the cost tier picks the model (Sonnet or Opus for every task); never Haiku by choice |
| Jev (TypeSafe, emerging) | First router to rank difficulty better than random (AUC 0.65); its best setting matches Sonnet-level quality but saves little |

The potential saving is real, but none of the off-the-shelf routers captures it yet.
Knowing the *kind* of task isn't enough; a router also has to judge how hard it is. Jev,
which is asked "how demanding is this?", is the first sign that this can work.

## Setup

Requires macOS or Linux, [uv](https://docs.astral.sh/uv/) and an Anthropic API key.

```bash
git clone git@github.com:sahajsoft/intelligent-routing-pov.git
cd intelligent-routing-pov/harness
uv sync --extra plots --extra routellm --extra arch --extra notdiamond   # Python 3.12 is picked automatically
uv run pytest -q                                      # offline, no keys needed
export ANTHROPIC_API_KEY='sk-ant-...'                 # environment variable only, never a file
```

**To re-run everything, from baseline to router comparison, follow
[`RUNBOOK.md`](RUNBOOK.md).** A full baseline costs about $2; testing routers is free or
nearly free.

## Repository

| Path | What it is |
|---|---|
| [`PLAN.md`](PLAN.md) | The PoV, hypotheses, what we compare, and the 4-week plan |
| [`RUNBOOK.md`](RUNBOOK.md) | Step-by-step re-run: setup, keys, baseline, oracle, report, routers |
| [`FINDINGS.md`](FINDINGS.md) | Dated evidence log, newest first |
| [`ROUTERS.md`](ROUTERS.md) | Which routers we test, and why |
| [`TODO.md`](TODO.md) | Next steps |
| [`harness/`](harness/README.md) | The evaluation harness (`routing-eval` CLI): commands, report columns, dataset, graders |

## Next steps

Grow the dataset to 300–500 tasks, calibrate the LLM judge against human grades, and test a
router trained on our own data (LLMRouter). See [`TODO.md`](TODO.md).
