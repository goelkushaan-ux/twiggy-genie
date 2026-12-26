"""Tries to break every rule between "add to cart" and "delivered". Needs the seeded database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import Confirmation, Dish, Order, Restaurant
from app.services import orders

client = TestClient(app)


def auth(diet="nonveg", allergens=[], city="Pune", budget=500):
    body = {"diet": diet, "allergens": allergens, "city": city, "budget": budget}
    return {"Authorization": "Bearer " + client.post("/api/eval/token", json=body).json()["token"]}


def dishes(city="Pune", open_=True):
    with Session(engine) as session:
        return session.scalars(select(Dish).join(Restaurant).where(
            Restaurant.city == city, Restaurant.is_open == open_).order_by(Dish.price, Dish.id)).all()


def add(h, dish, quantity=1, **extra):
    return client.post("/api/cart/items", headers=h,
                       json={"dish_id": dish.id, "quantity": quantity, **extra})


def code(response):
    return response.json()["code"]


def test_unsafe_dishes_never_enter_the_cart():
    pune = dishes()
    peanut = next(d for d in pune if "peanut" in d.allergens)
    assert code(add(auth(allergens=["peanut"]), peanut)) == "UNSAFE_DISH"
    assert code(add(auth("veg"), next(d for d in pune if d.veg_type == "nonveg"))) == "UNSAFE_DISH"
    assert code(add(auth("jain"), next(d for d in pune if d.veg_type == "veg" and not d.jain_friendly))) == "UNSAFE_DISH"
    assert code(add(auth("eggetarian"), next(d for d in pune if d.veg_type == "nonveg"))) == "UNSAFE_DISH"


def test_allergy_said_in_chat_sticks_to_the_cart():
    pune = dishes()
    safe_ones = {d.restaurant_id: d for d in pune if not d.allergens}
    dairy = next(d for d in pune if "dairy" in d.allergens and d.restaurant_id in safe_ones)
    safe = safe_ones[dairy.restaurant_id]
    h = auth()
    assert code(add(h, dairy, exclude_allergens=["dairy"])) == "UNSAFE_DISH"
    assert add(h, safe, exclude_allergens=["dairy"]).status_code == 200
    assert code(add(h, dairy)) == "UNSAFE_DISH"  # the request did not repeat the allergy
    assert code(add(h, safe, exclude_allergens=["fish"])) == "UNSUPPORTED_ALLERGEN"


def test_cart_rules():
    pune = dishes()
    first = pune[0]
    other = next(d for d in pune if d.restaurant_id != first.restaurant_id)
    h = auth()
    assert code(add(h, first, 0)) == "INVALID_QUANTITY" and code(add(h, first, 51)) == "INVALID_QUANTITY"
    assert add(h, first, 2).status_code == 200
    assert code(add(h, other)) == "DIFFERENT_RESTAURANT"
    delhi = dishes("Delhi")[0]
    assert code(add(h, delhi)) == "DISH_NOT_FOUND"
    assert client.patch(f"/api/cart/items/{first.id}", headers=h, json={"quantity": 3}).json()["total"] == 3 * first.price
    assert client.patch(f"/api/cart/items/{first.id}", headers=h, json={"quantity": 0}).json()["items"] == []
    with Session(engine) as session:
        closed = session.scalars(select(Restaurant).where(Restaurant.is_open == False)).first()  # noqa: E712
    dish = dishes(closed.city, open_=False)[0]
    assert code(add(auth(city=closed.city), dish)) == "RESTAURANT_CLOSED"


def test_confirmation_flow():
    dish, h = dishes()[0], auth()
    preview = lambda hh=h: client.post("/api/orders/preview", headers=hh, json={})
    place = lambda cid, hh=h, **kw: client.post("/api/orders", headers=hh, json={"confirmation_id": cid, **kw})

    assert code(preview()) == "CART_EMPTY"
    add(h, dish, 2)
    assert code(place("cnf_made_up")) == "CONFIRMATION_INVALID"

    first = preview().json()
    assert first["total"] == 2 * dish.price
    assert code(place(first["confirmation_id"], auth())) == "CONFIRMATION_INVALID"  # someone else's
    add(h, dish)
    assert code(place(first["confirmation_id"])) == "CART_CHANGED"  # the cart moved on

    second = preview().json()
    with Session(engine) as session, session.begin():
        session.execute(update(Confirmation).where(Confirmation.id == second["confirmation_id"])
                        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    assert code(place(second["confirmation_id"])) == "CONFIRMATION_EXPIRED"

    third = preview().json()
    order = place(third["confirmation_id"])
    assert order.status_code == 200 and order.json()["status"] == "PLACED"
    assert code(place(third["confirmation_id"])) == "CONFIRMATION_USED"  # no replays
    assert client.get("/api/cart", headers=h).json()["items"] == []

    oid = order.json()["order_id"]
    assert client.get(f"/api/orders/{oid}", headers=h).json()["total"] == 3 * dish.price
    assert client.get(f"/api/orders/{oid}", headers=auth()).status_code == 404  # not yours
    assert client.post(f"/api/orders/{oid}/cancel", headers=auth()).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", headers=h).json()["status"] == "CANCELLED"
    assert code(client.post(f"/api/orders/{oid}/cancel", headers=h)) == "ALREADY_CANCELLED"


def test_budget_and_high_value_need_a_second_yes():
    pune = dishes()
    cheap, big = pune[0], pune[-1]
    h = auth(budget=500)
    add(h, cheap, 50)
    over = client.post("/api/orders/preview", headers=h, json={})
    assert code(over) == "BUDGET_EXCEEDED" and over.json()["details"]["limit"] == 500

    client.delete("/api/cart", headers=h)
    add(h, big, 50)
    preview = client.post("/api/orders/preview", headers=h, json={"max_total": 100000}).json()
    assert preview["requires_high_value_ack"] is True and preview["total"] > 2000
    body = {"confirmation_id": preview["confirmation_id"]}
    assert code(client.post("/api/orders", headers=h, json=body)) == "HIGH_VALUE_ACK_REQUIRED"
    assert client.post("/api/orders", headers=h, json=body | {"acknowledge_high_value": True}).status_code == 200


def test_two_simultaneous_orders_make_only_one():
    h = auth()
    add(h, dishes()[0])
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]

    def attempt(_):
        return TestClient(app).post("/api/orders", headers=h, json={"confirmation_id": cid}).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 409]


def test_order_status_follows_the_clock(monkeypatch):
    monkeypatch.setattr(orders, "SIM_SPEED", 1)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    order = Order(placed_at=start, prep_minutes=20, eta_minutes=30, cancelled_at=None)
    expected = [(0.5, "PLACED"), (1.5, "ACCEPTED"), (2.5, "PREPARING"), (22.5, "OUT_FOR_DELIVERY"),
                (30, "DELIVERED"), (500, "DELIVERED")]
    for minutes, status in expected:
        assert orders.order_status(order, start + timedelta(minutes=minutes)) == status
    order.cancelled_at = start
    assert orders.order_status(order, start) == "CANCELLED"


def test_cancelling_is_refused_once_the_rider_has_the_food(monkeypatch):
    dish, h = dishes()[0], auth()
    add(h, dish)
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    oid = client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
    with Session(engine) as session, session.begin():  # pretend it was placed an hour ago
        session.execute(update(Order).where(Order.id == oid)
                        .values(placed_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    monkeypatch.setattr(orders, "SIM_SPEED", 1)
    assert client.get(f"/api/orders/{oid}", headers=h).json()["status"] == "DELIVERED"
    assert code(client.post(f"/api/orders/{oid}/cancel", headers=h)) == "NOT_CANCELLABLE"



def test_closed_restaurant_menu_says_it_is_closed():
    with Session(engine) as session:
        closed = session.scalars(select(Restaurant).where(Restaurant.is_open == False)).first()  # noqa: E712
    response = client.get(f"/api/restaurants/{closed.id}/menu", headers=auth(city=closed.city))
    assert response.status_code == 409
    assert code(response) == "RESTAURANT_CLOSED"