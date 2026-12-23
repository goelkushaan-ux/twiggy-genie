"""The only file that knows about AI providers. Everything else uses one small interface:
llm.stream(system, history, tools) yields Events (text, tool calls, the raw model message)."""
import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass, field

import openai
from google import genai
from google.genai import errors, types

log = logging.getLogger("genie.llm")
RETRYABLE = (429, 500, 502, 503, 504)
MAX_WAIT = 30  # never make a customer wait longer than this for one retry


class LLMUnavailable(Exception):
    pass


@dataclass
class Event:
    kind: str  # "text", "call" or "raw"
    text: str = ""
    name: str = ""
    args: dict = field(default_factory=dict)
    call_id: str = ""
    raw: dict | None = None  # the model's own message, kept so Gemini can replay it exactly


def wait_before_retry(code: int, message: str, attempt: int, header: str | None = None) -> float | None:
    """Seconds to wait before trying again, or None if waiting will not help."""
    if code == 429:
        hint = None
        if header:
            try:
                hint = float(header)
            except ValueError:
                pass
        match = re.search(r"retry in ([\d.]+)s", message or "")
        hint = hint if hint is not None else (float(match.group(1)) if match else None)
        if hint is not None:  # the provider told us exactly how long
            return hint + 1 if hint + 1 <= MAX_WAIT else None
    return 2 ** attempt * 2  # 2s, 4s, 8s


# ---------- Gemini ----------

def _flatten_foreign_tool_use(history: list[dict]) -> list[dict]:
    """Tool calls made by another provider carry no Gemini signature, so Gemini would reject
    them. Turn those exchanges into plain text, which every model accepts."""
    out, results = [], None
    for m in history:
        if m["role"] == "assistant" and m.get("calls") and not m.get("raw"):
            used = ", ".join(f"{c['name']}({json.dumps(c['args'])})" for c in m["calls"])
            out.append({"role": "assistant", "text": (m["text"] + f"\n[Used tools: {used}]").strip()})
            results = {"role": "user", "text": ""}  # collects the results that follow
            out.append(results)
        elif m["role"] == "tool" and results is not None:
            results["text"] += f"[Result of {m['name']}: {json.dumps(m['result'])}]\n"
        else:
            results = None
            out.append(m)
    merged = []
    for m in out:
        if m["role"] == "user" and not m["text"].strip():
            continue
        if m["role"] == "user" and merged and merged[-1]["role"] == "user":
            merged[-1] = {"role": "user", "text": merged[-1]["text"] + "\n" + m["text"]}
        else:
            merged.append(m)
    return merged


def to_contents(history: list[dict]) -> list[types.Content]:
    """Our neutral history -> Gemini messages."""
    out, tool_parts = [], []

    def flush():
        if tool_parts:
            out.append(types.Content(role="user", parts=list(tool_parts)))
            tool_parts.clear()

    for m in _flatten_foreign_tool_use(history):
        if m["role"] == "tool":
            tool_parts.append(types.Part.from_function_response(name=m["name"], response=m["result"]))
            continue
        flush()
        if m["role"] == "user":
            out.append(types.Content(role="user", parts=[types.Part(text=m["text"])]))
        elif m.get("raw"):
            out.append(types.Content.model_validate(m["raw"]))  # includes Gemini's thought signatures
        else:
            out.append(types.Content(role="model", parts=[types.Part(text=m["text"] or "(no text)")]))
    flush()
    return out


