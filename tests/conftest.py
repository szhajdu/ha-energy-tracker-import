"""Shared fixtures."""

import logging
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from energy_tracker_api import DeviceSummaryDto, EnergyTrackerClient, TokenStatusDto
from homeassistant.components.recorder.core import Recorder
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_TOKEN
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.energy_tracker_import.const import DOMAIN, SUBENTRY_METER

from .helpers import GAS_ID, WATER_ID, daily_points, price

# The test package logs every SQL statement.
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


@pytest.fixture(autouse=True)
async def _home_assistant(
    recorder_mock: Recorder, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Prepare Home Assistant. The recorder has to be requested before hass."""
    await hass.config.async_update(time_zone="Europe/Berlin", currency="EUR")


@pytest.fixture
def client() -> Generator[MagicMock]:
    """Replace the client of the Energy Tracker API."""
    mock = MagicMock(spec=EnergyTrackerClient)
    mock.__aenter__.return_value = mock
    mock.token = MagicMock(
        status=AsyncMock(
            return_value=TokenStatusDto(
                "Home", ["read:measuring-device", "read:daily-values"]
            )
        )
    )
    mock.devices = MagicMock(
        list_standard=AsyncMock(
            return_value=[
                DeviceSummaryDto(WATER_ID, "Water", "/cellar"),
                DeviceSummaryDto(GAS_ID, "Gas", "/"),
            ]
        )
    )
    mock.calculations = MagicMock(
        daily_values=AsyncMock(return_value=daily_points(10, 2.0))
    )
    package = "custom_components.energy_tracker_import"
    with (
        patch(f"{package}.config_flow.EnergyTrackerClient", return_value=mock),
        patch(f"{package}.coordinator.EnergyTrackerClient", return_value=mock),
    ):
        yield mock


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return an account with a gas meter."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Home",
        minor_version=2,
        data={CONF_TOKEN: "token"},
        subentries_data=[
            ConfigSubentryData(
                subentry_type=SUBENTRY_METER,
                title="Gas",
                unique_id=GAS_ID,
                data={
                    "device_id": GAS_ID,
                    "statistic_key": "gas",
                    "meter_type": "gas",
                    "unit": "kWh",
                    "factor": 11.0,
                    "prices": [price("2025-10-01", 0.1), price("2025-10-06", 0.2)],
                },
            )
        ],
    )


@pytest.fixture
async def loaded(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the account after it was set up."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
