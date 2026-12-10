"""Diagnostics support for Nubert X-Sub."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant

from . import NubertXSubConfigEntry

TO_REDACT = {CONF_ADDRESS, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: NubertXSubConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    client = entry.runtime_data

    return {
        "entry": async_redact_data(
            {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            TO_REDACT,
        ),
        "client": {
            "connected": client.connected,
            "idle_disconnect_seconds": client.idle_seconds,
            "pending_commands": sorted(client.pending_keys),
            "last_failure": client.last_failure,
        },
        "assumed_state": {
            "power": client.power,
            "level_db": client.level_db,
            "low_pass_hz": client.low_pass_hz,
        },
    }
