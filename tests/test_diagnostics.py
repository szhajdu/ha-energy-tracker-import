"""Tests for the diagnostics."""

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from .helpers import GAS_ID, price


async def test_diagnostics_hide_private_data(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, loaded: MockConfigEntry
) -> None:
    assert await async_setup_component(hass, "diagnostics", {})
    result = await get_diagnostics_for_config_entry(hass, hass_client, loaded)
    assert result == {
        "account": {"token": "**REDACTED**"},
        "last_update_success": True,
        "last_error": None,
        "time_zone": "Europe/Berlin",
        "currency": "EUR",
        "meters": [
            {
                "name": "Gas",
                "settings": {
                    "device_id": "**REDACTED**",
                    "statistic_key": "gas",
                    "meter_type": "gas",
                    "unit": "kWh",
                    "factor": 11.0,
                    "prices": [price("2025-10-01", 0.1), price("2025-10-06", 0.2)],
                },
                "last_reading": "2025-10-10T22:00:00+00:00",
            }
        ],
    }
    assert GAS_ID not in str(result)
