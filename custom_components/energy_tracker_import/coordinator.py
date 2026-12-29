"""Fetch daily values from Energy Tracker and import them."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import override

from energy_tracker_api import EnergyTrackerClient
from energy_tracker_api.exceptions import (
    AuthenticationError,
    ConflictError,
    EnergyTrackerAPIError,
    ForbiddenError,
    RateLimitError,
    ResourceNotFoundError,
    ValidationError,
)
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_ID,
    CONF_FACTOR,
    CONF_PRICE,
    CONF_PRICES,
    CONF_STATISTIC_KEY,
    CONF_UNIT,
    CONF_VALID_FROM,
    DOMAIN,
    RETRY_INTERVAL,
    SUBENTRY_METER,
    UPDATE_INTERVAL,
    unit_class,
)
from .importer import async_import_rows, statistic_ids
from .series import Price, build_series

_LOGGER = logging.getLogger(__name__)

type EnergyTrackerImportConfigEntry = ConfigEntry[EnergyTrackerImportCoordinator]


@dataclass(frozen=True, slots=True)
class MeterState:
    """Result of the last import of a meter."""

    last_reading: datetime | None


class EnergyTrackerImportCoordinator(DataUpdateCoordinator[dict[str, MeterState]]):
    """Import all meters of an account once a day."""

    config_entry: EnergyTrackerImportConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._lock = asyncio.Lock()

    @property
    def meters(self) -> list[ConfigSubentry]:
        """Return the configured meters."""
        return [
            subentry
            for subentry in self.config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_METER
        ]

    @override
    async def _async_update_data(self) -> dict[str, MeterState]:
        """Import every meter."""
        previous = self.data or {}
        data: dict[str, MeterState] = {}
        # Try again soon after a failure instead of a day later.
        self.update_interval = RETRY_INTERVAL
        for meter in self.meters:
            state = await self._async_import(meter)
            data[meter.subentry_id] = (
                state or previous.get(meter.subentry_id) or MeterState(None)
            )
        self.update_interval = UPDATE_INTERVAL
        return data

    async def async_sync_meter(self, meter: ConfigSubentry) -> None:
        """Import a single meter now."""
        if state := await self._async_import(meter):
            self.async_set_updated_data({**(self.data or {}), meter.subentry_id: state})

    async def _async_import(self, meter: ConfigSubentry) -> MeterState | None:
        """Import a meter. Returns None if only this meter has a problem."""
        device_id: str = meter.data[CONF_DEVICE_ID]
        issue_id = f"meter_problem_{meter.subentry_id}"
        try:
            async with (
                self._lock,
                EnergyTrackerClient(self.config_entry.data[CONF_TOKEN]) as client,
            ):
                points = await client.calculations.daily_values(
                    device_id, time_zone=self.hass.config.time_zone
                )
        except (AuthenticationError, ForbiddenError) as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except RateLimitError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                retry_after=err.retry_after,
            ) from err
        except (ResourceNotFoundError, ConflictError, ValidationError) as err:
            _LOGGER.warning("Could not import meter %s: %s", meter.title, err)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=(
                    "meter_missing"
                    if isinstance(err, ResourceNotFoundError)
                    else "meter_unusable"
                ),
                translation_placeholders={"meter": meter.title},
            )
            return None
        except EnergyTrackerAPIError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)

        series = build_series(
            points,
            factor=meter.data.get(CONF_FACTOR) or 1.0,
            prices=[
                Price(date.fromisoformat(item[CONF_VALID_FROM]), item[CONF_PRICE])
                for item in meter.data.get(CONF_PRICES, [])
            ],
            time_zone=dt_util.get_default_time_zone(),
        )
        if not series.usage:
            # Too few readings. Keep what was imported before.
            return MeterState(series.last_reading)

        usage_id, cost_id = statistic_ids(meter.data[CONF_STATISTIC_KEY])
        unit: str = meter.data[CONF_UNIT]
        written = await async_import_rows(
            self.hass,
            statistic_id=usage_id,
            name=meter.title,
            unit=unit,
            unit_class=unit_class(unit),
            rows=series.usage,
        )
        written += await async_import_rows(
            self.hass,
            statistic_id=cost_id,
            name=f"{meter.title} cost",
            unit=self.hass.config.currency,
            unit_class=None,
            rows=series.cost,
        )
        _LOGGER.debug("Imported meter %s, %s rows written", meter.title, written)
        return MeterState(series.last_reading)
