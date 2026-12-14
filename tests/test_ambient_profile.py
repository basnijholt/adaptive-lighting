"""Exercise the signed ambient model through AL settings and HA state changes."""

from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .test_switch import setup_lights, setup_switch

WEATHER = "weather.local"
TARGET = "ambient_brightness_pct"
CONFIG = {
    "weather_entity": WEATHER,
    "daylight_mode": "ambient",
    "ambient_base_brightness": 90,
    "ambient_sun_weight": 0.5,
    "ambient_twilight_weight": -1,
}


def attributes(hass, switch):
    """Read only the state published to HA."""
    return hass.states.get(switch.entity_id).attributes


async def configure(hass, switch, **settings):
    """Change the active profile as a dashboard action would."""
    await hass.services.async_call(
        "adaptive_lighting",
        "change_switch_settings",
        {"entity_id": switch.entity_id, **settings},
        blocking=True,
    )
    await hass.async_block_till_done()


def set_sun(hass, elevation=30, rising=False):
    hass.states.async_set(
        "sun.sun",
        "above_horizon" if elevation > 0 else "below_horizon",
        {"elevation": elevation, "azimuth": 270, "rising": rising},
    )


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
async def test_applied_endpoint_preserves_ramps_intensity_and_sleep(hass, mode):
    """Ambient adjusts the daytime endpoint once, leaving the rest of AL intact."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "partlycloudy", {"cloud_coverage": 50})
    _, switch = await setup_switch(hass, {**CONFIG, "brightness_mode": mode})
    profile = replace(switch._sun_light_settings, intensity=70)
    expected = replace(profile, ambient_brightness=None, max_brightness=95)
    assert attributes(hass, switch)[TARGET] == 95
    for hour in range(24):
        dt = datetime(2025, 6, 21, hour, tzinfo=profile.timezone)
        for sleep in (False, True):
            assert profile.brightness_and_color(
                dt,
                sleep,
            ) == expected.brightness_and_color(dt, sleep)


async def test_signed_weights_respect_profile_limits_and_partial_changes(hass):
    """Change direction at runtime, then check neutral, fixed and inverted limits."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(hass, CONFIG)
    assert attributes(hass, switch)[TARGET] == 100
    for options, target in (
        ({"ambient_sun_weight": -0.5}, 80),
        ({"ambient_range": 10}, 85),
        ({"ambient_sun_weight": 0}, 90),
        ({"ambient_base_brightness": 0, "max_brightness": 75}, 75),
        ({"ambient_sun_weight": 1}, 75),
        ({"ambient_sun_weight": -1, "min_brightness": 73}, 73),
        ({"min_brightness": 75}, 75),
        ({"min_brightness": 80}, 75),
    ):
        await configure(hass, switch, **options)
        assert attributes(hass, switch)[TARGET] == target


async def test_preview_observes_without_touching_lights(hass):
    """A preview may exceed profile caps and must never force a light command."""
    lights = await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {
            "lights": [lights[0].entity_id, lights[2].entity_id],
            "max_brightness": 60,
            "initial_transition": 0,
            "transition": 0,
        },
    )
    assert TARGET not in attributes(hass, switch)
    original = switch._sun_light_settings
    calls = []

    @callback
    def record(event):
        if event.data["domain"] != "adaptive_lighting":
            calls.append(event.data["domain"])

    remove = hass.bus.async_listen("call_service", record)
    try:
        await configure(hass, switch, **CONFIG, daylight_apply_to_profile=False)
        assert attributes(hass, switch)[TARGET] == 90
        set_sun(hass)
        hass.states.async_set(WEATHER, "sunny")
        await hass.async_block_till_done()
        assert attributes(hass, switch)[TARGET] == 100
        dt = datetime(2025, 6, 21, 12, tzinfo=original.timezone)
        assert switch._sun_light_settings.brightness_pct(
            dt,
            False,
        ) == original.brightness_pct(dt, False)
        assert not calls
        await switch.async_turn_off()
        set_sun(hass, -3)
        await hass.async_block_till_done()
        assert attributes(hass, switch)[TARGET] == 80
        await configure(hass, switch, ambient_range=100)
        assert attributes(hass, switch)[TARGET] == 40
        set_sun(hass, -8)
        await hass.async_block_till_done()
        assert attributes(hass, switch)[TARGET] == 1
        assert not calls
    finally:
        remove()


