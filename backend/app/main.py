from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import router
from app.auth import create_token
from app.db import Base, engine
from app.errors import ServiceError
from app.mcp_server import build_app
from app.models import Cart, Restaurant, User
from app.services.policy import normalise_allergens

Base.metadata.create_all(engine)  # creates only the tables that are missing
wrapped_mcp, inner_mcp = build_app()


@asynccontextmanager
async def lifespan(app):
    # The MCP session manager needs its own startup/shutdown, which a mounted app does not get.
    async with inner_mcp.router.lifespan_context(inner_mcp):
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(ServiceError)
def service_error(request: Request, error: ServiceError):
    return JSONResponse(error.as_dict(), status_code=error.status)

class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = Field(gt=0)

    @field_validator("allergens")
    @classmethod
    def normalise(cls, values):
        return normalise_allergens(values)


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
        session.add(Cart(user_id=user.id, extra_allergens=[]))
        return {"token": create_token(session, user)}


# Last on purpose: only requests no REST route matched reach it. It answers /mcp only.
app.mount("/", wrapped_mcp)
