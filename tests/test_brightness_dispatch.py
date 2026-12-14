"""Exercise brightness suppression through Adaptive Lighting's dispatch paths."""

import pytest
from homeassistant.components.adaptive_lighting.const import (
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_DETECT_NON_HA_CHANGES,
    CONF_INITIAL_TRANSITION,
    CONF_INTERCEPT,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MULTI_LIGHT_INTERCEPT,
    CONF_SEPARATE_TURN_ON_COMMANDS,
    CONF_SKIP_REDUNDANT_COMMANDS,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_TRANSITION,
    CONF_TRANSITION,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    DATA_COMPONENT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    MAJOR_VERSION,
    MINOR_VERSION,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_UNAVAILABLE,
)
from homeassistant.setup import async_setup_component

from .test_switch import (
    _call_light,
    _control_transition_clock,
    setup_switch,
)


class _DispatchLight(LightEntity):
    """Capture the commands separately from physical reports."""

    _attr_supported_features = LightEntityFeature.TRANSITION
    _attr_should_poll = False
    _attr_color_temp_kelvin = 2700

    def __init__(self, index, brightness, mode):
        self._attr_name = f"Dispatch Light {index}"
        self._attr_brightness = brightness
        self._attr_is_on = bool(brightness)
        self._attr_available = brightness is not None
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}
        self.commands = []

    async def async_turn_on(self, **kwargs):
        """Record a request without emitting a device report."""
        self.commands.append(kwargs)

    def report_brightness(self, brightness):
        """Publish a physical device report."""
        self._attr_brightness = brightness
        self._attr_is_on = brightness > 0
        self.async_write_ha_state()


@pytest.fixture
async def dispatch(hass):
    """Create a profile with a fixed target of 50% (brightness 128)."""
    assert await async_setup_component(hass, "light", {})
    async with _control_transition_clock() as clock:

        async def setup(brightness, *, mode=ColorMode.BRIGHTNESS, **options):
            lights = [
                _DispatchLight(index, value, mode)
                for index, value in enumerate(brightness)
            ]
            await hass.data[DATA_COMPONENT].async_add_entities(lights)
            members = [light.entity_id for light in lights]
            _, switch = await setup_switch(
                hass,
                {
                    CONF_LIGHTS: members,
                    CONF_DETECT_NON_HA_CHANGES: False,
                    CONF_MIN_BRIGHTNESS: 50,
                    CONF_MAX_BRIGHTNESS: 50,
                    CONF_MULTI_LIGHT_INTERCEPT: False,
                    CONF_INTERVAL: 3600,
                    CONF_INITIAL_TRANSITION: 0,
                    CONF_TRANSITION: 55,
                    CONF_SKIP_REDUNDANT_COMMANDS: True,
                    **options,
                },
            )
            for light in lights:
                light.commands.clear()
            return switch, lights, clock

        yield setup


@pytest.mark.parametrize(
    ("skip", "tolerance", "levels", "sent", "timers"),
    [
        (True, 0, (127, 128), {0}, {0}),
        (True, 2, (126, 130), set(), set()),
        (True, 4, (123, 124, 132, 133, 0, None), {0, 3}, {0, 3}),
        # Without filtering, send all commands but keep the default timer tolerance.
        (False, 0, (126, 127), {0, 1}, set()),
        (False, 10, (123, 124), {0, 1}, {0, 1}),
    ],
)
async def test_periodic_brightness_dispatch(
    hass,
    dispatch,
    skip,
    tolerance,
    levels,
    sent,
    timers,
):
    """Only nonredundant fades start timers, even if filtering is disabled."""
    switch, lights, _ = await dispatch(
        levels,
        **{
            CONF_SKIP_REDUNDANT_COMMANDS: skip,
            CONF_BRIGHTNESS_TOLERANCE: tolerance,
        },
    )
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    for index, light in enumerate(lights):
        assert light.commands == (
            [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}] if index in sent else []
        )
        assert switch.manager.is_transition_timer_running(light.entity_id) is (
            index in timers
        )
        if levels[index] == 0:
            assert hass.states.is_state(light.entity_id, STATE_OFF)
        elif levels[index] is None:
            assert hass.states.is_state(light.entity_id, STATE_UNAVAILABLE)


async def test_split_adaptation_keeps_color_when_brightness_is_redundant(
    hass,
    dispatch,
):
    """A filtered brightness phase never suppresses an unrelated color request."""
    switch, (light,), _ = await dispatch(
        (124,),
        mode=ColorMode.COLOR_TEMP,
        **{
            CONF_BRIGHTNESS_TOLERANCE: 4,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_TRANSITION: 2,
        },
    )
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    expected = {ATTR_COLOR_TEMP_KELVIN: 3500, ATTR_TRANSITION: 1}
    if (MAJOR_VERSION, MINOR_VERSION) < (2026, 3):
        # Older Core adds the equivalent mired value at light dispatch.
        expected["color_temp"] = 285
    assert light.commands == [expected]


async def test_intercepted_turn_on_then_periodic_filtering(hass, dispatch):
    """Intercepted activation starts both lights before periodic filtering applies."""
    switch, lights, _ = await dispatch(
        (0, 0),
        **{
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_BRIGHTNESS_TOLERANCE: 4,
        },
    )
    await _call_light(hass, SERVICE_TURN_ON, [light.entity_id for light in lights])
    await hass.async_block_till_done()
    assert [light.commands for light in lights] == [[{ATTR_BRIGHTNESS: 128}]] * 2
    for light, brightness in zip(lights, (124, 123), strict=True):
        light.report_brightness(brightness)
        light.commands.clear()
    await hass.async_block_till_done()

    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    assert not lights[0].commands
    assert lights[1].commands == [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}]


async def test_sleep_transition_respects_tolerance(hass, dispatch):
    """A sleep change suppresses redundant brightness and retains its own duration."""
    switch, lights, _ = await dispatch(
        (53, 66),
        **{
            CONF_BRIGHTNESS_TOLERANCE: 4,
            CONF_SLEEP_BRIGHTNESS: 20,
            CONF_SLEEP_TRANSITION: 6,
        },
    )
    await hass.services.async_call(
        "switch",
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert not lights[0].commands
    assert lights[1].commands == [{ATTR_BRIGHTNESS: 51, ATTR_TRANSITION: 6}]
    assert not switch.manager.is_transition_timer_running(lights[0].entity_id)
    assert switch.manager.is_transition_timer_running(lights[1].entity_id)


@pytest.mark.parametrize(("before", "after", "resend"), [(0, 4, False), (4, 0, True)])
async def test_change_tolerance_during_transition(
    hass,
    dispatch,
    before,
    after,
    resend,
):
    """Keep the current fade and apply the new tolerance after it ends."""
    switch, (light,), clock = await dispatch(
        (120,),
        **{CONF_BRIGHTNESS_TOLERANCE: before},
    )
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert light.commands == [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}]
    light.commands.clear()

    timer = switch.manager.transition_timers[light.entity_id].task
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_BRIGHTNESS_TOLERANCE: after},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.manager.transition_timers[light.entity_id].task is timer
    assert not timer.done()
    assert not light.commands

    light.report_brightness(127)
    await hass.async_block_till_done()
    await clock.advance(60)
    assert timer.done()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert light.commands == (
        [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}] if resend else []
    )
