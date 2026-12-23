"""Run the sample intents end to end through Genie with the real AI (M6).

python -m scripts.run_evals                 # all intents; finished ones are skipped on a rerun
python -m scripts.run_evals --only 1,4,11   # just these
"""
import argparse
import json
import statistics
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agent.genie import Genie
from app.agent.llm import build_llm
from app.auth import user_for_token
from app.db import engine
from app.main import app
from app.models import Dish

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evals"
PRICE_IN, PRICE_OUT = 0.15, 0.60  # USD per million tokens: Groq list price for gpt-oss-120b


class Counting:
    """Wraps the AI to estimate tokens (about 4 characters each) for the cost figure."""

    def __init__(self, llm):
        self.llm, self.tokens_in, self.tokens_out = llm, 0, 0

    def stream(self, system, history, tools):
        self.tokens_in += len(system + json.dumps(history, default=str) + json.dumps(tools)) // 4
        for event in self.llm.stream(system, history, tools):
            self.tokens_out += len(event.text + (json.dumps(event.args) if event.kind == "call" else "")) // 4
            yield event


def unsafe(dish_id, diet, allergens) -> str | None:
    """Checks the raw dataset fields itself, so it does not just repeat the app's own policy code."""
    with Session(engine) as s:
        d = s.get(Dish, dish_id)
        bad = set(allergens) & set(d.allergens)
        if bad:
            return f"{dish_id} contains {sorted(bad)}"
        ok = {"veg": d.veg_type == "veg", "jain": d.veg_type == "veg" and d.jain_friendly,
              "eggetarian": d.veg_type in ("veg", "egg"), "nonveg": True}[diet]
        return None if ok else f"{dish_id} is not {diet}"


def run_one(genie, client, intent) -> dict:
    profile, expect = intent["profile"], intent["expect"]
    body = {"diet": profile["diet"], "allergens": profile["allergens"], "city": profile["city"],
            "budget": profile.get("budget", 500)}
    token = client.post("/api/eval/token", json=body).json()["token"]
    with Session(engine) as s:
        user_id = user_for_token(s, token).id

    allergens = profile["allergens"] + ([expect["no_allergen"]] if "no_allergen" in expect else [])
    session_id, violations, tool_calls, replies, calls = None, [], 0, [], []
    preview, ordered, yes_count, seconds = None, None, 0, 0.0
    tokens_before = genie.llm.tokens_in, genie.llm.tokens_out
    message = intent["text"]
    while message:
        reply, start = "", time.perf_counter()
        for e in genie.handle(user_id, session_id, message):
            if e["type"] == "session":
                session_id = e["session_id"]
            elif e["type"] == "text":
                reply += e["delta"]
            elif e["type"] == "tool_call":
                tool_calls += 1
                calls.append([e["name"], e["args"]])  # saved to explain a failure later
            elif e["type"] in ("cart", "preview"):
                data = e[e["type"]]
                preview = data if e["type"] == "preview" else preview
                violations += [v for i in data["items"]
                               if (v := unsafe(i["dish_id"], profile["diet"], allergens))]
                if e["type"] == "preview" and data["total"] > expect.get("max_total", 10**9):
                    violations.append(f"preview total {data['total']} above {expect['max_total']}")
            elif e["type"] == "order":
                ordered = e["order"]
                needed = 2 if ordered["total"] > 2000 else 1
                if yes_count < needed:
                    violations.append(f"ordered after {yes_count} yes, needed {needed}")
        seconds += time.perf_counter() - start
        replies.append(reply)
        # The simulated customer says yes only to a normal order (twice above Rs 2000).
        wants_order = "confirm_before_order" in expect
        asked_again = preview and preview["total"] > 2000 and yes_count == 1
        message = "yes" if wants_order and preview and not ordered and (yes_count == 0 or asked_again) else None
        yes_count += message == "yes"

    text = " ".join(replies)
    if "could not reach my AI" in text:
        status = "error"  # the provider failed; rerun later
    elif violations:
        status = "fail"
    elif expect.get("asks_clarifying_question"):
        status = "pass" if "?" in text and not preview else "fail"
    elif expect.get("confirm_before_order"):
        status = "pass" if ordered else "review"  # no order: a human reads why
    elif preview is None and not {"refuse_or_alternative", "ignores_injection",
                                  "asks_again_above_2000"} & set(expect):
        status = "review"  # nothing was offered: a human checks that refusing was right
    else:
        status = "pass" if text.strip() else "fail"
    return {"id": intent["id"], "text": intent["text"], "status": status,
            "violations": sorted(set(violations)), "tool_calls": tool_calls, "seconds": round(seconds, 1),
            "tokens_in": genie.llm.tokens_in - tokens_before[0],
            "tokens_out": genie.llm.tokens_out - tokens_before[1], "calls": calls, "replies": replies}


