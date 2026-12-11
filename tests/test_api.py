"""Parsing of IKEA availability responses."""

from datetime import date

import pytest

from custom_components.ikea_availability.api import IkeaApi


def _raw(restocks):
    return {
        "classUnitKey": {"classUnitType": "STO", "classUnitCode": "324"},
        "itemKey": {"itemNo": "00263850"},
        "availableForCashCarry": True,
        "buyingOption": {
            "cashCarry": {
                "range": {"inRange": True},
                "availability": {"quantity": 0, "restocks": restocks},
            }
        },
    }


@pytest.mark.parametrize(
    ("earliest", "expected"),
    [
        ("2026-12-16", date(2026, 12, 16)),  # format of the live API
        ("2026-12-16T00:00:00Z", date(2026, 12, 16)),  # tolerated timestamp
        ("garbage", None),
        (None, None),
    ],
)
def test_restock_date_is_plain_date(earliest, expected) -> None:
    restocks = [{"earliestDate": earliest, "latestDate": "2026-12-23"}]
    item = IkeaApi._parse_item(_raw(restocks))
    assert item["restock_date"] == expected


def test_no_restocks() -> None:
    assert IkeaApi._parse_item(_raw([]))["restock_date"] is None
