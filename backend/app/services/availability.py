
from datetime import datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def current_ist_time() -> datetime:
    """Return the current time in Indian Standard Time."""
    return datetime.now(IST)


def restaurant_is_open(restaurant, at: datetime | None = None) -> bool:
    """
    Check restaurant availability using its manual flag and opening hours.
    Supports normal, overnight and 24/7 schedules.
    """

    if not restaurant.is_open:
        return False

    hours = (restaurant.open_hours or "").strip()

    if hours == "24/7":
        return True

    try:
        opening, closing = hours.split("-")
        opening_time = time.fromisoformat(opening.strip())
        closing_time = time.fromisoformat(closing.strip())
    except (ValueError, AttributeError):
        return False

    if at is None:
        at = current_ist_time()
    elif at.tzinfo is None:
        at = at.replace(tzinfo=IST)

    current_time = at.astimezone(IST).time()

    if opening_time == closing_time:
        return True

    if opening_time < closing_time:
        return opening_time <= current_time < closing_time

    return current_time >= opening_time or current_time < closing_time
