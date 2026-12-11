"""IKEA Availability: stock of IKEA products in selected stores.

Besides the sensors, the integration ships the Lovelace card
(frontend/ikea-availability-card.js) and loads it in every dashboard, so no
separate resource has to be registered.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import IkeaApi, load_stores
from .const import CARD_FILENAME, CARD_URL_BASE, DOMAIN
from .coordinator import IkeaConfigEntry, IkeaCoordinator

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card and add it to all dashboards (once per HA start)."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL_BASE, str(Path(__file__).parent / "frontend"), False)]
    )
    # cache busting: the version from manifest.json, so it changes with every release
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL_BASE}/{CARD_FILENAME}?v={integration.version}")
    return True


async def async_get_stores(hass: HomeAssistant):
    """Bundled store list, read once and cached in hass.data."""
    if (stores := hass.data.get(f"{DOMAIN}_stores")) is None:
        stores = await hass.async_add_executor_job(load_stores)
        hass.data[f"{DOMAIN}_stores"] = stores
    return stores


async def async_setup_entry(hass: HomeAssistant, entry: IkeaConfigEntry) -> bool:
    api = IkeaApi(async_get_clientsession(hass))
    coordinator = IkeaCoordinator(hass, entry, api, await async_get_stores(hass))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    _remove_stale_entities(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IkeaConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: IkeaConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _remove_stale_entities(
    hass: HomeAssistant, entry: IkeaConfigEntry, coordinator: IkeaCoordinator
) -> None:
    """Drop entities/devices of products or stores removed in the options."""
    wanted = {
        f"{entry.entry_id}_{pid}_{store.bu_code}"
        for pid in coordinator.products
        for store in coordinator.stores
    }
    ent_reg = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.unique_id not in wanted:
            ent_reg.async_remove(entity.entity_id)

    wanted_devices = {(DOMAIN, f"{entry.entry_id}_{pid}") for pid in coordinator.products}
    dev_reg = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if not device.identifiers & wanted_devices:
            dev_reg.async_update_device(device.id, remove_config_entry_id=entry.entry_id)
