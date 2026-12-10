"""Constants for the Nubert X-Sub integration."""

from homeassistant.const import Platform

DOMAIN = "nubert_xsub"

MANUFACTURER = "Nubert"
DEVICE_NAME = "Nubert X-Sub"
DEVICE_MODEL = "X-Sub"

ADVERTISEMENT_SERVICE_UUID = "ac934713-4019-4441-9387-d53ba93ae21a"
GATT_SERVICE_UUID = "3c92551f-8448-4636-93e1-12da5274a9a2"
CHARACTERISTIC_UUID = "dc968ed5-ed46-43d9-8562-ae5984e55e40"

DEFAULT_POWER = False
DEFAULT_LEVEL_DB = -6
DEFAULT_LOW_PASS_HZ = 60

POWER_NOTIFY_PREFIX = bytes((0x1E, 0x01))
POWER_WRITE_PREFIX = bytes((0x1F, 0x01))

LEVEL_NOTIFY_PREFIX = bytes((0x0A, 0x01))
LEVEL_WRITE_PREFIX = bytes((0x0B, 0x01))

LOW_PASS_NOTIFY_PREFIX = bytes((0x28, 0x01))
LOW_PASS_WRITE_PREFIX = bytes((0x29, 0x01))

# Level: device value 0x00..0x15 maps to -15..+6 dB.
LEVEL_MIN_DB = -15
LEVEL_MAX_DB = 6
LEVEL_OFFSET_DB = -LEVEL_MIN_DB  # device value = level_db + offset

# State query (as the Nubert app does it right after connecting):
# write 40 <count> <register...>; the X-Sub answers with one notification
# "<register> 01 <value>" per register, using the notify codes below.
STATE_QUERY_OPCODE = 0x40
# Power, level and low-pass (their notify codes).
STATE_QUERY_REGISTERS = (
    POWER_NOTIFY_PREFIX[0],
    LEVEL_NOTIFY_PREFIX[0],
    LOW_PASS_NOTIFY_PREFIX[0],
)

LOW_PASS_MIN_HZ = 35
LOW_PASS_MAX_HZ = 140
LOW_PASS_STEP_HZ = 5

# HomeKit-facing pseudo light entities use brightness as a 0–255 transport.
# The device values themselves have 22 steps: 0x00 through 0x15.
LIGHT_VALUE_MAX = 0x15

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.LIGHT,
]

# On-demand BLE connection: connect for a command, stay connected for a
# while so follow-up commands reuse the link, then disconnect.
IDLE_DISCONNECT_SECONDS = 60
IDLE_DISCONNECT_MIN_SECONDS = 10
IDLE_DISCONNECT_MAX_SECONDS = 600
CONNECT_MAX_ATTEMPTS = 3
CONNECT_TIMEOUT_SECONDS = 30  # per attempt

# Options (config entry options flow).
OPT_HOMEKIT_LIGHTS = "homekit_lights"  # bool, default True
OPT_IDLE_DISCONNECT = "idle_disconnect_seconds"  # int, default 60

# Persisted assumed state (helpers.storage.Store, one file per config entry).
STORAGE_VERSION = 1
STORAGE_SAVE_DELAY = 5  # seconds; bundles rapid slider changes into one write
STATE_POWER = "power"
STATE_LEVEL_DB = "level_db"
STATE_LOW_PASS_HZ = "low_pass_hz"

