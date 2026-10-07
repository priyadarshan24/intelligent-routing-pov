"""Model providers. Each returns a Completion with text, token usage and the model that answered.

Week 1: Bedrock (Converse API — also serves Intelligent Prompt Routing), the Anthropic API,
and an offline fake.
Week 2 adds OpenRouter / Not Diamond, RouteLLM and a LiteLLM-based DIY router.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .dataset import Task


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float            # wall clock measured by the harness (includes router overhead)
    stop_reason: str
    invoked_model_id: str        # the model that actually answered (differs from request for routers)
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    provider_latency_ms: float | None = None  # as reported by the provider, when available


class Provider(Protocol):
    def complete(self, model_id: str, prompt: str, *, system: str | None = None,
                 max_tokens: int = 16000,
                 additional_fields: dict[str, Any] | None = None) -> Completion: ...


class BedrockProvider:
    """Amazon Bedrock via the Converse API.

    Passing a prompt-router ARN as ``model_id`` invokes Intelligent Prompt Routing; the model
    it picked is reported in ``trace.promptRouter.invokedModelId``.
    """

    def __init__(self, region: str | None = None):
        import boto3
        from botocore.config import Config

        self._client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(retries={"max_attempts": 8, "mode": "adaptive"}, read_timeout=600),
        )

    def complete(self, model_id: str, prompt: str, *, system: str | None = None,
                 max_tokens: int = 16000,
                 additional_fields: dict[str, Any] | None = None) -> Completion:
        request: dict[str, Any] = {
            "modelId": model_id,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": max_tokens},
        }
        if system:
            request["system"] = [{"text": system}]
        if additional_fields:
            request["additionalModelRequestFields"] = additional_fields

        started = time.perf_counter()
        response = self._client.converse(**request)
        latency_ms = (time.perf_counter() - started) * 1000

        # Only text blocks are the answer; reasoning blocks are billed (in output tokens) but skipped.
        text = "".join(block["text"] for block in response["output"]["message"]["content"]
                       if "text" in block)
        usage = response["usage"]
        invoked = (response.get("trace", {}).get("promptRouter", {}).get("invokedModelId")
                   or model_id)
        return Completion(
            text=text,
            input_tokens=usage.get("inputTokens", 0),
            output_tokens=usage.get("outputTokens", 0),
            cache_read_tokens=usage.get("cacheReadInputTokens", 0),
            cache_write_tokens=usage.get("cacheWriteInputTokens", 0),
            latency_ms=latency_ms,
            provider_latency_ms=response.get("metrics", {}).get("latencyMs"),
            stop_reason=response.get("stopReason", "unknown"),
            invoked_model_id=invoked,
        )


class ProviderConfigError(RuntimeError):
    """A provider cannot be used as configured (e.g. missing credentials)."""


class AnthropicProvider:
    """Claude via the Anthropic API (official ``anthropic`` SDK).

    The API key is read from the ``ANTHROPIC_API_KEY`` environment variable only.
    Server-side refusal fallbacks are deliberately NOT enabled: they would silently answer
    with a different model and corrupt the per-model cost and quality measurements.
    A refusal is recorded as ``stop_reason="refusal"`` and graded like any other answer.
    """

    def __init__(self, client: Any = None):
        if client is None:
            import os

            import anthropic

            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise ProviderConfigError(
                    "ANTHROPIC_API_KEY is not set. Export it in your shell first "
                    "(see harness/README.md, 'Anthropic API key').")
            client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"],
                                         max_retries=6)
        self._client = client

    def complete(self, model_id: str, prompt: str, *, system: str | None = None,
                 max_tokens: int = 16000,
                 additional_fields: dict[str, Any] | None = None) -> Completion:
        request: dict[str, Any] = {
            "model": model_id,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            request["system"] = system
        if additional_fields:  # e.g. {"output_config": {"effort": "low"}} for effort sweeps
            request.update(additional_fields)

        started = time.perf_counter()
        response = self._client.messages.create(**request)
        latency_ms = (time.perf_counter() - started) * 1000

        # Only text blocks are the answer; thinking is billed (in output tokens) but skipped.
        text = "".join(block.text for block in response.content if block.type == "text")
        usage = response.usage
        return Completion(
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            latency_ms=latency_ms,
            stop_reason=response.stop_reason or "unknown",
            invoked_model_id=response.model,
        )


class FakeProvider:
    """Deterministic offline provider for dry runs and tests.

    - ``fake-strong`` answers every task with its reference answer.
    - ``fake-cheap`` answers easy tasks with the reference and everything else badly.
    - Judge prompts get score 5 if the candidate contains the reference (or, without a
      reference, if the candidate is a real answer), else 2.
    """

    def __init__(self, tasks: list[Task]):
        self._by_prompt = {t.prompt: t for t in tasks}

    def complete(self, model_id: str, prompt: str, *, system: str | None = None,
                 max_tokens: int = 16000,
                 additional_fields: dict[str, Any] | None = None) -> Completion:
        if "<candidate_response>" in prompt:
            text = self._judge(prompt)
        else:
            task = self._by_prompt.get(prompt)
            good = task is not None and (model_id == "fake-strong" or task.difficulty == "easy")
            text = _render_reference(task) if good else _BAD_ANSWER
        return Completion(
            text=text,
            input_tokens=max(1, len(prompt) // 4),
            output_tokens=max(1, len(text) // 4),
            latency_ms=1.0,
            stop_reason="end_turn",
            invoked_model_id=model_id,
        )

    @staticmethod
    def _judge(prompt: str) -> str:
        def section(tag: str) -> str:
            match = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", prompt, re.S)
            return match.group(1).strip() if match else ""

        reference, candidate = section("reference_answer"), section("candidate_response")
        good = reference in candidate if reference else not candidate.startswith(_BAD_ANSWER)
        score = 5 if good else 2
        return json.dumps({"score": score, "reason": "fake judge"})


_BAD_ANSWER = "I am not sure how to do this."


def _render_reference(task: Task) -> str:
    if task.reference is None:
        return f"A complete answer to {task.id}."
    fence = {"python_tests": "python", "test_quality": "python", "sql_result": "sql"}
    lang = fence.get(task.grader["type"])
    return f"```{lang}\n{task.reference}\n```" if lang else task.reference
