"""Tests for Planckian XY adaptation and native color readback."""

import asyncio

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
    CONF_DETECT_NON_HA_CHANGES,
    CONF_INITIAL_TRANSITION,
    CONF_INTERCEPT,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MULTI_LIGHT_INTERCEPT,
    CONF_PREFER_RGB_COLOR,
    CONF_SLEEP_RGB_COLOR,
    CONF_SLEEP_RGB_OR_COLOR_TEMP,
    CONF_USE_XY_FOR_COLOR_TEMP,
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
    ATTR_XY_COLOR,
    SERVICE_TURN_ON,
    ColorMode,
    LightEntity,
)
from homeassistant.components.light import DATA_COMPONENT as LIGHT_COMPONENT
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, CONF_LIGHTS, STATE_ON
from homeassistant.core import Context, State
from homeassistant.setup import async_setup_component
from homeassistant.util.color import (
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_RGB,
    color_xy_to_temperature,
)

from .test_switch import _call_light, setup_switch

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


@pytest.mark.parametrize(
    ("xy_first", "min_kelvin", "caller_xy"),
    [
        pytest.param(False, 2000, False, id="ct-first"),
        pytest.param(True, 2000, False, id="xy-first"),
        pytest.param(False, 4000, False, id="clamped-ct-first"),
        pytest.param(True, 4000, False, id="clamped-ct-last"),
        pytest.param(True, 2000, True, id="caller-xy-keeps-shared-payload"),
    ],
)
async def test_mixed_turn_on_uses_each_native_target(
    hass,
    xy_first,
    min_kelvin,
    caller_xy,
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
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    params = {ATTR_XY_COLOR: PLANCKIAN_XY} if caller_xy else {}
    await _call_light(hass, SERVICE_TURN_ON, lights, **params)
    await hass.async_block_till_done()

    expected = [
        (xy, ATTR_XY_COLOR, PLANCKIAN_XY),
        (
            ct,
            ATTR_COLOR_TEMP_KELVIN,
            (
                color_xy_to_temperature(*PLANCKIAN_XY)
                if caller_xy
                else max(min_kelvin, 3500)
            ),
        ),
        (
            rgb,
            ATTR_RGB_COLOR,
            (
                color_xy_to_RGB(*PLANCKIAN_XY)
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
