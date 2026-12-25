
import os
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.errors import ServiceError
from app.models import CartItem, Confirmation, Order, User
from app.services import cart as carts
from app.services.search import eta_minutes


CONFIRMATION_MINUTES = 10

# The simulator runs faster than real time.
SIM_SPEED = float(os.environ.get("SIM_SPEED", "6"))


def now() -> datetime:
    return datetime.now(timezone.utc)


def preview_order(
    session: Session,
    user: User,
    max_total: int | None = None
) -> dict:
    cart = carts.locked_cart(session, user)
    lines, restaurant = carts.validated_lines(session, user, cart)

    total = sum(d.price * q for d, q in lines)

    # The preview's spending limit is fixed for this confirmation.
    limit = max_total if max_total is not None else user.budget

    if total > limit:
        raise ServiceError(
            "BUDGET_EXCEEDED",
            f"total Rs {total} is above the limit of Rs {limit}; ask the customer",
            total=total,
            limit=limit
        )

    prep = max(d.prep_minutes for d, _ in lines)
    eta = eta_minutes(user, restaurant, prep)

    items = [
        {
            "dish_id": d.id,
            "name": d.name,
            "unit_price": d.price,
            "quantity": q,
            "line_total": d.price * q
        }
        for d, q in lines
    ]

    # Bind the confirmation to the complete order-relevant snapshot.
    snapshot = {
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "prep_minutes": prep,
        "eta_minutes": eta,
        "items": items,
        "address": user.address,
        "budget_limit": limit,
        "user_budget": user.budget,
        "total": total
    }

    # Only the newest unused preview remains valid.
    session.execute(
        delete(Confirmation).where(
            Confirmation.user_id == user.id,
            Confirmation.used_at.is_(None)
        )
    )

    confirmation = Confirmation(
        id="cnf_" + secrets.token_urlsafe(12),
        user_id=user.id,
        cart_version=cart.version,
        total=total,
        high_value=total > carts.HIGH_VALUE,
        snapshot=snapshot,
        expires_at=now() + timedelta(minutes=CONFIRMATION_MINUTES)
    )

    session.add(confirmation)
    session.commit()

    return {
        "confirmation_id": confirmation.id,
        "expires_at": confirmation.expires_at.isoformat(),
        "requires_high_value_ack": confirmation.high_value,
        "total": total,
        "eta_minutes": eta,
        **snapshot
    }


