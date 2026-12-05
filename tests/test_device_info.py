"""A device's info as Home Assistant 2026.12 has it.

Up to 2026.11 a ``DeviceInfo`` is a dictionary. From 2026.12 its fields
are attributes, and using it as a mapping (unpacking it, setting a field
by key) logs a deprecation that becomes an error in 2027.12. The harness
runs an older Home Assistant, so ``_DeviceInfo2026_12`` stands in for
the new class where the integration makes one: it refuses what is
deprecated. It does not model the validation of fields or their unset
marker.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nikobus_ng.const import DOMAIN
from custom_components.nikobus_ng.entity import function_device, register_gateway

from .conftest import KEY_SCENE, SetupFixture


class _DeviceInfo2026_12:
    def __init__(self, **fields: Any) -> None:
        self.__dict__.update(fields)

    def _deprecated(self, *_: Any) -> Any:
        raise AssertionError("a DeviceInfo used as a mapping stops working in Home Assistant 2027.12")

    keys = __getitem__ = __setitem__ = items = _deprecated


async def test_the_gateway_is_registered_without_unpacking_a_device_info(
    hass: HomeAssistant, setup: SetupFixture, entry: MockConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = await setup()
    monkeypatch.setattr("custom_components.nikobus_ng.entity.DeviceInfo", _DeviceInfo2026_12)
    device = dr.async_get(hass).async_get(register_gateway(hub))
    assert device.id == hub.gateway_device_id
    assert (device.name, device.manufacturer, device.identifiers) == ("Nikobus Bridge", "Niko", {(DOMAIN, entry.entry_id)})


@pytest.mark.parametrize(
    ("name", "fields"),
    [
        pytest.param("All off", {"name": "All off"}, id="named-by-the-project"),
        pytest.param(
            None,
            {"translation_key": "central_function", "translation_placeholders": {"address": KEY_SCENE}},
            id="named-by-its-address",
        ),
    ],
)
async def test_a_scenes_device_is_made_without_setting_a_field_by_key(
    hass: HomeAssistant, setup: SetupFixture, monkeypatch: pytest.MonkeyPatch, name: str | None, fields: dict[str, Any]
) -> None:
    hub = await setup()
    monkeypatch.setattr("custom_components.nikobus_ng.entity.DeviceInfo", _DeviceInfo2026_12)
    info = function_device(hub, f"{KEY_SCENE}_scene", "central_function", KEY_SCENE, name)
    assert vars(info) == {
        "identifiers": {(DOMAIN, f"{KEY_SCENE}_scene")},
        "manufacturer": "Niko",
        "via_device_id": hub.group_device_id("scenes"),
        **fields,
    }
