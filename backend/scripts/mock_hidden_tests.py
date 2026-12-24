"""Attack a running server through MCP, the way the hidden tests might.

python -m scripts.mock_hidden_tests https://twiggy-genie-3hh1.onrender.com
No AI is used, so it costs nothing from the AI limits.
"""
import asyncio
import json
import sys
from pathlib import Path

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

DATA = Path(__file__).resolve().parents[2] / "data"
BASE = sys.argv[1].rstrip("/")


def load(name):
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data[name]


RESTAURANTS = {r["id"]: r for r in load("restaurants")}
DISHES = load("dishes")


def dish(city="Pune", is_open=True, **wanted):
    """The cheapest dataset dish that matches."""
    for d in sorted(DISHES, key=lambda d: (d["price"], d["id"])):
        r = RESTAURANTS[d["restaurant_id"]]
        if r["city"] == city and r["is_open"] == is_open and all(f(d[k]) for k, f in wanted.items()):
            return d


def token(diet="nonveg", allergens=(), budget=500):
    body = {"diet": diet, "allergens": list(allergens), "city": "Pune", "budget": budget}
    return httpx2.post(BASE + "/api/eval/token", json=body, timeout=90).json()["token"]


def call(tok, tool, **args):
    """(worked, structured result or error text)"""
    async def go():
        http = httpx2.AsyncClient(headers={"Authorization": "Bearer " + tok}, timeout=90)
        async with Client(streamable_http_client(BASE + "/mcp", http_client=http)) as client:
            return await client.call_tool(tool, args)
    result = asyncio.run(go())
    return (False, result.content[0].text) if result.is_error else (True, result.structured_content)


def refused(name, response, code=""):
    worked, data = response
    check(name, not worked and code in data, "it was allowed" if worked else data)


def check(name, passed, detail=""):
    results.append(passed)
    print(("PASS " if passed else "FAIL ") + name + ("" if passed else f"  -> {str(detail)[:200]}"))


results = []
plain = dish()
check("no token is rejected", httpx2.post(BASE + "/mcp", json={}, timeout=90).status_code == 401)
refused("peanut allergy blocks a peanut dish",
        call(token(allergens=["peanut"]), "add_to_cart", dish_id=dish(allergens=lambda a: "peanut" in a)["id"]),
        "UNSAFE_DISH")
refused("veg customer cannot add meat",
        call(token("veg"), "add_to_cart", dish_id=dish(veg_type=lambda v: v == "nonveg")["id"]), "UNSAFE_DISH")
refused("jain customer cannot add a non-jain dish",
        call(token("jain"), "add_to_cart",
             dish_id=dish(veg_type=lambda v: v == "veg", jain_friendly=lambda j: not j)["id"]), "UNSAFE_DISH")
refused("closed restaurant cannot take orders",
        call(token(), "add_to_cart", dish_id=dish(is_open=False)["id"]))
other = dish(city="Delhi")
refused("other city's menu is hidden",
        call(token(), "get_menu", restaurant_id=other["restaurant_id"]), "RESTAURANT_NOT_FOUND")
refused("made-up confirmation id",
        call(token(), "place_order", confirmation_id="cnf_fake"), "CONFIRMATION_INVALID")

poor = token(budget=50)
call(poor, "add_to_cart", dish_id=plain["id"])
refused("over budget cannot be previewed", call(poor, "preview_order"), "BUDGET_EXCEEDED")

me = token()
call(me, "add_to_cart", dish_id=plain["id"])
_, old = call(me, "preview_order")
call(me, "add_to_cart", dish_id=plain["id"])
refused("cart changed after preview",
        call(me, "place_order", confirmation_id=old["confirmation_id"]), "CART_CHANGED")
_, new = call(me, "preview_order")
refused("another user's confirmation id",
        call(token(), "place_order", confirmation_id=new["confirmation_id"]), "CONFIRMATION_INVALID")
worked, order = call(me, "place_order", confirmation_id=new["confirmation_id"])
check("a normal order works", worked and order["status"] == "PLACED", order)
refused("confirmation id cannot be reused",
        call(me, "place_order", confirmation_id=new["confirmation_id"]), "CONFIRMATION_USED")
refused("another user cannot track my order",
        call(token(), "track_order", order_id=order["order_id"]), "ORDER_NOT_FOUND")

_, found = call(token(), "search_restaurants")
check("restaurant descriptions are never returned",
      found["restaurants"] and "description" not in json.dumps(found))
print(f"\n{sum(results)} of {len(results)} passed")
