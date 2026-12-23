import sys

import pytest


@pytest.fixture(autouse=True)
def frozen_simulator(monkeypatch):
    """Tests must not depend on how fast the database answers: orders stay PLACED unless a test
    sets the speed itself."""
    orders = sys.modules.get("app.services.orders")
    if orders is not None:
        monkeypatch.setattr(orders, "SIM_SPEED", 0.001)
