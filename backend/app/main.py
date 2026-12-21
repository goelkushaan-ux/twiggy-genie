from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import create_token
from app.db import Base, engine
from app.models import Restaurant, User

Base.metadata.create_all(engine)  # creates only the tables that are missing
app = FastAPI(title="Twiggy Genie")

ALLERGENS = {"peanut", "dairy", "gluten", "soy", "tree_nut", "egg", "shellfish"}
ALIASES = {"peanuts": ["peanut"], "nuts": ["peanut", "tree_nut"], "tree_nuts": ["tree_nut"],
           "milk": ["dairy"], "eggs": ["egg"]}


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = Field(gt=0)

    @field_validator("allergens")
    @classmethod
    def normalise(cls, values):
        result = set()
        for value in values:
            key = value.strip().lower().replace(" ", "_")
            for name in ALIASES.get(key, [key]):
                # Fail closed: never accept an allergy that we cannot check.
                if name not in ALLERGENS:
                    raise ValueError(f"unsupported allergen: {value}")
                result.add(name)
        return sorted(result)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    with Session(engine) as session, session.begin():
        # A new user has no address, so place them at the centre of their city.
        city, lat, lng = session.execute(
            select(func.min(Restaurant.city), func.avg(Restaurant.lat), func.avg(Restaurant.lng))
            .where(func.lower(Restaurant.city) == profile.city.strip().lower())
        ).one()
        if city is None:
            raise HTTPException(422, f"unsupported city: {profile.city}")
        user = User(diet=profile.diet, allergens=profile.allergens, city=city,
                    lat=lat, lng=lng, address=f"{city} city centre", budget=profile.budget)
        session.add(user)
        session.flush()  # gives the user an id
        return {"token": create_token(session, user)}
