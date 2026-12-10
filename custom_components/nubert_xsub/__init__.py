"""Nubert X-Sub integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from bleak_retry_connector import (
    BLEAK_EXCEPTIONS,
    BleakClientWithServiceCache,
    establish_connection,
)
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

from .const import (
    CHARACTERISTIC_UUID,
    CONNECT_MAX_ATTEMPTS,
    CONNECT_TIMEOUT_SECONDS,
    DEFAULT_LEVEL_DB,
    DEFAULT_LOW_PASS_HZ,
    DEFAULT_POWER,
    DOMAIN,
    GATT_SERVICE_UUID,
    IDLE_DISCONNECT_SECONDS,
    LEVEL_MAX_DB,
    LEVEL_MIN_DB,
    LEVEL_NOTIFY_PREFIX,
    LEVEL_OFFSET_DB,
    LEVEL_WRITE_PREFIX,
    LOW_PASS_MAX_HZ,
    LOW_PASS_MIN_HZ,
    LOW_PASS_NOTIFY_PREFIX,
    LOW_PASS_STEP_HZ,
    LOW_PASS_WRITE_PREFIX,
    OPT_IDLE_DISCONNECT,
    PLATFORMS,
    POWER_NOTIFY_PREFIX,
    POWER_WRITE_PREFIX,
    STATE_LEVEL_DB,
    STATE_LOW_PASS_HZ,
    STATE_POWER,
    STATE_QUERY_OPCODE,
    STATE_QUERY_REGISTERS,
    STORAGE_SAVE_DELAY,
    STORAGE_VERSION,
)
from .errors import XSubConnectionError, XSubError, XSubWriteError

_LOGGER = logging.getLogger(__name__)

type Listener = Callable[[], None]
type NubertXSubConfigEntry = ConfigEntry[NubertXSubClient]


def _storage_key(entry_id: str) -> str:
    """Return the .storage file key for one config entry."""
    return f"{DOMAIN}.{entry_id}"


class NubertXSubClient:
    """Manage the on-demand BLE connection and device commands."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.address: str = entry.data[CONF_ADDRESS]

        # Assumed state; replaced by the stored values in async_load_state().
        self.power = DEFAULT_POWER
        self.level_db = DEFAULT_LEVEL_DB
        self.low_pass_hz = DEFAULT_LOW_PASS_HZ
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            _storage_key(entry.entry_id),
        )

        self.client: BleakClientWithServiceCache | None = None
        self.connected = False
        self._listeners: set[Listener] = set()
        self._lock = asyncio.Lock()
        self._idle_unsub: CALLBACK_TYPE | None = None
        # Latest not-yet-sent value per setting:
        # (device value, attr, state, sequence number of the request).
        self._pending: dict[str, tuple[int, str, Any, int]] = {}
        # Every command gets a sequence number. When sending fails, the
        # sequence number at that moment and the error are remembered, so
        # commands that were already waiting fail at once instead of each
        # running its own (up to 3 x 30 s) connection attempt.
        self._seq = 0
        self._failure: tuple[int, XSubError] | None = None
        # Registers of the running state query that have not answered yet.
        self._query_waiting: set[int] = set()
        # Registers among those that got a command after the query was sent,
        # with the raw value sent last: the (older) query answer must not
        # overwrite the new value.
        self._query_superseded: dict[int, int] = {}

    async def async_load_state(self) -> None:
        """Load the last assumed state from storage."""
        data = await self._store.async_load() or {}

        self.power = bool(data.get(STATE_POWER, DEFAULT_POWER))
        self.level_db = int(data.get(STATE_LEVEL_DB, DEFAULT_LEVEL_DB))
        self.low_pass_hz = int(
            data.get(STATE_LOW_PASS_HZ, DEFAULT_LOW_PASS_HZ)
        )

        _LOGGER.debug(
            "Initialized X-Sub client: address=%s assumed power=%s "
            "level=%s dB low_pass=%s Hz (stored=%s)",
            self.address,
            self.power,
            self.level_db,
            self.low_pass_hz,
            bool(data),
        )

    async def async_save_state_now(self) -> None:
        """Write the state immediately (cancels a pending delayed save)."""
        await self._store.async_save(self._state_data())

    @property
    def pending_keys(self) -> set[str]:
        """Return the settings with a queued, not yet sent value."""
        return set(self._pending)

    @property
    def last_failure(self) -> str | None:
        """Return the last send error, for diagnostics."""
        if self._failure is None:
            return None
        err = self._failure[1]
        return f"{type(err).__name__}: {err}"

    def add_listener(self, listener: Listener) -> Callable[[], None]:
        """Register an entity state-update callback."""
        self._listeners.add(listener)

        def remove_listener() -> None:
            self._listeners.discard(listener)

        return remove_listener

    def _notify_listeners(self) -> None:
        """Update entities listening to this client."""
        for listener in tuple(self._listeners):
            listener()

    def _state_data(self) -> dict[str, Any]:
        """Return the assumed state in its stored form."""
        return {
            STATE_POWER: self.power,
            STATE_LEVEL_DB: self.level_db,
            STATE_LOW_PASS_HZ: self.low_pass_hz,
        }

    def _set_state(self, attr: str, value: Any) -> None:
        """Update one state value; schedule a save only if it changed."""
        if getattr(self, attr) == value:
            return

        setattr(self, attr, value)
        # Several changes within the delay end up in a single disk write.
        self._store.async_delay_save(self._state_data, STORAGE_SAVE_DELAY)
        _LOGGER.debug("Scheduled save of X-Sub state: %s=%s", attr, value)

    async def _async_connect_locked(self) -> BleakClientWithServiceCache:
        """Connect and subscribe to notifications; caller holds the lock."""
        if self.connected and self.client and self.client.is_connected:
            return self.client

        device = bluetooth.async_ble_device_from_address(
            self.hass,
            self.address,
            connectable=True,
        )
        if device is None:
            _LOGGER.warning(
                "Cannot connect: HA has no connectable BLE device for %s",
                self.address,
            )
            raise XSubConnectionError(
                f"No connectable Bluetooth device found for {self.address}"
            )

        _LOGGER.debug(
            "Connecting to X-Sub: address=%s name=%s",
            device.address,
            device.name,
        )

        client: BleakClientWithServiceCache | None = None

        try:
            # Try the cached GATT services first (much faster reconnects).
            # If the characteristic is missing there, the cache is stale:
            # clear it and connect once more with a fresh service discovery.
            for use_cache in (True, False):
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    name=f"Nubert X-Sub ({self.address})",
                    disconnected_callback=self._disconnected_callback,
                    max_attempts=CONNECT_MAX_ATTEMPTS,
                    timeout=CONNECT_TIMEOUT_SECONDS,
                    use_services_cache=use_cache,
                )
                characteristic = client.services.get_characteristic(
                    CHARACTERISTIC_UUID
                )
                if characteristic is not None:
                    break

                if not use_cache:
                    raise XSubConnectionError(
                        "Expected X-Sub characteristic not found: "
                        f"{CHARACTERISTIC_UUID}"
                    )

                _LOGGER.debug(
                    "X-Sub characteristic missing from cached GATT services; "
                    "clearing the cache and reconnecting"
                )
                await client.clear_cache()
                await client.disconnect()
                client = None

            _LOGGER.debug(
                "GATT ready: service=%s characteristic=%s properties=%s",
                GATT_SERVICE_UUID,
                characteristic.uuid,
                characteristic.properties,
            )

            await client.start_notify(
                characteristic,
                self._notification_callback,
            )

            self.client = client
            self.connected = True
            self._notify_listeners()

            _LOGGER.debug("Connected to X-Sub and subscribed to notifications")

            # The X-Sub does not report its settings on its own; ask for them
            # first so Home Assistant shows the real values. The answers
            # arrive as notifications; the command does not wait for them.
            await self._async_send_state_query(client)
            return client

        except asyncio.CancelledError:
            # The command was cancelled (e.g. Home Assistant is stopping).
            # CancelledError is no Exception, so clean up explicitly.
            _LOGGER.debug("X-Sub connect cancelled; cleaning up")
            await self._async_abort_connect(client)
            raise

        except Exception as err:
            await self._async_abort_connect(client)

            reason = str(err) or type(err).__name__
            _LOGGER.warning(
                "Could not connect to X-Sub %s: %s",
                self.address,
                reason,
            )
            if isinstance(err, XSubConnectionError):
                raise
            raise XSubConnectionError(reason) from err

    async def _async_send_state_query(
        self,
        client: BleakClientWithServiceCache,
    ) -> None:
        """Ask the X-Sub for power, level and low-pass (no waiting).

        The device answers with one notification per register, which the
        notification callback applies like any other notification. If it
        does not answer, the last known values stay.
        """
        self._query_waiting = set(STATE_QUERY_REGISTERS)
        self._query_superseded = {}
        query = bytes(
            (STATE_QUERY_OPCODE, len(STATE_QUERY_REGISTERS), *STATE_QUERY_REGISTERS)
        )
        _LOGGER.debug("Querying X-Sub state: %s", query.hex(" "))
        await client.write_gatt_char(CHARACTERISTIC_UUID, query, response=False)

    def _clear_query(self) -> None:
        """Forget the state query of a closed connection."""
        self._query_waiting = set()
        self._query_superseded = {}

    async def _async_abort_connect(
        self,
        client: BleakClientWithServiceCache | None,
    ) -> None:
        """Close a half-open connection after a failed or cancelled connect."""
        if client is not None and client.is_connected:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - best-effort cleanup
                _LOGGER.debug(
                    "Error cleaning up failed BLE connection",
                    exc_info=True,
                )

        self._clear_query()
        self.client = None
        self.connected = False
        self._notify_listeners()

    async def async_disconnect(self) -> None:
        """Stop notifications and disconnect completely."""
        self._cancel_idle_timer()
        async with self._lock:
            await self._async_disconnect_locked()

    async def _async_disconnect_locked(self) -> None:
        """Disconnect; caller holds the lock."""
        client = self.client

        if client is None:
            if self.connected:
                self.connected = False
                self._notify_listeners()
            _LOGGER.debug("Disconnect requested; no active BLE client")
            return

        _LOGGER.debug("Disconnecting from X-Sub")

        # Clear the state before disconnecting because Bleak can call
        # _disconnected_callback during client.disconnect().
        self._clear_query()
        self.client = None
        self.connected = False
        self._notify_listeners()

        if client.is_connected:
            try:
                await client.stop_notify(CHARACTERISTIC_UUID)
                _LOGGER.debug("Stopped X-Sub notifications")
            except Exception:
                _LOGGER.debug(
                    "Could not stop notifications during disconnect",
                    exc_info=True,
                )

            try:
                await client.disconnect()
            except Exception:
                _LOGGER.warning(
                    "Error while disconnecting from X-Sub",
                    exc_info=True,
                )

        _LOGGER.debug("X-Sub BLE connection closed")

    def _reset_idle_timer(self) -> None:
        """(Re)start the countdown to the automatic disconnect."""
        self._cancel_idle_timer()
        self._idle_unsub = async_call_later(
            self.hass,
            self.idle_seconds,
            self._async_idle_timeout,
        )

    @property
    def idle_seconds(self) -> int:
        """Return the configured idle time before disconnecting."""
        return int(
            self.entry.options.get(OPT_IDLE_DISCONNECT, IDLE_DISCONNECT_SECONDS)
        )

    def _cancel_idle_timer(self) -> None:
        """Stop the countdown to the automatic disconnect."""
        if self._idle_unsub is not None:
            self._idle_unsub()
            self._idle_unsub = None

    async def _async_idle_timeout(self, _now: datetime) -> None:
        """Disconnect after the idle time without commands."""
        self._idle_unsub = None
        async with self._lock:
            if self._idle_unsub is not None:
                # A command restarted the timer while we waited for the lock.
                return
            _LOGGER.debug(
                "No X-Sub command for %s s; disconnecting",
                self.idle_seconds,
            )
            await self._async_disconnect_locked()

    def _disconnected_callback(
        self,
        client: BleakClientWithServiceCache,
    ) -> None:
        """Handle a connection dropped by the device or Bluetooth stack."""
        if client is not self.client:
            # Our own cleanup (failed connect or requested disconnect):
            # state is already handled by the caller.
            _LOGGER.debug("Ignoring disconnect of inactive BLE client")
            return

        _LOGGER.warning(
            "BLE connection dropped unexpectedly: address=%s",
            self.address,
        )
        self._cancel_idle_timer()
        self._clear_query()
        self.client = None
        self.connected = False
        self._notify_listeners()

    def _notification_callback(self, sender: Any, data: bytearray) -> None:
        """Parse device state notifications."""
        payload = bytes(data)

        _LOGGER.debug(
            "Notification received: sender=%s payload=%s",
            sender,
            payload.hex(" "),
        )

        if len(payload) != 3 or payload[1] != 0x01:
            _LOGGER.debug(
                "Ignoring unrecognized notification: %s",
                payload.hex(" "),
            )
            return

        prefix = payload[:2]
        value = payload[2]

        register = payload[0]
        if register in self._query_waiting:
            commanded = self._query_superseded.get(register)
            if commanded is None:
                self._query_waiting.discard(register)
            elif value != commanded:
                # Answer to the query sent before a newer command (the
                # command's own notification carries the commanded value).
                self._query_waiting.discard(register)
                del self._query_superseded[register]
                _LOGGER.debug(
                    "Ignoring outdated query answer: %s", payload.hex(" ")
                )
                return

        if prefix == POWER_NOTIFY_PREFIX and value in (0, 1):
            # Protocol: 00 = on, 01 = off.
            self._set_state("power", value == 0)
            _LOGGER.debug("Power notification: power=%s", self.power)

        elif (
            prefix == LEVEL_NOTIFY_PREFIX
            and 0 <= value <= LEVEL_MAX_DB + LEVEL_OFFSET_DB
        ):
            self._set_state("level_db", value - LEVEL_OFFSET_DB)
            _LOGGER.debug("Level notification: level=%s dB", self.level_db)

        elif prefix == LOW_PASS_NOTIFY_PREFIX:
            frequency_hz = LOW_PASS_MIN_HZ + value * LOW_PASS_STEP_HZ
            if not LOW_PASS_MIN_HZ <= frequency_hz <= LOW_PASS_MAX_HZ:
                _LOGGER.debug(
                    "Ignoring out-of-range low-pass index: %s",
                    value,
                )
                return

            self._set_state("low_pass_hz", frequency_hz)
            _LOGGER.debug(
                "Low-pass notification: frequency=%s Hz",
                frequency_hz,
            )

        else:
            _LOGGER.debug(
                "Notification opcode not handled: %s",
                payload.hex(" "),
            )
            return

        self._notify_listeners()

    async def _async_send(
        self,
        key: str,
        prefix: bytes,
        notify_register: int,
        value: int,
        state_attr: str,
        state_value: Any,
    ) -> None:
        """Send one setting, connecting first if needed.

        Commands for the same setting that queue up while the BLE link is
        busy (e.g. a slider being dragged) collapse into the latest value:
        each call only records its value, and whichever call gets the lock
        first sends the most recent one.

        If sending fails, every command that was already waiting at that
        moment fails with the same error instead of trying again on its own.
        """
        self._seq += 1
        seq = self._seq
        self._pending[key] = (value, state_attr, state_value, seq)

        async with self._lock:
            if self._failure is not None and self._failure[0] >= seq:
                # Sending failed while this command was waiting. Drop its
                # value too, unless a newer command has replaced it since.
                pending = self._pending.get(key)
                if pending is not None and pending[3] <= self._failure[0]:
                    del self._pending[key]
                err = self._failure[1]
                raise type(err)(*err.args)

            item = self._pending.pop(key, None)
            if item is None:
                # A newer value for this setting was sent successfully.
                _LOGGER.debug("Skipping %s; newer value already sent", key)
                return

            value, state_attr, state_value, _ = item
            try:
                await self._async_write_locked(
                    key, prefix + bytes((value,)), notify_register
                )
            except XSubError as err:
                self._failure = (self._seq, err)
                raise
            self._reset_idle_timer()

        self._set_state(state_attr, state_value)
        self._notify_listeners()

    async def _async_write_locked(
        self,
        key: str,
        payload: bytes,
        notify_register: int,
    ) -> None:
        """Write one command; caller holds the lock.

        If the write fails, the link is probably broken even if Bleak still
        reports it as connected. Drop it, reconnect and try exactly once more.
        """
        for attempt in (1, 2):
            client = await self._async_connect_locked()
            if notify_register in self._query_waiting:
                self._query_superseded[notify_register] = payload[-1]
            _LOGGER.debug(
                "Writing %s command (attempt %s): %s",
                key,
                attempt,
                payload.hex(" "),
            )
            try:
                await client.write_gatt_char(
                    CHARACTERISTIC_UUID,
                    payload,
                    response=False,
                )
            except BLEAK_EXCEPTIONS as err:
                reason = str(err) or type(err).__name__
                _LOGGER.debug(
                    "Writing %s failed (attempt %s): %s", key, attempt, reason
                )
                await self._async_disconnect_locked()
                if attempt == 2:
                    _LOGGER.warning(
                        "Could not send %s command to X-Sub %s: %s",
                        key,
                        self.address,
                        reason,
                    )
                    raise XSubWriteError(reason) from err
            else:
                _LOGGER.debug("Write completed: %s", key)
                return

    async def async_set_power(self, is_on: bool) -> None:
        """Set subwoofer power."""
        # Protocol: 00 = on, 01 = off.
        value = 0 if is_on else 1
        await self._async_send(
            "power",
            POWER_WRITE_PREFIX,
            POWER_NOTIFY_PREFIX[0],
            value,
            "power",
            is_on,
        )

    async def async_set_level(self, level_db: int) -> None:
        """Set level in dB."""
        if not LEVEL_MIN_DB <= level_db <= LEVEL_MAX_DB:
            raise ValueError(f"Level out of range: {level_db}")

        await self._async_send(
            "level",
            LEVEL_WRITE_PREFIX,
            LEVEL_NOTIFY_PREFIX[0],
            level_db + LEVEL_OFFSET_DB,
            "level_db",
            level_db,
        )

    async def async_set_low_pass(self, frequency_hz: int) -> None:
        """Set low-pass frequency in Hz."""
        if not LOW_PASS_MIN_HZ <= frequency_hz <= LOW_PASS_MAX_HZ:
            raise ValueError(
                f"Low-pass frequency out of range: {frequency_hz}"
            )

        if (frequency_hz - LOW_PASS_MIN_HZ) % LOW_PASS_STEP_HZ:
            raise ValueError(
                f"Invalid low-pass frequency: {frequency_hz}"
            )

        value = (frequency_hz - LOW_PASS_MIN_HZ) // LOW_PASS_STEP_HZ
        await self._async_send(
            "low_pass",
            LOW_PASS_WRITE_PREFIX,
            LOW_PASS_NOTIFY_PREFIX[0],
            value,
            "low_pass_hz",
            frequency_hz,
        )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
) -> bool:
    """Set up the config entry; BLE connects on the first command."""
    address = entry.data[CONF_ADDRESS]

    _LOGGER.debug(
        "Setting up Nubert X-Sub config entry: entry_id=%s address=%s",
        entry.entry_id,
        address,
    )

    client = NubertXSubClient(hass, entry)
    await client.async_load_state()
    entry.runtime_data = client

    # The manual "BLE connection" switch was replaced by on-demand
    # connecting; remove its leftover registry entry.
    ent_reg = er.async_get(hass)
    if old_switch := ent_reg.async_get_entity_id(
        "switch", DOMAIN, f"{entry.unique_id}_ble_connection"
    ):
        ent_reg.async_remove(old_switch)
        _LOGGER.info("Removed obsolete entity %s", old_switch)

    async def _async_on_hass_stop(event: Event) -> None:
        """Close the BLE connection when Home Assistant stops."""
        _LOGGER.debug("Home Assistant is stopping; disconnecting X-Sub")
        await client.async_disconnect()

    entry.async_on_unload(
        hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP,
            _async_on_hass_stop,
        )
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.debug(
        "X-Sub platforms set up; BLE connects on the first command"
    )
    return True


async def _async_update_listener(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
) -> None:
    """Reload the entry so changed options take effect."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
) -> bool:
    """Unload the config entry and disconnect."""
    _LOGGER.debug("Unloading Nubert X-Sub entry %s", entry.entry_id)

    unload_ok = await hass.config_entries.async_unload_platforms(
        entry,
        PLATFORMS,
    )

    if unload_ok:
        client = entry.runtime_data
        await client.async_disconnect()
        # Flush a pending delayed save so it cannot fire after removal.
        await client.async_save_state_now()

        _LOGGER.debug("Nubert X-Sub entry unloaded")

    return unload_ok


async def async_remove_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Delete the stored state when the integration entry is removed."""
    await Store(hass, STORAGE_VERSION, _storage_key(entry.entry_id)).async_remove()
    _LOGGER.debug("Removed stored X-Sub state for entry %s", entry.entry_id)
