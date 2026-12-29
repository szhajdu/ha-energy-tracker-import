"""Base entity for Energy Tracker Import."""

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import EnergyTrackerImportCoordinator


class MeterEntity(CoordinatorEntity[EnergyTrackerImportCoordinator]):
    """An entity that belongs to a meter."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EnergyTrackerImportCoordinator,
        meter: ConfigSubentry,
        key: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.meter = meter
        device_id = meter.data[CONF_DEVICE_ID]
        self._attr_translation_key = key
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=meter.title,
            manufacturer="Energy Tracker",
            entry_type=DeviceEntryType.SERVICE,
        )
