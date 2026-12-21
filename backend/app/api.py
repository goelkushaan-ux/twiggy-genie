from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth import user_for_token
from app.db import engine
from app.models import User
from app.services import search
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
