from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def customer():
    token = client.post("/api/eval/token", json={
        "diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 2000}).json()["token"]
    return token, {"Authorization": f"Bearer {token}"}


def order(headers, quantity):
    client.delete("/api/cart", headers=headers)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": quantity})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    assert client.post("/api/orders", headers=headers,
                       json={"confirmation_id": preview["confirmation_id"]}).status_code < 300


def usual(token, name=""):
    from sqlalchemy.orm import Session

    from app.auth import user_for_token
    from app.db import engine
    from app.services.usual import usual_order
    with Session(engine) as session:
        return usual_order(session, user_for_token(session, token), name)


def test_usual_is_the_most_repeated_order_and_is_private():
    token, headers = customer()
    for quantity in (2, 2, 1):
        order(headers, quantity)
    result = usual(token)
    assert result["times_ordered"] == 2 and result["dishes"][0]["quantity"] == 2
    assert usual(token, "no such place")["found"] is False
    assert usual(customer()[0])["found"] is False  # another customer sees nothing
