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
        # Streamed: the SDK refuses non-streaming requests with a large max_tokens
        # (they could exceed 10 minutes). The final message is the same either way.
        with self._client.messages.stream(**request) as stream:
            response = stream.get_final_message()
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


class OpenAIProvider:
    """OpenAI models via the Responses API (plain HTTP; used for the LLM judge).

    The API key is read from the ``OPENAI_API_KEY`` environment variable only. Task prompts
    and answers are sent to OpenAI. ``additional_fields`` is merged into the request (e.g.
    ``{"reasoning": {"effort": "low"}}``); reasoning tokens are billed as output tokens.
    """

    URL = "https://api.openai.com/v1/responses"
    RETRY_STATUSES = {429, 500, 502, 503, 504}

    def __init__(self, fetch: Any = None, retries: int = 6):
        import os
        if not os.environ.get("OPENAI_API_KEY"):
            raise ProviderConfigError("OPENAI_API_KEY is not set (needed for the OpenAI judge; "
                                      "task prompts and answers are sent to OpenAI)")
        self._key = os.environ["OPENAI_API_KEY"]
        self._fetch = fetch or _urllib_post
        self._retries = retries

    def complete(self, model_id: str, prompt: str, *, system: str | None = None,
                 max_tokens: int = 16000,
                 additional_fields: dict[str, Any] | None = None) -> Completion:
        body: dict[str, Any] = {"model": model_id, "input": prompt,
                                "max_output_tokens": max_tokens}
        if system:
            body["instructions"] = system
        body.update(additional_fields or {})
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        for attempt in range(self._retries + 1):
            status, raw = self._fetch(self.URL, headers, json.dumps(body).encode(), 600)
            if status == 200:
                break
            if status not in self.RETRY_STATUSES or attempt == self._retries:
                raise RuntimeError(f"OpenAI API error {status}: {raw[:300]!r}")
            time.sleep(min(2 ** attempt, 30))
        latency_ms = (time.perf_counter() - started) * 1000
        data = json.loads(raw)
        text = "".join(c.get("text", "") for item in data.get("output", [])
                       if item.get("type") == "message"
                       for c in item.get("content") or [] if c.get("type") == "output_text")
        usage = data.get("usage") or {}
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
        incomplete = (data.get("incomplete_details") or {}).get("reason")
        return Completion(
            text=text,
            input_tokens=usage.get("input_tokens", 0) - cached,
            output_tokens=usage.get("output_tokens", 0),
            cache_read_tokens=cached,
            latency_ms=latency_ms,
            stop_reason="max_tokens" if incomplete == "max_output_tokens"
            else (incomplete or data.get("status", "unknown")),
            invoked_model_id=data.get("model", model_id),
        )


def _urllib_post(url: str, headers: dict[str, str], body: bytes,
                 timeout_s: float) -> tuple[int, bytes]:
    import urllib.error
    import urllib.request
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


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
        reply: dict[str, Any] = {"score": score, "reason": "fake judge"}
        dims = re.findall(r"^- (\w+):", section("quality_rubric"), re.M)
        if dims:
            reply.update(quality={d: score for d in dims}, quality_reason="fake judge")
        return json.dumps(reply)


_BAD_ANSWER = "I am not sure how to do this."


def _render_reference(task: Task) -> str:
    if task.reference is None:
        return f"A complete answer to {task.id}."
    fence = {"python_tests": "python", "test_quality": "python", "sql_result": "sql",
             "sql_schema": "sql"}
    lang = fence.get(task.grader["type"])
    return f"```{lang}\n{task.reference}\n```" if lang else task.reference