async def test_switching_weather_sources_and_models_while_off(hass):
    """Rebind even if the source stays the same, and remove obsolete attributes."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(hass, CONFIG)
    await switch.async_turn_off()
    await configure(hass, switch, daylight_mode="simple")
    assert TARGET not in attributes(hass, switch)
    await configure(hass, switch, daylight_mode="ambient")
    assert attributes(hass, switch)[TARGET] == 100
    await configure(hass, switch, weather_entity="weather.new")
    assert attributes(hass, switch)[TARGET] == 90
    hass.states.async_set("weather.new", "partlycloudy", {"cloud_coverage": 50})
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 95
    await configure(hass, switch, daylight_mode="windows")
    assert TARGET not in attributes(hass, switch)
    assert "daylight_factor" in attributes(hass, switch)
    await configure(hass, switch, daylight_mode="ambient")
    assert "daylight_factor" not in attributes(hass, switch)
    assert attributes(hass, switch)[TARGET] == 95


async def test_unavailable_inputs_drop_only_affected_signals(hass):
    """Weather alone still works without solar data, and twilight without weather."""
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(
        hass,
        {**CONFIG, "ambient_fog_weight": -0.5, "ambient_west_weight": -1},
    )
    assert attributes(hass, switch)[TARGET] == 80
    hass.states.async_set(WEATHER, "sunny")
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 30})
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 100
    set_sun(hass)
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 80
    hass.states.async_set(WEATHER, "unavailable", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 90
    set_sun(hass, -3)
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 80
    set_sun(hass, -3, rising=True)
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 90


async def test_local_clock_and_twilight_without_weather_entity(hass, freezer):
    """A profile can use local time and the Sun integration alone."""
    freezer.move_to(dt_util.now().replace(hour=13, minute=0, second=0))
    _, switch = await setup_switch(
        hass,
        {
            "daylight_mode": "ambient",
            "max_brightness": 75,
            "ambient_midday_weight": -0.5,
            "ambient_twilight_weight": -1,
        },
    )
    assert attributes(hass, switch)[TARGET] == 65
    set_sun(hass, -3)
    await hass.async_block_till_done()
    assert attributes(hass, switch)[TARGET] == 55


async def test_preview_clock_updates_while_off_and_releases_timer(hass, freezer):
    """Only profiles with a time weight need the extra clock observer."""
    freezer.move_to(dt_util.now().replace(hour=13, minute=0, second=0))
    entry, switch = await setup_switch(hass, {})
    await switch.async_turn_off()
    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_track_time_interval",
    ) as register:
        await configure(hass, switch, **CONFIG, daylight_apply_to_profile=False)
        register.assert_not_called()
        await configure(hass, switch, ambient_midday_weight=-1)
        register.assert_called_once()
        _, refresh, interval = register.call_args.args
        assert interval == timedelta(minutes=1)
        assert attributes(hass, switch)[TARGET] == 70
        freezer.tick(timedelta(hours=1))
        refresh(dt_util.utcnow())
        assert attributes(hass, switch)[TARGET] == 74
        await configure(hass, switch, ambient_midday_weight=0)
        register.return_value.assert_called_once_with()
        assert attributes(hass, switch)[TARGET] == 90

        register.reset_mock()
        await configure(hass, switch, ambient_evening_weight=1)
        register.assert_called_once()
        assert await hass.config_entries.async_unload(entry.entry_id)
        register.return_value.assert_called_once_with()
