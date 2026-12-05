"""A shutter whose output has LED keys: a run commanded here stays a commanded run.

The key set for the output is one no simulated module is linked to, so
the module moves only when the test says so. That is the interval this
is about: the press is on the bus and the motor has not been seen yet.
"""

from __future__ import annotations

import asyncio

from homeassistant.core import HomeAssistant, State
from nikobus_connect.travel import TravelCalculator
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
)

from custom_components.nikobus_ng.const import RELEASE_READ_DELAY
from custom_components.nikobus_ng.cover import NikobusCover
from custom_components.nikobus_ng.hub import NikobusHub

from .conftest import ROLLER, SetupFixture, WallSimulator, wait_for
from .test_cover import COVER, _Clock, _tick
from .test_remaining import _options, _reloaded

#: A key of the simulated plate that no module holds a link for.
LED_KEY = "4B7086"


async def _a_closed_shutter_with_led_keys(
    hass: HomeAssistant, setup: SetupFixture, entry: MockConfigEntry
) -> tuple[NikobusHub, NikobusCover, _Clock]:
    mock_restore_cache(hass, [State(COVER, "closed", {"current_position": 0})])
    hub = await setup()
    await _options(
        hass, entry, {"next_step_id": "led_key"}, {"output": f"{ROLLER}:1"}, {"on_key": LED_KEY, "off_key": LED_KEY}
    )
    hub = await _reloaded(hass, entry, hub)
    entity: NikobusCover = hass.data["domain_entities"]["cover"][COVER]
    clock = _Clock()
    entity._travel = TravelCalculator(10.0, 10.0, clock=clock)
    entity._travel.set_position(0)
    return hub, entity, clock


async def _report(hass: HomeAssistant, simulator: WallSimulator, hub: NikobusHub, value: int) -> None:
    """The module's output as a state read gives it."""
    simulator.gateway.modules[ROLLER].outputs[0] = value
    assert await hub.async_read_group(ROLLER, 1)
    await hass.async_block_till_done()


async def _commanded_to_half(hass: HomeAssistant, simulator: WallSimulator, hub: NikobusHub) -> None:
    """Ask for half open, and let the read that follows the press find the motor still at rest."""
    await hass.services.async_call("cover", "set_cover_position", {"entity_id": COVER, "position": 50}, blocking=True)
    await wait_for(lambda: simulator.host_presses == [LED_KEY])
    await asyncio.sleep(RELEASE_READ_DELAY + 0.3)
    await _report(hass, simulator, hub, 0x00)


async def test_a_read_before_the_motor_is_seen_does_not_end_a_run_commanded_by_led_key(
    hass: HomeAssistant, simulator: WallSimulator, setup: SetupFixture, entry: MockConfigEntry
) -> None:
    hub, entity, clock = await _a_closed_shutter_with_led_keys(hass, setup, entry)
    await _commanded_to_half(hass, simulator, hub)
    state = hass.states.get(COVER)
    assert (state.state, state.attributes["movement_source"]) == ("opening", "ha")

    await _report(hass, simulator, hub, 0x01)
    state = hass.states.get(COVER)
    assert (state.state, state.attributes["movement_source"]) == ("opening", "ha")

    # The estimate reaches the position asked for: the run is ended here, by the key.
    clock.now += 5
    await _tick(hass, entity)
    await wait_for(lambda: simulator.host_presses == [LED_KEY, LED_KEY])
    state = hass.states.get(COVER)
    assert (state.state, state.attributes["current_position"]) == ("open", 50)


async def test_the_motor_seen_running_then_at_rest_ends_a_run_commanded_by_led_key(
    hass: HomeAssistant, simulator: WallSimulator, setup: SetupFixture, entry: MockConfigEntry
) -> None:
    hub, _entity, clock = await _a_closed_shutter_with_led_keys(hass, setup, entry)
    await _commanded_to_half(hass, simulator, hub)
    await _report(hass, simulator, hub, 0x01)
    assert hass.states.get(COVER).attributes["movement_source"] == "ha"

    clock.now += 2
    await _report(hass, simulator, hub, 0x00)
    state = hass.states.get(COVER)
    assert (state.state, state.attributes["current_position"]) == ("open", 20)
    # Stopped elsewhere: nothing is left to end here.
    assert simulator.host_presses == [LED_KEY]


async def test_the_other_direction_reported_is_a_run_started_elsewhere(
    hass: HomeAssistant, simulator: WallSimulator, setup: SetupFixture, entry: MockConfigEntry
) -> None:
    """As before the change: this one guards it, and passes on 0.10.12 too."""
    hub, _entity, _clock = await _a_closed_shutter_with_led_keys(hass, setup, entry)
    await _commanded_to_half(hass, simulator, hub)
    await _report(hass, simulator, hub, 0x02)
    state = hass.states.get(COVER)
    assert (state.state, state.attributes["movement_source"]) == ("closing", "nikobus")
