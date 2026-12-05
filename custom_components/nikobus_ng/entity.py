"""Base classes of the entities.

An output entity is a view of one byte of its module's state: it keeps
nothing itself, so there is no optimistic value to reconcile with what
the bus reports.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import (
    CONF_USE_AS,
    DIMMER_MODULE,
    DOMAIN,
    GROUP_INTERFACES,
    GROUP_OUTPUT_MODULES,
    GROUP_REMOTES,
    GROUP_SCENES,
    GROUP_SHUTTER_GROUPS,
    GROUP_SYSTEM_MODULES,
    GROUP_WALL_BUTTONS,
    INPUT_MODULE_TYPES,
    MANUFACTURER,
    ROLLER_MODULE,
    SWITCH_MODULE,
    USE_AS_LIGHT,
    USE_AS_SWITCH,
)

if TYPE_CHECKING:
    from .hub import NikobusHub
    from .inventory import Key, OutputModule

_GATEWAY_MODELS = {"pc_link": "PC-Link", "feedback_module": "Feedback module", "pc_logic": "PC-Logic"}


def gateway_fields(hub: NikobusHub) -> dict[str, Any]:
    """The fields of the gateway's device, for the device registry.

    As a dictionary: a ``DeviceInfo`` is no mapping from Home Assistant
    2026.12 on, and unpacking one stops working in 2027.12.
    """
    return {
        "identifiers": {(DOMAIN, hub.entry.entry_id)},
        "manufacturer": MANUFACTURER,
        "model": _GATEWAY_MODELS.get(hub.connection.gateway_family or "", "Gateway"),
        "name": "Nikobus Bridge",
        "serial_number": hub.connection.gateway_address,
    }


def gateway_device(hub: NikobusHub) -> DeviceInfo:
    """The device every other device of the entry hangs under."""
    return DeviceInfo(**gateway_fields(hub))


def register_gateway(hub: NikobusHub) -> str:
    """Create or update the gateway's device, ahead of the devices that hang under it. Returns its id."""
    registry = dr.async_get(hub.hass)
    return registry.async_get_or_create(config_entry_id=hub.entry.entry_id, **gateway_fields(hub)).id


def plate_group(entry: dict[str, Any]) -> str:
    """Where a plate is filed, by what the inventory calls it.

    An input of a PC-Logic or a Modular Interface goes with the system
    modules, an interface with the interfaces, anything on radio with
    the remotes, the rest with the wall buttons. "interface" is looked
    for first: the word has "rf" in it.
    """
    if entry.get("pc_logic_parent_type") in INPUT_MODULE_TYPES:
        return GROUP_SYSTEM_MODULES
    kind = f"{entry.get('type') or ''} {entry.get('description') or ''}".lower()
    if "interface" in kind:
        return GROUP_INTERFACES
    if "rf" in kind:
        return GROUP_REMOTES
    return GROUP_WALL_BUTTONS


def plate_device(hub: NikobusHub, address: str, entry: dict[str, Any]) -> DeviceInfo:
    """The device of a plate, a transmitter or a detector."""
    description = str(entry.get("description") or entry.get("type") or "Nikobus button").strip()
    return DeviceInfo(
        identifiers={(DOMAIN, address)},
        manufacturer=MANUFACTURER,
        model=entry.get("model"),
        name=hub.inventory.device_name(address) or description,
        suggested_area=hub.inventory.device_area(address),
        # An input hangs under the module it is an input of, where that module is known.
        via_device_id=hub.system_module_ids.get(str(entry.get("pc_logic_parent_address") or "").upper())
        or hub.group_device_id(plate_group(entry)),
    )


def function_device(hub: NikobusHub, identifier: str, kind: str, address: str, name: str | None) -> DeviceInfo:
    """The device of a light scene or a shutter group: its own, so that it is shown under its own name."""
    group = GROUP_SHUTTER_GROUPS if kind == "shutter_group" else GROUP_SCENES
    hub.function_identifiers.add(identifier)
    # Gathered first: a DeviceInfo takes no field by key from Home Assistant 2026.12 on.
    fields: dict[str, Any] = {
        "identifiers": {(DOMAIN, identifier)},
        "manufacturer": MANUFACTURER,
        "via_device_id": hub.group_device_id(group),
    }
    if name:
        fields["name"] = name
    else:
        fields["translation_key"] = kind
        fields["translation_placeholders"] = {"address": address}
    return DeviceInfo(**fields)


def output_platform(hub: NikobusHub, module: OutputModule, channel: int) -> Platform:
    """What an output is in Home Assistant: its module's kind, unless the options say otherwise."""
    key = f"{module.address}:{channel}"
    if module.module_type == DIMMER_MODULE:
        return Platform.FAN if key in hub.fan_outputs else Platform.LIGHT
    if module.module_type == SWITCH_MODULE:
        return Platform.LIGHT if key in hub.light_outputs else Platform.SWITCH
    use_as = hub.shutters.get(key, {}).get(CONF_USE_AS)
    return {USE_AS_SWITCH: Platform.SWITCH, USE_AS_LIGHT: Platform.LIGHT}.get(use_as, Platform.COVER)


def outputs_of(hub: NikobusHub, platform: Platform) -> list[tuple[OutputModule, int]]:
    """The outputs a platform creates entities for, and drops the moved ones' old entities.

    An output the options moved to another platform keeps its unique id
    there; the entity it had here is removed from the registry.
    """
    registry = er.async_get(hub.hass)
    mine: list[tuple[OutputModule, int]] = []
    for module in hub.inventory.output_modules():
        for channel in range(1, module.channels + 1):
            if output_platform(hub, module, channel) is platform:
                mine.append((module, channel))
            elif entity_id := registry.async_get_entity_id(platform, DOMAIN, f"{module.address}_{channel}"):
                registry.async_remove(entity_id)
    return mine


