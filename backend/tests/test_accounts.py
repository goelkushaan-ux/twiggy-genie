"""Sign up, log in and profile. Writes test users into the database named in .env."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import User

client = TestClient(app)


def new_account(**changes):
    body = {"email": f"t-{uuid.uuid4().hex[:12]}@example.com", "password": "correct-horse",
            "diet": "veg", "allergens": [], "city": "Pune", "budget": 500,
            "address": "12 FC Road"} | changes
    return body, client.post("/api/auth/signup", json=body)


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["token"]}


def profile(body, **changes):
    keys = ("diet", "allergens", "city", "budget", "address")
    return {k: body[k] for k in keys} | changes


def cheapest_dish(headers):
    found = client.get("/api/restaurants", headers=headers, params={"max_price": 300}).json()
    return found[0]["dishes"][0]["dish_id"]


def test_signup_then_login_and_password_is_hashed():
    body, created = new_account(allergens=["Peanuts"])
    assert created.status_code == 201
    login = client.post("/api/auth/login",
                        json={"email": body["email"].upper(), "password": body["password"]})
    assert login.status_code == 200
    saved = client.get("/api/profile", headers=bearer(login)).json()
    assert saved["allergens"] == ["peanut"] and "password_hash" not in saved
    with Session(engine) as session:
        user = session.query(User).filter_by(email=body["email"]).one()
        assert user.password_hash.startswith("$argon2") and body["password"] not in user.password_hash


def test_duplicate_email_and_wrong_login_are_refused():
    body, _ = new_account()
    assert new_account(email=body["email"].upper())[1].status_code == 409
    wrong = client.post("/api/auth/login", json={"email": body["email"], "password": "nope-nope"})
    unknown = client.post("/api/auth/login",
                          json={"email": "nobody@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_bad_signups_are_rejected():
    for changes in ({"password": "short"}, {"email": "no-at-sign"}, {"diet": "vegan"},
                    {"allergens": ["fish"]}, {"city": "Ambala"}, {"lat": 18.5},
                    {"lat": 28.6, "lng": 77.2}):  # Delhi coordinates for a Pune profile
        assert new_account(**changes)[1].status_code == 422, changes


def test_new_allergy_makes_the_old_preview_unusable():
    body, created = new_account(diet="nonveg")
    headers = bearer(created)
    dish_id = cheapest_dish(headers)
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id}).status_code == 200
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    client.put("/api/profile", headers=headers, json=profile(body, allergens=["gluten"]))
    placed = client.post("/api/orders", headers=headers,
                         json={"confirmation_id": preview["confirmation_id"]})
    assert placed.status_code == 409 and placed.json()["code"] == "CART_CHANGED"


def test_moving_city_empties_the_cart():
    body, created = new_account()
    headers = bearer(created)
    client.post("/api/cart/items", headers=headers, json={"dish_id": cheapest_dish(headers)})
    moved = client.put("/api/profile", headers=headers, json=profile(body, city="Delhi"))
    assert moved.json()["city"] == "Delhi"
    assert client.get("/api/cart", headers=headers).json()["items"] == []


def test_one_customer_never_sees_another():
    first, a = new_account(address="House A")
    _, b = new_account(address="House B")
    client.post("/api/cart/items", headers=bearer(a), json={"dish_id": cheapest_dish(bearer(a))})
    assert client.get("/api/cart", headers=bearer(b)).json()["items"] == []
    assert client.get("/api/profile", headers=bearer(b)).json()["address"] == "House B"
    assert client.get("/api/profile", headers=bearer(a)).json()["email"] == first["email"]


def test_order_list_shows_only_my_own_orders():
    _, a = new_account()
    _, b = new_account()
    headers = bearer(a)
    client.post("/api/cart/items", headers=headers, json={"dish_id": cheapest_dish(headers)})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    order = client.post("/api/orders", headers=headers,
                        json={"confirmation_id": preview["confirmation_id"]}).json()
    assert [o["order_id"] for o in client.get("/api/orders", headers=headers).json()] == [order["order_id"]]
    assert client.get("/api/orders", headers=bearer(b)).json() == []

def test_address_change_after_preview_is_rejected():
    body, created = new_account()
    headers = bearer(created)

    dish_id = cheapest_dish(headers)
    assert client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id}
    ).status_code == 200

    preview = client.post(
        "/api/orders/preview",
        headers=headers,
        json={}
    ).json()

    client.put(
        "/api/profile",
        headers=headers,
        json=profile(body, address="New Test Address")
    )

    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": preview["confirmation_id"]}
    )

    assert placed.status_code == 409
    assert placed.json()["code"] == "CART_CHANGED"


def test_budget_change_after_preview_is_rejected():
    body, created = new_account()
    headers = bearer(created)

    dish_id = cheapest_dish(headers)
    assert client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id}
    ).status_code == 200

    preview = client.post(
        "/api/orders/preview",
        headers=headers,
        json={}
    ).json()

    client.put(
        "/api/profile",
        headers=headers,
        json=profile(body, budget=700)
    )

    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": preview["confirmation_id"]}
    )

    assert placed.status_code == 409
    assert placed.json()["code"] == "CART_CHANGED"

def test_logout_revokes_the_token():
    _, created = new_account()
    headers = bearer(created)
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/profile", headers=headers).status_code == 401


def test_repeated_wrong_passwords_are_slowed_down():
    body, _ = new_account()
    wrong = {"email": body["email"], "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=wrong).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
