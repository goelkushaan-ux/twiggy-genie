from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant, User
from app.services.policy import is_safe

MINUTES_PER_KM = 3  # assumption: 20 km/h in city traffic
# Words that say nothing about which dish: no dish is called "lunch".
GENERIC_WORDS = {"food", "meal", "breakfast", "lunch", "dinner", "snack", "something",
                 "light", "veg", "vegetarian", "jain", "snacks", "meals", "any", "dish", "dishes", "item", "items"}


def distance_km(lat1, lng1, lat2, lng2) -> float:
    """Haversine formula: straight-line distance between two points on Earth."""
    a = (sin(radians(lat2 - lat1) / 2) ** 2
         + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lng2 - lng1) / 2) ** 2)
    return 12742 * asin(sqrt(a))


def eta_minutes(user, restaurant, prep_minutes: int) -> int:
    travel = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng) * MINUTES_PER_KM
    return round(prep_minutes + travel)


def dish_view(dish, user, restaurant) -> dict:
    return {"dish_id": dish.id, "name": dish.name, "price": dish.price,
            "veg_type": dish.veg_type, "spice_level": dish.spice_level,
            "allergens": dish.allergens, "eta_minutes": eta_minutes(user, restaurant, dish.prep_minutes)}


def restaurant_view(r) -> dict:
    # description is left out on purpose: it is untrusted and may hold injected instructions.
    return {"restaurant_id": r.id, "name": r.name, "cuisine": r.cuisine,
            "rating": r.rating, "is_open": r.is_open}


def search_restaurants(session: Session, user: User, *, query=None, cuisine=None, veg_only=False,
                       max_price=None, min_rating=None, max_eta=None, min_spice=None,
                       exclude_allergens=(), limit=10) -> list[dict]:
    """Open restaurants in the user's city with their safe, matching dishes."""
    rows = session.execute(
        select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.city == user.city, Restaurant.is_open)
    ).all()

    # A query made only of generic words would wrongly match nothing, so ignore it.
    if query and set(query.lower().split()) <= GENERIC_WORDS:
        query = None

    found = {}
    for dish, r in rows:
        if not is_safe(dish, user, list(exclude_allergens)):
            continue
        if query and not any(query.lower() in text.lower() for text in (dish.name, r.cuisine, r.name)):
            continue
        if cuisine and cuisine.lower() != r.cuisine.lower():
            continue
        if veg_only and dish.veg_type != "veg":
            continue
        if max_price is not None and dish.price > max_price:
            continue
        if min_rating is not None and r.rating < min_rating:
            continue
        if min_spice is not None and dish.spice_level < min_spice:
            continue
        if max_eta is not None and eta_minutes(user, r, dish.prep_minutes) > max_eta:
            continue
        entry = found.setdefault(r.id, restaurant_view(r) | {"dishes": []})
        entry["dishes"].append(dish_view(dish, user, r))

    results = sorted(found.values(), key=lambda e: (-e["rating"], e["restaurant_id"]))[:limit]
    for entry in results:
        entry["dishes"] = sorted(entry["dishes"], key=lambda d: (d["price"], d["dish_id"]))[:5]
    return results


def get_menu(session: Session, user: User, restaurant_id: str, exclude_allergens=()) -> dict | None:
    r = session.get(Restaurant, restaurant_id)
    if r is None or r.city != user.city:  # cannot deliver from another city
        return None
    dishes = session.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id))
    safe = [dish_view(d, user, r) for d in dishes if is_safe(d, user, list(exclude_allergens))]
    return restaurant_view(r) | {"dishes": safe}
