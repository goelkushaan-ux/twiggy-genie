from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.errors import ServiceError
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.services.policy import normalise_allergens, violation

MAX_QUANTITY = 50
HIGH_VALUE = 2000  # above this total, the customer must confirm twice


def locked_cart(session: Session, user: User) -> Cart:
    """The user's cart, locked so two requests cannot change it at the same time."""
    cart = session.scalars(select(Cart).where(Cart.user_id == user.id).with_for_update()).first()
    if cart is None:
        cart = Cart(user_id=user.id, extra_allergens=[])
        session.add(cart)
        session.flush()
    return cart


def _lines(session: Session, cart: Cart):
    rows = session.execute(
        select(CartItem, Dish).join(Dish, CartItem.dish_id == Dish.id)
        .where(CartItem.cart_id == cart.id).order_by(Dish.id)).all()
    return [(dish, item.quantity) for item, dish in rows]


def _bump(cart: Cart):
    cart.version += 1  # old confirmations stop matching


def add_to_cart(session: Session, user: User, dish_id: str, quantity: int = 1,
                exclude_allergens: list[str] = []) -> dict:
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ServiceError("INVALID_QUANTITY", f"quantity must be 1 to {MAX_QUANTITY}")
    try:
        extra = normalise_allergens(exclude_allergens)
    except ValueError as error:
        raise ServiceError("UNSUPPORTED_ALLERGEN", str(error))

    dish = session.get(Dish, dish_id)
    restaurant = session.get(Restaurant, dish.restaurant_id) if dish else None
    if restaurant is None or restaurant.city != user.city:  # same error: no probing other cities
        raise ServiceError("DISH_NOT_FOUND", f"no dish {dish_id} available in your city")
    if not restaurant.is_open:
        raise ServiceError("RESTAURANT_CLOSED", f"{restaurant.name} is closed")

    cart = locked_cart(session, user)
    restrictions = sorted(set(cart.extra_allergens) | set(extra))  # only ever grows
    reason = violation(dish, user, restrictions)
    if reason:
        raise ServiceError("UNSAFE_DISH", f"{dish.name} {reason}", dish_id=dish.id)

    lines = _lines(session, cart)
    if lines and cart.restaurant_id != dish.restaurant_id:
        raise ServiceError("DIFFERENT_RESTAURANT",
                           "the cart has items from another restaurant; clear it first",
                           cart_restaurant_id=cart.restaurant_id)
    item = session.get(CartItem, (cart.id, dish.id))
    if item is None:
        session.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))
    elif item.quantity + quantity > MAX_QUANTITY:
        raise ServiceError("INVALID_QUANTITY", f"at most {MAX_QUANTITY} of one dish")
    else:
        item.quantity += quantity
    cart.restaurant_id, cart.extra_allergens = dish.restaurant_id, restrictions
    _bump(cart)
    session.flush()
    view = cart_view(session, user)
    session.commit()
    return view


def set_quantity(session: Session, user: User, dish_id: str, quantity: int) -> dict:
    """Set an exact quantity; 0 removes the dish."""
    if not 0 <= quantity <= MAX_QUANTITY:
        raise ServiceError("INVALID_QUANTITY", f"quantity must be 0 to {MAX_QUANTITY}")
    cart = locked_cart(session, user)
    item = session.get(CartItem, (cart.id, dish_id))
    if item is None:
        raise ServiceError("ITEM_NOT_IN_CART", f"{dish_id} is not in your cart")
    if quantity == 0:
        session.delete(item)
    else:
        item.quantity = quantity
    session.flush()
    if not _lines(session, cart):
        cart.restaurant_id = None
    _bump(cart)
    session.flush()
    view = cart_view(session, user)
    session.commit()
    return view


def clear_cart(session: Session, user: User) -> dict:
    cart = locked_cart(session, user)
    session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None  # extra_allergens stay until an order is placed
    _bump(cart)
    session.flush()
    view = cart_view(session, user)
    session.commit()
    return view


def cart_view(session: Session, user: User) -> dict:
    cart = session.scalars(select(Cart).where(Cart.user_id == user.id)).first()
    lines = _lines(session, cart) if cart else []
    items = [{"dish_id": d.id, "name": d.name, "unit_price": d.price, "quantity": q,
              "line_total": d.price * q} for d, q in lines]
    total = sum(i["line_total"] for i in items)  # delivery fee is 0 in this dataset
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart and cart.restaurant_id else None
    return {"restaurant_id": restaurant.id if restaurant else None,
            "restaurant_name": restaurant.name if restaurant else None,
            "items": items, "delivery_fee": 0, "total": total,
            "budget": user.budget, "over_budget": total > user.budget,
            "high_value": total > HIGH_VALUE,
            "excluded_allergens": sorted(set(user.allergens) | set(cart.extra_allergens if cart else [])),
            "version": cart.version if cart else 0}


def validated_lines(session: Session, user: User, cart: Cart):
    """Re-check the whole cart against the rules, right before money is involved."""
    lines = _lines(session, cart)
    if not lines:
        raise ServiceError("CART_EMPTY", "your cart is empty")
    restaurant = session.get(Restaurant, cart.restaurant_id)
    if restaurant.city != user.city:  # the customer may have moved since adding
        raise ServiceError("OTHER_CITY", f"{restaurant.name} does not deliver to {user.city}")
    if not restaurant.is_open:
        raise ServiceError("RESTAURANT_CLOSED", f"{restaurant.name} is closed")
    for dish, _ in lines:
        reason = violation(dish, user, cart.extra_allergens)
        if reason:
            raise ServiceError("UNSAFE_DISH", f"{dish.name} {reason}", dish_id=dish.id)
    return lines, restaurant
