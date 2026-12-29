"""Config flow for Energy Tracker Import."""

import logging
import math
from collections.abc import Mapping
from datetime import date
from typing import Any, override

import probatio
from energy_tracker_api import DeviceSummaryDto, EnergyTrackerClient, TokenStatusDto
from energy_tracker_api.exceptions import (
    AuthenticationError,
    EnergyTrackerAPIError,
    ForbiddenError,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_TOKEN
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    DateSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_DEVICE_ID,
    CONF_FACTOR,
    CONF_METER_TYPE,
    CONF_PRICE,
    CONF_PRICES,
    CONF_STATISTIC_KEY,
    CONF_UNIT,
    CONF_VALID_FROM,
    DOMAIN,
    SCOPE_DAILY_VALUES,
    SCOPES_DEVICES,
    SUBENTRY_METER,
    UNITS,
    MeterType,
)
from .importer import new_statistic_key

_LOGGER = logging.getLogger(__name__)

TOKEN_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)

_NAME_HINTS = {
    MeterType.GAS: ("gas", "gaz", "gáz"),
    MeterType.WATER: ("water", "wasser", "víz", "eau", "agua", "acqua"),
    MeterType.ELECTRICITY: (
        "electr",
        "strom",
        "áram",
        "villany",
        "solar",
        "pv",
        "power",
    ),
}


def _guess_type(name: str) -> MeterType:
    """Suggest a type, the API does not tell it."""
    lowered = name.lower()
    for meter_type, hints in _NAME_HINTS.items():
        if any(hint in lowered for hint in hints):
            return meter_type
    return MeterType.OTHER


async def _check_token(token: str) -> tuple[TokenStatusDto | None, str | None]:
    """Return the token status or an error key."""
    try:
        async with EnergyTrackerClient(token) as client:
            status = await client.token.status()
    except AuthenticationError, ForbiddenError:
        return None, "invalid_auth"
    except EnergyTrackerAPIError:
        return None, "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error while checking the token")
        return None, "unknown"
    scopes = {str(scope) for scope in status.scopes}
    if SCOPE_DAILY_VALUES not in scopes or not scopes & SCOPES_DEVICES:
        return None, "missing_scopes"
    return status, None


class EnergyTrackerImportConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an Energy Tracker account."""

    VERSION = 1
    MINOR_VERSION = 2

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Meters are added to an account."""
        return {SUBENTRY_METER: MeterFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            self._async_abort_entries_match({CONF_TOKEN: token})
            status, error = await _check_token(token)
            if status:
                return self.async_create_entry(
                    title=status.display_name or "Energy Tracker",
                    data={CONF_TOKEN: token},
                )
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="user", data_schema=TOKEN_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a new token after the old one was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace a rejected token."""
        return await self._async_replace_token(
            "reauth_confirm", self._get_reauth_entry(), user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace the token."""
        return await self._async_replace_token(
            "reconfigure", self._get_reconfigure_entry(), user_input
        )

    async def _async_replace_token(
        self, step_id: str, entry: ConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            status, error = await _check_token(token)
            if status:
                if token == entry.data[CONF_TOKEN]:
                    # Nothing changes, so the update listener would not reload.
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_update_and_abort(
                    entry, data_updates={CONF_TOKEN: token}
                )
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id=step_id, data_schema=TOKEN_SCHEMA, errors=errors
        )


class MeterFlow(ConfigSubentryFlow):
    """Add or change a meter."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._devices: dict[str, DeviceSummaryDto] = {}
        self._device_id = ""
        self._title = ""
        self._type = MeterType.OTHER

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose one of the meters in the account."""
        if user_input is not None:
            self._device_id = user_input[CONF_DEVICE_ID]
            self._title = self._devices[self._device_id].name
            self._type = _guess_type(self._title)
            return await self.async_step_type()

        try:
            async with EnergyTrackerClient(
                self._get_entry().data[CONF_TOKEN]
            ) as client:
                devices = await client.devices.list_standard()
        except AuthenticationError, ForbiddenError:
            return self.async_abort(reason="invalid_auth")
        except EnergyTrackerAPIError:
            return self.async_abort(reason="cannot_connect")

        used = {
            subentry.unique_id
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            for subentry in entry.subentries.values()
        }
        self._devices = {
            device.id: device for device in devices if device.id not in used
        }
        if not self._devices:
            return self.async_abort(reason="no_meters")

        options = [
            SelectOptionDict(
                value=device.id,
                label=(
                    f"{device.name} ({device.folder_path})"
                    if device.folder_path.strip("/")
                    else device.name
                ),
            )
            for device in sorted(self._devices.values(), key=lambda item: item.name)
        ]
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_DEVICE_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=options, mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
        )

    async def async_step_type(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose what the meter measures."""
        if user_input is not None:
            self._type = MeterType(user_input[CONF_METER_TYPE])
            return await self.async_step_values()
        return self.async_show_form(
            step_id="type",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_METER_TYPE, default=self._type.value
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[item.value for item in MeterType],
                            mode=SelectSelectorMode.LIST,
                            translation_key=CONF_METER_TYPE,
                        )
                    )
                }
            ),
            description_placeholders={"meter": self._title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a meter."""
        subentry = self._get_reconfigure_subentry()
        self._device_id = subentry.data[CONF_DEVICE_ID]
        self._title = subentry.title
        self._type = MeterType(subentry.data[CONF_METER_TYPE])
        return await self.async_step_values()

    async def async_step_values(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Set unit, factor and prices."""
        reconfigure = self.source == "reconfigure"
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _validate(user_input)
            if not errors:
                data |= {
                    CONF_DEVICE_ID: self._device_id,
                    CONF_METER_TYPE: self._type.value,
                }
                if reconfigure:
                    meter = self._get_reconfigure_subentry()
                    data[CONF_STATISTIC_KEY] = meter.data[CONF_STATISTIC_KEY]
                    return self.async_update_and_abort(
                        self._get_entry(), meter, data=data
                    )
                data[CONF_STATISTIC_KEY] = new_statistic_key(self.hass, self._title)
                return self.async_create_entry(
                    title=self._title, data=data, unique_id=self._device_id
                )

        units = UNITS[self._type]
        suggested = user_input or (
            dict(self._get_reconfigure_subentry().data)
            if reconfigure
            else {CONF_UNIT: units[0]}
        )
        schema = probatio.Schema(
            {
                probatio.Required(CONF_UNIT): SelectSelector(
                    SelectSelectorConfig(
                        options=units, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                probatio.Optional(CONF_FACTOR): NumberSelector(
                    NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
                ),
                probatio.Optional(CONF_PRICES): ObjectSelector(
                    ObjectSelectorConfig(
                        multiple=True,
                        label_field=CONF_PRICE,
                        description_field=CONF_VALID_FROM,
                        translation_key=CONF_PRICES,
                        fields={
                            CONF_VALID_FROM: {
                                "required": True,
                                "selector": DateSelector(),
                            },
                            CONF_PRICE: {
                                "required": True,
                                "selector": NumberSelector(
                                    NumberSelectorConfig(
                                        step="any", mode=NumberSelectorMode.BOX
                                    )
                                ),
                            },
                        },
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="values",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders={
                "meter": self._title,
                "currency": self.hass.config.currency,
            },
        )


def _validate(user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the data to store and errors by field."""
    data: dict[str, Any] = {CONF_UNIT: user_input[CONF_UNIT]}
    errors: dict[str, str] = {}

    if (factor := user_input.get(CONF_FACTOR)) is not None:
        if not math.isfinite(factor) or factor <= 0:
            errors[CONF_FACTOR] = "invalid_factor"
        data[CONF_FACTOR] = float(factor)

    prices = sorted(
        (date.fromisoformat(item[CONF_VALID_FROM]), float(item[CONF_PRICE]))
        for item in user_input.get(CONF_PRICES, [])
    )
    if not all(math.isfinite(price) for _, price in prices):
        errors[CONF_PRICES] = "invalid_prices"
    elif len({valid_from for valid_from, _ in prices}) < len(prices):
        errors[CONF_PRICES] = "duplicate_date"
    data[CONF_PRICES] = [
        {CONF_VALID_FROM: valid_from.isoformat(), CONF_PRICE: price}
        for valid_from, price in prices
    ]
    return data, errors
