"""Regression tests for per-profile manual brightness detection."""

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes,
)
from homeassistant.components.adaptive_lighting.const import (
    CONF_AUTORESET_CONTROL,
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_DETECT_NON_HA_CHANGES,
    CONF_INITIAL_TRANSITION,
    CONF_MANUAL_BRIGHTNESS_THRESHOLD,
    CONF_MANUAL_CONTROL,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
    CONF_SKIP_REDUNDANT_COMMANDS,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_TRANSITION,
    CONF_TAKE_OVER_CONTROL,
    CONF_TAKE_OVER_CONTROL_MODE,
    CONF_TRANSITION,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    TakeOverControlMode,
)
from homeassistant.components.adaptive_lighting.switch import _attributes_have_changed
from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_LIGHTS,
    CONF_NAME,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import Context

from .test_switch import (
    ENTITY_LIGHT_1,
    ENTITY_LIGHT_2,
    ENTITY_LIGHT_3,
    _call_light,
    _control_transition_clock,
    _track_adaptive_light_calls,
    set_light_brightness,
    setup_lights,
    setup_lights_and_switch,
    setup_switch,
)

FIXED_TARGET = {
    CONF_MIN_BRIGHTNESS: 50,
    CONF_MAX_BRIGHTNESS: 50,
    CONF_MIN_COLOR_TEMP: 4000,
    CONF_MAX_COLOR_TEMP: 4000,
}


def _report_brightness(light, brightness):
    """Publish a device report without a Home Assistant light service call."""
    set_light_brightness(light, brightness)
    light.async_set_context(Context())
    light.async_write_ha_state()


async def _interval(hass, switch):
    """Run one periodic adaptation and finish its Home Assistant tasks."""
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()


def _manual_events(hass):
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    return events


def _manual_axes(switch, light):
    return switch.manager.get_manual_control_attributes(light.entity_id)


def _manual_brightness(manager, entity_id):
    return manager.last_manual_control_state[entity_id][
        LightControlAttributes.BRIGHTNESS
    ][ATTR_BRIGHTNESS]


@pytest.mark.parametrize("threshold", [0, 1, 4, 5, 10, 15, 25, 50])
@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("excess", [0, 1])
def test_manual_threshold_boundaries(threshold, sign, excess):
    """Only differences strictly greater than the threshold are manual."""
    difference = sign * (threshold + excess)
    result = _attributes_have_changed(
        "light.test",
        {ATTR_BRIGHTNESS: 102},
        {ATTR_BRIGHTNESS: 102 + difference},
        Context(),
        attributes=LightControlAttributes.BRIGHTNESS,
        manual_brightness_threshold=threshold,
    )
    assert (LightControlAttributes.BRIGHTNESS in result) == (excess == 1)


@pytest.mark.parametrize(
    ("threshold", "tolerance", "reported", "manual", "corrected"),
    [
        (10, 4, 132, False, False),  # Exactly redundant.
        (10, 4, 133, False, True),  # Outside tolerance, below the threshold.
        (3, 8, 124, True, False),  # Manual even within redundancy tolerance.
        (0, 0, 129, True, False),
        (None, 0, 103, False, True),  # Default threshold, exact boundary.
        (None, 0, 102, True, False),  # One unit past the default threshold.
    ],
)
async def test_interval_manual_detection_and_redundancy(
    hass,
    threshold,
    tolerance,
    reported,
    manual,
    corrected,
):
    """Detection and command filtering make independent decisions during adaptation."""
    config = {
        **FIXED_TARGET,
        CONF_BRIGHTNESS_TOLERANCE: tolerance,
        CONF_SKIP_REDUNDANT_COMMANDS: True,
    }
    if threshold is not None:
        config[CONF_MANUAL_BRIGHTNESS_THRESHOLD] = threshold
    switch, (light, *_) = await setup_lights_and_switch(hass, config)
    entity_id = light.entity_id
    manager = switch.manager
    assert manager.last_service_data[entity_id][ATTR_BRIGHTNESS] == 128
    events = _manual_events(hass)
    calls = _track_adaptive_light_calls(hass)

    _report_brightness(light, reported)
    await _interval(hass, switch)

    expected = (
        LightControlAttributes.BRIGHTNESS if manual else LightControlAttributes.NONE
    )
    assert _manual_axes(switch, light) == expected
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == (
        [expected] if manual else []
    )
    assert [
        call[ATTR_BRIGHTNESS]
        for call in calls
        if call[ATTR_ENTITY_ID] == entity_id and ATTR_BRIGHTNESS in call
    ] == ([128] if corrected else [])
    assert light.brightness == (128 if corrected else reported)


