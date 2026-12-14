"""Regression tests for passive previews, restarts and stale simulations."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from .test_ambient_profile import WEATHER, attributes, configure, set_sun
from .test_explain import explain
from .test_simulator import simulate
from .test_switch import (
    _track_adaptive_light_calls,
    set_light_brightness,
    set_light_color_mode,
    setup_lights,
    setup_lights_and_switch,
    setup_switch,
)
from .test_window_profile import CONFIG as WINDOWS


@pytest.mark.parametrize("mode", ["windows", "ambient", "virtual"])
async def test_tuning_preview_and_undo_leave_active_lights_alone(hass, mode):
    """Observe a room, adjust weights and go back without touching commands."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    switch, lights = await setup_lights_and_switch(hass)
    await hass.async_block_till_done()
    assert hass.states.is_state(lights[0].entity_id, "on")
    before = hass.states.get(lights[0].entity_id)
    log = []

    @callback
    def observe(event):
        if event.data["domain"] == "light":
            log.append(event.data["service"])

    remove = hass.bus.async_listen("call_service", observe)
    config = dict(WINDOWS, daylight_mode=mode, daylight_apply_to_profile=False)
    del config["max_brightness"]
    try:
        with patch.object(switch.manager, "reset", wraps=switch.manager.reset) as reset:
            await configure(hass, switch, **config)
            result = await explain(hass, switch.entity_id)
            assert result["preview"]
            await configure(
                hass,
                switch,
                daylight_window_west=-0.5,
                daylight_response_up=50,
                daylight_max_factor=0.97,
            )
            hass.states.async_set(WEATHER, "cloudy")
            await hass.async_block_till_done()
            await configure(
                hass,
                switch,
                daylight_mode="simple",
                weather_entity="None",
                daylight_apply_to_profile=True,
            )
            reset.assert_not_called()
            assert not log
            assert hass.states.get(lights[0].entity_id) is before
            assert "daylight_factor" not in attributes(hass, switch)
            assert "ambient_brightness_pct" not in attributes(hass, switch)
            await configure(hass, switch, **config)
            await configure(hass, switch, daylight_apply_to_profile=True)
            assert reset.called
    finally:
        remove()


async def test_restored_and_stale_readings_are_not_simulated(hass, freezer):
    """Weather eligibility must agree between live profiles and both actions."""
    set_sun(hass)
    _, switch = await setup_switch(
        hass,
        {
            "weather_entity": WEATHER,
            "daylight_mode": "virtual",
            "ambient_color_fog_weight": 1,
        },
    )
    for status in ("missing", "restored", "unavailable", "current", "stale"):
        if status == "restored":
            hass.states.async_set(WEATHER, "fog", {"restored": True})
        if status == "unavailable":
            hass.states.async_set(WEATHER, status)
        if status == "current":
            hass.states.async_set(WEATHER, "fog")
        if status == "stale":
            freezer.move_to(dt_util.utcnow() + timedelta(hours=3))
        await hass.async_block_till_done()
        result = await explain(hass, switch.entity_id)
        assert result["weather_status"] == status
        assert result["weather"] == ("fog" if status == "current" else None)
        if status == "current":
            assert (await simulate(hass, switch, weather="current"))["samples"]
        else:
            with pytest.raises(ServiceValidationError):
                await simulate(hass, switch, weather="current")
    assert (await simulate(hass, switch, weather="clear"))["samples"]


async def test_virtual_restart_uses_stored_configuration_and_fresh_inputs(hass):
    """Restore the saved preview, drop action overrides and recompute the estimate."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    entry, switch = await setup_switch(
        hass,
        {
            "daylight_mode": "virtual",
            "weather_entity": WEATHER,
            "daylight_apply_to_profile": False,
            "ambient_base_brightness": 75,
            "ambient_lux_weight": 1,
            "ambient_lux_smoothing": 300,
        },
    )
    assert attributes(hass, switch)["ambient_light_factor"] > 0
    await configure(hass, switch, ambient_base_brightness=50)
    assert await hass.config_entries.async_unload(entry.entry_id)
    set_sun(hass, -10)
    hass.states.async_set(WEATHER, "fog", {"restored": True})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    data = await explain(hass, switch.entity_id)
    assert data["weather_status"] == "restored"
    assert data["preview"]
    assert data["light_factor"] == 0
    assert data["brightness_pct"]["day_target"] == 75


@pytest.mark.parametrize("manual", [False, True])
async def test_weather_change_respects_manual_control(hass, freezer, manual):
    """Recompute the target on a cloudy day, leaving a manual dimmer alone."""
    freezer.move_to("2025-06-21 19:00:00+00:00")
    light = (await setup_lights(hass))[0]
    set_light_color_mode(light, ColorMode.BRIGHTNESS)
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 180, "elevation": 30})
    _, switch = await setup_switch(
        hass,
        {
            "lights": [light.entity_id],
            "weather_entity": WEATHER,
            "daylight_mode": "windows",
            "daylight_response_up": 100,
            "max_brightness": 90,
            "initial_transition": 0,
            "transition": 0,
            "take_over_control": True,
            "detect_non_ha_changes": True,
        },
    )
    initial = light.brightness
    if manual:
        set_light_brightness(light, initial - 50)
        light.async_write_ha_state()
    calls = _track_adaptive_light_calls(hass)
    hass.states.async_set(WEATHER, "cloudy", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    assert not calls
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    attrs = attributes(hass, switch)
    target = round(255 * attrs["brightness_pct"] / 100)
    assert target > initial
    assert (light.entity_id in attrs["manual_control_brightness"]) is manual
    assert [call[ATTR_BRIGHTNESS] for call in calls] == ([] if manual else [target])
    assert light.brightness == (initial - 50 if manual else target)
