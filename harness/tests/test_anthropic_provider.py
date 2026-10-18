"""AnthropicProvider with a stand-in client (no network)."""

from types import SimpleNamespace

import pytest

from routing_eval.cli import main
from routing_eval.config import load_catalog
from routing_eval.providers import AnthropicProvider, ProviderConfigError


class StubMessages:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def stream(self, **request):
        self.requests.append(request)
        response = self.response

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def get_final_message(self):
                return response
        return Stream()


def stub_client(**usage_overrides):
    usage = dict(input_tokens=120, output_tokens=80, cache_read_input_tokens=None,
                 cache_creation_input_tokens=None) | usage_overrides
    response = SimpleNamespace(
        model="claude-haiku-4-5",
        stop_reason="end_turn",
        usage=SimpleNamespace(**usage),
        content=[SimpleNamespace(type="thinking", thinking=""),
                 SimpleNamespace(type="text", text="part one "),
                 SimpleNamespace(type="text", text="part two")],
    )
    return SimpleNamespace(messages=StubMessages(response))


def test_maps_response_to_completion_and_skips_thinking():
    client = stub_client()
    completion = AnthropicProvider(client=client).complete("claude-haiku-4-5", "hi")
    assert completion.text == "part one part two"
    assert (completion.input_tokens, completion.output_tokens) == (120, 80)
    assert (completion.cache_read_tokens, completion.cache_write_tokens) == (0, 0)
    assert completion.invoked_model_id == "claude-haiku-4-5"
    assert completion.stop_reason == "end_turn"


def test_request_shape_system_and_additional_fields():
    client = stub_client()
    AnthropicProvider(client=client).complete(
        "claude-opus-5-5", "prompt", system="be terse", max_tokens=500,
        additional_fields={"output_config": {"effort": "low"}})
    request = client.messages.requests[0]
    assert request == {"model": "claude-opus-5-5", "max_tokens": 500,
                       "messages": [{"role": "user", "content": "prompt"}],
                       "system": "be terse", "output_config": {"effort": "low"}}


def test_no_system_key_when_system_is_empty():
    client = stub_client()
    AnthropicProvider(client=client).complete("claude-haiku-4-5", "prompt")
    assert "system" not in client.messages.requests[0]


def test_cache_tokens_are_reported():
    client = stub_client(cache_read_input_tokens=1000, cache_creation_input_tokens=50)
    completion = AnthropicProvider(client=client).complete("claude-haiku-4-5", "hi")
    assert (completion.cache_read_tokens, completion.cache_write_tokens) == (1000, 50)


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ProviderConfigError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider()


def test_run_stops_before_any_call_when_key_missing(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("routing_eval.cli.RESULTS_DIR", tmp_path)
    code = main(["run", "--setup", "api-cheapest", "--run-name", "nokey", "--limit", "2"])
    assert code == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "nokey").exists()


def test_api_and_bedrock_entries_are_priced_separately():
    catalog = load_catalog()
    assert catalog.resolve("claude-haiku-4-5", provider="anthropic").key == "api-claude-haiku-4-5"
    bedrock_arn = "arn:aws:bedrock:us-east-1:1:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert catalog.resolve(bedrock_arn, provider="bedrock").key == "claude-haiku-4-5"
