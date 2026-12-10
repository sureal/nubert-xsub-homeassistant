"""Base entity for Nubert X-Sub."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
)
from homeassistant.helpers.entity import Entity

from . import NubertXSubClient, NubertXSubConfigEntry
from .const import DEVICE_MODEL, DEVICE_NAME, DOMAIN, MANUFACTURER
from .errors import XSubConnectionError, XSubWriteError


class NubertXSubEntity(Entity):
    """Common device info and state updates for all X-Sub entities."""

    _attr_has_entity_name = True
    # State is pushed by the client (commands and BLE notifications).
    _attr_should_poll = False

    def __init__(
        self,
        client: NubertXSubClient,
        entry: NubertXSubConfigEntry,
        unique_id_suffix: str,
    ) -> None:
        """Initialize the entity."""
        self.client = client
        self._attr_unique_id = f"{entry.unique_id}_{unique_id_suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            connections={(CONNECTION_BLUETOOTH, client.address)},
            name=DEVICE_NAME,
            manufacturer=MANUFACTURER,
            model=DEVICE_MODEL,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to client updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.client.add_listener(self.async_write_ha_state)
        )

    async def _async_command(self, command: Awaitable[None]) -> None:
        """Run a client command and turn its errors into HA errors."""
        try:
            await command
        except XSubConnectionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except XSubWriteError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_value",
                translation_placeholders={"error": str(err)},
            ) from err
