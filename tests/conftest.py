"""Shared fixtures for the Nubert X-Sub tests."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from bleak.exc import BleakError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubert_xsub.const import (
    CHARACTERISTIC_UUID,
    DOMAIN,
)

ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Allow loading the custom integration in every test."""
    yield


@pytest.fixture(autouse=True)
def mock_bluetooth_stack() -> Generator[None]:
    """Do not start Home Assistant's real Bluetooth stack.

    On machines with Bluetooth support (e.g. GitHub's Ubuntu runners) the
    bluetooth integration would open a raw HCI socket, which the test
    harness blocks. The integration's BLE access is faked per test.
    """
    with patch(
        "homeassistant.components.bluetooth.async_setup", return_value=True
    ):
        yield


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Return a config entry for one X-Sub."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Nubert X-Sub EEFF",
        unique_id=ADDRESS,
        data={"address": ADDRESS},
    )


class FakeServices:
    """GATT services that may or may not contain the X-Sub characteristic."""

    def __init__(self, has_characteristic: bool = True) -> None:
        self._has = has_characteristic

    def get_characteristic(self, uuid: str) -> Any:
        if self._has and uuid == CHARACTERISTIC_UUID:
            return SimpleNamespace(uuid=uuid, properties=["write", "notify"])
        return None


class FakeBleakClient:
    """Minimal stand-in for BleakClientWithServiceCache."""

    def __init__(
        self,
        *,
        has_characteristic: bool = True,
        fail_write: bool = False,
        hang_on_notify: bool = False,
        device_state: dict[int, int] | None = None,
        answers_query: bool = True,
        answer_delay: float | None = None,
    ) -> None:
        self.services = FakeServices(has_characteristic)
        self.is_connected = True
        self.fail_write = fail_write
        self.hang_on_notify = hang_on_notify
        # Commands (power/level/low-pass) only; queries are recorded
        # separately.
        self.writes: list[bytes] = []
        self.queries: list[bytes] = []
        # Register -> raw value the simulated X-Sub reports on a query.
        # Defaults match the integration's defaults (off, -6 dB, 60 Hz).
        self.device_state = (
            {0x1E: 0x01, 0x0A: 0x09, 0x28: 0x05}
            if device_state is None
            else device_state
        )
        self.answers_query = answers_query
        # None: answer a query at once; otherwise this many seconds later
        # (like the real X-Sub, which answers about 50 ms per register).
        self.answer_delay = answer_delay
        self.cache_cleared = False
        self.notify_callback: Any = None

    async def clear_cache(self) -> bool:
        self.cache_cleared = True
        return True

    async def disconnect(self) -> bool:
        self.is_connected = False
        return True

    async def start_notify(self, characteristic: Any, callback: Any) -> None:
        if self.hang_on_notify:
            await asyncio.Event().wait()
        self.notify_callback = callback

    async def stop_notify(self, characteristic: Any) -> None:
        self.notify_callback = None

    async def write_gatt_char(
        self, uuid: str, data: bytes, response: bool = False
    ) -> None:
        await asyncio.sleep(0)  # yield like a real BLE write
        data = bytes(data)
        if data[0] == 0x40:
            self.queries.append(data)
            if self.answers_query:
                answers = [
                    bytearray((register, 0x01, self.device_state[register]))
                    for register in data[2 : 2 + data[1]]
                    if register in self.device_state
                ]
                if self.answer_delay is None:
                    for answer in answers:
                        self._notify(answer)
                else:
                    asyncio.get_running_loop().call_later(
                        self.answer_delay, self._notify_all, answers
                    )
            return
        if self.fail_write:
            raise BleakError("write failed")
        self.writes.append(data)
        # The X-Sub applies the command and reports the new value.
        register = data[0] - 1
        self.device_state[register] = data[2]
        self._notify(bytearray((register, 0x01, data[2])))

    def _notify(self, payload: bytearray) -> None:
        if self.notify_callback is not None:
            self.notify_callback(None, payload)

    def _notify_all(self, payloads: list[bytearray]) -> None:
        for payload in payloads:
            self._notify(payload)


class FakeBle:
    """Controls what establish_connection returns, one item per call."""

    def __init__(self) -> None:
        self.plan: list[FakeBleakClient | BaseException] = []
        self.calls: list[dict[str, Any]] = []

    async def establish_connection(
        self, client_class: Any, device: Any, **kwargs: Any
    ) -> FakeBleakClient:
        self.calls.append(kwargs)
        await asyncio.sleep(0)  # yield like a real connection attempt
        if not self.plan:
            raise TimeoutError
        item = self.plan.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


@pytest.fixture
def fake_ble() -> Generator[FakeBle]:
    """Patch the BLE layer of the integration."""
    ble = FakeBle()
    with (
        patch(
            "custom_components.nubert_xsub.establish_connection",
            ble.establish_connection,
        ),
        patch(
            "custom_components.nubert_xsub.bluetooth.async_ble_device_from_address",
            return_value=SimpleNamespace(address=ADDRESS, name="nubert X-Sub"),
        ),
    ):
        yield ble