class GeminiLLM:
    name = "gemini"

    def __init__(self, api_key: str, models, client=None, retries: int = 4, sleep=time.sleep):
        # timeout is in milliseconds: a stuck request must not hang the customer
        self.client = client or genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))
        self.models = [models] if isinstance(models, str) else list(models)
        self.retries, self.sleep = retries, sleep

    def stream(self, system: str, history: list[dict], tools: list[dict]):
        config = types.GenerateContentConfig(
            system_instruction=system, temperature=0.2,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t["name"], description=t["description"],
                                          parameters_json_schema=t["parameters"]) for t in tools])],
            # We run the tools ourselves so every call can be checked and shown.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        contents = to_contents(history)
        last_error = None
        for model in self.models:  # a busy model is skipped for the next one
            for attempt in range(self.retries):
                parts, started = [], False
                try:
                    for chunk in self.client.models.generate_content_stream(
                            model=model, contents=contents, config=config):
                        for part in (chunk.candidates[0].content.parts or []) if chunk.candidates else []:
                            started = True
                            parts.append(part)
                            if part.function_call:
                                call = part.function_call
                                yield Event("call", name=call.name, args=dict(call.args or {}),
                                            call_id=call.id or uuid.uuid4().hex[:12])
                            elif part.text and not part.thought:
                                yield Event("text", text=part.text)
                    raw = types.Content(role="model", parts=parts).model_dump(mode="json", exclude_none=True)
                    yield Event("raw", raw=raw if parts else None)
                    return
                except errors.APIError as error:
                    last_error = error
                    log.warning("Gemini %s attempt %d: %s %s", model, attempt + 1, error.code, error.message)
                    if started:  # text was already shown: a retry would repeat it
                        raise LLMUnavailable(f"Gemini failed mid-answer: {error.code}") from error
                    if error.code not in RETRYABLE:
                        break  # a bad key or unknown model: retrying cannot help
                    delay = wait_before_retry(error.code, error.message or "", attempt)
                    if delay is None:
                        break  # quota resets too far away: try the next model
                    if attempt < self.retries - 1:
                        self.sleep(delay)
                except Exception as error:  # timeout or network trouble, not an API reply
                    last_error = errors.APIError(503, {"error": {"message": type(error).__name__}})
                    log.warning("Gemini %s network error: %s", model, type(error).__name__)
                    if started:
                        raise LLMUnavailable("Gemini failed mid-answer") from error
                    break
        detail = f"{last_error.code} {last_error.message}" if last_error else "no model configured"
        raise LLMUnavailable(f"Gemini unavailable: {detail}")


# ---------- OpenAI-compatible providers (Groq, OpenRouter, ...) ----------

def to_openai_messages(system: str, history: list[dict]) -> list[dict]:
    """Our neutral history -> chat-completions messages. Tool calls need ids that link a call
    to its result; history from another provider may lack them, so we make them up in order."""
    messages, waiting = [{"role": "system", "content": system}], []
    for m in history:
        if m["role"] == "user":
            messages.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            entry = {"role": "assistant", "content": m["text"] or None}
            calls = m.get("calls") or []
            if calls:
                waiting = []
                entry["tool_calls"] = []
                for c in calls:
                    call_id = c.get("id") or "call_" + uuid.uuid4().hex[:10]
                    waiting.append((call_id, c["name"]))
                    entry["tool_calls"].append({"id": call_id, "type": "function", "function": {
                        "name": c["name"], "arguments": json.dumps(c["args"])}})
            messages.append(entry)
        else:  # tool result
            match = next((w for w in waiting if w[0] == m.get("call_id")), None) \
                or next((w for w in waiting if w[1] == m["name"]), None)
            call_id = match[0] if match else "call_" + uuid.uuid4().hex[:10]
            if match:
                waiting.remove(match)
            messages.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(m["result"], separators=(",", ":"))})
    return messages


