
"""Sign up, log in and the customer's profile (M1)."""
import re

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import login_limit
from app.api import bearer, current_user, get_session
from app.auth import create_token, hash_token
from app.models import ApiToken, Cart, CartItem, Restaurant, User
from app.profile import ProfileIn
from app.services import cart as carts
from app.services.search import distance_km

router = APIRouter(prefix="/api")

# Argon2 is made for passwords: deliberately slow, and salted so equal passwords look different.
hasher = PasswordHasher()

# Checked when an email is unknown, so a wrong email takes as long as a wrong password.
DUMMY_HASH = hasher.hash("no-such-user")

MAX_KM_FROM_CITY = 50


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("not a valid email address")
        return value


class FullProfile(ProfileIn):
    """What a real customer saves: the eval profile plus an address."""
    address: str = Field(min_length=3, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def both_or_neither(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("send both lat and lng, or neither")
        return self


class Signup(Login, FullProfile):
    password: str = Field(min_length=8, max_length=128)


def city_centre(session: Session, city_name: str):
    """(city as spelled in the dataset, lat, lng): the average position of its restaurants."""
    city, lat, lng = session.execute(
        select(
            func.min(Restaurant.city),
            func.avg(Restaurant.lat),
            func.avg(Restaurant.lng)
        ).where(func.lower(Restaurant.city) == city_name.strip().lower())
    ).one()

    if city is None:
        raise HTTPException(422, f"unsupported city: {city_name}")

    return city, lat, lng


def profile_columns(session: Session, profile: FullProfile) -> dict:
    """Turn a validated request into User columns."""
    city, lat, lng = city_centre(session, profile.city)

    if profile.lat is not None:
        # The ETA uses these, so they must belong to the chosen city.
        if distance_km(lat, lng, profile.lat, profile.lng) > MAX_KM_FROM_CITY:
            raise HTTPException(422, f"that location is not in {city}")

        lat, lng = profile.lat, profile.lng

    return {
        "diet": profile.diet,
        "allergens": profile.allergens,
        "budget": profile.budget,
        "address": profile.address,
        "city": city,
        "lat": lat,
        "lng": lng
    }


def profile_view(user: User) -> dict:
    # Listed one by one, so password_hash can never leak by accident.
    return {
        "email": user.email,
        "diet": user.diet,
        "allergens": user.allergens,
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "budget": user.budget
    }


@router.post("/auth/signup", status_code=201)
def signup(body: Signup, session: Session = Depends(get_session)):
    user = User(
        email=body.email,
        password_hash=hasher.hash(body.password),
        **profile_columns(session, body)
    )

    session.add(user)

    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(409, "an account with this email already exists")

    session.add(Cart(user_id=user.id, extra_allergens=[]))

    token = create_token(session, user)
    session.commit()

    return {"token": token}


@router.post("/auth/login")
def login(body: Login, session: Session = Depends(get_session)):
    if login_limit.is_blocked(body.email):
        raise HTTPException(429, "too many wrong attempts; try again in a few minutes")

    user = session.scalars(
        select(User).where(User.email == body.email)
    ).first()

    try:
        hasher.verify(
            user.password_hash if user else DUMMY_HASH,
            body.password
        )
    except VerifyMismatchError:
        user = None

    if user is None:
        login_limit.record_failure(body.email)
        raise HTTPException(401, "wrong email or password")

    login_limit.reset(body.email)
    token = create_token(session, user)
    session.commit()

    return {"token": token}


@router.post("/auth/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer),
           user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Revokes only the token used for this request."""
    session.execute(delete(ApiToken).where(ApiToken.token_hash == hash_token(credentials.credentials)))
    session.commit()


@router.get("/profile")
def get_profile(user: User = Depends(current_user)):
    return profile_view(user)


@router.put("/profile")
def update_profile(
    body: FullProfile,
    user: User = Depends(current_user),
    session: Session = Depends(get_session)
):
    columns = profile_columns(session, body)

    # No cart change or order can run in between.
    cart = carts.locked_cart(session, user)

    if columns["city"] != user.city:
        # Old dishes cannot be delivered to the new city.
        session.execute(
            delete(CartItem).where(CartItem.cart_id == cart.id)
        )
        cart.restaurant_id = None

    for name, value in columns.items():
        setattr(user, name, value)

    # Any waiting preview is now stale:
    # diet, address, budget or location may have changed.
    cart.version += 1

    session.commit()

    return profile_view(user)
