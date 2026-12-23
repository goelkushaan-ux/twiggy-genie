"""Checks our Gemini adapter against a fake client. A real Gemini call is a separate, manual check."""
from google.genai import errors, types

import pytest

from app.agent.llm import GeminiLLM, LLMUnavailable, models_from_env, to_contents

TOOLS = [{"name": "view_cart", "description": "d", "parameters": {"type": "object", "properties": {}}}]


class FakeClient:
    def __init__(self, chunks):
        self.models = self
        self.chunks, self.config = chunks, None

    def generate_content_stream(self, model, contents, config):
        self.config = config
        yield from self.chunks


def chunk(*parts):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=list(parts)))])


def test_history_becomes_gemini_messages():
    signed = types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name="view_cart", args={}), thought_signature=b"sig")])
    history = [{"role": "user", "text": "hi"},
               {"role": "assistant", "text": "", "calls": [{"name": "view_cart", "args": {}}],
                "raw": signed.model_dump(mode="json", exclude_none=True)},
               {"role": "tool", "name": "view_cart", "result": {"ok": True, "total": 0}},
               {"role": "assistant", "text": "Your cart is empty."}]
    contents = to_contents(history)
    assert [c.role for c in contents] == ["user", "model", "user", "model"]
    assert contents[1].parts[0].thought_signature == b"sig"  # replayed exactly
    assert contents[2].parts[0].function_response.name == "view_cart"


def test_streaming_text_and_calls_and_config():
    fake = FakeClient([chunk(types.Part(text="Let me ")), chunk(types.Part(text="check.")),
                       chunk(types.Part(function_call=types.FunctionCall(name="view_cart", args={})))])
    events = list(GeminiLLM("key", "model-x", client=fake).stream("sys", [{"role": "user", "text": "hi"}], TOOLS))
    assert [e.kind for e in events] == ["text", "text", "call", "raw"]
    assert "".join(e.text for e in events if e.kind == "text") == "Let me check."
    assert events[2].name == "view_cart" and events[3].raw["role"] == "model"
    assert fake.config.automatic_function_calling.disable is True


class FlakyClient:
    """Fails with the given errors per model, then answers normally."""

    def __init__(self, failures):
        self.models, self.failures, self.calls = self, failures, []

    def generate_content_stream(self, model, contents, config):
        self.calls.append(model)
        queue = self.failures.get(model, [])
        if queue:
            raise queue.pop(0)
        yield chunk(types.Part(text="hello"))


def busy():
    return errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}})


def test_busy_model_is_retried_then_replaced_by_a_backup():
    sleeps = []
    client = FlakyClient({"main": [busy()] * 4})  # main never recovers
    llm = GeminiLLM("k", ["main", "backup"], client=client, sleep=sleeps.append)
    events = list(llm.stream("s", [{"role": "user", "text": "hi"}], TOOLS))
    assert client.calls == ["main"] * 4 + ["backup"] and sleeps == [2, 4, 8]
    assert events[0].text == "hello"


def test_a_short_hiccup_is_retried_on_the_same_model():
    client = FlakyClient({"main": [busy()]})
    llm = GeminiLLM("k", ["main", "backup"], client=client, sleep=lambda s: None)
    assert list(llm.stream("s", [{"role": "user", "text": "hi"}], TOOLS))[0].text == "hello"
    assert client.calls == ["main", "main"]


def test_everything_failing_reports_the_real_reason():
    bad_key = errors.ClientError(403, {"error": {"message": "API key invalid", "status": "PERMISSION_DENIED"}})
    client = FlakyClient({"main": [bad_key], "backup": [busy()] * 4})
    llm = GeminiLLM("k", ["main", "backup"], client=client, sleep=lambda s: None)
    with pytest.raises(LLMUnavailable, match="503 overloaded"):
        list(llm.stream("s", [{"role": "user", "text": "hi"}], TOOLS))
    assert client.calls == ["main"] + ["backup"] * 4  # a bad key is not retried


def test_models_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "a")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "b, a ,c")
    assert models_from_env() == ["a", "b", "c"]
