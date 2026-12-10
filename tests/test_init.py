"""Tests for setup, unload, entities and diagnostics."""

from __future__ import annotations

import pytest
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubert_xsub.const import DOMAIN
from custom_components.nubert_xsub.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import ADDRESS, FakeBle, FakeBleakClient

POWER = "switch.nubert_x_sub_power"
LEVEL = "number.nubert_x_sub_level"
LEVEL_LIGHT = "light.nubert_x_sub_level"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities_always_available(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """All control entities are available without a BLE connection."""
    await _setup(hass, mock_entry)
    for entity_id in (POWER, LEVEL, LEVEL_LIGHT, "number.nubert_x_sub_low_pass_frequency"):
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert state.state != "unavailable", entity_id
    assert hass.states.get(POWER).state == STATE_OFF
    assert hass.states.get(LEVEL).state == "-6"


async def test_obsolete_connection_switch_is_removed(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """The old manual BLE connection switch is removed on setup."""
    mock_entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "switch", DOMAIN, f"{ADDRESS}_ble_connection", config_entry=mock_entry
    )
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert not ent_reg.async_get_entity_id("switch", DOMAIN, f"{ADDRESS}_ble_connection")


async def test_service_calls_send_commands(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Service calls on the entities reach the device."""
    await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]

    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
    )
    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: LEVEL, "value": 2}, blocking=True
    )
    await hass.services.async_call(
        "light", "turn_on", {ATTR_ENTITY_ID: LEVEL_LIGHT, "brightness": 3}, blocking=True
    )

    assert ble.writes == [
        bytes((0x1F, 0x01, 0x00)),
        bytes((0x0B, 0x01, 17)),
        bytes((0x0B, 0x01, 0)),  # 1 % in Apple Home -> lowest level
    ]
    assert hass.states.get(POWER).state == STATE_ON
    assert hass.states.get(LEVEL).state == "-15"


async def test_connection_error_is_translated(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """An unreachable X-Sub raises a translated HomeAssistantError."""
    await _setup(hass, mock_entry)
    fake_ble.plan = [TimeoutError()]

    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(
            "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
        )
    assert exc.value.translation_key == "cannot_connect"
    assert hass.states.get(POWER).state == STATE_OFF


async def test_invalid_value_is_translated(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """A value the device does not support raises ServiceValidationError."""
    await _setup(hass, mock_entry)
    # 37 Hz is inside min/max but not on the 5 Hz grid of the device.
    with pytest.raises(ServiceValidationError) as exc:
        await hass.services.async_call(
            "number",
            "set_value",
            {ATTR_ENTITY_ID: "number.nubert_x_sub_low_pass_frequency", "value": 37},
            blocking=True,
        )
    assert exc.value.translation_key == "invalid_value"
    assert fake_ble.calls == []


async def test_unload(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Unloading disconnects the BLE link."""
    await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
    )
    assert ble.is_connected

    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert not ble.is_connected


async def test_diagnostics(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Diagnostics include the state and redact the address."""
    await _setup(hass, mock_entry)
    diag = await async_get_config_entry_diagnostics(hass, mock_entry)

    assert diag["entry"]["data"]["address"] == "**REDACTED**"
    assert diag["entry"]["unique_id"] == "**REDACTED**"
    assert ADDRESS not in str(diag)
    assert diag["client"] == {
        "connected": False,
        "idle_disconnect_seconds": 60,
        "pending_commands": [],
        "last_failure": None,
    }
    assert diag["assumed_state"] == {
        "power": False,
        "level_db": -6,
        "low_pass_hz": 60,
    }
