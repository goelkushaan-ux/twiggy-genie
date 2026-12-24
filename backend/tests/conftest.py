
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services import availability


IST = ZoneInfo("Asia/Kolkata")
TEST_TIME = datetime(2026, 1, 1, 19, 0, tzinfo=IST)


@pytest.fixture(autouse=True)
def frozen_simulator(monkeypatch):
    """Keep simulator speed and restaurant availability deterministic."""

    orders = sys.modules.get("app.services.orders")

    if orders is not None:
        monkeypatch.setattr(orders, "SIM_SPEED", 0.001)

    monkeypatch.setattr(
        availability,
        "current_ist_time",
        lambda: TEST_TIME
    )
