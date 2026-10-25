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

1. **Tasks:** 99 realistic SDLC tasks across 15 categories (stories, requirements review,
   architecture, schema design, code, bug fixes, refactoring, SQL, tests, PR review,
   incidents, DevOps, RAG Q&A, code explanation, quick facts), plus a **hard slice** of 9
   long-context tasks. Category agents wrote them and separate reviewer agents checked them.
2. **Baseline:** every task is answered by each model (Haiku 5.5, Haiku 4.5, Sonnet 5.5,
   Opus 5.5), **three times**, and graded automatically: tests, SQL results, schema checks,
   required facts, or an LLM judge (OpenAI `gpt-6.1-sol`, so Claude isn't graded by Claude).
   Every answer also gets a 1–5 **quality** score. A task passes if it passes in 2 of 3 runs.
3. **Oracle:** for each task, the cheapest model that answered correctly. This is the most
   any router could save.
4. **Routers, tested offline:** each router recommends a model per task. The harness reuses
   the saved answer from that model, so testing a router makes no new model calls. A router
   is scored on how often it picks the oracle's model, what its mistakes cost (wasted money
   or wrong answers), and its overall correctness, quality and cost.

## Results so far

October 2026, three runs per task. The full walkthrough is in [`GUIDE.md`](GUIDE.md); every number and caveat in [`FINDINGS.md`](FINDINGS.md).

**Models.** "Bar 4" is the normal pass mark; "bar 5" requires a perfect judge score.

| Model | Realistic mix (99), bar 4 | Bar 5 | Quality (1–5) | Cost per run (99 tasks) | Hard slice (9) |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 85% | 60% | 4.23 | **$0.20** | 3 / 9 |
| Claude Haiku 4.5 | 36% | 29% | 3.20 | $0.51 | 0 / 9 |
| Claude Sonnet 5.5 | 92% | 74% | 4.43 | $2.94 | 8 / 9 |
| Claude Opus 5.5 | 95% | 75% | 4.38 | $5.59 | **9 / 9** |
| **Oracle (perfect routing)** | **97%**, $1.08 | **83%**, $1.16 | | | 9 / 9, $1.49 |

**Routers** (realistic mix, bar 4):

| Router | Correct | Cost | Verdict |
|---|---|---|---|
| Always Haiku 5.5 | 86% | $0.20 | The default to beat |
| Random 50/50 (Haiku 5.5 / Sonnet) | 91% | $1.74 | Reference point |
| Jev (TypeSafe) | 93% | $1.84 | Best value; 37% under always-Sonnet, but close to random |
| OpenRouter Auto | 90% | $1.50 | Cheap, but its picks drift week to week |
| Task-type rule / Arch-Router 1.5B | 92% / 91% | $2.10 / $2.69 | No better than random |
| Not Diamond | 96% | $4.51 | Never picks Haiku; best on the hard slice (100%) |
| RouteLLM BERT / MF | 88% / 86% | $2.12 / $0.20 | Not useful; MF can't take long prompts |
| AWS Bedrock Intelligent Prompt Routing | – | – | Can't route current Claude models |

**What it means:**

- **Haiku 5.5 handles most typical SDLC work:** 85% correct at 4% of Opus's cost, with quality
  close to Sonnet and Opus.
- **Bigger models pay off on long-context work.** On the hard slice Haiku 5.5 drops to 30%
  and Opus is the only model that passes every task.
- **Today's routers barely beat random on typical work.** On hard work they split: some
  over-escalate, others send hard tasks to Haiku.
- **Neither the task's author nor a router reading the prompt can reliably tell which tasks
  need a bigger model.** That's the gap between a router and the oracle.
- **The judge agreed with a senior engineer's pass/fail call on 82%** of a 17-answer blind
  sample.

## Setup

Requires macOS or Linux, [uv](https://docs.astral.sh/uv/), an Anthropic API key and an OpenAI API key (for the judge).

```bash
git clone git@github.com:sahajsoft/intelligent-routing-pov.git
cd intelligent-routing-pov/harness
uv sync --extra plots --extra routellm --extra arch --extra notdiamond   # Python 3.12 is picked automatically
uv run pytest -q                                      # offline, no keys needed
export ANTHROPIC_API_KEY='sk-ant-...'                 # environment variables only, never a file
export OPENAI_API_KEY='sk-proj-...'                   # the judge
```

**To re-run everything, from baseline to router comparison, follow
[`RUNBOOK.md`](RUNBOOK.md).** One run of the 99 tasks on four models costs about $12 (three
runs about $35; the hard slice about $24); testing routers is free or nearly free.

## Repository

| Path | What it is |
|---|---|
| [`GUIDE.md`](GUIDE.md) | **Start here:** methodology, routers, results and what they mean, with links to every file |
| [`PLAN.md`](PLAN.md) | The original plan and hypotheses (historical) |
| [`RUNBOOK.md`](RUNBOOK.md) | Step-by-step re-run: setup, keys, baseline, oracle, report, routers |
| [`FINDINGS.md`](FINDINGS.md) | Dated evidence log, newest first |
| [`ROUTERS.md`](ROUTERS.md) | The original router shortlist and rationale (historical) |
| [`TODO.md`](TODO.md) | Next steps |
| [`harness/`](harness/README.md) | The evaluation harness (`routing-eval` CLI): commands, report columns, dataset, graders |

## Next steps

Tighten the judge where it disagrees with the human (requirements reviews, quality scale),
extend the calibration to 30 answers, and train a router on our own measured results with a
train/test split. See [`TODO.md`](TODO.md).
