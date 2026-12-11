"""One sensor per product and store; state = pieces in stock."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Store
from .const import DOMAIN
from .coordinator import IkeaConfigEntry, IkeaCoordinator


def format_article_no(pid: str) -> str:
    return f"{pid[:3]}.{pid[3:6]}.{pid[6:]}" if len(pid) == 8 else pid


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IkeaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        IkeaStockSensor(coordinator, pid, store)
        for pid in coordinator.products
        for store in coordinator.stores
    )


class IkeaStockSensor(CoordinatorEntity[IkeaCoordinator], SensorEntity):
    """Stock of one product in one IKEA store."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:package-variant-closed"
    # Static or frequently changing details are not needed in the history.
    _unrecorded_attributes = frozenset(
        {
            "product_name", "product_type", "product_url", "product_price",
            "store_name", "country", "last_refresh", "entity_picture",
        }
    )  # fmt: skip

    def __init__(self, coordinator: IkeaCoordinator, product_id: str, store: Store) -> None:
        super().__init__(coordinator)
        self._pid = product_id
        self._store = store
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{product_id}_{store.bu_code}"
        self._attr_name = store.name
        info = coordinator.product_info.get(product_id) or {}
        name = info.get("name") or format_article_no(product_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{product_id}")},
            name=f"IKEA {name}",
            model=info.get("type") or None,
            model_id=format_article_no(product_id),
            manufacturer="IKEA",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=info.get("url") or None,
        )

    @property
    def _item(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        return data.items.get((self._pid, self._store.bu_code)) if data else None

    @property
    def available(self) -> bool:
        return super().available and self._item is not None

    @property
    def native_value(self) -> int | None:
        item = self._item
        return item["stock"] if item else None

    @property
    def entity_picture(self) -> str | None:
        return (self.coordinator.product_info.get(self._pid) or {}).get("image")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._item or {}
        info = self.coordinator.product_info.get(self._pid) or {}
        data = self.coordinator.data

        def iso(value):
            return value.isoformat() if value else None

        return {
            # identification (used by the card)
            "product_id": self._pid,
            "store_id": self._store.bu_code,
            "store_name": self._store.name,
            "country": self._store.country_code,
            # availability
            "probability": item.get("probability"),
            "restock_date": iso(item.get("restock_date")),  # plain date: "YYYY-MM-DD"
            "in_range": item.get("in_range"),
            "home_delivery_in_range": item.get("home_delivery_in_range"),
            "updated_at": iso(item.get("updated_at")),
            "last_refresh": iso(data.last_refresh) if data else None,
            # product details
            "product_name": info.get("name"),
            "product_type": info.get("type"),
            "product_url": info.get("url"),
            "product_price": info.get("price"),
        }
