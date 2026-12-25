"""Talks to the real server over HTTP with the official MCP client, like Claude or Cursor would."""
import asyncio
import socket
import threading
import time

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import Dish, Restaurant

EIGHT = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "list_orders",
}


@pytest.fixture(scope="module")
def base():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="error"
        )
    )

    threading.Thread(target=server.run, daemon=True).start()

    while not server.started:
        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}"

    server.should_exit = True


def token(base, diet="nonveg", allergens=(), city="Pune", budget=500):
    body = {
        "diet": diet,
        "allergens": list(allergens),
        "city": city,
        "budget": budget
    }
    return httpx2.post(
        base + "/api/eval/token",
        json=body,
        timeout=60
    ).json()["token"]


def call(base, tok, name, **args):
    async def go():
        client = httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + tok},
            timeout=60
        )
        async with Client(
            streamable_http_client(
                base + "/mcp",
                http_client=client
            )
        ) as c:
            return await c.call_tool(name, args)

    return asyncio.run(go())


def ok(result):
    assert not result.is_error, result.content[0].text
    return result.structured_content


def error_code(result):
    assert result.is_error
    return result.content[0].text.split(": ")[1]


def pune_dish(**wanted):
    with Session(engine) as session:
        dishes = session.scalars(
            select(Dish)
            .join(Restaurant)
            .where(
                Restaurant.city == "Pune",
                Restaurant.is_open
            )
            .order_by(Dish.price, Dish.id)
        ).all()

    return next(
        d for d in dishes
        if all(wanted[k](getattr(d, k)) for k in wanted)
    )


def test_auth_is_required(base):
    assert httpx2.post(
        base + "/mcp",
        json={},
        timeout=60
    ).status_code == 401

    assert httpx2.post(
        base + "/mcp",
        json={},
        headers={"Authorization": "Bearer nope"},
        timeout=60
    ).status_code == 401

    assert httpx2.get(
        base + "/nothing",
        timeout=60
    ).status_code == 404


def test_tools_and_schemas(base):
    async def go():
        client = httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + token(base)},
            timeout=60
        )
        async with Client(
            streamable_http_client(
                base + "/mcp",
                http_client=client
            )
        ) as c:
            return (await c.list_tools()).tools

    tools = {
        t.name: t
        for t in asyncio.run(go())
    }

    assert EIGHT <= set(tools)

    for name in EIGHT:
        assert tools[name].input_schema["type"] == "object", name
        assert tools[name].output_schema, name

    assert "confirmation_id" in (
        tools["place_order"].input_schema["properties"]
    )


def test_two_users_never_see_each_other(base):
    dish = pune_dish(price=lambda p: True)

    alice = token(base)
    bob = token(base, allergens=["peanut"])

    ok(call(
        base,
        alice,
        "add_to_cart",
        dish_id=dish.id,
        quantity=2
    ))

    assert ok(
        call(base, bob, "view_cart")
    )["items"] == []

    assert ok(
        call(base, alice, "view_cart")
    )["total"] == 2 * dish.price

    assert ok(
        call(base, bob, "view_cart")
    )["excluded_allergens"] == ["peanut"]



def test_full_order_through_mcp(base):
    dish = pune_dish(price=lambda p: True)
    tok = token(base)

    # Fake confirmation must be rejected.
    assert error_code(
        call(
            base,
            tok,
            "place_order",
            confirmation_id="cnf_fake"
        )
    ) == "CONFIRMATION_INVALID"

    # Add item and preview.
    ok(call(
        base,
        tok,
        "add_to_cart",
        dish_id=dish.id
    ))

    preview = ok(
        call(base, tok, "preview_order")
    )

    # Place order with genuine confirmation.
    order = ok(
        call(
            base,
            tok,
            "place_order",
            confirmation_id=preview["confirmation_id"]
        )
    )

    assert order["status"] == "PLACED"
    assert order["total"] == dish.price

    # Confirmation cannot be reused.
    assert error_code(
        call(
            base,
            tok,
            "place_order",
            confirmation_id=preview["confirmation_id"]
        )
    ) == "CONFIRMATION_USED"

    # Customer can track their own order.
    assert ok(
        call(
            base,
            tok,
            "track_order",
            order_id=order["order_id"]
        )
    )["order_id"] == order["order_id"]

    # Another customer cannot track this order.
    other_user_token = token(base)

    assert error_code(
        call(
            base,
            other_user_token,
            "track_order",
            order_id=order["order_id"]
        )
    ) == "ORDER_NOT_FOUND"

    # Customer can cancel their order.
    cancelled = ok(
        call(
            base,
            tok,
            "cancel_order",
            order_id=order["order_id"]
        )
    )

    assert cancelled["status"] == "CANCELLED"

    # Order history reflects the updated status.
    history = ok(
        call(base, tok, "list_orders")
    )

    assert any(
        o["order_id"] == order["order_id"]
        for o in history["result"]
    )

    other_user_token = token(base)
    # Another customer cannot see this order in their history.
    other_history = ok(
        call(base, other_user_token, "list_orders")
    )

    assert all(
        o["order_id"] != order["order_id"]
        for o in other_history["result"]
    )

    assert other_history["result"] == []


def test_safety_rules_hold_over_mcp(base):
    peanut = pune_dish(
        allergens=lambda a: "peanut" in a
    )

    assert error_code(
        call(
            base,
            token(base, allergens=["peanut"]),
            "add_to_cart",
            dish_id=peanut.id
        )
    ) == "UNSAFE_DISH"

    meat = pune_dish(
        veg_type=lambda v: v == "nonveg"
    )

    assert error_code(
        call(
            base,
            token(base, "veg"),
            "add_to_cart",
            dish_id=meat.id
        )
    ) == "UNSAFE_DISH"

    found = ok(
        call(
            base,
            token(base, "jain", ["peanut"]),
            "search_restaurants"
        )
    )["restaurants"]

    for dish in (
        d
        for r in found
        for d in r["dishes"]
    ):
        assert "peanut" not in dish["allergens"]
        assert dish["veg_type"] == "veg"