def place_order(
    session: Session,
    user: User,
    confirmation_id: str,
    acknowledge_high_value: bool = False
) -> dict:
        # Same lock order as preview_order (cart first), so they cannot deadlock.
    cart = carts.locked_cart(session, user)

    # Lock confirmation so simultaneous requests cannot use it twice.
    confirmation = session.scalars(
        select(Confirmation)
        .where(
            Confirmation.id == confirmation_id,
            Confirmation.user_id == user.id
        )
        .with_for_update()
    ).first()

    if confirmation is None:
        raise ServiceError(
            "CONFIRMATION_INVALID",
            "unknown confirmation id; call preview_order first"
        )

    if confirmation.used_at is not None:
        raise ServiceError(
            "CONFIRMATION_USED",
            "this confirmation was already used"
        )

    if confirmation.expires_at < now():
        raise ServiceError(
            "CONFIRMATION_EXPIRED",
            "the preview expired; call preview_order again"
        )

    if cart.version != confirmation.cart_version:
        raise ServiceError(
            "CART_CHANGED",
            "the cart changed after the preview; preview again"
        )

    lines, restaurant = carts.validated_lines(session, user, cart)

    total = sum(d.price * q for d, q in lines)
    prep = max(d.prep_minutes for d, _ in lines)

    current_items = [
        {
            "dish_id": d.id,
            "name": d.name,
            "unit_price": d.price,
            "quantity": q,
            "line_total": d.price * q
        }
        for d, q in lines
    ]

    snap = confirmation.snapshot

    # Verify the exact cart contents, not just its version.
    if current_items != snap["items"]:
        raise ServiceError(
            "CART_CHANGED",
            "cart items, quantities or prices changed; preview again"
        )

    # Verify restaurant and preparation details.
    if (
        restaurant.id != snap["restaurant_id"]
        or restaurant.name != snap["restaurant_name"]
        or prep != snap["prep_minutes"]
    ):
        raise ServiceError(
            "CART_CHANGED",
            "restaurant or preparation details changed; preview again"
        )

    # Verify total and the spending limits.
    if total != confirmation.total or total != snap["total"]:
        raise ServiceError(
            "CART_CHANGED",
            "the order total changed; preview again"
        )

    if total > snap["budget_limit"]:
        raise ServiceError(
            "BUDGET_EXCEEDED",
            "the order exceeds the confirmed spending limit",
            total=total,
            limit=snap["budget_limit"]
        )

    if user.budget != snap["user_budget"]:
        raise ServiceError(
            "PROFILE_CHANGED",
            "your budget changed after preview; preview again"
        )

    # Verify delivery address has not changed.
    if user.address != snap["address"]:
        raise ServiceError(
            "ADDRESS_CHANGED",
            "your delivery address changed after preview; preview again"
        )

    # Require a separate acknowledgement for high-value orders.
    if confirmation.high_value and not acknowledge_high_value:
        raise ServiceError(
            "HIGH_VALUE_ACK_REQUIRED",
            f"the total is above Rs {carts.HIGH_VALUE}; "
            "the customer must confirm again",
            total=confirmation.total
        )

    order = Order(
        id="ORD-" + secrets.token_hex(4).upper(),
        user_id=user.id,
        confirmation_id=confirmation.id,
        restaurant_id=snap["restaurant_id"],
        restaurant_name=snap["restaurant_name"],
        items=snap["items"],
        total=confirmation.total,
        address=snap["address"],
        prep_minutes=snap["prep_minutes"],
        eta_minutes=snap["eta_minutes"],
        placed_at=now()
    )

    session.add(order)

    # Mark confirmation as used in the same transaction as order creation.
    confirmation.used_at = now()

    # Clear cart after successful order creation.
    session.execute(
        delete(CartItem).where(CartItem.cart_id == cart.id)
    )

    cart.restaurant_id = None
    cart.extra_allergens = []
    cart.version += 1

    session.flush()

    view = order_view(order)

    session.commit()

    return view


def order_status(order: Order, at: datetime | None = None) -> str:
    """Calculate status from the clock; no background job is required."""

    if order.cancelled_at is not None:
        return "CANCELLED"

    elapsed = (
        ((at or now()) - order.placed_at).total_seconds()
        / 60
        * SIM_SPEED
    )

    out_at = 2 + order.prep_minutes
    delivered_at = max(order.eta_minutes, out_at + 1)

    for limit, status in (
        (1, "PLACED"),
        (2, "ACCEPTED"),
        (out_at, "PREPARING"),
        (delivered_at, "OUT_FOR_DELIVERY")
    ):
        if elapsed < limit:
            return status

    return "DELIVERED"


def order_view(order: Order) -> dict:
    return {
        "order_id": order.id,
        "status": order_status(order),
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "items": order.items,
        "total": order.total,
        "address": order.address,
        "eta_minutes": order.eta_minutes,
        "placed_at": order.placed_at.isoformat()
    }


def _own_order(
    session: Session,
    user: User,
    order_id: str,
    lock: bool = False
) -> Order:

    query = select(Order).where(
        Order.id == order_id,
        Order.user_id == user.id
    )

    order = session.scalars(
        query.with_for_update() if lock else query
    ).first()

    if order is None:
        raise ServiceError(
            "ORDER_NOT_FOUND",
            f"no order {order_id}"
        )

    return order


def track_order(
    session: Session,
    user: User,
    order_id: str
) -> dict:
    return order_view(_own_order(session, user, order_id))


def list_orders(
    session: Session,
    user: User,
    limit: int = 5
) -> list[dict]:

    rows = session.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )

    return [order_view(order) for order in rows]


def cancel_order(
    session: Session,
    user: User,
    order_id: str
) -> dict:

    order = _own_order(session, user, order_id, lock=True)
    status = order_status(order)

    if status == "CANCELLED":
        raise ServiceError(
            "ALREADY_CANCELLED",
            "this order is already cancelled"
        )

    if status not in ("PLACED", "ACCEPTED", "PREPARING"):
        raise ServiceError(
            "NOT_CANCELLABLE",
            f"the order is {status} and can no longer be cancelled"
        )

    order.cancelled_at = now()

    session.flush()

    view = order_view(order)

    session.commit()

    return view