@pytest.mark.parametrize(
    ("mode", "brightness_enabled", "detect", "takeover", "manual", "send_color"),
    [
        ("pause_all", True, True, True, True, False),
        ("pause_changed", True, True, True, True, True),
        ("pause_all", False, True, True, False, True),
        ("pause_all", True, False, True, False, True),
        ("pause_all", True, False, False, False, True),
        # Enabling detection implicitly enables takeover during setup.
        ("pause_all", True, True, False, True, False),
    ],
    ids=[
        "pause-all",
        "pause-changed",
        "axis-disabled",
        "detection-off",
        "takeover-off",
        "detection-requires-takeover",
    ],
)
async def test_detection_uses_enabled_axes_and_takeover_mode(
    hass,
    mode,
    brightness_enabled,
    detect,
    takeover,
    manual,
    send_color,
):
    """The threshold only applies when brightness detection is active."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            **FIXED_TARGET,
            CONF_MANUAL_BRIGHTNESS_THRESHOLD: 0,
            CONF_DETECT_NON_HA_CHANGES: detect,
            CONF_TAKE_OVER_CONTROL: takeover,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
        },
    )
    if not brightness_enabled:
        await switch.adapt_brightness_switch.async_turn_off()
    calls = _track_adaptive_light_calls(hass)

    _report_brightness(light, 129)
    await _interval(hass, switch)

    entity_id = light.entity_id
    expected = (
        LightControlAttributes.BRIGHTNESS if manual else LightControlAttributes.NONE
    )
    assert _manual_axes(switch, light) == expected
    attrs = {key for call in calls if call[ATTR_ENTITY_ID] == entity_id for key in call}
    assert (ATTR_BRIGHTNESS in attrs) == (brightness_enabled and not manual)
    assert (ATTR_COLOR_TEMP_KELVIN in attrs) is send_color


@pytest.mark.parametrize("threshold", [0, 50])
async def test_manual_threshold_leaves_ha_service_and_color_detection_unchanged(
    hass,
    threshold,
):
    """An explicit one-unit HA change and an external color change are both manual."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            **FIXED_TARGET,
            CONF_MANUAL_BRIGHTNESS_THRESHOLD: threshold,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
        },
    )
    entity_id = light.entity_id
    events = _manual_events(hass)
    await _call_light(hass, SERVICE_TURN_ON, entity_id, brightness=129)
    await hass.async_block_till_done()
    manager = switch.manager
    assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS
    assert _manual_brightness(manager, entity_id) == 129

    light.async_set_context(Context())
    await light.async_turn_on(color_temp_kelvin=3000)
    light.async_write_ha_state()
    await _interval(hass, switch)

    assert _manual_axes(switch, light) == LightControlAttributes.ALL
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.BRIGHTNESS,
        LightControlAttributes.ALL,
    ]


async def test_manual_baseline_only_renews_autoreset_above_threshold(hass):
    """A report at the threshold preserves the baseline and the reset deadline."""
    async with _control_transition_clock() as clock:
        switch, (light, *_) = await setup_lights_and_switch(
            hass,
            {
                **FIXED_TARGET,
                CONF_MANUAL_BRIGHTNESS_THRESHOLD: 4,
                CONF_AUTORESET_CONTROL: 60,
            },
        )
        entity_id = light.entity_id
        manager = switch.manager
        events = _manual_events(hass)

        _report_brightness(light, 133)
        await _interval(hass, switch)
        timer = manager.auto_reset_manual_control_timers[entity_id]
        first_task = timer.task
        assert _manual_brightness(manager, entity_id) == 133
        assert manager.last_service_data[entity_id][ATTR_BRIGHTNESS] == 128

        await clock.advance(20)
        _report_brightness(light, 137)
        await _interval(hass, switch)
        assert timer.task is first_task
        assert _manual_brightness(manager, entity_id) == 133
        assert len(events) == 1

        _report_brightness(light, 138)
        await _interval(hass, switch)
        assert timer.task is not first_task
        assert _manual_brightness(manager, entity_id) == 138
        assert len(events) == 2

        await clock.advance(40)
        assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS
        await clock.advance(20)
        await hass.async_block_till_done()
        assert _manual_axes(switch, light) == LightControlAttributes.NONE
        assert entity_id not in manager.last_manual_control_state
        assert light.brightness == 128


