from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.accounts import city_centre
from app.accounts import router as accounts_router
from app.api import router
from app.auth import create_token
from app.db import Base, engine
from app.errors import ServiceError
from app.mcp_server import build_app
from app.models import Cart, User
from app.profile import ProfileIn

Base.metadata.create_all(engine)  # creates only the tables that are missing
wrapped_mcp, inner_mcp = build_app()


@asynccontextmanager
async def lifespan(app):
    # The MCP session manager needs its own startup/shutdown, which a mounted app does not get.
    async with inner_mcp.router.lifespan_context(inner_mcp):
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
# Lets the web app (another domain) call this API. Safe with "*": we use bearer tokens, not cookies.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(accounts_router)


@app.exception_handler(ServiceError)
def service_error(request: Request, error: ServiceError):
    return JSONResponse(error.as_dict(), status_code=error.status)

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/eval/token")
def eval_token(profile: ProfileIn):
    with Session(engine) as session, session.begin():
        # A new user has no address, so place them at the centre of their city.
        city, lat, lng = city_centre(session, profile.city)
        user = User(diet=profile.diet, allergens=profile.allergens, city=city,
                    lat=lat, lng=lng, address=f"{city} city centre", budget=profile.budget)
        session.add(user)
        session.flush()  # gives the user an id
        session.add(Cart(user_id=user.id, extra_allergens=[]))
        return {"token": create_token(session, user)}


# Last on purpose: only requests no REST route matched reach it. It answers /mcp only.
app.mount("/", wrapped_mcp)
