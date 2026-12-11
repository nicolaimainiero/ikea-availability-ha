"""Polls IKEA for all configured products and stores of one config entry."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import IkeaApi, IkeaApiError, Store
from .const import (
    CONF_FETCH_PRODUCT_INFO,
    CONF_PRODUCTS,
    CONF_SCAN_INTERVAL,
    CONF_STORES,
    DEFAULT_FETCH_PRODUCT_INFO,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    PRODUCT_INFO_TTL_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

type IkeaConfigEntry = ConfigEntry[IkeaCoordinator]


@dataclass
class IkeaData:
    """Result of one refresh."""

    last_refresh: datetime
    # (product_id, bu_code) → item dict from IkeaApi; missing = no data
    items: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class IkeaCoordinator(DataUpdateCoordinator[IkeaData]):
    """One request per country and product; all stores of a country come at once."""

    config_entry: IkeaConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: IkeaConfigEntry,
        api: IkeaApi,
        all_stores: dict[str, Store],
    ) -> None:
        opts = entry.options
        minutes = int(opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=minutes),
        )
        self.api = api
        self.products: list[str] = list(opts.get(CONF_PRODUCTS, []))
        self.stores: list[Store] = [
            all_stores[c] for c in opts.get(CONF_STORES, []) if c in all_stores
        ]
        self.fetch_product_info: bool = opts.get(
            CONF_FETCH_PRODUCT_INFO, DEFAULT_FETCH_PRODUCT_INFO
        )
        # Country used for name/image/price: that of the first configured store.
        self.info_country = self.stores[0].country_code if self.stores else "de"
        self.product_info: dict[str, dict[str, Any]] = {}
        self._product_info_at: float = 0

    @property
    def countries(self) -> dict[str, list[Store]]:
        result: dict[str, list[Store]] = {}
        for store in self.stores:
            result.setdefault(store.country_code, []).append(store)
        return result

    async def _async_update_data(self) -> IkeaData:
        data = IkeaData(last_refresh=dt_util.utcnow())
        jobs: list[tuple[str, str]] = [
            (country, pid) for country in self.countries for pid in self.products
        ]
        results = await asyncio.gather(
            *(self.api.async_get_availability(c, p) for c, p in jobs),
            return_exceptions=True,
        )

        failures = 0
        for (country, pid), result in zip(jobs, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, IkeaApiError):
                    _LOGGER.exception("Unexpected error for %s in %s", pid, country, exc_info=result)
                failures += 1
                msg = f"{pid} ({country.upper()}): {result}"
                _LOGGER.warning("Verfügbarkeit fehlgeschlagen: %s", msg)
                data.errors.append(msg)
                continue
            wanted = {s.bu_code for s in self.countries[country]}
            for item in result:
                if item["bu_code"] in wanted:
                    data.items[(pid, item["bu_code"])] = item

        if jobs and failures == len(jobs):
            raise UpdateFailed("; ".join(data.errors[:3]))

        await self._async_refresh_product_info()
        return data

    async def _async_refresh_product_info(self) -> None:
        if not self.fetch_product_info:
            return
        missing = [p for p in self.products if not self.product_info.get(p)]
        if not missing and time.monotonic() - self._product_info_at < PRODUCT_INFO_TTL_SECONDS:
            return
        infos = await asyncio.gather(
            *(self.api.async_get_product_info(self.info_country, p) for p in self.products)
        )
        for pid, info in zip(self.products, infos, strict=True):
            if info or pid not in self.product_info:  # keep old info if lookup failed
                self.product_info[pid] = info
        self._product_info_at = time.monotonic()
