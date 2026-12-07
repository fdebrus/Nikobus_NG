"""An LED key that no LED can follow.

An output is switched through its LED key so that the LEDs stay in
step. The simulated plates are 05-064, a type without feedback LEDs.
Where a test needs a plate with LEDs, the stored entry of one is given
the type and model the library writes for a 05-064-02, and says so.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.nikobus_ng.const import CONF_LED_KEYS, DOMAIN

from .conftest import ENTRY_ID, KEY_SWITCH_1, KEY_SWITCH_8, PLATE, SWITCH, SetupFixture
from .test_remaining import _options, _reloaded, _stored

ISSUE = f"led_keys_without_leds_{ENTRY_ID}"


def _with_leds(hass_storage: dict[str, Any], plate: str) -> None:
    """Make a stored plate a 05-064-02: four keys with feedback LEDs."""
    _stored(hass_storage)["buttons"]["nikobus_button"][plate].update(device_type="40", model="05-064-02")


async def test_the_form_says_once_that_no_led_follows_and_keeps_the_key_when_asked(
    hass: HomeAssistant, setup: SetupFixture, entry: MockConfigEntry
) -> None:
    hub = await setup()
    keys = {"on_key": KEY_SWITCH_1, "off_key": KEY_SWITCH_1}
    result = await _options(hass, entry, {"next_step_id": "led_key"}, {"output": f"{SWITCH}:1"}, keys)
    assert (result["type"], result["errors"]) == (FlowResultType.FORM, {"base": "led_key_without_led"})
    assert "keep_led_keys" in {str(field) for field in result["data_schema"].schema}
    assert CONF_LED_KEYS not in entry.options

    result = await hass.config_entries.options.async_configure(result["flow_id"], {**keys, "keep_led_keys": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_LED_KEYS] == {f"{SWITCH}:1": keys}
    await _reloaded(hass, entry, hub)
    # Kept on purpose: the repair, whose fix removes the keys it lists, does not list it.
    assert entry.options["led_keys_kept"] == [f"{SWITCH}:1"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None


async def test_a_key_on_a_plate_with_leds_is_taken_without_a_word(
    hass: HomeAssistant, hass_storage: dict[str, Any], setup: SetupFixture, entry: MockConfigEntry
) -> None:
    _with_leds(hass_storage, PLATE)
    hub = await setup()
    result = await _options(
        hass, entry, {"next_step_id": "led_key"}, {"output": f"{SWITCH}:1"}, {"on_key": KEY_SWITCH_1}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await _reloaded(hass, entry, hub)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None


async def test_a_key_without_leds_is_taken_when_a_plate_with_leds_drives_the_output(
    hass: HomeAssistant, hass_storage: dict[str, Any], scanned: SetupFixture, entry: MockConfigEntry
) -> None:
    """The scan read that the key of the plate with LEDs drives output 1: a press keeps its LED in step."""
    _with_leds(hass_storage, PLATE)
    hub = await scanned()
    assert [key.bus_address for key in hub.inventory.keys_driving(SWITCH, 1)] == [KEY_SWITCH_1]
    result = await _options(
        hass, entry, {"next_step_id": "led_key"}, {"output": f"{SWITCH}:1"}, {"on_key": KEY_SWITCH_8}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await _reloaded(hass, entry, hub)


async def test_the_repair_lists_such_keys_and_removes_them(
    hass: HomeAssistant, setup: SetupFixture, entry: MockConfigEntry, hass_client: ClientSessionGenerator
) -> None:
    assert await async_setup_component(hass, "repairs", {})
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_LED_KEYS: {f"{SWITCH}:1": {"on_key": KEY_SWITCH_1, "off_key": KEY_SWITCH_1}}}
    )
    hub = await setup()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    assert issue.is_fixable
    assert issue.translation_placeholders["count"] == "1"
    assert f"output 1: key {KEY_SWITCH_1}" in issue.translation_placeholders["outputs"]

    client = await hass_client()
    response = await client.post("/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": ISSUE})
    flow = await response.json()
    response = await client.post(f"/api/repairs/issues/fix/{flow['flow_id']}", json={})
    assert (await response.json())["type"] == "create_entry"
    await _reloaded(hass, entry, hub)
    assert entry.options[CONF_LED_KEYS] == {}
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None
