"""An audio trigger that also drives other modules gives them no zone.

Nikobus-HA #601: a "Zone 3 On" trigger whose address is also linked in
five output modules gave each of them a media player.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from nikobus_connect.discovery.fileio import merge_linked_modules

from custom_components.nikobus_ng.inventory import Inventory

AUDIO_OUTPUT: dict[str, Any] = {
    "module_address": "8334",
    "channel": 1,
    "mode": "M16 (On)",
    "button_address": "8083CF",
    "push_button_address": "8083CF",
    "audio_function": "M16 (On)",
    "audio_function_raw": 13,
    "audio_object": "Zone 1",
    "audio_object_raw": 0,
    "audio_power": False,
    "audio_zone": 1,
    "audio_zone_raw": 0,
    "description": "Zone 1 On",
}
SWITCH_OUTPUT: dict[str, Any] = {
    "module_address": "0E0A",
    "channel": 3,
    "mode": "M01 (On / off)",
    "button_address": "8083CF",
}


def _inventory(hass: HomeAssistant) -> Inventory:
    """The trigger as the library's own merge files it."""
    inventory = Inventory(hass, "entry-1")
    merge_linked_modules(inventory.buttons, {("8083CF", 0, None): [AUDIO_OUTPUT, SWITCH_OUTPUT]})
    return inventory


async def test_only_the_audio_module_gets_the_zone(hass: HomeAssistant) -> None:
    assert _inventory(hass).audio_zones() == {("8334", 1): {"M16 (On)": "8083CF"}}


async def test_a_store_without_audio_outputs_still_gives_the_zone(hass: HomeAssistant) -> None:
    inventory = _inventory(hass)
    for link in inventory.buttons["nikobus_button"]["8083CF"]["operation_points"]["AUD"]["linked_modules"]:
        for output in link["outputs"]:
            output.pop("audio_function", None)
    assert inventory.audio_zones() == {("8334", 1): {"M16 (On)": "8083CF"}}
