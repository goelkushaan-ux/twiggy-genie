"""'My usual': the order this customer places most often, worked out from their own history."""
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Order, Restaurant, User
from app.services.availability import restaurant_is_open
from app.services.policy import is_safe


def usual_order(session: Session, user: User, restaurant_name: str = "") -> dict:
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None))  # own orders only
        .order_by(Order.placed_at.desc())
        .limit(50)
    ).all()
    wanted = restaurant_name.strip().lower()
    orders = [o for o in orders if wanted in o.restaurant_name.lower()]
    if not orders:
        return {"found": False, "restaurant_name": "", "times_ordered": 0, "dishes": [], "skipped": []}

    # Two orders are the same if they hold the same dishes in the same quantities.
    def basket(order):
        return order.restaurant_id, tuple(sorted((i["dish_id"], i["quantity"]) for i in order.items))

    counts = Counter(basket(o) for o in orders)
    best = max(orders, key=lambda o: counts[basket(o)])  # ties go to the newest order

    # History is not permission: check today's diet, allergies and opening status again.
    restaurant = session.get(Restaurant, best.restaurant_id)
    is_open = restaurant is not None and restaurant.city == user.city and restaurant_is_open(restaurant)
    dishes, skipped = [], []
    for item in best.items:
        dish = session.get(Dish, item["dish_id"])
        if is_open and dish is not None and is_safe(dish, user):
            dishes.append({"dish_id": dish.id, "name": item["name"],
                           "quantity": item["quantity"], "price": dish.price})
        else:
            skipped.append(item["name"])
    return {"found": True, "restaurant_name": best.restaurant_name,
            "times_ordered": counts[basket(best)], "dishes": dishes, "skipped": skipped}
