# Router shortlist — Intelligent Routing PoV

> **Historical document (written 2026-10-07).** It records the original router shortlist and selection rationale. What we did and found is in [GUIDE.md](GUIDE.md) and [FINDINGS.md](FINDINGS.md). Open work is in [TODO.md](TODO.md).

Final list of routers to evaluate, with the rationale for each. Decided 2026-10-07 after a
market scan (sources at the end). Re-check before Week 2. This market changes monthly.

## Selection criteria

A router is in only if it:
1. **Predicts per prompt** which model is good enough (quality-aware). Routing only on
   price, latency or errors does not count. Pure gateways fail this.
2. **Can route between current Claude models** (Haiku 4.5 / Sonnet 5.5 / Opus 5.5), so it can
   be compared with our oracle on equal terms.
3. **Represents a category clients will ask about**: build, open source, SaaS, cloud-managed,
   aggregator.
4. **Can be run in a few weeks** with our harness, and is actively maintained.

Every router is scored on the same tasks against the same oracle: **% of oracle savings
captured at equal quality**, plus bad misroutes and latency overhead. Routers whose model pool
can't be limited to our three models are reported separately.

## Final list

### Tier 1 — must run

| # | Router | Category | What it tests | Rationale |
|---|---|---|---|---|
| 1 | **Sahaj DIY router** (rules / small classifier by task type, LiteLLM for the call) | Build | Is a simple, transparent router enough? | First results show task type predicts Haiku's success better than difficulty (Haiku 3/3 on RAG Q&A, 0/3 on user stories). Cheapest to run, fully explainable, and becomes Sahaj's accelerator. |
| 2 | **LLMRouter** (UIUC ULAB, MIT) — run 2–3 methods, e.g. KNN, MLP, matrix factorisation | Open source, trained on our data | Does training on your own tasks pay off? | 16+ routing methods in one framework. Our baseline runs already produce its training data. Covers RouteLLM's best method. Active (releases to Aug 2026, ~3k stars, paper). Needs the 300–500-task dataset and a train/test split. |
| 3 | **Not Diamond** | SaaS, learned | Commercial learned routing, generic vs custom-trained | Leading commercial router. Recommends a model per prompt from a configured set; we make the call, so it fits the harness. Supports training a custom router on your data. |
| 4 | **Arch-Router 1.5B** (Katanemo) | Open model, policy-based | Can a small model route to rules written in plain language? | Developer writes "domain → action" policies (e.g. "writing user stories → Sonnet"). No training needed. Upgrade path from the DIY router. **Check licence**: released under a research licence, which may limit client use. |

### Tier 2 — run if access or time allows

| # | Router | Category | What it tests | Rationale |
|---|---|---|---|---|
| 5 | **Azure Foundry Model Router** | Cloud managed | Is the lag AWS-specific or true of managed routers generally? | Direct counterpart to Bedrock IPR. Includes recent Claude models (Haiku 4.5, Sonnet 4.5, Opus 4.8). Needs an Azure subscription with Claude deployed. Its pool isn't our exact three models. |
| 6 | **OpenRouter Auto Router** | Aggregator | Zero-setup routing | Most widely used aggregator; ~30-type task classifier. Pool and pricing are OpenRouter's. Prompts go to a third party (data-handling question). Represents Unify / Requesty too. |
| 7 | **RouteLLM** (LMSYS, Apache 2.0), pretrained checkpoints | Open source, off the shelf | How well does a generic router transfer with no training? | Best-known open-source router. Pretrained on chat data, not engineering tasks. Cheap to add as the "no training" data point next to LLMRouter. |

### Non-router alternatives (same scorecard, Week 2)

Routing is one cost lever. The PoV must show whether simpler levers beat it (hypotheses 3–4).

| Alternative | What it tests |
|---|---|
| **Effort sweep**: Sonnet 5.5 and Opus 5.5 at low / medium / high effort | Does one model at lower effort match a router? (Opus 5.5 ran at its default medium in the first baseline.) |
| **Anthropic advisor tool**: cheaper executor that consults a stronger advisor model mid-task | Model-native escalation instead of up-front routing. Verify which executor/advisor pairs are allowed for our models. |
| **Prompt caching** | Savings without any routing (mainly for the Week 3 agentic scenario). |

### Already tested

| Router | Result |
|---|---|
| **AWS Bedrock Intelligent Prompt Routing** | Cannot route current Claude models. The default router uses a retired model. Custom routers with Haiku 4.5 / Sonnet 4.5 / 5.5 are rejected. See [FINDINGS.md](FINDINGS.md). |

## Considered and excluded

| Router | Why excluded |
|---|---|
| Google Vertex AI Model Optimizer | Routes Gemini models only, and is experimental. Can't route Claude. Same situation as Bedrock IPR; worth a sentence in the write-up. |
| Martian | The Model Router product page is no longer active. |
| NVIDIA LLM Router Blueprint | Deprecated 2026-06-20. |
| Unify, Requesty | Aggregators with smart routing, similar to OpenRouter. Add only if a client asks. |
| LiteLLM, Portkey, Bifrost, Kong AI Gateway | Gateways: route on rules, cost, latency or fallback, not per-prompt quality. LiteLLM is used as plumbing for the DIY router. |
| vLLM Semantic Router | Intent-based routing for self-hosted model serving. Overlaps with DIY + Arch-Router. |
| RouterArena leaderboard leaders (Paix2, KT-ModelRouter, Sqwish) | Benchmark entries with little evidence of enterprise use. RouterArena itself is a useful methodology reference. |

## Sources

- [Not Diamond — awesome-ai-model-routing](https://github.com/Not-Diamond/awesome-ai-model-routing)
- [LLMRouter (UIUC)](https://github.com/ulab-uiuc/LLMRouter)
- [Arch-Router-1.5B (Hugging Face)](https://huggingface.co/katanemo/Arch-Router-1.5B), [paper](https://arxiv.org/html/2506.16655v1)
- [Azure model router how-to](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/model-router), [what's new](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/whats-new-model-router)
- [NVIDIA LLM Router blueprint (deprecation notice)](https://github.com/NVIDIA-AI-Blueprints/llm-router)
- [Martian profile](https://www.llmreference.com/router/martian)
- [Vertex AI Model Optimizer announcement](https://cloud.google.com/blog/products/ai-machine-learning/gemini-2-5-pro-flash-on-vertex-ai)
- [RouterArena](https://github.com/RouteWorks/RouterArena), [ICLR 2026 paper](https://proceedings.iclr.cc/paper_files/paper/2026/file/4987bb24bc53c198785922d1bd9e18cf-Paper-Conference.pdf)
- [Maxim — top routing tools 2026](https://www.getmaxim.ai/articles/top-5-model-routing-tools-in-2026-llm-routers-compared/)
- [RouteLLM vs OpenRouter vs Not Diamond (2026)](https://nomadx.ae/blog/llm-model-routing-routellm-openrouter-notdiamond-2026/)
