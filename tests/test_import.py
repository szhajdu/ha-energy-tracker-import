"""Tests for the import into the statistics."""

from datetime import timedelta
from functools import partial
from typing import Any
from unittest.mock import MagicMock

import pytest
from energy_tracker_api.exceptions import (
    AuthenticationError,
    ConflictError,
    NetworkError,
    RateLimitError,
    ResourceNotFoundError,
)
from homeassistant.components.recorder.statistics import get_metadata
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.energy_tracker_import.const import DOMAIN

from .helpers import (
    COST,
    LAST_READING,
    USAGE,
    daily_points,
    press_sync,
    stored_sums,
)


async def test_import(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry
) -> None:
    assert await stored_sums(hass, USAGE) == [22.0 * day for day in range(1, 11)]
    # Five days cost 0.1, five days 0.2 per kWh.
    assert (await stored_sums(hass, COST))[-1] == pytest.approx(33)
    assert client.calculations.daily_values.await_args.kwargs == {
        "time_zone": "Europe/Berlin"
    }

    metadata: dict[str, Any] = await get_instance(hass).async_add_executor_job(
        partial(get_metadata, hass, statistic_source=DOMAIN)
    )
    assert {
        key: (value["name"], value["unit_of_measurement"])
        for key, (_, value) in metadata.items()
    } == {USAGE: ("Gas", "kWh"), COST: ("Gas cost", "EUR")}

    state = hass.states.get(LAST_READING)
    assert state
    assert state.state == "2025-10-10T22:00:00+00:00"


async def test_changed_and_removed_readings(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry
) -> None:
    values = client.calculations.daily_values
    await stored_sums(hass, USAGE)

    values.return_value = daily_points(10, 3)
    await press_sync(hass)
    assert (await stored_sums(hass, USAGE))[-1] == 330

    values.return_value = daily_points(8, 3)
    await press_sync(hass)
    assert await stored_sums(hass, USAGE) == [33.0 * day for day in range(1, 9)]

    values.return_value = []
    await press_sync(hass)
    assert len(await stored_sums(hass, USAGE)) == 8


async def test_daily_update(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry
) -> None:
    await stored_sums(hass, USAGE)
    client.calculations.daily_values.return_value = daily_points(11, 2)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=1, minutes=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(await stored_sums(hass, USAGE)) == 11


async def test_failed_update_is_repeated_soon(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry
) -> None:
    values = client.calculations.daily_values
    values.side_effect = NetworkError("no")
    now = dt_util.utcnow() + timedelta(days=1, minutes=1)
    async_fire_time_changed(hass, now)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(LAST_READING)
    assert state
    assert state.state == "unavailable"

    values.side_effect = None
    values.reset_mock()
    async_fire_time_changed(hass, now + timedelta(hours=1, minutes=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    values.assert_awaited_once()
    assert len(await stored_sums(hass, USAGE)) == 10


@pytest.mark.parametrize(
    "error", [NetworkError("no"), RateLimitError("no", retry_after=60)]
)
async def test_button_shows_errors(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry, error: Exception
) -> None:
    client.calculations.daily_values.side_effect = error
    with pytest.raises(HomeAssistantError):
        await press_sync(hass)
    assert loaded.state is ConfigEntryState.LOADED
    assert len(await stored_sums(hass, USAGE)) == 10


async def test_button_asks_for_new_token(
    hass: HomeAssistant, client: MagicMock, loaded: MockConfigEntry
) -> None:
    client.calculations.daily_values.side_effect = AuthenticationError("no")
    with pytest.raises(HomeAssistantError):
        await press_sync(hass)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (NetworkError("no"), ConfigEntryState.SETUP_RETRY),
        (AuthenticationError("no"), ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_failed_start(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    error: Exception,
    state: ConfigEntryState,
) -> None:
    client.calculations.daily_values.side_effect = error
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is state


@pytest.mark.parametrize(
    ("error", "issue"),
    [
        (ResourceNotFoundError("no"), "meter_missing"),
        (ConflictError("no"), "meter_unusable"),
    ],
)
async def test_problem_with_one_meter_is_reported(
    hass: HomeAssistant,
    client: MagicMock,
    loaded: MockConfigEntry,
    error: Exception,
    issue: str,
) -> None:
    client.calculations.daily_values.side_effect = error
    await press_sync(hass)
    issue_id = f"meter_problem_{next(iter(loaded.subentries))}"
    reported = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert reported
    assert reported.translation_key == issue
    assert len(await stored_sums(hass, USAGE)) == 10

    client.calculations.daily_values.side_effect = None
    await press_sync(hass)
    assert not ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def test_unload(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED
    assert len(await stored_sums(hass, USAGE)) == 10
