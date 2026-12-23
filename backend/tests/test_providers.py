"""The provider layer against fake clients: retries, fallback, message conversion."""
import json
from types import SimpleNamespace as NS

import httpx2
import openai
import pytest
from google.genai import errors, types

from app.agent.llm import (ChainLLM, Event, GeminiLLM, LLMUnavailable, OpenAICompatLLM, build_llm,
                           to_contents, to_openai_messages, wait_before_retry)

TOOLS = [{"name": "view_cart", "description": "d", "parameters": {"type": "object", "properties": {}}}]
ASK = [{"role": "user", "text": "hi"}]


def status_error(code, message="boom", headers=None):
    response = httpx2.Response(code, headers=headers or {}, request=httpx2.Request("POST", "http://x"))
    return openai.APIStatusError(message, response=response, body=None)


def piece(index=0, id=None, name=None, args=None):
    function = NS(name=name, arguments=args) if (name or args) else None
    return NS(index=index, id=id, function=function)


def chunk(content=None, tool_calls=None):
    return NS(choices=[NS(delta=NS(content=content, tool_calls=tool_calls))])


class FakeOpenAI:
    def __init__(self, *results):
        self.results, self.calls, self.chat = list(results), [], self
        self.completions = self

    def create(self, model, **kwargs):
        self.calls.append((model, kwargs))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return iter(result)


def llm(client, **kw):
    return OpenAICompatLLM("groq", "k", "http://x", kw.pop("models", ["m1", "m2"]), client=client,
                           sleep=kw.pop("sleep", lambda s: None), **kw)


def test_streamed_text_and_split_tool_call_are_assembled():
    client = FakeOpenAI([chunk("Let me "), chunk("look."),
                         chunk(tool_calls=[piece(0, "call_a", "add_to_cart", '{"dish_id": "D1"')]),
                         chunk(tool_calls=[piece(0, None, None, ', "quantity": 2}')]),
                         chunk(tool_calls=[piece(1, "call_b", "view_cart", "")])])
    events = list(llm(client, reasoning_effort="low").stream("sys", ASK, TOOLS))
    assert [e.kind for e in events] == ["text", "text", "call", "call", "raw"]
    assert (events[2].name, events[2].args, events[2].call_id) == ("add_to_cart", {"dish_id": "D1", "quantity": 2}, "call_a")
    assert events[3].args == {}
    _, kwargs = client.calls[0]
    assert kwargs["reasoning_effort"] == "low" and kwargs["tools"][0]["function"]["name"] == "view_cart"


def test_rate_limit_waits_as_told_then_succeeds():
    sleeps, client = [], FakeOpenAI(status_error(429, "slow down", {"retry-after": "7"}), [chunk("ok")])
    events = list(llm(client, sleep=sleeps.append).stream("s", ASK, TOOLS))
    assert events[0].text == "ok" and sleeps == [8.0] and [c[0] for c in client.calls] == ["m1", "m1"]


def test_bad_request_goes_straight_to_the_next_model_and_long_waits_are_skipped():
    client = FakeOpenAI(status_error(400, "bad param"), status_error(429, "limit", {"retry-after": "3600"}))
    with pytest.raises(LLMUnavailable, match="429"):
        list(llm(client).stream("s", ASK, TOOLS))
    assert [c[0] for c in client.calls] == ["m1", "m2"]


def test_network_failure_is_retried():
    request = httpx2.Request("POST", "http://x")
    client = FakeOpenAI(openai.APIConnectionError(request=request), [chunk("back")])
    assert list(llm(client).stream("s", ASK, TOOLS))[0].text == "back"


def test_openai_messages_link_every_tool_result_to_its_call():
    history = [{"role": "user", "text": "hi"},
               {"role": "assistant", "text": "", "calls": [{"name": "a", "args": {"x": 1}, "id": "c1"},
                                                           {"name": "b", "args": {}}]},  # no id: from Gemini
               {"role": "tool", "name": "a", "call_id": "c1", "result": {"ok": True}},
               {"role": "tool", "name": "b", "result": {"ok": False}},
               {"role": "assistant", "text": "done"}]
    messages = to_openai_messages("sys", history)
    calls = messages[2]["tool_calls"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "tool", "assistant"]
    assert messages[3]["tool_call_id"] == calls[0]["id"] == "c1"
    assert messages[4]["tool_call_id"] == calls[1]["id"] and calls[1]["id"].startswith("call_")
    assert json.loads(calls[0]["function"]["arguments"]) == {"x": 1}


def test_gemini_receives_foreign_tool_use_as_plain_text():
    history = [{"role": "user", "text": "hi"},
               {"role": "assistant", "text": "", "calls": [{"name": "view_cart", "args": {}, "id": "c1"}], "raw": None},
               {"role": "tool", "name": "view_cart", "call_id": "c1", "result": {"ok": True, "total": 0}},
               {"role": "assistant", "text": "Empty."},
               {"role": "user", "text": "add one"}]
    contents = to_contents(history)
    assert [c.role for c in contents] == ["user", "model", "user", "model", "user"]
    assert all(p.function_call is None and p.function_response is None for c in contents for p in c.parts)
    assert "Result of view_cart" in contents[2].parts[0].text


def test_chain_falls_back_only_before_anything_was_shown():
    class Down:
        name = "a"
        def stream(self, *args):
            raise LLMUnavailable("a is down")
            yield

    class Up:
        name = "b"
        def stream(self, *args):
            yield Event("text", text="from b")

    class DiesMidAnswer:
        name = "c"
        def stream(self, *args):
            yield Event("text", text="par")
            raise LLMUnavailable("c broke")

    assert list(ChainLLM([Down(), Up()]).stream("s", ASK, TOOLS))[0].text == "from b"
    with pytest.raises(LLMUnavailable, match="c broke"):
        list(ChainLLM([DiesMidAnswer(), Up()]).stream("s", ASK, TOOLS))
    with pytest.raises(LLMUnavailable, match="a is down"):
        list(ChainLLM([Down()]).stream("s", ASK, TOOLS))


def test_wait_rules():
    assert wait_before_retry(503, "", 0) == 2 and wait_before_retry(503, "", 2) == 8
    assert wait_before_retry(429, "Please retry in 27.9s.", 0) == pytest.approx(28.9)
    assert wait_before_retry(429, "Please retry in 90s.", 0) is None
    assert wait_before_retry(429, "limit", 1, header="5") == 6


def test_gemini_waits_as_told_on_quota_errors():
    quota = errors.ClientError(429, {"error": {"message": "Please retry in 10s.", "status": "RESOURCE_EXHAUSTED"}})

    class Client:
        def __init__(self):
            self.models, self.n = self, 0

        def generate_content_stream(self, model, contents, config):
            self.n += 1
            if self.n == 1:
                raise quota
            yield types.GenerateContentResponse(candidates=[types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text="hi")]))])

    sleeps = []
    events = list(GeminiLLM("k", ["m"], client=Client(), sleep=sleeps.append).stream("s", ASK, TOOLS))
    assert events[0].text == "hi" and sleeps == [11.0]


def test_providers_are_built_from_the_environment(monkeypatch):
    for var in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "LLM_PROVIDERS"):
        monkeypatch.delenv(var, raising=False)
    assert build_llm() is None
    monkeypatch.setenv("GROQ_API_KEY", "g")
    assert build_llm().name == "groq"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert [p.name for p in build_llm().providers] == ["groq", "gemini"]  # Groq is the default first choice
    monkeypatch.setenv("LLM_PROVIDERS", "gemini,groq")
    assert [p.name for p in build_llm().providers] == ["gemini", "groq"]
