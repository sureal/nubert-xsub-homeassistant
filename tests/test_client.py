"""Tests for the on-demand BLE client."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.nubert_xsub import NubertXSubClient
from custom_components.nubert_xsub.errors import (
    XSubConnectionError,
    XSubWriteError,
)

from .conftest import FakeBle, FakeBleakClient

LEVEL_WRITE = 0x0B
LOW_PASS_WRITE = 0x29
POWER_WRITE = 0x1F


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> NubertXSubClient:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def test_setup_does_not_connect(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Setting up the entry must not open a BLE connection."""
    client = await _setup(hass, mock_entry)
    assert fake_ble.calls == []
    assert client.connected is False
    assert hass.states.get("switch.nubert_x_sub_power").state != "unavailable"


async def test_command_connects_writes_and_idles_out(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """A command connects on demand and the link closes after the idle time."""
    client = await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]

    await client.async_set_level(3)

    assert ble.writes == [bytes((LEVEL_WRITE, 0x01, 18))]
    assert client.level_db == 3
    assert client.connected

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert not client.connected
    assert not ble.is_connected


async def test_follow_up_command_reuses_connection(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Commands within the idle time share one connection."""
    client = await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]

    await client.async_set_power(True)
    await client.async_set_low_pass(80)

    assert len(fake_ble.calls) == 1
    assert ble.writes == [
        bytes((POWER_WRITE, 0x01, 0x00)),
        bytes((LOW_PASS_WRITE, 0x01, 9)),
    ]


async def test_stale_gatt_cache_is_cleared(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """A missing characteristic in the cache triggers a fresh discovery."""
    client = await _setup(hass, mock_entry)
    stale = FakeBleakClient(has_characteristic=False)
    fresh = FakeBleakClient()
    fake_ble.plan = [stale, fresh]

    await client.async_set_power(True)

    assert [c["use_services_cache"] for c in fake_ble.calls] == [True, False]
    assert stale.cache_cleared and not stale.is_connected
    assert fresh.writes


async def test_write_failure_reconnects_and_retries(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """A failed write drops the link, reconnects and sends once more."""
    client = await _setup(hass, mock_entry)
    broken = FakeBleakClient(fail_write=True)
    good = FakeBleakClient()
    fake_ble.plan = [broken, good]

    await client.async_set_level(-15)

    assert not broken.is_connected
    assert good.writes == [bytes((LEVEL_WRITE, 0x01, 0))]
    assert client.level_db == -15


async def test_second_write_failure_raises(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Two failed writes raise and leave the assumed state unchanged."""
    client = await _setup(hass, mock_entry)
    fake_ble.plan = [
        FakeBleakClient(fail_write=True),
        FakeBleakClient(fail_write=True),
    ]

    with pytest.raises(XSubWriteError):
        await client.async_set_power(True)

    assert client.power is False
    assert not client.connected


async def test_queued_commands_fail_together(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Commands waiting during a failed connect fail without own attempts."""
    client = await _setup(hass, mock_entry)
    fake_ble.plan = [TimeoutError()]

    results = await asyncio.gather(
        client.async_set_power(True),
        client.async_set_level(1),
        client.async_set_low_pass(60),
        return_exceptions=True,
    )

    assert len(fake_ble.calls) == 1
    assert all(isinstance(r, XSubConnectionError) for r in results)

    # A later command tries again.
    good = FakeBleakClient()
    fake_ble.plan = [good]
    await client.async_set_level(2)
    assert good.writes


async def test_slider_values_are_coalesced(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Values queued while busy collapse into the latest one per setting."""
    client = await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]

    await asyncio.gather(*(client.async_set_level(v) for v in (-5, -4, -3)))

    assert ble.writes[-1] == bytes((LEVEL_WRITE, 0x01, 12))
    assert len(ble.writes) < 3
    assert client.level_db == -3


async def test_cancelled_connect_is_cleaned_up(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Cancelling during connect closes the half-open connection."""
    client = await _setup(hass, mock_entry)
    hanging = FakeBleakClient(hang_on_notify=True)
    fake_ble.plan = [hanging]

    task = hass.async_create_task(client.async_set_power(True))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert not hanging.is_connected
    assert not client.connected


@pytest.mark.parametrize(
    ("payload", "attr", "expected"),
    [
        ((0x1E, 0x01, 0x00), "power", True),
        ((0x1E, 0x01, 0x01), "power", False),
        ((0x0A, 0x01, 0x00), "level_db", -15),
        ((0x0A, 0x01, 0x15), "level_db", 6),
        ((0x28, 0x01, 0x00), "low_pass_hz", 35),
        ((0x28, 0x01, 0x15), "low_pass_hz", 140),
    ],
)
async def test_notifications_update_state(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    fake_ble: FakeBle,
    payload: tuple[int, ...],
    attr: str,
    expected: object,
) -> None:
    """Notifications from the device update the assumed state."""
    client = await _setup(hass, mock_entry)
    client._notification_callback(None, bytearray(payload))
    assert getattr(client, attr) == expected


@pytest.mark.parametrize(
    "payload",
    [(0x0A, 0x01, 0x16), (0x28, 0x01, 0x16), (0x0A, 0x02, 0x01), (0x0A, 0x01)],
)
async def test_invalid_notifications_are_ignored(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    fake_ble: FakeBle,
    payload: tuple[int, ...],
) -> None:
    """Out-of-range or malformed notifications do not change the state."""
    client = await _setup(hass, mock_entry)
    before = (client.power, client.level_db, client.low_pass_hz)
    client._notification_callback(None, bytearray(payload))
    assert (client.power, client.level_db, client.low_pass_hz) == before


async def test_invalid_values_are_rejected(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Values outside the device range raise ValueError without connecting."""
    client = await _setup(hass, mock_entry)
    for coro in (
        client.async_set_level(7),
        client.async_set_low_pass(30),
        client.async_set_low_pass(37),
    ):
        with pytest.raises(ValueError):
            await coro
    assert fake_ble.calls == []


STATE_QUERY = bytes((0x40, 0x03, 0x1E, 0x0A, 0x28))


async def test_state_is_read_after_connecting(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """The first thing after connecting is a state query; HA shows the result."""
    client = await _setup(hass, mock_entry)
    # Device is on, at -2 dB and 40 Hz; HA still assumes the defaults.
    ble = FakeBleakClient(device_state={0x1E: 0x00, 0x0A: 0x0D, 0x28: 0x01})
    fake_ble.plan = [ble]

    await client.async_set_low_pass(80)

    assert ble.queries == [STATE_QUERY]
    assert client.power is True
    assert client.level_db == -2
    assert client.low_pass_hz == 80  # the command itself wins
    await hass.async_block_till_done()
    assert hass.states.get("switch.nubert_x_sub_power").state == "on"
    assert hass.states.get("number.nubert_x_sub_level").state == "-2"


async def test_state_is_read_once_per_connection(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Follow-up commands on an open link do not query again."""
    client = await _setup(hass, mock_entry)
    ble = FakeBleakClient()
    fake_ble.plan = [ble]

    await client.async_set_power(True)
    await client.async_set_level(0)

    assert ble.queries == [STATE_QUERY]


async def test_command_does_not_wait_for_the_answer(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """The command follows the query at once; late answers still update HA."""
    client = await _setup(hass, mock_entry)
    # Device is on, at -2 dB and 40 Hz; it answers the query late.
    ble = FakeBleakClient(
        device_state={0x1E: 0x00, 0x0A: 0x0D, 0x28: 0x01}, answer_delay=0.05
    )
    fake_ble.plan = [ble]
    seen_low_pass: list[int] = []
    client.add_listener(lambda: seen_low_pass.append(client.low_pass_hz))

    await client.async_set_low_pass(80)

    # Sent before any answer arrived.
    assert ble.queries == [STATE_QUERY]
    assert ble.writes == [bytes((LOW_PASS_WRITE, 0x01, 9))]
    assert client.power is False
    assert client.low_pass_hz == 80

    await asyncio.sleep(0.1)
    assert client.power is True
    assert client.level_db == -2
    # The outdated 40 Hz answer never overwrote the new value.
    assert client.low_pass_hz == 80
    assert 40 not in seen_low_pass


async def test_no_answer_still_sends_command(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """If the X-Sub never answers the query, the command is sent anyway."""
    client = await _setup(hass, mock_entry)
    ble = FakeBleakClient(answers_query=False)
    fake_ble.plan = [ble]

    await client.async_set_power(True)

    assert ble.queries == [STATE_QUERY]
    assert ble.writes == [bytes((POWER_WRITE, 0x01, 0x00))]
    assert client.power is True
