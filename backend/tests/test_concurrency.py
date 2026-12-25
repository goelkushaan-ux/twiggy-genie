"""Requests that arrive at the same moment for one user."""
import threading

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def ready_to_order():
    token = client.post("/api/eval/token", json={
        "diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 2000}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    return headers, preview["confirmation_id"]


def at_the_same_time(headers, *requests):
    barrier = threading.Barrier(len(requests))
    codes = [None] * len(requests)

    def send(i, url, body):
        barrier.wait()
        codes[i] = client.post(url, headers=headers, json=body).status_code

    threads = [threading.Thread(target=send, args=(i, *r)) for i, r in enumerate(requests)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return codes


def test_preview_and_place_together_never_deadlock():
    for _ in range(10):
        headers, confirmation_id = ready_to_order()
        codes = at_the_same_time(
            headers,
            ("/api/orders", {"confirmation_id": confirmation_id}),
            ("/api/orders/preview", {}))
        assert 500 not in codes, codes


def test_two_place_requests_make_one_order():
    for _ in range(5):
        headers, confirmation_id = ready_to_order()
        body = {"confirmation_id": confirmation_id}
        at_the_same_time(headers, ("/api/orders", body), ("/api/orders", body))
        assert len(client.get("/api/orders", headers=headers).json()) == 1
