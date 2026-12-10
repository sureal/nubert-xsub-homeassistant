"""Number entities for Nubert X-Sub."""

from __future__ import annotations

import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfFrequency, UnitOfSoundPressure
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NubertXSubConfigEntry
from .const import (
    LEVEL_MAX_DB,
    LEVEL_MIN_DB,
    LOW_PASS_MAX_HZ,
    LOW_PASS_MIN_HZ,
    LOW_PASS_STEP_HZ,
)
from .entity import NubertXSubEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the X-Sub number entities."""
    client = entry.runtime_data

    async_add_entities(
        [
            SubwooferLevelNumber(client, entry, "level"),
            SubwooferLowPassNumber(client, entry, "low_pass"),
        ]
    )


class SubwooferLevelNumber(NubertXSubEntity, NumberEntity):
    """Control the subwoofer level in dB."""

    _attr_translation_key = "level"
    _attr_native_min_value = LEVEL_MIN_DB
    _attr_native_max_value = LEVEL_MAX_DB
    _attr_native_step = 1
    # Relative gain in dB; no device class on purpose (not a sound pressure).
    _attr_native_unit_of_measurement = UnitOfSoundPressure.DECIBEL
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> int:
        """Return the current level in dB."""
        return self.client.level_db

    async def async_set_native_value(self, value: float) -> None:
        """Set the level in dB."""
        level = int(value)
        _LOGGER.debug("User set X-Sub level to %s dB", level)
        await self._async_command(self.client.async_set_level(level))


class SubwooferLowPassNumber(NubertXSubEntity, NumberEntity):
    """Control the low-pass frequency."""

    _attr_translation_key = "low_pass_frequency"
    _attr_native_min_value = LOW_PASS_MIN_HZ
    _attr_native_max_value = LOW_PASS_MAX_HZ
    _attr_native_step = LOW_PASS_STEP_HZ
    _attr_native_unit_of_measurement = UnitOfFrequency.HERTZ
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> int:
        """Return the current low-pass frequency in Hz."""
        return self.client.low_pass_hz

    async def async_set_native_value(self, value: float) -> None:
        """Set the low-pass frequency."""
        frequency = int(value)
        _LOGGER.debug("User set X-Sub low-pass to %s Hz", frequency)
        await self._async_command(self.client.async_set_low_pass(frequency))
