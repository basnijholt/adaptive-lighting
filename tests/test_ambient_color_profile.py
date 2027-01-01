"""Exercise independent ambient brightness and white temperature in HA."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .test_ambient_profile import (
    CONFIG,
    TARGET,
    WEATHER,
    attributes,
    configure,
    set_sun,
)
from .test_switch import setup_lights, setup_switch

KELVIN = "ambient_color_temp_kelvin"


def endpoints(hass, switch):
    """Read the two ambient endpoints together, as seen by automations."""
    state = attributes(hass, switch)
    return state[TARGET], state[KELVIN]


def at_noon(settings):
    noon, _ = settings.sun.noon_and_midnight(date(2025, 6, 21))
    return settings.brightness_and_color(noon, is_sleep=False)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
@pytest.mark.parametrize("rgb", [False, True])
async def test_independent_endpoints_preserve_color_processing(hass, mode, rgb):
    """Signed controls feed the usual ramps, intensity, sleep and RGB/XY handling."""
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(
        hass,
        {
            **CONFIG,
            "color_temp_mode": mode,
            "ambient_fog_weight": -0.5,
            "ambient_base_color_temp": 3800,
            "ambient_color_fog_weight": 0.6,
            "transition_until_sleep": True,
            "sleep_rgb_or_color_temp": "rgb_color" if rgb else "color_temp",
        },
    )
    assert endpoints(hass, switch) == (80, 4100)
    profile = replace(
        switch._sun_light_settings,
        intensity=65 if rgb else 100,
        use_xy_for_color_temp=rgb,
    )
    expected = replace(
        profile,
        ambient_brightness=None,
        max_brightness=80,
        ambient_color_temp=None,
        max_color_temp=4100,
    )
    for hour in range(24):
        dt = datetime(2025, 6, 21, hour, tzinfo=profile.timezone)
        for sleep in (False, True):
            assert profile.brightness_and_color(
                dt,
                sleep,
            ) == expected.brightness_and_color(dt, sleep)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
async def test_non_multiple_of_five_and_neutral_color(hass, mode):
    """Brightness-only profiles keep their old rounding. Active endpoints are exact."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(
        hass,
        {**CONFIG, "max_color_temp": 4703, "color_temp_mode": mode},
    )
    profile = switch._sun_light_settings
    assert endpoints(hass, switch) == (100, 4703)
    assert at_noon(profile) == at_noon(replace(profile, ambient_color_temp=None))
    await configure(hass, switch, ambient_color_west_weight=-1)
    assert endpoints(hass, switch) == (100, 4203)
    assert at_noon(switch._sun_light_settings)["color_temp_kelvin"] == 4203
    await configure(hass, switch, ambient_color_west_weight=1)
    assert at_noon(switch._sun_light_settings)["color_temp_kelvin"] == 4703


@pytest.mark.parametrize(
    ("mode", "color_enabled", "expected"),
    [
        ("color_temp", True, 3100),
        ("color_temp", False, None),
        ("brightness", True, None),
    ],
)
async def test_ambient_respects_light_capabilities_and_color_switch(
    hass,
    mode,
    color_enabled,
    expected,
):
    """Only adjustable lights with color enabled receive a bounded Kelvin target."""
    lights = await setup_lights(hass)
    entity_id = lights[0].entity_id
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(
        hass,
        {
            **CONFIG,
            "lights": [entity_id],
            "ambient_base_color_temp": 2700,
            "ambient_color_fog_weight": 1,
            "skip_redundant_commands": False,
        },
    )
    noon, _ = switch._sun_light_settings.sun.noon_and_midnight(date(2025, 6, 21))
    if not color_enabled:
        await switch.adapt_color_switch.async_turn_off()
    attrs = {"supported_color_modes": [mode]}
    if mode == "color_temp":
        attrs.update(min_color_temp_kelvin=2500, max_color_temp_kelvin=3100)
    hass.states.async_set(entity_id, "on", attrs)
    assert endpoints(hass, switch) == (90, 3200)
    with patch(
        "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
        return_value=noon,
    ):
        data = await switch.prepare_adaptation_data(entity_id, transition=0)
    assert data is not None
    command = await data.next_service_call_data()
    assert command["brightness"] == round(255 * 0.9)
    assert command.get("color_temp_kelvin") == expected
    assert "xy_color" not in command
    assert "rgb_color" not in command


