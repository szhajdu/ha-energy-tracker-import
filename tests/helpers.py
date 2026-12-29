"""Helpers for the tests."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from energy_tracker_api import CalculationPointDto
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.helpers.recorder import get_instance
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

BERLIN = ZoneInfo("Europe/Berlin")
GAS_ID = "11111111-aaaa-4bbb-8ccc-222222222222"
WATER_ID = "33333333-aaaa-4bbb-8ccc-444444444444"
USAGE = "energy_tracker_import:11111111_aaaa_4bbb_8ccc_222222222222_usage"
COST = "energy_tracker_import:11111111_aaaa_4bbb_8ccc_222222222222_cost"
SYNC_BUTTON = "button.gas_sync_now"
LAST_READING = "sensor.gas_last_reading"


def price(valid_from: str, value: float) -> dict[str, Any]:
    """Return a price as the form sends it."""
    return {"valid_from": valid_from, "price": value}


def daily_points(days: int, value: float) -> list[CalculationPointDto]:
    """Return the same usage for a number of days from 1 October 2025."""
    start = datetime(2025, 10, 1, tzinfo=BERLIN)
    return [
        CalculationPointDto(
            date=(start + timedelta(days=day)).astimezone(UTC),
            actual_value=value,
            actual_duration=86400,
            expected_value=value,
            expected_duration=86400,
        )
        for day in range(days)
    ]


async def stored_sums(hass: HomeAssistant, statistic_id: str) -> list[float]:
    """Return the stored cumulative totals."""
    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2020, 1, 1, tzinfo=UTC),
        None,
        {statistic_id},
        "hour",
        None,
        {"sum"},
    )
    return [round(row["sum"] or 0, 6) for row in rows.get(statistic_id, [])]


async def press_sync(hass: HomeAssistant) -> None:
    """Press the button of the gas meter."""
    await hass.services.async_call(
        "button", "press", {"entity_id": SYNC_BUTTON}, blocking=True
    )
