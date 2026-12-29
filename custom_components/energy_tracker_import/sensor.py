"""Sensors for Energy Tracker Import."""

from datetime import datetime
from typing import override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EnergyTrackerImportConfigEntry
from .entity import MeterEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyTrackerImportConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of each meter."""
    coordinator = entry.runtime_data
    for meter in coordinator.meters:
        async_add_entities(
            [LastReadingSensor(coordinator, meter, "last_reading")],
            config_subentry_id=meter.subentry_id,
        )


class LastReadingSensor(MeterEntity, SensorEntity):
    """When the meter was read last."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    @override
    def native_value(self) -> datetime | None:
        """Return the time of the last reading."""
        state = self.coordinator.data.get(self.meter.subentry_id)
        return state.last_reading if state else None
