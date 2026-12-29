"""Constants for Energy Tracker Import."""

from datetime import timedelta
from enum import StrEnum

DOMAIN = "energy_tracker_import"

SUBENTRY_METER = "meter"

CONF_DEVICE_ID = "device_id"
CONF_FACTOR = "factor"
CONF_METER_TYPE = "meter_type"
CONF_PRICE = "price"
CONF_PRICES = "prices"
CONF_STATISTIC_KEY = "statistic_key"
CONF_UNIT = "unit"
CONF_VALID_FROM = "valid_from"

UPDATE_INTERVAL = timedelta(days=1)
RETRY_INTERVAL = timedelta(hours=1)

SCOPE_DAILY_VALUES = "read:daily-values"
SCOPES_DEVICES = {"measuring-device", "read:measuring-device"}

ENERGY_UNITS = ["kWh", "MWh", "Wh", "MJ", "GJ"]
VOLUME_UNITS = ["m³", "L", "ft³", "CCF", "gal"]


class MeterType(StrEnum):
    """What a meter measures."""

    ELECTRICITY = "electricity"
    GAS = "gas"
    WATER = "water"
    OTHER = "other"


# The first unit is the suggested one.
UNITS: dict[MeterType, list[str]] = {
    MeterType.ELECTRICITY: ENERGY_UNITS,
    MeterType.GAS: ["m³", "ft³", "CCF", "L", *ENERGY_UNITS],
    MeterType.WATER: VOLUME_UNITS,
    MeterType.OTHER: [*ENERGY_UNITS, *VOLUME_UNITS],
}


def unit_class(unit: str) -> str:
    """Return the recorder's unit class for a supported unit."""
    return "energy" if unit in ENERGY_UNITS else "volume"
