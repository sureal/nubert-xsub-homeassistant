"""Tests for the config and options flow."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubert_xsub.const import (
    ADVERTISEMENT_SERVICE_UUID,
    DOMAIN,
    OPT_HOMEKIT_LIGHTS,
    OPT_IDLE_DISCONNECT,
)

from .conftest import ADDRESS, FakeBle

OTHER_ADDRESS = "11:22:33:44:55:66"


def _service_info(
    address: str = ADDRESS,
    service_uuids: list[str] | None = None,
) -> BluetoothServiceInfoBleak:
    return BluetoothServiceInfoBleak(
        name="nubert X-Sub",
        address=address,
        rssi=-60,
        manufacturer_data={},
        service_data={},
        service_uuids=(
            [ADVERTISEMENT_SERVICE_UUID] if service_uuids is None else service_uuids
        ),
        source="local",
        device=None,
        advertisement=None,
        connectable=True,
        time=0,
        tx_power=None,
    )


def _patch_discovered(infos: list[BluetoothServiceInfoBleak]):
    return patch(
        "custom_components.nubert_xsub.config_flow.async_discovered_service_info",
        return_value=infos,
    )


def _patch_setup():
    return patch(
        "custom_components.nubert_xsub.async_setup_entry", return_value=True
    )


async def test_bluetooth_discovery_asks_for_confirmation(
    hass: HomeAssistant,
) -> None:
    """A discovered X-Sub is only added after the user confirms."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_BLUETOOTH},
        data=_service_info(),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "bluetooth_confirm"

    with _patch_setup():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Nubert X-Sub EEFF"
    assert result["data"] == {"address": ADDRESS}
    assert result["result"].unique_id == ADDRESS


async def test_bluetooth_discovery_already_configured(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A discovered X-Sub that is already set up is ignored."""
    mock_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_BLUETOOTH},
        data=_service_info(),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_step_lists_discovered_devices(hass: HomeAssistant) -> None:
    """Manual setup offers the X-Subs Home Assistant can see."""
    infos = [
        _service_info(),
        _service_info(OTHER_ADDRESS, service_uuids=["0000180f-0000-1000-8000-00805f9b34fb"]),
    ]
    with _patch_discovered(infos):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    choices = result["data_schema"].schema["address"].container
    assert list(choices) == [ADDRESS]  # other device has no X-Sub UUID

    with _patch_setup():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"address": ADDRESS}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Nubert X-Sub EEFF"


async def test_user_step_hides_configured_devices(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """Already configured X-Subs are not offered again."""
    mock_entry.add_to_hass(hass)
    with _patch_discovered([_service_info()]):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_user_step_without_devices(hass: HomeAssistant) -> None:
    """Without any visible X-Sub the flow aborts with a hint."""
    with _patch_discovered([]):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_options_flow(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_ble: FakeBle
) -> None:
    """Options are saved, the entry reloads and lights can be turned off."""
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get_entity_id("light", DOMAIN, f"{ADDRESS}_level_light")

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {OPT_HOMEKIT_LIGHTS: False, OPT_IDLE_DISCONNECT: 120},
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options == {
        OPT_HOMEKIT_LIGHTS: False,
        OPT_IDLE_DISCONNECT: 120,
    }

    # The reload removed the light entities and applied the idle time.
    assert not ent_reg.async_get_entity_id("light", DOMAIN, f"{ADDRESS}_level_light")
    assert not ent_reg.async_get_entity_id(
        "light", DOMAIN, f"{ADDRESS}_low_pass_light"
    )
    assert mock_entry.runtime_data.idle_seconds == 120