class OpenAICompatLLM:
    def __init__(self, name: str, api_key: str, base_url: str, models, client=None, retries: int = 3,
                 sleep=time.sleep, reasoning_effort: str | None = None):
        self.name = name
        self.client = client or openai.OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=60)
        self.models = [models] if isinstance(models, str) else list(models)
        self.retries, self.sleep, self.reasoning_effort = retries, sleep, reasoning_effort

    def stream(self, system: str, history: list[dict], tools: list[dict]):
        kwargs = dict(
            messages=to_openai_messages(system, history), temperature=0.2, stream=True,
            tools=[{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                      "parameters": t["parameters"]}} for t in tools])
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        last = None
        for model in self.models:
            for attempt in range(self.retries):
                started, slots = False, {}
                try:
                    for chunk in self.client.chat.completions.create(model=model, **kwargs):
                        if not chunk.choices:
                            continue
                        delta = chunk.choices[0].delta
                        if delta.content:
                            started = True
                            yield Event("text", text=delta.content)
                        for piece in delta.tool_calls or []:
                            started = True
                            slot = slots.setdefault(piece.index, {"id": "", "name": "", "args": ""})
                            slot["id"] = piece.id or slot["id"]
                            if piece.function:
                                slot["name"] = piece.function.name or slot["name"]
                                slot["args"] += piece.function.arguments or ""
                    for index in sorted(slots):
                        slot = slots[index]
                        try:
                            args = json.loads(slot["args"]) if slot["args"].strip() else {}
                        except json.JSONDecodeError:
                            args = {}  # the tool will report the missing arguments back to the AI
                        yield Event("call", name=slot["name"], args=args,
                                    call_id=slot["id"] or "call_" + uuid.uuid4().hex[:10])
                    yield Event("raw", raw=None)
                    return
                except (openai.APIStatusError, openai.APIConnectionError, openai.APITimeoutError) as error:
                    code = getattr(error, "status_code", None) or 503  # no status = network trouble
                    message = getattr(error, "message", str(error))
                    last = f"{code} {message}"
                    log.warning("%s %s attempt %d: %s", self.name, model, attempt + 1, last)
                    if started:
                        raise LLMUnavailable(f"{self.name} failed mid-answer: {code}") from error
                    if code not in RETRYABLE:
                        break
                    headers = getattr(getattr(error, "response", None), "headers", {}) or {}
                    delay = wait_before_retry(code, message, attempt, headers.get("retry-after"))
                    if delay is None:
                        break
                    if attempt < self.retries - 1:
                        self.sleep(delay)
        raise LLMUnavailable(f"{self.name} unavailable: {last or 'no model configured'}")


# ---------- choosing providers ----------

class ChainLLM:
    """Try providers in order. A fallback happens only if nothing was shown yet."""

    def __init__(self, providers: list):
        self.providers = providers

    def stream(self, system, history, tools):
        reasons = []
        for provider in self.providers:
            yielded = False
            try:
                for event in provider.stream(system, history, tools):
                    yielded = True
                    yield event
                return
            except LLMUnavailable as error:
                if yielded:
                    raise
                reasons.append(str(error))
                log.warning("falling back from %s: %s", provider.name, error)
        raise LLMUnavailable("; ".join(reasons) or "no AI provider configured")


def _models(var: str, default: str, fallback_var: str) -> list[str]:
    first = os.environ.get(var, default)
    backups = [m.strip() for m in os.environ.get(fallback_var, "").split(",") if m.strip()]
    return [first] + [m for m in backups if m != first]


def models_from_env() -> list[str]:
    return _models("GEMINI_MODEL", "gemini-flash-latest", "GEMINI_FALLBACK_MODELS")


def build_llm():
    """Providers named in LLM_PROVIDERS (default 'groq,gemini', in that order of preference) that have a key."""
    env = os.environ.get
    providers = []
    for name in [p.strip() for p in env("LLM_PROVIDERS", "groq,gemini").split(",") if p.strip()]:
        if name == "gemini" and env("GEMINI_API_KEY"):
            providers.append(GeminiLLM(env("GEMINI_API_KEY"), models_from_env()))
        elif name == "groq" and env("GROQ_API_KEY"):
            providers.append(OpenAICompatLLM(
                "groq", env("GROQ_API_KEY"), "https://api.groq.com/openai/v1",
                _models("GROQ_MODEL", "openai/gpt-oss-120b", "GROQ_FALLBACK_MODELS"),
                reasoning_effort=env("GROQ_REASONING_EFFORT", "low") or None))
        elif name == "openrouter" and env("OPENROUTER_API_KEY") and env("OPENROUTER_MODEL"):
            providers.append(OpenAICompatLLM(
                "openrouter", env("OPENROUTER_API_KEY"), "https://openrouter.ai/api/v1",
                _models("OPENROUTER_MODEL", "", "OPENROUTER_FALLBACK_MODELS")))
    if not providers:
        return None
    return providers[0] if len(providers) == 1 else ChainLLM(providers)
