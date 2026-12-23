"""Needs the seeded database. Creates test users."""
from itertools import product

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"]


def auth(diet="nonveg", allergens=[], city="Pune"):
    body = {"diet": diet, "allergens": allergens, "city": city, "budget": 500}
    return {"Authorization": "Bearer " + client.post("/api/eval/token", json=body).json()["token"]}


def search(headers, **params):
    return client.get("/api/restaurants", headers=headers, params=params).json()


def test_results_never_break_diet_or_allergy():
    for diet, city in product(["veg", "jain", "eggetarian"], CITIES):
        results = search(auth(diet, ["peanut", "dairy"], city))
        for dish in (d for r in results for d in r["dishes"]):
            assert not {"peanut", "dairy"} & set(dish["allergens"])
            assert dish["veg_type"] in ({"veg", "egg"} if diet == "eggetarian" else {"veg"})


def test_filters_and_hidden_fields():
    results = search(auth(), max_price=300, max_eta=30, min_spice=4)
    assert results
    for r in results:
        assert r["is_open"] and "description" not in r
        for d in r["dishes"]:
            assert d["price"] <= 300 and d["eta_minutes"] <= 30 and d["spice_level"] >= 4


def test_request_can_only_add_restrictions():
    results = search(auth(allergens=["peanut"]), exclude_allergens="gluten")
    found = {a for r in results for d in r["dishes"] for a in d["allergens"]}
    assert not {"peanut", "gluten"} & found


def test_token_and_city_are_enforced():
    assert client.get("/api/restaurants").status_code in (401, 403)
    assert client.get("/api/restaurants", headers={"Authorization": "Bearer x"}).status_code == 401
    other_city = search(auth(city="Delhi"))[0]["restaurant_id"]
    assert client.get(f"/api/restaurants/{other_city}/menu", headers=auth()).status_code == 404


def test_query_matches_dish_cuisine_or_restaurant_names_not_adjectives():
    h = auth()
    assert search(h, query="spicy") == []  # an adjective is not a name: the AI must use min_spice
    chinese = search(h, query="chinese")
    assert chinese and all(r["cuisine"] == "Chinese" for r in chinese)
    dish = chinese[0]["dishes"][0]["name"].split()[0]
    assert search(h, query=dish.lower())


def test_meal_words_are_not_treated_as_dish_names():
    h = auth()
    assert search(h, query="dinner") == search(h) != []
    assert search(h, query="jain lunch") == search(h)