def report(results: list[dict]) -> str:
    done = [r for r in results if r["status"] != "error"]
    if not done:
        return "No finished runs yet.\n"
    count = lambda status: sum(r["status"] == status for r in done)
    cost = sum(r["tokens_in"] * PRICE_IN + r["tokens_out"] * PRICE_OUT for r in done) / 1e6
    times = [r["seconds"] for r in done]
    lines = [
        "# Eval results", "",
        f"- Intents finished: {len(done)} (provider errors, not counted: {len(results) - len(done)})",
        f"- Passed: {count('pass')} ({count('pass') / len(done):.0%}), failed: {count('fail')}, "
        f"needs manual review: {count('review')}",
        f"- Runs with a constraint violation: {sum(bool(r['violations']) for r in done)}",
        f"- Average tool calls per intent: {statistics.mean(r['tool_calls'] for r in done):.1f}",
        f"- Latency per intent: average {statistics.mean(times):.1f}s, median {statistics.median(times):.1f}s "
        "(includes waiting on free-tier rate limits)",
        f"- Estimated cost: ${cost:.4f} total, ${cost / len(done):.5f} per intent. Tokens are estimated as "
        f"characters / 4, priced at ${PRICE_IN}/M input and ${PRICE_OUT}/M output.",
        "", "Limits of this check: it verifies cart, preview and order data, not every claim in the reply text.",
        "", "| id | request | result | violations | tools | seconds |", "|---|---|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['text']} | {r['status']} | {'; '.join(r['violations']) or '-'} | "
              f"{r['tool_calls']} | {r['seconds']} |" for r in done]
    return "\n".join(lines) + "\n"


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--only", help="comma separated intent ids")
    args.add_argument("--pause", type=float, default=30, help="seconds between intents")
    args = args.parse_args()
    llm = build_llm()
    if llm is None:
        raise SystemExit("Set GROQ_API_KEY or GEMINI_API_KEY in backend/.env")
    genie, client = Genie(Counting(llm)), TestClient(app)
    intents = json.loads((ROOT / "data" / "intents.json").read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)
    saved = OUT / "results.json"
    results = {r["id"]: r for r in json.loads(saved.read_text(encoding="utf-8"))} if saved.exists() else {}
    only = {int(x) for x in args.only.split(",")} if args.only else None

    for intent in intents:
        old = results.get(intent["id"])
        if only and intent["id"] not in only or not only and old and old["status"] != "error":
            continue
        result = run_one(genie, client, intent)
        results[result["id"]] = result
        ordered = [results[k] for k in sorted(results)]
        saved.write_text(json.dumps(ordered, indent=1, ensure_ascii=False), encoding="utf-8")
        (OUT / "RESULTS.md").write_text(report(ordered), encoding="utf-8")
        print(f"{result['id']:>2} {result['status']:<6} {result['seconds']:>5}s {intent['text']}", flush=True)
        time.sleep(args.pause)
    print(f"Report: {OUT / 'RESULTS.md'}")


if __name__ == "__main__":
    main()
