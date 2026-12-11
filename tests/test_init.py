"""Config flow, sensors, options and card registration."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.ikea_availability.api import IkeaNotFoundError
from custom_components.ikea_availability.const import DOMAIN

USER_INPUT = {
    "stores": ["324", "421"],
    "products": ["002.638.50", "20275814, 70275813"],
    "scan_interval": 15,
    "fetch_product_info": True,
}


async def _setup(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    await hass.async_block_till_done()
    return result


async def test_flow_and_sensors(hass: HomeAssistant, mock_ikea) -> None:
    result = await _setup(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["products"] == ["00263850", "20275814", "70275813"]

    entities = [s for s in hass.states.async_all("sensor") if "product_id" in s.attributes]
    assert len(entities) == 6  # 3 products × 2 stores

    st = next(s for s in entities if s.attributes["product_id"] == "00263850"
              and s.attributes["store_id"] == "324")
    assert st.state == "12"
    assert st.attributes["store_name"] == "Berlin-Lichtenberg"
    assert st.attributes["product_name"] == "BILLY"
    assert st.attributes["entity_picture"] == "https://img/billy.jpg"

    out = next(s for s in entities if s.attributes["store_id"] == "421")
    assert out.state == "0"
    assert out.attributes["probability"] == "OUT_OF_STOCK"
    assert out.attributes["restock_date"].startswith("2026-12-18")

    # one request per country and product, not per store
    assert mock_ikea.await_count == 3 + 1  # +1 validation request in the flow


async def test_options_remove_stale_entities(hass: HomeAssistant, mock_ikea) -> None:
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**USER_INPUT, "stores": ["421"], "products": ["00263850"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    reg = er.async_get(hass)
    assert len(er.async_entries_for_config_entry(reg, entry.entry_id)) == 1


async def test_flow_errors(hass: HomeAssistant, mock_ikea) -> None:
    assert await async_setup_component(hass, "http", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "products": ["1234"]}
    )
    assert result["errors"] == {"products": "invalid_product"}

    mock_ikea.side_effect = IkeaNotFoundError("nope")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"products": "unknown_product"}


async def test_card_is_served(hass: HomeAssistant, hass_client, mock_ikea) -> None:
    await _setup(hass)
    client = await hass_client()
    resp = await client.get("/ikea_availability/frontend/ikea-availability-card.js")
    assert resp.status == 200
    assert "ikea-availability-card" in await resp.text()
