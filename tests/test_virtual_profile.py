"""Verify virtual daylight from HA observations through AL's two output channels."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .test_ambient_color_profile import at_noon, endpoints
from .test_ambient_profile import WEATHER, attributes, configure, set_sun
from .test_switch import setup_lights, setup_switch

LUX = "ambient_estimated_lux"
FACTOR = "ambient_light_factor"
VIRTUAL = {
    "daylight_mode": "virtual",
    "ambient_base_brightness": 70,
    "ambient_base_color_temp": 3000,
}


def daylight(hass, switch):
    """Read both the raw outdoor estimate and the effective light factor."""
    state = attributes(hass, switch)
    return state[LUX], state[FACTOR]


async def test_stored_lux_weight_has_no_effect_on_ambient_rounding(hass):
    """Leaving Virtual must restore the legacy white point for an odd endpoint."""
    set_sun(hass, 10)
    _, switch = await setup_switch(
        hass,
        {"daylight_mode": "ambient", "max_color_temp": 4203},
    )
    previous = at_noon(switch._sun_light_settings)
    await configure(hass, switch, daylight_mode="virtual", ambient_color_lux_weight=-1)
    assert at_noon(switch._sun_light_settings)["color_temp_kelvin"] == 3703
    await configure(hass, switch, daylight_mode="ambient")
    assert at_noon(switch._sun_light_settings) == previous


async def test_lux_weights_feed_brightness_and_kelvin_independently(hass):
    """The two AL channels can use the same estimate with opposite signs."""
    set_sun(hass, 5)
    _, switch = await setup_switch(hass, VIRTUAL)
    assert daylight(hass, switch) == (4760, 0.476)
    assert endpoints(hass, switch) == (70, 3000)
    await configure(hass, switch, ambient_lux_weight=-1)
    assert endpoints(hass, switch) == (60, 3000)
    await configure(hass, switch, ambient_color_lux_weight=1)
    assert endpoints(hass, switch) == (60, 3238)
    actual = at_noon(switch._sun_light_settings)
    assert actual["brightness_pct"] == 60
    assert actual["color_temp_kelvin"] == 3238
    await configure(hass, switch, ambient_lux_reference=20000)
    assert daylight(hass, switch) == (4760, 0.238)
    assert endpoints(hass, switch) == (65, 3119)
    await configure(hass, switch, ambient_lux_weight=1, ambient_color_lux_weight=-1)
    assert endpoints(hass, switch) == (75, 2881)


async def test_virtual_preview_updates_even_with_neutral_weights(hass):
    """No commands on enabling a preview or receiving observations."""
    lights = await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {
            "lights": [lights[0].entity_id, lights[2].entity_id],
            "initial_transition": 0,
            "transition": 0,
        },
    )
    original = at_noon(switch._sun_light_settings)
    calls = []

    @callback
    def record(event):
        if event.data["domain"] != "adaptive_lighting":
            calls.append(event.data["domain"])

    remove = hass.bus.async_listen("call_service", record)
    try:
        await configure(
            hass,
            switch,
            **VIRTUAL,
            weather_entity=WEATHER,
            daylight_apply_to_profile=False,
        )
        hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
        set_sun(hass, 0)
        await hass.async_block_till_done()
        assert daylight(hass, switch) == (732, 0.0732)
        set_sun(hass, 10)
        await hass.async_block_till_done()
        assert daylight(hass, switch) == (10900, 1)
        assert endpoints(hass, switch) == (70, 3000)
        await configure(hass, switch, ambient_lux_weight=1, ambient_color_lux_weight=-1)
        assert endpoints(hass, switch) == (90, 2500)
        await configure(hass, switch, daylight_facades="90:1:90")
        assert daylight(hass, switch) == (10900, 0.218)
        await configure(hass, switch, daylight_facades="270:1:90")
        assert daylight(hass, switch) == (10900, 1)
        assert at_noon(switch._sun_light_settings) == original
        assert not calls
    finally:
        remove()


async def test_switch_into_and_out_of_virtual_while_off(hass):
    """Lux weights are dormant in Ambient and all virtual diagnostics are scoped."""
    set_sun(hass, 5)
    _, switch = await setup_switch(
        hass,
        {**VIRTUAL, "ambient_lux_weight": 1, "ambient_color_lux_weight": -1},
    )
    await switch.async_turn_off()
    await configure(hass, switch, daylight_mode="ambient")
    assert endpoints(hass, switch) == (70, 3000)
    assert LUX not in attributes(hass, switch)
    assert FACTOR not in attributes(hass, switch)
    await configure(hass, switch, daylight_mode="virtual")
    assert daylight(hass, switch) == (4760, 0.476)
    assert endpoints(hass, switch) == (80, 2762)
    set_sun(hass, 10)
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (90, 2500)
    await configure(hass, switch, daylight_mode="simple")
    assert LUX not in attributes(hass, switch)
    assert FACTOR not in attributes(hass, switch)


async def test_invalid_sun_clears_estimate_and_preserves_weather(hass):
    """Invalid solar input disables lux weighting without suppressing fog."""
    set_sun(hass, 5)
    hass.states.async_set(WEATHER, "fog", {"cloud_coverage": 0})
    _, switch = await setup_switch(
        hass,
        {
            **VIRTUAL,
            "weather_entity": WEATHER,
            "ambient_lux_weight": -1,
            "ambient_color_lux_weight": 1,
            "ambient_color_fog_weight": 0.5,
        },
    )
    assert daylight(hass, switch) == (714, 0.0714)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": "nan"})
    await hass.async_block_till_done()
    assert daylight(hass, switch) == (None, None)
    assert endpoints(hass, switch) == (70, 3250)
    hass.states.async_set("sun.sun", "unavailable", {"elevation": 10})
    await hass.async_block_till_done()
    assert daylight(hass, switch) == (None, None)
    set_sun(hass, 10)
    hass.states.async_set(WEATHER, "unavailable", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    assert daylight(hass, switch) == (10900, 1)
    assert endpoints(hass, switch) == (50, 3500)


@pytest.mark.parametrize("mode", ["ambient", "virtual"])
async def test_uv_elevation_and_solar_direction_follow_ha_observations(hass, mode):
    """The two modes consume UV, elevation and the rising flag independently."""
    set_sun(hass, 30)
    hass.states.async_set(WEATHER, "sunny", {"uv_index": 4})
    _, switch = await setup_switch(
        hass,
        {
            **VIRTUAL,
            "daylight_mode": mode,
            "weather_entity": WEATHER,
            "ambient_uv_weight": 1,
            "ambient_color_elevation_weight": -1,
            "ambient_sunrise_weight": -1,
            "ambient_color_sunset_weight": 1,
        },
    )
    assert endpoints(hass, switch) == (80, 2750)
    hass.states.async_set(WEATHER, "sunny")
    set_sun(hass, 0, rising=True)
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (50, 3000)
    set_sun(hass, 0, rising=False)
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (70, 3500)


async def test_hysteresis_holds_factor_but_publishes_raw_lux(hass):
    """Small variations remain observable without changing the profile targets."""
    set_sun(hass, 5)
    _, switch = await setup_switch(
        hass,
        {**VIRTUAL, "ambient_lux_hysteresis": 10, "ambient_color_lux_weight": 1},
    )
    set_sun(hass, 5.1)
    await hass.async_block_till_done()
    lux, factor = daylight(hass, switch)
    assert lux > 4760
    assert factor == 0.476
    assert endpoints(hass, switch) == (70, 3238)
    set_sun(hass, 10)
    await hass.async_block_till_done()
    assert daylight(hass, switch) == (10900, 1)


async def test_smoothing_tracks_elapsed_time_and_resets_for_new_sources(hass, freezer):
    """An off profile follows the timer and starts fresh on a new calibration."""
    set_sun(hass, 5)
    _, switch = await setup_switch(hass, VIRTUAL)
    await switch.async_turn_off()
    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_track_time_interval",
    ) as register:
        await configure(hass, switch, ambient_lux_hysteresis=0)
        register.assert_not_called()
        await configure(hass, switch, ambient_lux_smoothing=300)
        register.assert_called_once()
        _, refresh, interval = register.call_args.args
        assert interval == timedelta(minutes=1)
        set_sun(hass, 10)
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=1))
        refresh(dt_util.utcnow())
        lux, smoothed = daylight(hass, switch)
        assert lux == 10900
        assert 0.476 < smoothed < 1
        await configure(hass, switch, ambient_lux_weight=0.5)
        assert daylight(hass, switch) == (10900, smoothed)
        await configure(hass, switch, ambient_lux_reference=20000)
        assert daylight(hass, switch) == (10900, 0.545)
        await configure(hass, switch, daylight_facades="90:1:90")
        assert daylight(hass, switch) == (10900, 0.109)
        await configure(hass, switch, daylight_facades="")
        hass.states.async_set(WEATHER, "fog", {"cloud_coverage": 0})
        await configure(hass, switch, weather_entity=WEATHER)
        assert daylight(hass, switch) == (1635, 0.0818)
        register.reset_mock()
        await configure(hass, switch, ambient_lux_smoothing=0)
        register.return_value.assert_called_once_with()
