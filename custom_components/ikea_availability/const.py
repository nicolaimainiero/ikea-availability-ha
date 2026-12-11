"""Constants for the IKEA Availability integration."""

from __future__ import annotations

DOMAIN = "ikea_availability"
VERSION = "2.0.0"

CONF_STORES = "stores"
CONF_PRODUCTS = "products"
CONF_SCAN_INTERVAL = "scan_interval"  # minutes
CONF_FETCH_PRODUCT_INFO = "fetch_product_info"

DEFAULT_SCAN_INTERVAL = 15
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 1440
DEFAULT_FETCH_PRODUCT_INFO = True

# Product name, image and price rarely change: refresh them once a day.
PRODUCT_INFO_TTL_SECONDS = 24 * 60 * 60

CARD_FILENAME = "ikea-availability-card.js"
CARD_URL_BASE = f"/{DOMAIN}/frontend"
