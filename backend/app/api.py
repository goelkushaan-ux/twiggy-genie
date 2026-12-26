import asyncio
import json
import time

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent import genie as genie_module
from app.auth import user_for_token
from app.db import engine
from app.models import User
from app.services import cart as carts
from app.services import orders, search
from app.services.policy import normalise_allergens

router = APIRouter(prefix="/api")
bearer = HTTPBearer()  # reads "Authorization: Bearer <token>"


def get_session():
    with Session(engine) as session:
        yield session


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer),
                 session: Session = Depends(get_session)) -> User:
    user = user_for_token(session, credentials.credentials)
    if user is None:
        raise HTTPException(401, "invalid or expired token")
    return user


def extra_allergens(exclude_allergens: list[str] = Query([])) -> list[str]:
    try:
        return normalise_allergens(exclude_allergens)
    except ValueError as error:
        raise HTTPException(422, str(error))


@router.get("/restaurants")
def restaurants(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
                max_price: int | None = None, min_rating: float | None = None,
                max_eta: int | None = None, min_spice: int | None = None,
                extra: list[str] = Depends(extra_allergens),
                user: User = Depends(current_user), session: Session = Depends(get_session)):
    return search.search_restaurants(
        session, user, query=query, cuisine=cuisine, veg_only=veg_only, max_price=max_price,
        min_rating=min_rating, max_eta=max_eta, min_spice=min_spice, exclude_allergens=extra)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, extra: list[str] = Depends(extra_allergens),
         user: User = Depends(current_user), session: Session = Depends(get_session)):
    result = search.get_menu(session, user, restaurant_id, extra)
    if result is None:
        raise HTTPException(404, "restaurant not found in your city")
    return result


class AddItem(BaseModel):
    dish_id: str
    quantity: int = 1
    exclude_allergens: list[str] = []


class SetQuantity(BaseModel):
    quantity: int


class Preview(BaseModel):
    max_total: int | None = None


class Place(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False


@router.get("/cart")
def get_cart(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return carts.cart_view(session, user)


@router.post("/cart/items")
def add_item(body: AddItem, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return carts.add_to_cart(session, user, body.dish_id, body.quantity, body.exclude_allergens)


@router.patch("/cart/items/{dish_id}")
def change_item(dish_id: str, body: SetQuantity, user: User = Depends(current_user),
                session: Session = Depends(get_session)):
    return carts.set_quantity(session, user, dish_id, body.quantity)


@router.delete("/cart")
def empty_cart(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return carts.clear_cart(session, user)


@router.post("/orders/preview")
def preview(body: Preview, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return orders.preview_order(session, user, body.max_total)


@router.post("/orders")
def place(body: Place, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return orders.place_order(session, user, body.confirmation_id, body.acknowledge_high_value)


@router.get("/orders")
def my_orders(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return orders.list_orders(session, user)


STREAM_SECONDS, STREAM_PAUSE = 300, 3  # the browser reconnects when a stream ends


def _statuses(token: str) -> list[dict] | None:
    """A short database visit, so a long stream never holds a connection."""
    with Session(engine) as session:
        user = user_for_token(session, token)
        if user is None:
            return None
        return [{"order_id": o["order_id"], "restaurant_name": o["restaurant_name"], "status": o["status"]}
                for o in orders.list_orders(session, user)]


@router.get("/orders/stream")  # must stay above /orders/{order_id}
async def order_stream(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    """Server-sent events: the customer's order statuses, sent again whenever one changes."""
    token = credentials.credentials
    first = await run_in_threadpool(_statuses, token)
    if first is None:
        raise HTTPException(401, "invalid or expired token")

    async def events():
        current, sent, end = first, None, time.monotonic() + STREAM_SECONDS
        while current is not None:  # None means the token was revoked
            yield f"data: {json.dumps(current)}\n\n" if current != sent else ": ping\n\n"
            sent = current
            if time.monotonic() >= end:
                return
            await asyncio.sleep(STREAM_PAUSE)
            current = await run_in_threadpool(_statuses, token)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/orders/{order_id}")
def get_order(order_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return orders.track_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return orders.cancel_order(session, user, order_id)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(current_user)):
    """Streams Genie's reply as server-sent events: text, tool calls, cart and preview cards."""
    genie = genie_module.get_genie()
    if genie is None:
        raise HTTPException(503, "chat is not configured: GEMINI_API_KEY is missing")
    user_id = user.id

    def events():
        for event in genie.handle(user_id, body.session_id, body.message):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
