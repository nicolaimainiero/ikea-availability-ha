"""Client for IKEA's (unofficial) stock and product search endpoints.

Python port of the parts of https://github.com/ephigenia/ikea-availability-checker
that are needed here, plus a best-effort lookup of name, type, image and price
via the public search endpoint used by ikea.com.

Neither endpoint is official. If IKEA changes them, only this module needs
to be adapted.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime
import json
import logging
from pathlib import Path
import re
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

INGKA_BASE_URL = "https://api.ingka.ikea.com"
# Client ID taken from the ikea.com websites (same as ikea-availability-checker).
INGKA_CLIENT_ID = "da465052-7912-43b2-82fa-9dc39cdccef8"
SEARCH_URL = "https://sik.search.blue.cdtapps.com/{cc}/{lang}/search-result-page"

# Some countries are split into several INGKA retail units with their own
# stock pool (Spain: mainland, Canary Islands, Balearic Islands).
COUNTRY_TO_RETAIL_UNITS: dict[str, list[str]] = {"es": ["ES", "CE", "SP"]}

# Language segment for requests to a country (fallback: the country code).
COUNTRY_LANGUAGE: dict[str, str] = {
    "ae": "en", "at": "de", "au": "en", "be": "fr", "ca": "en", "ch": "de",
    "cn": "zh", "cz": "cs", "dk": "da", "gb": "en", "hk": "en", "ie": "en",
    "jo": "en", "jp": "ja", "kr": "ko", "kw": "en", "my": "en", "qa": "en",
    "sa": "en", "se": "sv", "sg": "en", "th": "en", "tw": "zh", "us": "en",
}  # fmt: skip

STORES_FILE = Path(__file__).parent / "stores.json"


class IkeaApiError(Exception):
    """Request to IKEA failed or returned unexpected data."""


class IkeaNotFoundError(IkeaApiError):
    """IKEA does not know the product in this retail unit."""


@dataclass(frozen=True, slots=True)
class Store:
    """An IKEA store (buCode = IKEA's store number)."""

    bu_code: str
    name: str
    country_code: str

    @property
    def label(self) -> str:
        return f"{self.name} ({self.country_code.upper()}, {self.bu_code})"


def load_stores() -> dict[str, Store]:
    """Read the bundled store list. Blocking: run in the executor."""
    raw = json.loads(STORES_FILE.read_text(encoding="utf-8"))
    stores = {}
    for s in raw:
        # Names are "local │ latin" for some countries; keep the latin part.
        name = s["name"].split("│")[-1].strip()
        stores[s["buCode"]] = Store(s["buCode"], name, s["countryCode"].lower())
    return dict(sorted(stores.items(), key=lambda kv: (kv[1].country_code, kv[1].name)))


def normalize_product_id(value: Any) -> str:
    """'002.638.50' / 's49xxxxx' → '00263850'."""
    return re.sub(r"[^0-9]", "", str(value))


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_date(value: Any) -> date | None:
    """Calendar date such as restocks[].earliestDate ('2026-12-16')."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        parsed = _parse_dt(value)  # tolerate a full timestamp
        return parsed.date() if parsed else None


class IkeaApi:
    """Async client. One instance per config entry."""

    def __init__(self, session: aiohttp.ClientSession, timeout: float = 15) -> None:
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    # ------------------------------------------------------------ availability
    async def async_get_availability(
        self, country_code: str, product_id: str
    ) -> list[dict[str, Any]]:
        """Stock of one product in all stores of a country."""
        units = COUNTRY_TO_RETAIL_UNITS.get(country_code.lower(), [country_code.upper()])
        primary, *extras = units

        async def extra(unit: str) -> list[dict[str, Any]]:
            try:
                return await self._fetch_availability(unit, product_id)
            except IkeaNotFoundError:  # product simply not sold on the islands
                return []

        results = await asyncio.gather(
            self._fetch_availability(primary, product_id), *(extra(u) for u in extras)
        )
        return [item for part in results for item in part]

    async def _fetch_availability(self, unit: str, product_id: str) -> list[dict[str, Any]]:
        url = f"{INGKA_BASE_URL}/cia/availabilities/ru/{unit}"
        params = {"itemNos": product_id, "expand": "StoresList,Restocks"}
        headers = {"x-client-id": INGKA_CLIENT_ID, "accept": "application/json;version=1"}
        try:
            async with self._session.get(
                url, params=params, headers=headers, timeout=self._timeout
            ) as resp:
                if resp.status == 404:
                    raise IkeaNotFoundError(f"Artikel {product_id} unbekannt ({unit})")
                data = await resp.json(content_type=None)
                if resp.status >= 400:
                    message = (data or {}).get("message") if isinstance(data, dict) else None
                    raise IkeaApiError(message or f"HTTP {resp.status}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise IkeaApiError(f"{type(err).__name__}: {err}") from err

        if isinstance(data, dict) and data.get("errors"):
            errors = data["errors"]
            if all(isinstance(e, dict) and e.get("code") == 404 for e in errors):
                raise IkeaNotFoundError(f"Artikel {product_id} unbekannt ({unit})")
            raise IkeaApiError(errors[0].get("message") or "Unbekannter Fehler der IKEA-API")
        if not isinstance(data, dict) or not isinstance(data.get("availabilities"), list):
            raise IkeaApiError("Unerwartete Antwort der IKEA-API")
        return [p for a in data["availabilities"] if (p := self._parse_item(a))]

    @staticmethod
    def _parse_item(item: dict[str, Any]) -> dict[str, Any] | None:
        unit = item.get("classUnitKey") or {}
        option = item.get("buyingOption")
        if unit.get("classUnitType") != "STO" or not option:
            return None
        cash_carry = option.get("cashCarry") or {}
        availability = cash_carry.get("availability") or {}
        result: dict[str, Any] = {
            "bu_code": unit.get("classUnitCode"),
            "product_id": (item.get("itemKey") or {}).get("itemNo"),
            "stock": 0,
            "probability": None,
            "restock_date": None,
            "updated_at": None,
            "in_range": (cash_carry.get("range") or {}).get("inRange") is True,
            "home_delivery_in_range": (
                ((option.get("homeDelivery") or {}).get("range") or {}).get("inRange") is True
            ),
        }
        if item.get("availableForCashCarry"):
            try:
                result["stock"] = int(availability.get("quantity") or 0)
            except (TypeError, ValueError):
                result["stock"] = 0
            result["updated_at"] = _parse_dt(availability.get("updateDateTime"))
            result["probability"] = (
                ((availability.get("probability") or {}).get("thisDay") or {}).get("messageType")
            )
        restocks = availability.get("restocks") or []
        if restocks:
            result["restock_date"] = _parse_date(restocks[0].get("earliestDate"))
        return result

    # ------------------------------------------------------------ product info
    async def async_get_product_info(self, country_code: str, product_id: str) -> dict[str, Any]:
        """Name, type, image, URL and price. Never raises; returns {} on failure."""
        cc = country_code.lower()
        lang = COUNTRY_LANGUAGE.get(cc, cc)
        params = {"q": product_id, "types": "PRODUCT", "size": "5", "c": "sr", "v": "20210322"}
        try:
            async with self._session.get(
                SEARCH_URL.format(cc=cc, lang=lang),
                params=params,
                headers={"accept": "application/json"},
                timeout=self._timeout,
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            _LOGGER.debug("Product info for %s (%s) failed: %s", product_id, cc, err)
            return {}

        product = _find_product(data, product_id)
        if not product:
            return {}
        price = None
        current = ((product.get("salesPrice") or {}).get("current")) or {}
        if current.get("wholeNumber"):
            price = "".join(
                str(current.get(k) or "")
                for k in ("prefix", "wholeNumber", "separator", "decimals", "suffix")
            ).strip()
        return {
            "name": product.get("name"),
            "type": product.get("typeName"),
            "image": product.get("mainImageUrl") or product.get("contextualImageUrl"),
            "url": product.get("pipUrl"),
            "price": price,
        }


def _find_product(node: Any, item_no: str, depth: int = 0) -> dict[str, Any] | None:
    """Search the (deeply nested) search response for the product object."""
    if depth > 12 or not isinstance(node, (dict, list)):
        return None
    if isinstance(node, dict):
        if normalize_product_id(node.get("itemNo") or node.get("id") or "") == item_no and (
            node.get("mainImageUrl") or node.get("name")
        ):
            return node
        children = node.values()
    else:
        children = node
    for child in children:
        if found := _find_product(child, item_no, depth + 1):
            return found
    return None
