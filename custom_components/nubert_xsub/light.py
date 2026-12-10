"""Light entities for controlling Nubert X-Sub settings through HomeKit."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NubertXSubConfigEntry
from .const import (
    DOMAIN,
    LEVEL_OFFSET_DB,
    LIGHT_VALUE_MAX,
    LOW_PASS_MIN_HZ,
    LOW_PASS_STEP_HZ,
    OPT_HOMEKIT_LIGHTS,
)
from .entity import NubertXSubEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the X-Sub light entities (if enabled in the options)."""
    client = entry.runtime_data

    if not entry.options.get(OPT_HOMEKIT_LIGHTS, True):
        # Remove the registry entries so the lights also disappear from
        # HomeKit; re-enabling recreates them with the same unique IDs.
        ent_reg = er.async_get(hass)
        for suffix in ("level_light", "low_pass_light"):
            if entity_id := ent_reg.async_get_entity_id(
                "light", DOMAIN, f"{entry.unique_id}_{suffix}"
            ):
                ent_reg.async_remove(entity_id)
                _LOGGER.debug("Removed %s (HomeKit lights disabled)", entity_id)
        return

    async_add_entities(
        [
            XSubLevelLight(client, entry, "level_light"),
            XSubLowPassLight(client, entry, "low_pass_light"),
        ]
    )


class XSubSettingLight(NubertXSubEntity, LightEntity):
    """Base class for slider-only X-Sub light entities."""

    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS

    @property
    def is_on(self) -> bool:
        """Always report the pseudo-light as on."""
        return True

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ignore turn-off requests; this entity is a parameter slider."""
        _LOGGER.debug("Ignoring turn-off request for %s", self.entity_id)

    def _brightness_for_value(self, value: int) -> int:
        """Convert a device step (0–21) to HA brightness (0–255)."""
        return round(value * 255 / LIGHT_VALUE_MAX)

    def _value_for_brightness(self, brightness: int) -> int:
        """Convert HA brightness (0–255) to a device step (0–21)."""
        bounded_brightness = max(0, min(255, brightness))
        return round(bounded_brightness * LIGHT_VALUE_MAX / 255)


class XSubLevelLight(XSubSettingLight):
    """Control the X-Sub level using a light brightness slider."""

    _attr_translation_key = "level"

    @property
    def brightness(self) -> int:
        """Return the current level as HA light brightness."""
        value = self.client.level_db + LEVEL_OFFSET_DB
        return self._brightness_for_value(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the level from the requested brightness."""
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness is None:
            return

        level_db = self._value_for_brightness(int(brightness)) - LEVEL_OFFSET_DB
        _LOGGER.debug("User set X-Sub level light to %s dB", level_db)
        await self._async_command(self.client.async_set_level(level_db))


class XSubLowPassLight(XSubSettingLight):
    """Control the X-Sub low-pass frequency using a light brightness slider."""

    _attr_translation_key = "low_pass_frequency"

    @property
    def brightness(self) -> int:
        """Return the current frequency as HA light brightness."""
        value = (
            self.client.low_pass_hz - LOW_PASS_MIN_HZ
        ) // LOW_PASS_STEP_HZ
        return self._brightness_for_value(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the low-pass frequency from the requested brightness."""
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness is None:
            return

        value = self._value_for_brightness(int(brightness))
        frequency_hz = LOW_PASS_MIN_HZ + value * LOW_PASS_STEP_HZ
        _LOGGER.debug("User set X-Sub low-pass light to %s Hz", frequency_hz)
        await self._async_command(self.client.async_set_low_pass(frequency_hz))