@pytest.mark.parametrize("reset_at_sleep", [False, True])
async def test_sleep_mode_rebases_or_preserves_manual_brightness(hass, reset_at_sleep):
    """Sleep uses the same threshold and honors the manual-reset option."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            **FIXED_TARGET,
            CONF_MANUAL_BRIGHTNESS_THRESHOLD: 4,
            CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE: reset_at_sleep,
            CONF_SLEEP_BRIGHTNESS: 25,
            CONF_SLEEP_TRANSITION: 0,
        },
    )
    entity_id = light.entity_id
    manager = switch.manager
    _report_brightness(light, 133)
    await _interval(hass, switch)
    assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    if reset_at_sleep:
        assert _manual_axes(switch, light) == LightControlAttributes.NONE
        assert manager.last_service_data[entity_id][ATTR_BRIGHTNESS] == 64
        assert light.brightness == 64
        _report_brightness(light, 68)
        await _interval(hass, switch)
        assert _manual_axes(switch, light) == LightControlAttributes.NONE
        assert light.brightness == 64
        _report_brightness(light, 69)
    else:
        assert light.brightness == 133
        assert _manual_brightness(manager, entity_id) == 133
        _report_brightness(light, 138)
    await _interval(hass, switch)
    assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS
    assert light.brightness == (69 if reset_at_sleep else 138)


async def test_manual_threshold_applies_after_transition(hass):
    """An active fade prevents detection even if the readback exceeds the threshold."""
    async with _control_transition_clock() as clock:
        switch, lights = await setup_lights_and_switch(
            hass,
            {
                **FIXED_TARGET,
                CONF_LIGHTS: [ENTITY_LIGHT_3],
                CONF_MANUAL_BRIGHTNESS_THRESHOLD: 0,
                CONF_INITIAL_TRANSITION: 8,
                CONF_TRANSITION: 8,
            },
        )
        light = lights[2]
        await _call_light(hass, SERVICE_TURN_ON, ENTITY_LIGHT_3)
        await hass.async_block_till_done()
        manager = switch.manager
        assert light.brightness == 128
        assert manager.is_transition_timer_running(ENTITY_LIGHT_3)
        _report_brightness(light, 129)

        await _interval(hass, switch)
        assert _manual_axes(switch, light) == LightControlAttributes.NONE
        await clock.advance(9)
        assert not manager.is_transition_timer_running(ENTITY_LIGHT_3)
        await _interval(hass, switch)
        assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS
        assert light.brightness == 129


async def test_manual_threshold_runtime_setting_is_per_profile(hass):
    """The real settings service changes detection only on the selected profile."""
    first_light, second_light, *_ = await setup_lights(hass)

    async def profile(name, entity_id, threshold):
        _, switch = await setup_switch(
            hass,
            {
                **FIXED_TARGET,
                CONF_INITIAL_TRANSITION: 0,
                CONF_TRANSITION: 0,
                CONF_DETECT_NON_HA_CHANGES: True,
                CONF_SKIP_REDUNDANT_COMMANDS: True,
                CONF_NAME: name,
                CONF_LIGHTS: [entity_id],
                CONF_MANUAL_BRIGHTNESS_THRESHOLD: threshold,
            },
        )
        return switch

    strict = await profile("strict", ENTITY_LIGHT_1, 3)
    lenient = await profile("lenient", ENTITY_LIGHT_2, 50)
    events = _manual_events(hass)

    _report_brightness(first_light, 134)
    _report_brightness(second_light, 134)
    await _interval(hass, strict)
    await _interval(hass, lenient)
    assert first_light.brightness == 134
    assert second_light.brightness == 128
    assert [event.data[SWITCH_DOMAIN] for event in events] == [strict.entity_id]

    baseline = lenient.manager.last_service_data[ENTITY_LIGHT_2].copy()
    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: lenient.entity_id, CONF_MANUAL_BRIGHTNESS_THRESHOLD: 3},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not calls
    assert lenient.manager.last_service_data.get(ENTITY_LIGHT_2) == baseline

    _report_brightness(second_light, 134)
    await _interval(hass, lenient)
    assert second_light.brightness == 134
    assert [event.data[SWITCH_DOMAIN] for event in events] == [
        strict.entity_id,
        lenient.entity_id,
    ]


async def test_zero_brightness_is_compared_while_light_is_on(hass):
    """An on light can report zero, both as a new value and as a later baseline."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {**FIXED_TARGET, CONF_MANUAL_BRIGHTNESS_THRESHOLD: 0},
    )
    entity_id = light.entity_id
    manager = switch.manager
    events = _manual_events(hass)

    for brightness in (0, 1):
        _report_brightness(light, brightness)
        state = hass.states.get(entity_id)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_BRIGHTNESS] == brightness
        await _interval(hass, switch)
        assert _manual_axes(switch, light) == LightControlAttributes.BRIGHTNESS
        assert _manual_brightness(manager, entity_id) == brightness

    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.BRIGHTNESS,
        LightControlAttributes.BRIGHTNESS,
    ]
