"""Tests for Planckian XY adaptation and native color readback."""

import asyncio
from datetime import datetime, time, timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    COLOR_ATTRS,
    LightControlAttributes,
    _remove_redundant_attributes,
)
from homeassistant.components.adaptive_lighting.color_and_brightness import (
    color_temperature_to_planckian_xy,
)
from homeassistant.components.adaptive_lighting.const import (
    CONF_ADAPT_UNTIL_SLEEP,
    CONF_DETECT_NON_HA_CHANGES,
    CONF_INITIAL_TRANSITION,
    CONF_INTERCEPT,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MULTI_LIGHT_INTERCEPT,
    CONF_ONLY_ONCE,
    CONF_PREFER_RGB_COLOR,
    CONF_SEPARATE_TURN_ON_COMMANDS,
    CONF_SLEEP_RGB_COLOR,
    CONF_SLEEP_RGB_OR_COLOR_TEMP,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_TIME,
    CONF_USE_XY_FOR_COLOR_TEMP,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SLEEP_RGB_COLOR,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
)
from homeassistant.components.adaptive_lighting.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.adaptive_lighting.switch import _attributes_have_changed
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.components.light import DATA_COMPONENT as LIGHT_COMPONENT
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, CONF_LIGHTS, STATE_ON
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util.color import (
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_RGB,
    color_xy_to_temperature,
)

from .test_switch import _call_light, _control_transition_clock, setup_switch

PLANCKIAN_XY = (0.4053, 0.3908)  # 3500 K
LEGACY_XY = (0.453, 0.374)  # HA's conversion of the legacy 3500 K RGB triplet


class _NativeColorLight(LightEntity):
    """Report the color HA passes to a driver with one native color mode."""

    _attr_is_on = False
    _attr_should_poll = False
    _attr_min_color_temp_kelvin = 2000
    _attr_max_color_temp_kelvin = 6500

    def __init__(self, name, mode):
        self._attr_name = name
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}

    async def async_turn_on(self, **kwargs):
        self._attr_is_on = True
        for attr in (
            ATTR_BRIGHTNESS,
            ATTR_XY_COLOR,
            ATTR_COLOR_TEMP_KELVIN,
            ATTR_RGB_COLOR,
        ):
            if attr in kwargs:
                setattr(self, f"_attr_{attr}", kwargs[attr])
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):  # noqa: ARG002
        self._attr_is_on = False
        self.async_write_ha_state()


async def _setup_native_lights(hass, *lights):
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities(lights)


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        pytest.param({}, LEGACY_XY, id="off-by-default"),
        pytest.param({CONF_USE_XY_FOR_COLOR_TEMP: True}, PLANCKIAN_XY, id="opt-in"),
        pytest.param(
            {CONF_USE_XY_FOR_COLOR_TEMP: True, CONF_PREFER_RGB_COLOR: True},
            LEGACY_XY,
            id="prefer-rgb",
        ),
    ],
)
async def test_planckian_xy_color_only_turn_on(hass, options, expected):
    """Send the opt-in target even when brightness is disabled."""
    xy = _NativeColorLight("xy", ColorMode.XY)
    await _setup_native_lights(hass, xy)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [xy.entity_id],
            CONF_INTERCEPT: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            **options,
        },
    )
    await switch.adapt_brightness_switch.async_turn_off()
    await _call_light(hass, SERVICE_TURN_ON, xy.entity_id)
    await hass.async_block_till_done()
    assert xy.xy_color == expected


async def test_planckian_xy_default_kelvin_sleep_turn_on(hass):
    xy = _NativeColorLight("xy", ColorMode.XY)
    await _setup_native_lights(hass, xy)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [xy.entity_id],
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
        },
    )
    await switch.sleep_mode_switch.async_turn_on()
    await hass.async_block_till_done()
    await _call_light(hass, SERVICE_TURN_ON, xy.entity_id)
    await hass.async_block_till_done()

    expected = color_temperature_to_planckian_xy(DEFAULT_SLEEP_COLOR_TEMP)
    assert hass.states.get(xy.entity_id).attributes[ATTR_XY_COLOR] == expected
    assert switch.manager.last_service_data[xy.entity_id][ATTR_XY_COLOR] == expected