async def test_fog_only_changes_kelvin_and_respects_profile_limits(hass):
    """Publish color-only observations, including after changes to profile bounds."""
    _, switch = await setup_switch(
        hass,
        {
            **CONFIG,
            "min_color_temp": 2700,
            "max_color_temp": 3600,
            "ambient_base_color_temp": 3200,
            "ambient_color_fog_weight": 0.5,
        },
    )
    assert endpoints(hass, switch) == (90, 3200)
    hass.states.async_set(WEATHER, "fog")
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (90, 3450)
    for options, target in (
        ({"ambient_color_range": 1500}, 3600),
        ({"ambient_color_fog_weight": -1}, 2700),
        ({"ambient_color_range": 0}, 3200),
        ({"ambient_base_color_temp": "None"}, 3600),
        ({"ambient_color_range": 200}, 3400),
        ({"min_color_temp": 3600}, 3600),
        ({"min_color_temp": 3800}, 3600),
    ):
        await configure(hass, switch, **options)
        assert endpoints(hass, switch) == (90, target)
    await configure(hass, switch, min_color_temp=2700)
    hass.states.async_set(WEATHER, "unavailable")
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (90, 3600)


async def test_color_preview_never_commands_lights_and_uses_absolute_limits(hass):
    """Previewing either endpoint leaves the active light profile unchanged."""
    lights = await setup_lights(hass)
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(
        hass,
        {
            "lights": [lights[0].entity_id, lights[2].entity_id],
            "initial_transition": 0,
            "transition": 0,
            "max_brightness": 60,
            "max_color_temp": 3000,
        },
    )
    assert KELVIN not in attributes(hass, switch)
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
            **CONFIG,
            daylight_apply_to_profile=False,
            ambient_base_color_temp=4000,
            ambient_color_range=9000,
            ambient_color_fog_weight=1,
        )
        assert endpoints(hass, switch) == (90, 10000)
        await configure(hass, switch, ambient_color_fog_weight=-1)
        assert endpoints(hass, switch) == (90, 1000)
        assert at_noon(switch._sun_light_settings) == original
        await switch.async_turn_off()
        hass.states.async_set(WEATHER, "cloudy")
        await hass.async_block_till_done()
        assert endpoints(hass, switch) == (90, 4000)
        assert not calls
    finally:
        remove()
    await configure(hass, switch, daylight_apply_to_profile=True)
    assert endpoints(hass, switch) == (60, 3000)
    await configure(hass, switch, daylight_mode="simple")
    assert KELVIN not in attributes(hass, switch)


async def test_clock_only_color_updates_while_off(hass, freezer):
    """A temperature weight alone is sufficient to enable the clock observer."""
    freezer.move_to(dt_util.now().replace(hour=13, minute=0, second=0))
    _, switch = await setup_switch(hass, {"daylight_mode": "ambient"})
    await switch.async_turn_off()
    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_track_time_interval",
    ) as register:
        await configure(hass, switch, ambient_color_midday_weight=-1)
        register.assert_called_once()
        _, refresh, interval = register.call_args.args
        assert interval == timedelta(minutes=1)
        assert endpoints(hass, switch) == (100, 5000)
        freezer.tick(timedelta(hours=1))
        refresh(dt_util.utcnow())
        assert endpoints(hass, switch) == (100, 5100)
        await configure(hass, switch, ambient_color_midday_weight=0)
        register.return_value.assert_called_once_with()
        assert endpoints(hass, switch) == (100, 5500)
