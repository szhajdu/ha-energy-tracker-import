"""Diagnostics for Energy Tracker Import."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_TOKEN
from homeassistant.core import HomeAssistant

from .const import CONF_DEVICE_ID
from .coordinator import EnergyTrackerImportConfigEntry

TO_REDACT = {CONF_TOKEN, CONF_DEVICE_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EnergyTrackerImportConfigEntry
) -> dict[str, Any]:
    """Return the settings and the state of the last import."""
    coordinator = entry.runtime_data
    error = coordinator.last_exception
    return {
        "account": async_redact_data(entry.data, TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "last_error": repr(error) if error else None,
        "time_zone": hass.config.time_zone,
        "currency": hass.config.currency,
        "meters": [
            {
                "name": meter.title,
                "settings": async_redact_data(meter.data, TO_REDACT),
                "last_reading": state.last_reading.isoformat()
                if (state := coordinator.data.get(meter.subentry_id))
                and state.last_reading
                else None,
            }
            for meter in coordinator.meters
        ],
    }