async def test_runtime_planckian_option_and_diagnostics(hass):
    """Changing a live profile records XY; RGB sleep keeps its literal target."""
    xy = _NativeColorLight("xy", ColorMode.XY)
    await _setup_native_lights(hass, xy)
    sleep_rgb = (33, 58, 250)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [xy.entity_id],
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_SLEEP_RGB_COLOR: sleep_rgb,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: ATTR_RGB_COLOR,
        },
    )
    await _call_light(hass, SERVICE_TURN_ON, xy.entity_id)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    assert xy.xy_color == LEGACY_XY

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_USE_XY_FOR_COLOR_TEMP: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert xy.xy_color == PLANCKIAN_XY
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    target = diagnostics["lights"]["light_1"]["global_manager_last_adaptation_values"]
    assert target[ATTR_XY_COLOR] == list(PLANCKIAN_XY)
    assert ATTR_RGB_COLOR not in target

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert xy.xy_color == color_RGB_to_xy(*sleep_rgb)
    assert ATTR_XY_COLOR not in switch.manager.last_service_data[xy.entity_id]


async def test_mixed_sleep_turn_on_partitions_default_rgb_target(hass):
    """The default list-valued sleep RGB target can be dispatched separately."""
    ct = _NativeColorLight("a_ct", ColorMode.COLOR_TEMP)
    ct._attr_min_color_temp_kelvin = DEFAULT_SLEEP_COLOR_TEMP
    rgb = _NativeColorLight("b_rgb", ColorMode.RGB)
    await _setup_native_lights(hass, ct, rgb)
    lights = [ct.entity_id, rgb.entity_id]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: ATTR_RGB_COLOR,
        },
    )
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    await _call_light(hass, SERVICE_TURN_ON, lights)
    await hass.async_block_till_done()

    for light, attr, expected_color in (
        (ct, ATTR_COLOR_TEMP_KELVIN, DEFAULT_SLEEP_COLOR_TEMP),
        (rgb, ATTR_RGB_COLOR, tuple(DEFAULT_SLEEP_RGB_COLOR)),
    ):
        assert getattr(light, attr) == expected_color
        baseline = switch.manager.last_service_data[light.entity_id]
        assert baseline.keys() & COLOR_ATTRS == {attr}
        assert baseline[attr] == expected_color


@pytest.mark.parametrize(
    ("xy_first", "min_kelvin", "caller_xy", "split"),
    [
        pytest.param(False, 2000, None, False, id="ct-first"),
        pytest.param(True, 2000, None, False, id="xy-first"),
        pytest.param(False, 4000, None, False, id="clamped-ct-first"),
        pytest.param(True, 4000, None, False, id="clamped-ct-last"),
        pytest.param(True, 2000, (0.5, 0.4), False, id="caller-xy"),
        pytest.param(True, 2000, (0.5, 0.4), True, id="caller-xy-split"),
        pytest.param(False, 2000, (0.5, 0.4), False, id="caller-xy-ct-first"),
    ],
)
async def test_mixed_turn_on_uses_each_native_target(
    hass,
    xy_first,
    min_kelvin,
    caller_xy,
    split,
):
    """The shared color cannot change the target or baseline of other modes."""
    xy = _NativeColorLight("a_xy" if xy_first else "b_xy", ColorMode.XY)
    ct = _NativeColorLight("b_ct" if xy_first else "a_ct", ColorMode.COLOR_TEMP)
    rgb = _NativeColorLight("c_rgb", ColorMode.RGB)
    ct._attr_min_color_temp_kelvin = min_kelvin
    await _setup_native_lights(hass, xy, ct, rgb)
    lights = sorted((xy.entity_id, ct.entity_id, rgb.entity_id))
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    params = {ATTR_XY_COLOR: caller_xy} if caller_xy else {}
    await _call_light(hass, SERVICE_TURN_ON, lights, **params)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()

    expected = [
        (xy, ATTR_XY_COLOR, caller_xy or PLANCKIAN_XY),
        (
            ct,
            ATTR_COLOR_TEMP_KELVIN,
            (
                color_xy_to_temperature(*caller_xy)
                if caller_xy
                else max(min_kelvin, 3500)
            ),
        ),
        (
            rgb,
            ATTR_RGB_COLOR,
            (
                color_xy_to_RGB(*caller_xy)
                if caller_xy
                else tuple(map(round, color_temperature_to_rgb(3500)))
            ),
        ),
    ]
    manager = switch.manager
    for light, attr, value in expected:
        assert light.is_on
        assert light.brightness == 128
        assert getattr(light, attr) == value
        baseline = manager.last_service_data[light.entity_id]
        if caller_xy:
            assert not baseline.keys() & COLOR_ATTRS
        else:
            assert baseline.keys() & COLOR_ATTRS == {attr}
            assert baseline[attr] == value

    # Report a slightly rounded XY and then a local color change, outside HA.
    if caller_xy:
        return
    for coords, manual in (
        ((0.405, 0.391), LightControlAttributes.NONE),
        ((0.408, 0.391), LightControlAttributes.NONE),
        ((0.14, 0.06), LightControlAttributes.COLOR),
    ):
        await xy.async_turn_on(xy_color=coords)
        await manager.update_manually_controlled_from_untracked_change(
            switch,
            xy.entity_id,
            force=False,
            context=Context(),
        )
        assert manager.get_manual_control_attributes(xy.entity_id) == manual


