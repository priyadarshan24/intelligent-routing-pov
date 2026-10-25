# PoV Plan — Intelligent Model Routing for Engineering Workloads

> **Historical document (written 2026-10-05/07).** It records the original plan and hypotheses. What we actually did and found is in [GUIDE.md](GUIDE.md) and [FINDINGS.md](FINDINGS.md); open work is in [TODO.md](TODO.md).

**Owner:** Priyadarshan P (Sahaj — Intelligent Engineering)
**Started:** 2026-10-05
**Status:** Week 1 in progress

---

## 1. The PoV

> **"Intelligent model routing for engineering workloads: how much it really saves,
> and when to use a managed router or build your own."**

We are deliberately *not* writing a generic "router A vs router B" comparison — public
benchmarks (RouterBench, RouterArena) already exist and tool details change every quarter.
Our edge is **evidence on Sahaj-style delivery workloads** (code generation, test generation,
code review, SQL, user stories, incident summaries, RAG Q&A, agentic tasks) plus a
**decision framework** clients can use. The tool comparison is the evidence behind the PoV,
not the headline.

### Hypotheses (each one could turn out false)

| # | Hypothesis | How we test it |
|---|---|---|
| H1 | Prompt-level routers (e.g. AWS Bedrock Intelligent Prompt Routing) save meaningful cost on mixed chat/Q&A traffic, but much less on code and agentic workloads. | Savings vs always-strong, broken down by task type (Week 2) |
| H2 | For engineering workflows, routing designed into the workflow (cheap model for sub-steps, strong model for planning) beats a black-box prompt router. | Agentic scenario: per-call router vs per-step routing (Week 3) |
| H3 | Caching and effort/thinking-budget settings save as much as routing, or more. Routing is one lever, not the strategy. | Non-routing controls alongside routers (Weeks 2–3) |
| H4 | Providers are building routing into the model itself (auto modes, adaptive reasoning effort), which will absorb part of what standalone routers do. | Same model, low vs high effort, compared with routers (Week 2) |

---

## 2. What we compare

| Category | Setup | Why it's there |
|---|---|---|
| Baselines | Always-strong model, always-cheap model | Upper and lower bounds on cost and quality |
| **Oracle** | Cheapest model that passes each prompt, chosen after the fact | Most any router could save. This is the key number in the PoV |
| Managed, cloud-native | **AWS Bedrock Intelligent Prompt Routing** (anchor); Azure Foundry Model Router if we can get access | What clients get out of the box |
| Learned third-party | Not Diamond or OpenRouter Auto | Cross-provider learned routing |
| Open source, self-hosted | RouteLLM or vLLM Semantic Router | The "own it" option for regulated clients |
| Sahaj DIY | LiteLLM with a cheap classifier or rules (task type + complexity) | Is a simple approach good enough? Becomes our accelerator |
| Non-routing controls | One model at low vs high effort; prompt caching | Tests H3 and H4 |

> **Final router list and rationale: [ROUTERS.md](ROUTERS.md)** (2026-10-07). The table above is
> the original category plan.
>
> Verify Bedrock IPR's current limits in Week 1: supported model families, whether it
> only routes within one family, and how the response-quality-difference threshold works.

---

## 3. Metrics

- **Cost per successful task**, not cost per token
- **% of oracle savings captured** by each router
- **Quality loss vs always-strong** (pass rate, mean score)
- **Share of traffic sent to the cheap model**
- **Router latency overhead** (p50 / p95)
- **Bad misroutes**: a hard task sent to the cheap model that then failed
- **Operational fit** (qualitative): lock-in, observability, how adjustable it is,
  data residency, enterprise readiness

---

## 4. Plan (about 4 weeks, part-time)

### Week 1 — Dataset and test harness
- [x] Write down the plan (this file)
- [x] Harness skeleton: dataset schema, providers (Bedrock Converse + offline fake), graders,
      runner, oracle, report (`harness/`)
