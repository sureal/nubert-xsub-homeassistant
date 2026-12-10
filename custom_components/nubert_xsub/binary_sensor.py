"""Diagnostic binary sensor for the Nubert X-Sub BLE connection."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NubertXSubConfigEntry
from .entity import NubertXSubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the connection sensor."""
    async_add_entities(
        [XSubConnectionSensor(entry.runtime_data, entry, "ble_connected")]
    )


class XSubConnectionSensor(NubertXSubEntity, BinarySensorEntity):
    """Show whether the on-demand BLE link is currently open."""

    _attr_translation_key = "ble_connection"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        """Return True while the BLE connection is open."""
        return self.client.connected
