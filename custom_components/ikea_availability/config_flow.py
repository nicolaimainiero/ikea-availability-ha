"""UI setup: pick stores from the bundled list and enter article numbers."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from . import async_get_stores
from .api import IkeaApi, IkeaApiError, IkeaNotFoundError, normalize_product_id
from .const import (
    CONF_FETCH_PRODUCT_INFO,
    CONF_PRODUCTS,
    CONF_SCAN_INTERVAL,
    CONF_STORES,
    DEFAULT_FETCH_PRODUCT_INFO,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)


def _split_products(raw: list[str] | str) -> list[str]:
    """Accept one field per article, or several separated by commas/spaces."""
    values = raw if isinstance(raw, list) else [raw]
    result: list[str] = []
    for value in values:
        for part in str(value).replace(";", ",").replace(" ", ",").split(","):
            if part.strip() and (pid := normalize_product_id(part)) not in result:
                result.append(pid)
    return result


async def _async_validate(flow, user_input: dict[str, Any]) -> tuple[dict, dict[str, str]]:
    """Normalise input and check it against IKEA. Returns (options, errors)."""
    errors: dict[str, str] = {}
    products = _split_products(user_input.get(CONF_PRODUCTS, []))
    stores = list(dict.fromkeys(user_input.get(CONF_STORES, [])))

    if not stores:
        errors[CONF_STORES] = "no_stores"
    if not products:
        errors[CONF_PRODUCTS] = "no_products"
    elif any(len(p) != 8 for p in products):
        errors[CONF_PRODUCTS] = "invalid_product"

    if not errors:
        all_stores = await async_get_stores(flow.hass)
        api = IkeaApi(async_get_clientsession(flow.hass))
        try:
            await api.async_get_availability(all_stores[stores[0]].country_code, products[0])
        except IkeaNotFoundError:
            errors[CONF_PRODUCTS] = "unknown_product"
        except IkeaApiError:
            errors["base"] = "cannot_connect"

    options = {
        CONF_STORES: stores,
        CONF_PRODUCTS: products,
        CONF_SCAN_INTERVAL: int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        CONF_FETCH_PRODUCT_INFO: user_input.get(
            CONF_FETCH_PRODUCT_INFO, DEFAULT_FETCH_PRODUCT_INFO
        ),
    }
    return options, errors


async def _async_schema(flow, defaults: dict[str, Any]) -> vol.Schema:
    stores = await async_get_stores(flow.hass)
    store_options = [SelectOptionDict(value=code, label=s.label) for code, s in stores.items()]
    return vol.Schema(
        {
            vol.Required(CONF_STORES, default=defaults.get(CONF_STORES, [])): SelectSelector(
                SelectSelectorConfig(
                    options=store_options, multiple=True, mode=SelectSelectorMode.DROPDOWN
                )
            ),
            vol.Required(CONF_PRODUCTS, default=defaults.get(CONF_PRODUCTS, [])): TextSelector(
                TextSelectorConfig(multiple=True)
            ),
            vol.Required(
                CONF_SCAN_INTERVAL, default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    unit_of_measurement="min",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_FETCH_PRODUCT_INFO,
                default=defaults.get(CONF_FETCH_PRODUCT_INFO, DEFAULT_FETCH_PRODUCT_INFO),
            ): BooleanSelector(),
        }
    )


class IkeaAvailabilityConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = await _async_validate(self, user_input)
            if not errors:
                return self.async_create_entry(title="IKEA Verfügbarkeit", data={}, options=options)
        return self.async_show_form(
            step_id="user",
            data_schema=await _async_schema(self, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return IkeaAvailabilityOptionsFlow()


class IkeaAvailabilityOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = await _async_validate(self, user_input)
            if not errors:
                return self.async_create_entry(data=options)
        return self.async_show_form(
            step_id="init",
            data_schema=await _async_schema(self, user_input or dict(self.config_entry.options)),
            errors=errors,
        )
