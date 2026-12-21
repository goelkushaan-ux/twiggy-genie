from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)  # dataset ID, e.g. R001
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)  # index = faster search by city
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: may contain prompt injections
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(primary_key=True)  # e.g. D0001
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]  # veg, egg or nonveg
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(JSON)
    price: Mapped[int]  # whole rupees, so no rounding errors
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(unique=True)  # empty for eval users
    password_hash: Mapped[str | None]
    diet: Mapped[str]  # veg, jain, eggetarian or nonveg
    allergens: Mapped[list[str]] = mapped_column(JSON)
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    address: Mapped[str]
    budget: Mapped[int]


class ApiToken(Base):
    __tablename__ = "api_tokens"

    token_hash: Mapped[str] = mapped_column(primary_key=True)  # never the raw token
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