async def test_mixed_turn_on_adapts_brightness_with_on_off_light_first(hass):
    """The first member cannot supply brightness, but the XY bulb still needs it."""
    on_off = _NativeColorLight("a_on_off", ColorMode.ONOFF)
    xy = _NativeColorLight("b_xy", ColorMode.XY)
    await _setup_native_lights(hass, on_off, xy)
    lights = [on_off.entity_id, xy.entity_id]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_ONLY_ONCE: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    caller_xy = (0.5, 0.4)
    await _call_light(hass, SERVICE_TURN_ON, lights, **{ATTR_XY_COLOR: caller_xy})
    await hass.async_block_till_done()

    assert on_off.is_on
    assert xy.is_on
    assert xy.xy_color == caller_xy
    assert xy.brightness == 128
    assert switch.manager.last_service_data[xy.entity_id] == {
        ATTR_ENTITY_ID: xy.entity_id,
        ATTR_BRIGHTNESS: 128,
    }


async def test_split_turn_on_preserves_caller_xy_transition(hass):
    """Caller color and adaptive brightness share the full requested transition."""
    xy = _NativeColorLight("xy", ColorMode.XY)
    xy._attr_supported_features = LightEntityFeature.TRANSITION
    await _setup_native_lights(hass, xy)
    await setup_switch(
        hass,
        {
            CONF_LIGHTS: [xy.entity_id],
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    caller_xy = (0.5, 0.4)
    with patch.object(xy, "async_turn_on", wraps=xy.async_turn_on) as sent:
        async with _control_transition_clock():
            await _call_light(
                hass,
                SERVICE_TURN_ON,
                xy.entity_id,
                **{ATTR_XY_COLOR: caller_xy, ATTR_TRANSITION: 30},
            )
            await hass.async_block_till_done()

    sent.assert_awaited_once_with(
        **{ATTR_XY_COLOR: caller_xy, ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 30},
    )


@pytest.mark.parametrize("blend", ["intensity", "sunset"])
@pytest.mark.parametrize("on_turn_on", [False, True], ids=["update", "intercept"])
async def test_mixed_xy_and_rgb_sleep_blend_is_continuous(hass, blend, on_turn_on):
    """Each bulb starts blending from the white it received before the blend."""
    rgb = _NativeColorLight("a_rgb", ColorMode.RGB)
    xy = _NativeColorLight("b_xy", ColorMode.XY)
    await _setup_native_lights(hass, rgb, xy)
    lights = [rgb.entity_id, xy.entity_id]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_SUNRISE_TIME: time(6),
            CONF_SUNSET_TIME: time(18),
            CONF_ADAPT_UNTIL_SLEEP: blend == "sunset",
            CONF_SLEEP_RGB_OR_COLOR_TEMP: ATTR_RGB_COLOR,
            CONF_SLEEP_RGB_COLOR: (33, 58, 250),
        },
    )
    sunset = datetime(2026, 3, 21, 18, tzinfo=switch._sun_light_settings.timezone)
    with patch(
        "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
        return_value=sunset,
    ) as clock:
        await _call_light(hass, SERVICE_TURN_ON, lights)
        await hass.async_block_till_done()
        white_rgb = tuple(map(round, color_temperature_to_rgb(3500)))
        assert rgb.rgb_color == white_rgb
        assert xy.xy_color == PLANCKIAN_XY

        if blend == "intensity":
            await switch.async_set_intensity(99, adapt=False)
        else:
            clock.return_value = sunset + timedelta(seconds=1)
        if on_turn_on:
            await _call_light(hass, SERVICE_TURN_OFF, lights)
            await _call_light(hass, SERVICE_TURN_ON, lights)
        else:
            await switch._update_attrs_and_maybe_adapt_lights(
                context=switch.create_context("test"),
                transition=0,
                force=True,
            )
        await hass.async_block_till_done()

    assert rgb.rgb_color == pytest.approx(white_rgb, abs=7)
    assert xy.xy_color == pytest.approx(PLANCKIAN_XY, abs=0.007)


