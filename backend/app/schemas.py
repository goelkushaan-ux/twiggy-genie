"""Typed shapes of what the MCP tools return. They become each tool's output schema."""
from pydantic import BaseModel


class DishInfo(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    eta_minutes: int


class RestaurantInfo(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    dishes: list[DishInfo]


class SearchResult(BaseModel):
    restaurants: list[RestaurantInfo]


class CartLine(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int


class Cart(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    delivery_fee: int
    total: int
    budget: int
    over_budget: bool
    high_value: bool
    excluded_allergens: list[str]
    version: int


class Preview(BaseModel):
    confirmation_id: str
    expires_at: str
    requires_high_value_ack: bool
    total: int
    eta_minutes: int
    address: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartLine]


class UsualDish(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price: int


class Usual(BaseModel):
    found: bool
    restaurant_name: str
    times_ordered: int
    dishes: list[UsualDish]
    skipped: list[str]


class Order(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartLine]
    total: int
    address: str
    eta_minutes: int
    placed_at: str
