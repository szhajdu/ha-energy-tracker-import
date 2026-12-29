"""Tests for updates from older versions."""

from typing import Any
from unittest.mock import MagicMock

import pytest
from energy_tracker_api.exceptions import NetworkError
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.energy_tracker_import.const import DOMAIN, SUBENTRY_METER

from .helpers import COST, GAS_ID, USAGE, WATER_ID, daily_points, stored_sums


def old_id(device_id: str, kind: str) -> str:
    """Return a statistic ID of version 0.1.0."""
    return f"{DOMAIN}:{device_id.replace('-', '_')}_{kind}"


def old_meter(device_id: str, name: str) -> ConfigSubentryData:
    """Return a meter as version 0.1.0 stored it."""
    data: dict[str, Any] = {
        "device_id": device_id,
        "meter_type": "gas",
        "unit": "kWh",
        "prices": [],
    }
    return ConfigSubentryData(
        subentry_type=SUBENTRY_METER, title=name, unique_id=device_id, data=data
    )


def store(hass: HomeAssistant, statistic_id: str, unit: str) -> None:
    """Store statistics like version 0.1.0 did."""
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name="Old",
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class="energy" if unit == "kWh" else None,
            unit_of_measurement=unit,
        ),
        [
            StatisticData(start=point.date, state=float(day), sum=float(day))
            for day, point in enumerate(daily_points(3, 1), start=1)
        ],
    )


async def test_statistics_move_to_readable_names(
    hass: HomeAssistant, client: MagicMock
) -> None:
    for device_id in (GAS_ID, WATER_ID):
        store(hass, old_id(device_id, "usage"), "kWh")
    store(hass, old_id(GAS_ID, "cost"), "EUR")
    assert len(await stored_sums(hass, old_id(GAS_ID, "usage"))) == 3

    # Without a connection, only the migration changes something.
    client.calculations.daily_values.side_effect = NetworkError("no")
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=1,
        data={"token": "token"},
        subentries_data=[old_meter(GAS_ID, "Gas"), old_meter(WATER_ID, "Gas")],
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.minor_version == 2
    keys = [meter.data["statistic_key"] for meter in entry.subentries.values()]
    assert keys == ["gas", "gas_2"]
    for statistic_id in (USAGE, COST, f"{DOMAIN}:gas_2_usage"):
        assert await stored_sums(hass, statistic_id) == [1, 2, 3]
    for device_id in (GAS_ID, WATER_ID):
        assert await stored_sums(hass, old_id(device_id, "usage")) == []


@pytest.mark.usefixtures("client")
async def test_newer_version_is_refused(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={"token": "token"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
