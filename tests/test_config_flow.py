"""Tests for the forms."""

from typing import Any
from unittest.mock import MagicMock

import pytest
from energy_tracker_api import DeviceSummaryDto, TokenStatusDto
from energy_tracker_api.exceptions import AuthenticationError, NetworkError
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.energy_tracker_import.const import DOMAIN

from .helpers import COST, GAS_ID, USAGE, WATER_ID, price, stored_sums


async def test_add_account(hass: HomeAssistant, client: MagicMock) -> None:
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": " token "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home"
    assert result["data"] == {"token": "token"}


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (AuthenticationError("no"), "invalid_auth"),
        (NetworkError("no"), "cannot_connect"),
        (RuntimeError("no"), "unknown"),
        ([TokenStatusDto("Home", ["read:daily-values"])], "missing_scopes"),
        ([TokenStatusDto("Home", ["measuring-device"])], "missing_scopes"),
    ],
)
async def test_unusable_token_can_be_corrected(
    hass: HomeAssistant, client: MagicMock, status: Any, error: str
) -> None:
    client.token.status.side_effect = status
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "token"}
    )
    assert result["errors"] == {"base": error}

    client.token.status.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "token"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_token_is_used_only_once(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "token"}
    )
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize("token", ["token", "new"])
@pytest.mark.parametrize("source", ["reauth", "reconfigure"])
async def test_replace_token(
    hass: HomeAssistant,
    client: MagicMock,
    loaded: MockConfigEntry,
    source: str,
    token: str,
) -> None:
    client.calculations.daily_values.reset_mock()
    start = (
        loaded.start_reauth_flow
        if source == "reauth"
        else loaded.start_reconfigure_flow
    )
    flow = await start(hass)

    client.token.status.side_effect = AuthenticationError("no")
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": token}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    client.token.status.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": token}
    )
    await hass.async_block_till_done()
    assert result["reason"] == f"{source}_successful"
    assert loaded.data == {"token": token}
    client.calculations.daily_values.assert_awaited_once()


async def test_add_meter(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    flows = hass.config_entries.subentries
    flow = await flows.async_init(
        (loaded.entry_id, "meter"), context={"source": SOURCE_USER}
    )
    schema = flow["data_schema"]
    assert schema is not None
    options = schema.schema["device_id"].config["options"]
    assert options == [{"value": WATER_ID, "label": "Water (/cellar)"}]

    step = await flows.async_configure(flow["flow_id"], {"device_id": WATER_ID})
    assert step["step_id"] == "type"
    assert step["data_schema"] is not None
    assert step["data_schema"]({}) == {"meter_type": "water"}

    step = await flows.async_configure(flow["flow_id"], {"meter_type": "water"})
    assert step["step_id"] == "values"

    result = await flows.async_configure(
        flow["flow_id"],
        {"unit": "m³", "prices": [price("2026-01-01", 3), price("2025-01-01", 2)]},
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    meter = next(m for m in loaded.subentries.values() if m.unique_id == WATER_ID)
    assert meter.title == "Water"
    assert meter.data == {
        "device_id": WATER_ID,
        "statistic_key": "water",
        "meter_type": "water",
        "unit": "m³",
        "prices": [price("2025-01-01", 2), price("2026-01-01", 3)],
    }
    assert hass.states.get("button.water_sync_now")

    flow = await flows.async_init(
        (loaded.entry_id, "meter"), context={"source": SOURCE_USER}
    )
    assert flow["reason"] == "no_meters"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (AuthenticationError("no"), "invalid_auth"),
        (NetworkError("no"), "cannot_connect"),
    ],
)
async def test_meters_cannot_be_listed(
    hass: HomeAssistant,
    client: MagicMock,
    loaded: MockConfigEntry,
    error: Exception,
    reason: str,
) -> None:
    client.devices.list_standard.side_effect = error
    flow = await hass.config_entries.subentries.async_init(
        (loaded.entry_id, "meter"), context={"source": SOURCE_USER}
    )
    assert flow["reason"] == reason


@pytest.mark.parametrize(
    ("values", "errors"),
    [
        ({"factor": 0}, {"factor": "invalid_factor"}),
        ({"prices": [price("2026-01-01", 1)] * 2}, {"prices": "duplicate_date"}),
        ({"prices": [price("2026-01-01", float("nan"))]}, {"prices": "invalid_prices"}),
    ],
)
async def test_wrong_values_are_explained(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    values: dict[str, Any],
    errors: dict[str, str],
) -> None:
    flow = await loaded.start_subentry_reconfigure_flow(
        hass, next(iter(loaded.subentries))
    )
    result = await hass.config_entries.subentries.async_configure(
        flow["flow_id"], {"unit": "kWh", **values}
    )
    assert result["errors"] == errors


async def test_change_meter(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    assert (await stored_sums(hass, USAGE))[-1] == 220
    assert await stored_sums(hass, COST)

    flow = await loaded.start_subentry_reconfigure_flow(
        hass, next(iter(loaded.subentries))
    )
    result = await hass.config_entries.subentries.async_configure(
        flow["flow_id"], {"unit": "m³"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    meter = next(iter(loaded.subentries.values()))
    assert meter.data == {
        "device_id": GAS_ID,
        "statistic_key": "gas",
        "meter_type": "gas",
        "unit": "m³",
        "prices": [],
    }
    assert (await stored_sums(hass, USAGE))[-1] == 20
    assert await stored_sums(hass, COST) == []


@pytest.mark.parametrize(
    ("name", "meter_type"),
    [("Gaszähler", "gas"), ("Víz", "water"), ("Solar", "electricity"), ("X", "other")],
)
async def test_type_is_suggested(
    hass: HomeAssistant,
    client: MagicMock,
    loaded: MockConfigEntry,
    name: str,
    meter_type: str,
) -> None:
    client.devices.list_standard.return_value = [DeviceSummaryDto("id", name, "/")]
    flows = hass.config_entries.subentries
    flow = await flows.async_init(
        (loaded.entry_id, "meter"), context={"source": SOURCE_USER}
    )
    step = await flows.async_configure(flow["flow_id"], {"device_id": "id"})
    assert step["data_schema"] is not None
    assert step["data_schema"]({}) == {"meter_type": meter_type}


@pytest.mark.parametrize(
    ("name", "key"), [("Gas", "gas_2"), ("Gaszähler 1.OG", "gaszahler_1_og")]
)
async def test_statistics_get_a_readable_unique_name(
    hass: HomeAssistant,
    client: MagicMock,
    loaded: MockConfigEntry,
    name: str,
    key: str,
) -> None:
    client.devices.list_standard.return_value = [DeviceSummaryDto("id", name, "/")]
    flows = hass.config_entries.subentries
    flow = await flows.async_init(
        (loaded.entry_id, "meter"), context={"source": SOURCE_USER}
    )
    for values in ({"device_id": "id"}, {"meter_type": "gas"}, {"unit": "m³"}):
        await flows.async_configure(flow["flow_id"], values)
    await hass.async_block_till_done()
    meter = next(m for m in loaded.subentries.values() if m.unique_id == "id")
    assert meter.data["statistic_key"] == key
    assert await stored_sums(hass, f"energy_tracker_import:{key}_usage")
    assert (await stored_sums(hass, USAGE))[-1] == 220
