"""Import meter data from Energy Tracker into long-term statistics."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from .const import CONF_DEVICE_ID, CONF_STATISTIC_KEY
from .coordinator import EnergyTrackerImportConfigEntry, EnergyTrackerImportCoordinator
from .importer import async_move_statistics, new_statistic_key

PLATFORMS = [Platform.BUTTON, Platform.SENSOR]


async def async_setup_entry(
    hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
) -> bool:
    """Set up an Energy Tracker account."""
    coordinator = EnergyTrackerImportCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Keep the daily import running even if all entities are disabled.
    entry.async_on_unload(coordinator.async_add_listener(lambda: None))
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_migrate_entry(
    hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
) -> bool:
    """Migrate data of an older version."""
    if entry.minor_version == 1:
        # 0.1.0 used the device ID of Energy Tracker in the statistic IDs.
        for meter in list(entry.subentries.values()):
            key = new_statistic_key(hass, meter.title)
            await async_move_statistics(hass, slugify(meter.data[CONF_DEVICE_ID]), key)
            hass.config_entries.async_update_subentry(
                entry, meter, data={**meter.data, CONF_STATISTIC_KEY: key}
            )
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
) -> bool:
    """Unload an Energy Tracker account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(
    hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
) -> None:
    """Reload after the token or a meter changed."""
    await hass.config_entries.async_reload(entry.entry_id)
