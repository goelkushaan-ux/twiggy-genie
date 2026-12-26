from fastapi.testclient import TestClient

from app import api
from app.main import app

client = TestClient(app)


def test_stream_sends_own_orders_and_needs_a_token(monkeypatch):
    monkeypatch.setattr(api, "STREAM_SECONDS", 0)
    token = client.post("/api/eval/token", json={
        "diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 2000}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]})

    body = client.get("/api/orders/stream", headers=headers).text
    assert body.startswith("data: ") and '"status": "PLACED"' in body
    assert client.get("/api/orders/stream", headers={"Authorization": "Bearer wrong"}).status_code == 401
