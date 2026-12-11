"""Shared fixtures: the IKEA API is mocked, no network access."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _item(bu, pid, stock, probability="HIGH_IN_STOCK", restock=None):
    return {
        "bu_code": bu,
        "product_id": pid,
        "stock": stock,
        "probability": probability,
        "restock_date": restock,
        "updated_at": datetime(2026, 12, 11, 6, 0, tzinfo=UTC),
        "in_range": True,
        "home_delivery_in_range": True,
    }


@pytest.fixture
def mock_ikea():
    async def availability(country, pid):
        return [
            _item("324", pid, 12),
            _item("421", pid, 0, "OUT_OF_STOCK", datetime(2026, 12, 18, tzinfo=UTC)),
            _item("999", pid, 1),  # store that is not configured
        ]

    info = {"name": "BILLY", "type": "Bücherregal", "image": "https://img/billy.jpg",
            "url": "https://ikea/billy", "price": "49.99€"}
    with (
        patch("custom_components.ikea_availability.api.IkeaApi.async_get_availability",
              AsyncMock(side_effect=availability)) as avail,
        patch("custom_components.ikea_availability.api.IkeaApi.async_get_product_info",
              AsyncMock(return_value=info)),
    ):
        yield avail