#: The column of each key, from the left: the same on every plate, since a
#: plate with fewer keys has the first columns of the eight-key one.
_COLUMNS = {"1A": 1, "1B": 1, "1C": 2, "1D": 2, "2A": 3, "2B": 3, "2C": 4, "2D": 4}


def position_mark(key: Key) -> str:
    """A key's place as its name carries it: its row as an arrow, its column counted from the left.

    " ↑2" is the upper key of the second column; nothing for a key
    that sits on no plate. Arrows keep the name short, and need no
    translation.
    """
    position = key.position
    column = _COLUMNS.get(key.label.upper())
    if position is None or column is None:
        return ""
    return f" {'↑' if position.startswith('upper') else '↓'}{column}"


def key_details(hub: NikobusHub, key: Key) -> dict[str, Any]:
    """What a key is on the bus and what it drives, for its event entity and its press button."""
    inventory = hub.inventory
    linked = inventory.linked_outputs(key)
    details: dict[str, Any] = {
        "bus_address": key.bus_address,
        "wall_button_address": key.plate,
        "wall_button_key": key.label,
        "wall_button_model": key.plate_entry.get("model"),
        "wall_button_type": key.plate_entry.get("type"),
        # One line to read at a glance; the links themselves follow.
        "drives": ", ".join(link["name"] or f"{link['module']} output {link['channel']}" for link in linked),
        "linked_outputs": linked,
    }
    if key.position is not None:
        details["position"] = key.position
    if (scene := inventory.scenes.get(key.bus_address)) is not None:
        details["triggers_scene"] = inventory.scene_name(scene) or key.bus_address
    return details


class NikobusEntity(Entity):
    """Anything that needs the bus to be there."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: NikobusHub) -> None:
        self.hub = hub

    @property
    def available(self) -> bool:
        """Whether the gateway is connected."""
        return self.hub.connected


class GatewayEntity(NikobusEntity):
    """An entity of the gateway itself, woken by its status changes."""

    def __init__(self, hub: NikobusHub, key: str) -> None:
        super().__init__(hub)
        self._attr_unique_id = f"{hub.entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = gateway_device(hub)

    async def async_added_to_hass(self) -> None:
        """Follow the connection and the discovery."""
        self.async_on_remove(self.hub.subscribe_status(self.async_write_ha_state))


class ChannelEntity(NikobusEntity):
    """One output of a switch, dimmer or roller module."""

    _attr_translation_key = "output"
    # The wiring does not change with the state: it is not worth a row per change.
    _unrecorded_attributes = frozenset({"controlled_by"})

    def __init__(self, hub: NikobusHub, module: OutputModule, channel: int) -> None:
        super().__init__(hub)
        self._address = module.address
        self._channel = channel
        self._attr_unique_id = f"{module.address}_{channel}"
        inventory = hub.inventory
        if name := inventory.channel_name(module.address, channel):
            self._attr_name = name
        else:
            self._attr_translation_placeholders = {"channel": str(channel)}
        # An output no key drives, on a module whose links are all known,
        # is most likely not wired: it is there, but not enabled.
        self._attr_entity_registry_enabled_default = (
            name is not None
            or not inventory.links_read(module.address)
            or inventory.is_linked(module.address, channel)
        )
        self._attr_extra_state_attributes = {
            "nikobus_address": module.address,
            "channel": channel,
            "channel_description": name,
            "module_description": inventory.device_name(module.address) or module.description,
            "module_model": module.model or None,
            "controlled_by": [
                *inventory.drivers(module.address, channel),
                *(
                    {"button": f"PC-Link calendar channel {label}"}
                    for label in inventory.calendar_channels_driving(module.address, channel)
                ),
            ],
        }
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, module.address)},
            manufacturer=MANUFACTURER,
            model=module.model or None,
            name=inventory.device_name(module.address) or f"{module.description} {module.address}",
            suggested_area=inventory.device_area(module.address),
            via_device_id=hub.group_device_id(GROUP_OUTPUT_MODULES),
        )

    async def async_added_to_hass(self) -> None:
        """Follow the module's state."""
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.subscribe(self._address, self._on_module_update))

    def _on_module_update(self) -> None:
        self.async_write_ha_state()

    @property
    def _value(self) -> int | None:
        """The output's byte; ``None`` until its group was heard."""
        return self.hub.value(self._address, self._channel)


class DimmedEntity(ChannelEntity):
    """A dimmed output, switched on at the level it last had."""

    _last_level: int | None = None

    @callback
    def async_write_ha_state(self) -> None:
        """Remember the level while the output is on."""
        if value := self._value:
            self._last_level = value
        super().async_write_ha_state()

    @property
    def _level_to_turn_on(self) -> int:
        """The last level seen since Home Assistant started, else full."""
        return self._last_level or 0xFF


class OnOffEntity(ChannelEntity):
    """An output that is on or off: a relay, or a roller output wired to a load.

    A relay is closed with 0xFF. A roller output has two relays, of which
    the first is the one a load is wired to: it is closed with 0x01.
    """

    def __init__(self, hub: NikobusHub, module: OutputModule, channel: int) -> None:
        super().__init__(hub, module, channel)
        self._on_value = 0x01 if module.module_type == ROLLER_MODULE else 0xFF

    @property
    def is_on(self) -> bool | None:
        """Whether the output is on; unknown until its group was heard."""
        value = self._value
        return None if value is None else value != 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Close the relay."""
        await self.hub.async_set_output(self._address, self._channel, self._on_value)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Open the relay."""
        await self.hub.async_set_output(self._address, self._channel, 0x00)
