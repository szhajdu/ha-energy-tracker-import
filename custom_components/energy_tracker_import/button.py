"""Buttons for Energy Tracker Import."""

from typing import override

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EnergyTrackerImportConfigEntry
from .entity import MeterEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyTrackerImportConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the button of each meter."""
    coordinator = entry.runtime_data
    for meter in coordinator.meters:
        async_add_entities(
            [SyncButton(coordinator, meter, "sync")],
            config_subentry_id=meter.subentry_id,
        )


class SyncButton(MeterEntity, ButtonEntity):
    """Import the meter now."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    @override
    def available(self) -> bool:
        """Allow a retry after a failed import."""
        return True

    @override
    async def async_press(self) -> None:
        """Import the meter."""
        try:
            await self.coordinator.async_sync_meter(self.meter)
        except ConfigEntryAuthFailed:
            self.coordinator.config_entry.async_start_reauth(self.hass)
            raise
