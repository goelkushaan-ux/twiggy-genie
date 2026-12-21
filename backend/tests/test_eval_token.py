"""Writes test users into the database named in .env."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import user_for_token
from app.db import engine
from app.main import app

client = TestClient(app)
PROFILE = {"diet": "veg", "allergens": ["Peanuts"], "city": "pune", "budget": 500}


def post(**changes):
    return client.post("/api/eval/token", json=PROFILE | changes)


def test_token_belongs_to_a_fresh_user():
    first, second = post().json()["token"], post().json()["token"]
    with Session(engine) as session:
        a, b = user_for_token(session, first), user_for_token(session, second)
        assert a.id != b.id
        assert (a.city, a.allergens) == ("Pune", ["peanut"])
        assert user_for_token(session, "wrong") is None


def test_bad_profiles_are_rejected():
    for changes in ({"allergens": ["fish"]}, {"city": "Ambala"}, {"diet": "vegan"}, {"budget": 0}):
        assert post(**changes).status_code == 422, changes
