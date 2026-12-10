"""Switch entities for Nubert X-Sub."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NubertXSubConfigEntry
from .entity import NubertXSubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up switch entities."""
    async_add_entities(
        [SubwooferPowerSwitch(entry.runtime_data, entry, "power")]
    )


class SubwooferPowerSwitch(NubertXSubEntity, SwitchEntity):
    """Turn the subwoofer on and off."""

    _attr_translation_key = "power"

    @property
    def is_on(self) -> bool:
        """Return the assumed power state."""
        return self.client.power

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the subwoofer on."""
        await self._async_command(self.client.async_set_power(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the subwoofer off."""
        await self._async_command(self.client.async_set_power(False))
