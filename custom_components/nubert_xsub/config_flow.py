"""Config flow for Nubert X-Sub."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import (
    ADVERTISEMENT_SERVICE_UUID,
    DOMAIN,
    IDLE_DISCONNECT_MAX_SECONDS,
    IDLE_DISCONNECT_MIN_SECONDS,
    IDLE_DISCONNECT_SECONDS,
    OPT_HOMEKIT_LIGHTS,
    OPT_IDLE_DISCONNECT,
)

_LOGGER = logging.getLogger(__name__)


def _entry_title(address: str) -> str:
    """Return a title that tells several X-Subs apart."""
    return f"Nubert X-Sub {address.replace(':', '')[-4:].upper()}"


class NubertXSubConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Nubert X-Sub."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovery_info: BluetoothServiceInfoBleak | None = None
        self._discovered: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> NubertXSubOptionsFlow:
        """Return the options flow."""
        return NubertXSubOptionsFlow()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a discovered X-Sub; ask the user before adding it."""
        address = discovery_info.address

        _LOGGER.debug(
            "Bluetooth discovery: name=%s address=%s service_uuids=%s",
            discovery_info.name,
            address,
            discovery_info.service_uuids,
        )

        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        self._discovery_info = discovery_info
        self.context["title_placeholders"] = {"name": _entry_title(address)}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the setup of a discovered X-Sub."""
        assert self._discovery_info is not None
        address = self._discovery_info.address

        if user_input is not None:
            return self.async_create_entry(
                title=_entry_title(address),
                data={CONF_ADDRESS: address},
            )

        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={
                "name": _entry_title(address),
                "address": address,
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick one of the X-Subs Home Assistant can see."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            _LOGGER.debug("User selected X-Sub %s", address)

            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=_entry_title(address),
                data={CONF_ADDRESS: address},
            )

        configured = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if (
                ADVERTISEMENT_SERVICE_UUID in info.service_uuids
                and info.address not in configured
            ):
                self._discovered[info.address] = (
                    f"{info.name or 'Nubert X-Sub'} ({info.address})"
                )

        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_ADDRESS): vol.In(self._discovered)}
            ),
        )


class NubertXSubOptionsFlow(OptionsFlow):
    """Options for an X-Sub entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    OPT_HOMEKIT_LIGHTS: bool(user_input[OPT_HOMEKIT_LIGHTS]),
                    OPT_IDLE_DISCONNECT: int(user_input[OPT_IDLE_DISCONNECT]),
                }
            )

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        OPT_HOMEKIT_LIGHTS,
                        default=options.get(OPT_HOMEKIT_LIGHTS, True),
                    ): bool,
                    vol.Required(
                        OPT_IDLE_DISCONNECT,
                        default=options.get(
                            OPT_IDLE_DISCONNECT, IDLE_DISCONNECT_SECONDS
                        ),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=IDLE_DISCONNECT_MIN_SECONDS,
                            max=IDLE_DISCONNECT_MAX_SECONDS,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="s",
                        )
                    ),
                }
            ),
        )