@pytest.mark.parametrize("fail", [False, True], ids=["success", "driver-error"])
async def test_mixed_turn_on_waits_for_parallel_color_partition(hass, fail):
    """The shared bulb can turn on while its peer is still handling the call."""
    ct = _NativeColorLight("a_ct", ColorMode.COLOR_TEMP)
    xy = _NativeColorLight("b_xy", ColorMode.XY)
    await _setup_native_lights(hass, ct, xy)
    lights = [ct.entity_id, xy.entity_id]
    await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
        },
    )

    shared_on = asyncio.Event()
    partition_started = asyncio.Event()
    release_partition = asyncio.Event()
    turn_on_ct, turn_on_xy = ct.async_turn_on, xy.async_turn_on

    async def mark_shared_on(**kwargs):
        await turn_on_ct(**kwargs)
        shared_on.set()

    async def delayed_turn_on(**kwargs):
        partition_started.set()
        await release_partition.wait()
        if fail:
            msg = "XY driver failed"
            raise HomeAssistantError(msg)
        await turn_on_xy(**kwargs)

    with (
        patch.object(ct, "async_turn_on", side_effect=mark_shared_on),
        patch.object(xy, "async_turn_on", side_effect=delayed_turn_on),
    ):
        turning_on = asyncio.create_task(_call_light(hass, SERVICE_TURN_ON, lights))
        try:
            async with asyncio.timeout(2):
                await partition_started.wait()
                await shared_on.wait()
            assert not turning_on.done()
        finally:
            release_partition.set()
            if fail:
                with pytest.raises(HomeAssistantError, match="XY driver failed"):
                    await turning_on
            else:
                await turning_on
        await hass.async_block_till_done()
    assert ct.color_temp_kelvin == 3500
    if not fail:
        assert xy.xy_color == PLANCKIAN_XY


@pytest.mark.parametrize(
    ("kelvin", "xy"),
    [
        (500, (0.6531, 0.3447)),
        (2700, (0.46, 0.411)),
        (3500, PLANCKIAN_XY),
        (5500, (0.3324, 0.3408)),
        (25000, (0.2636, 0.2671)),
    ],
)
def test_planckian_locus_and_domain(kelvin, xy):
    assert color_temperature_to_planckian_xy(kelvin) == xy


@pytest.mark.parametrize(
    ("target", "reported", "mode", "redundant"),
    [
        (PLANCKIAN_XY, [0.405, 0.391], ColorMode.XY, True),
        (PLANCKIAN_XY, [0.401, 0.391], ColorMode.XY, False),
        (PLANCKIAN_XY, PLANCKIAN_XY, ColorMode.COLOR_TEMP, False),
        ((True, 0.5), (1, 0.5), ColorMode.XY, False),
        ((1, 0.5), (True, 0.5), ColorMode.XY, False),
        ((1.001, 0.5), (1, 0.5), ColorMode.XY, False),
        (PLANCKIAN_XY, [0.4053], ColorMode.XY, False),
        (PLANCKIAN_XY, [0.4053, "0.39"], ColorMode.XY, False),
    ],
)
def test_xy_redundancy_checks_coordinates_and_mode(target, reported, mode, redundant):
    state = State(
        "light.xy",
        STATE_ON,
        {ATTR_XY_COLOR: reported, ATTR_COLOR_MODE: mode},
    )
    command = {ATTR_XY_COLOR: target}
    assert _remove_redundant_attributes(command, state) == (
        {} if redundant else command
    )


@pytest.mark.parametrize(
    ("old", "new", "changed"),
    [
        (
            {ATTR_RGB_COLOR: color_xy_to_RGB(*PLANCKIAN_XY)},
            {ATTR_COLOR_MODE: ColorMode.XY},
            LightControlAttributes.NONE,
        ),
        (
            {ATTR_XY_COLOR: PLANCKIAN_XY},
            {ATTR_COLOR_MODE: ColorMode.RGB},
            LightControlAttributes.COLOR,
        ),
        (
            {ATTR_XY_COLOR: PLANCKIAN_XY},
            {ATTR_XY_COLOR: None},
            LightControlAttributes.COLOR,
        ),
        (
            {ATTR_XY_COLOR: PLANCKIAN_XY},
            {ATTR_COLOR_TEMP_KELVIN: 3500},
            LightControlAttributes.COLOR,
        ),
        (
            {ATTR_COLOR_TEMP_KELVIN: 3500},
            {ATTR_COLOR_MODE: ColorMode.XY},
            LightControlAttributes.COLOR,
        ),
    ],
)
def test_native_xy_mode_changes(old, new, changed):
    reported = {
        ATTR_XY_COLOR: PLANCKIAN_XY,
        ATTR_RGB_COLOR: color_xy_to_RGB(*PLANCKIAN_XY),
    }
    assert (
        _attributes_have_changed("light.xy", old, reported | new, Context()) == changed
    )
