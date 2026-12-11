# Nubert X-Sub for Home Assistant

A custom [Home Assistant](https://www.home-assistant.io/) integration that controls a Nubert subwoofer with the **X-Sub** wireless module over Bluetooth Low Energy (BLE).

> **Disclaimer:** This is an independent community project. It is not affiliated with, endorsed by or supported by Nubert electronic GmbH. "Nubert" and "X-Sub" are trademarks of their respective owner and are used here only to describe compatibility.

## Features

- **Power** on/off
- **Level** from −15 dB to +6 dB in 1 dB steps
- **Low-pass frequency** from 35 Hz to 140 Hz in 5 Hz steps
- **Automatic Bluetooth discovery** with a confirmation step
- **Reads the current settings** from the subwoofer every time it connects
- **Connects on demand:** the BLE link is opened for a command, kept open for a configurable idle time (default 60 s) so follow-up commands are instant, then closed again. Because the subwoofer accepts only one connection at a time, this lets the Nubert app connect in between.
- **Slider-friendly:** while a command is being sent, newer values for the same setting replace older ones, so dragging a slider sends only what is needed.
- **Optional HomeKit sliders:** level and low-pass frequency are also exposed as dimmable lights, because Apple Home has no number sliders. Use them via the [HomeKit Bridge](https://www.home-assistant.io/integrations/homekit/).
- Translations: English, German, French, Spanish, Italian, Dutch, Danish, Swedish, Norwegian, Polish, Czech and Slovak
- Diagnostics download and debug logging

## Requirements

- Home Assistant **2025.2** or newer
- A Bluetooth adapter or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) with active connections, within range of the subwoofer

## Installation

### Marketplace (formerly HACS)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sureal&repository=nubert-xsub-homeassistant&category=integration)

Select the button above to open this repository in your Home Assistant, then install **Nubert X-Sub** and restart Home Assistant. Or add it by hand:

1. In Home Assistant, go to **Settings → Marketplace**.
2. Select **Add from link** and enter `https://github.com/sureal/nubert-xsub-homeassistant`.
3. Install **Nubert X-Sub** and restart Home Assistant.

### Manual

Copy `custom_components/nubert_xsub` into the `custom_components` folder of your Home Assistant configuration and restart Home Assistant.

## Setup

When the subwoofer is powered on and in range, Home Assistant discovers it automatically. Go to **Settings → Devices & services**, select **Configure** on the discovered *Nubert X-Sub* and confirm.

[![Open your Home Assistant instance and start setting up Nubert X-Sub.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nubert_xsub)

To add it manually, use the button above or select **Add integration → Nubert X-Sub** and pick the subwoofer from the list of X-Subs that Home Assistant currently sees.

## Entities

| Entity | Type | Notes |
| --- | --- | --- |
| Power | Switch | |
| Level | Number | −15 to +6 dB |
| Low-pass frequency | Number | 35 to 140 Hz |
| Level | Light | Optional, brightness maps to the level (for HomeKit) |
| Low-pass frequency | Light | Optional, brightness maps to the frequency (for HomeKit) |
| BLE connection | Binary sensor | Diagnostic, shows whether the link is currently open |

The control entities are always available, even when no BLE connection is open.

### About the shown values

The subwoofer does not push its settings on its own. Each time the integration connects, it therefore first asks the subwoofer for power, level and low-pass frequency (the same query the Nubert app uses) and updates Home Assistant with the answers. The command itself is sent right away and does not wait for these answers. Between connections, the integration shows the last known values and keeps them across restarts. If you change a setting with the Nubert app, Home Assistant shows it the next time it connects, for example with the next command.

### HomeKit sliders

The light entities use brightness as a slider: 0–100 % in Apple Home covers the 22 steps of the setting. Turning such a "light" off is ignored on purpose, so a tap on the tile does not change the subwoofer. Set 1 % to reach the lowest value.

## Options

Select **Configure** on the integration entry:

| Option | Default | Description |
| --- | --- | --- |
| Provide lights for HomeKit | On | Adds the two slider lights. Turning this off removes them. |
| Disconnect after idle time | 60 s | How long the BLE link stays open after the last command (10–600 s). |

## Troubleshooting

- **"Could not connect"**: make sure the subwoofer is powered and in range of a Bluetooth adapter or proxy with free connection slots. The subwoofer accepts only one connection at a time, so close the Nubert app while Home Assistant sends commands (and vice versa: while Home Assistant is connected, the app cannot connect).
- **Debug logging:** on the integration page, select **Enable debug logging**, reproduce the problem and then disable it again to download the log.
- **Diagnostics:** on the device page, select **Download diagnostics**. The Bluetooth address is redacted.

## Development

- Requires python 3.13, as this version is used by HomeAssistant
- On a mac use brew install python@3.13
- You can use setupLocalTesting.sh or use the following commands:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest
```

## License

[Apache License 2.0](LICENSE)
