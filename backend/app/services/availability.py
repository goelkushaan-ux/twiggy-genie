from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def current_ist_time() -> datetime:
    """Return the current time in Indian Standard Time."""
    return datetime.now(IST)


def restaurant_is_open(restaurant, at: datetime | None = None) -> bool:
    """A restaurant is open unless the dataset marks it is_open = false.

    open_hours is deliberately not used, so ordering does not depend on the time of day.
    """
    return restaurant.is_open