- [x] Objective graders: Python unit tests, test-suite quality (mutants), SQL result match
- [x] LLM-judge grader with rubric + judge-calibration command
- [x] Seed dataset covering all 8 task types and 3 difficulty levels
- [x] Get Bedrock access and fill in `harness/config/` from `routing-eval discover` (2026-10-07)
- [x] Try a custom prompt router with current Claude models: rejected by Bedrock (see §6)
- [ ] Optional: evaluate IPR's routing quality on a supported family (Nova Lite <-> Pro)
- [ ] Grow the dataset to 300–500 prompts: sanitised internal prompts + public slices
      (BigCodeBench, SWE-bench Lite subset)
- [ ] Human-grade ~50 judge-graded items and run `routing-eval calibrate`
- [x] Anthropic API provider added (2026-10-07): Bedrock model access blocked by an AWS
      billing issue (INVALID_PAYMENT_INSTRUMENT); same models, first-party prices
- [x] First real baseline run (api-cheap, api-mid, api-strong) → first oracle numbers
      (see [FINDINGS.md](FINDINGS.md); next actions in [TODO.md](TODO.md))

### Week 2 — Baselines, oracle and routers
- [ ] Run all setups on the same dataset
- [ ] Add providers: OpenRouter / Not Diamond, RouteLLM, LiteLLM DIY router
- [ ] Effort sweep (low / medium / high) on one model as a routing alternative
- [ ] Cost-vs-quality (Pareto) chart, share routed to cheap model, latency overhead, bad misroutes

### Week 3 — Agentic and workflow scenario
- [ ] One realistic workflow (ticket → code change → tests)
- [ ] Compare: one strong model throughout, router on every call, routing designed per step
- [ ] Add caching and effort settings on top

### Week 4 — Analysis and write-up
- [ ] PoV document: findings, charts, decision framework (workload + constraint → approach)
- [ ] Package the harness as a **"2-week LLM cost-optimisation assessment"** offering run on a
      client's own prompts

**Rough cost:** a few hundred USD in tokens. Most of the effort is the dataset and grading.

---

## 5. Deliverables

1. PoV paper (internal + client-facing version)
2. Cost-vs-quality charts per task type and per router
3. Decision framework: when to use managed vs third-party vs DIY vs "just tune effort/caching"
4. Reusable evaluation harness → client assessment offering

---

## 6. Risks and open questions

> **Finding (2026-10-07):** Bedrock's default Anthropic prompt router only routes between
> Claude 3 Haiku and Claude 3.5 Sonnet, two generations behind the current models (Haiku 4.5,
> Sonnet 5.5, Opus 5.5 are all available in the same account). Claude 3.5 Sonnet is not even
> in the account's active inference-profile list. Managed routers lag model releases.
>
> **Finding (2026-10-07): Bedrock IPR cannot route between current Claude models at all.**
> - The default Anthropic router fails every request: "This model version has reached the
>   end of its life" (it still points at retired Claude 3.5 Sonnet). Smoke run: 3/3 errors.
> - Custom routers with Haiku 4.5 + Sonnet 5.5 or Haiku 4.5 + Sonnet 4.5 are rejected:
>   "Prompt routing is not supported for the specified model identifier" (tried both
>   foundation-model and inference-profile ARNs).
> - Control: the identical request with Nova Lite + Nova Pro is accepted, so the rejection is
>   about the models, not the request. Evidence script: `harness/scripts/probe_prompt_router.py`.
> - AWS docs list only Claude 3 Haiku, 3.5 Haiku, 3.5 Sonnet, 3.5 Sonnet v2 as supported.
>
> Implication for the PoV: for Claude-based workloads, Bedrock IPR is not a usable option
> today. Routing for current Claude models has to come from third-party or DIY routers.

- **Bedrock IPR scope**: may only route within one model family and support a limited set of
  models; the comparison has to be fair about that.
- **Judge bias**: LLM-as-judge may favour the judge's own model family → calibrate against
  human grades; prefer objective graders (tests, SQL results) wherever possible.
- **Dataset representativeness**: seed prompts are synthetic; internal prompts must be
  sanitised (no client code or data) before use.
- **Pricing drift**: Bedrock pricing differs from Anthropic first-party pricing and changes;
  keep prices in config and record the date they were checked.
- **Fast-moving market**: tool features may change during the PoV; record versions and dates.
