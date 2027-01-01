"""Preset expansion for new profiles, stored settings and partial actions."""

from copy import deepcopy

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.config import CONFIG_SCHEMA
from homeassistant.components.adaptive_lighting.const import (
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    DOMAIN,
    PRESET_OPTIONS,
    change_switch_settings_schema,
)
from homeassistant.components.adaptive_lighting.presets import expand_preset
from homeassistant.components.adaptive_lighting.switch import validate
from homeassistant.core import callback
from homeassistant.setup import async_setup_component

from .test_ambient_color_profile import endpoints
from .test_ambient_profile import WEATHER, configure, set_sun
from .test_switch import setup_lights, setup_switch

ACTION = vol.Schema(change_switch_settings_schema())


def test_custom_preserves_existing_settings():
    """An omitted preset or Custom cannot activate a model or reset any weights."""
    assert "ambient_preset" not in ACTION({})
    assert expand_preset({}) == {}
    custom = {"ambient_preset": "custom"}
    assert expand_preset(custom) == custom
    settings = {"daylight_mode": "windows", "ambient_fog_weight": -1}
    for raw in (settings, {**settings, **custom}):
        profile = CONFIG_SCHEMA({DOMAIN: raw})[DOMAIN][0]
        assert profile["ambient_preset"] == "custom"
        assert profile["daylight_mode"] == "windows"
        assert profile["ambient_fog_weight"] == -1
        assert profile["ambient_lux_smoothing"] == 0


@pytest.mark.parametrize("invalid", [None, False, 1, "", "not_a_preset", [], {}])
def test_unknown_preset_is_rejected(invalid):
    """YAML, hand-authored actions and direct calls share the same choices."""
    settings = {"ambient_preset": invalid}
    with pytest.raises(vol.Invalid, match="ambient_preset"):
        CONFIG_SCHEMA({DOMAIN: [settings]})
    with pytest.raises(vol.Invalid):
        ACTION(settings)
    with pytest.raises(vol.Invalid, match="ambient_preset"):
        expand_preset(settings)


@pytest.mark.parametrize(
    ("name", "base", "brightness"),
    [
        ("balanced", 80, {"lux": 1, "twilight": -0.5}),
        ("daylight", 90, {"lux": -1}),
        ("rhythm", 90, {"morning": -0.5, "evening": -1}),
        ("strong_sun", 90, {"lux": 0.5, "twilight": -1}),
        ("weather", 90, {"cloud": 0.25, "fog": 0.25, "precipitation": 0.25}),
    ],
)
def test_preset_expands_before_defaults(name, base, brightness):
    """Every preset sets only its own signals and has identical YAML/action values."""
    color = {"fog": 1, "twilight": -0.6} if name in ("balanced", "strong_sun") else {}
    source = {"ambient_preset": name}
    expected = {
        "ambient_preset": name,
        "daylight_mode": "virtual",
        "daylight_weather_curve": "linear",
        "ambient_base_brightness": base,
        "ambient_range": 20,
        "ambient_color_range": 500,
        "ambient_lux_reference": 10000,
        "ambient_lux_smoothing": 300,
        "ambient_lux_hysteresis": 2,
        **{key: brightness.get(k, 0) for k, key in AMBIENT_WEIGHT_KEYS.items()},
        **{key: color.get(k, 0) for k, key in AMBIENT_COLOR_WEIGHT_KEYS.items()},
    }
    assert expand_preset(source) == expected
    assert expand_preset(expected) == expected
    assert source == {"ambient_preset": name}
    imported = CONFIG_SCHEMA({DOMAIN: [source]})[DOMAIN][0]
    for profile in (imported, validate(None, ACTION(source))):
        assert {k: profile[k] for k in expected} == expected
        assert profile.get("ambient_base_color_temp") is None


@pytest.mark.parametrize("preset", PRESET_OPTIONS)
def test_explicit_values_always_win(preset):
    """Explicit zero, False, limits and room-specific inputs survive expansion."""
    options = {
        "ambient_preset": preset,
        "weather_entity": WEATHER,
        "daylight_facades": "270:1:90",
        "daylight_apply_to_profile": False,
        "daylight_weather_curve": "tanh",
        "ambient_lux_smoothing": 0,
        "ambient_lux_hysteresis": 0,
        "ambient_lux_weight": 0,
        "ambient_color_fog_weight": 0,
        "ambient_base_brightness": 0,
        "ambient_range": 0,
        "ambient_base_color_temp": 3200,
        "ambient_color_range": 0,
        "max_brightness": 65,
    }
    yaml_profile = CONFIG_SCHEMA({DOMAIN: [options]})[DOMAIN][0]
    for profile in (yaml_profile, validate(None, ACTION(options))):
        assert {k: profile[k] for k in options} == options
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({DOMAIN: {**options, "ambient_lux_weight": 2}})


def test_change_preserves_room_but_replaces_residual_weights():
    """Only explicit reselection resets tuning. Ordinary updates are incremental."""
    room = {
        "weather_entity": WEATHER,
        "daylight_facades": "180:1:80",
        "daylight_apply_to_profile": False,
        "ambient_base_color_temp": 3600,
        "lights": ["light.desk"],
        "min_brightness": 10,
        "max_brightness": 50,
        "sunrise_time": "07:00:00",
        "sleep_brightness": 7,
    }
    current = validate(None, {**room, "ambient_preset": "strong_sun"})
    prior = deepcopy(current)
    tuned = validate(None, ACTION({"ambient_lux_weight": 0}), current)
    assert current == prior
    assert tuned["ambient_lux_weight"] == 0
    assert validate(None, ACTION({"transition": 10}), tuned)["ambient_lux_weight"] == 0
    updated = validate(None, ACTION({"ambient_preset": "rhythm"}), tuned)
    assert updated["ambient_twilight_weight"] == 0
    assert updated["ambient_color_fog_weight"] == 0
    assert updated["ambient_morning_weight"] == -0.5
    assert {k: updated[k] for k in room} == {k: prior[k] for k in room}


async def test_preset_import_keeps_manual_overrides(hass):
    """Real YAML setup should retain explicit overrides after defaults and import."""
    set_sun(hass, 15)
    assert await async_setup_component(
        hass,
        DOMAIN,
        {
            DOMAIN: {
                "ambient_preset": "balanced",
                "ambient_lux_weight": 0,
                "ambient_base_color_temp": 3100,
                "daylight_apply_to_profile": False,
            },
        },
    )
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    switch = hass.data[DOMAIN][entry.entry_id]["switch"]
    assert endpoints(hass, switch) == (80, 3100)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    switch = hass.data[DOMAIN][entry.entry_id]["switch"]
    assert endpoints(hass, switch) == (80, 3100)


async def test_runtime_preset_preview_never_commands_lights(hass):
    """Switch presets on an existing live profile without directing the lamps."""
    lights = await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {"lights": [lights[0].entity_id], "ambient_base_color_temp": 3200},
    )
    set_sun(hass, 30)
    hass.states.async_set(WEATHER, "sunny")
    calls = []

    @callback
    def record(event):
        if event.data["domain"] == "light":
            calls.append(event.data["service"])

    remove = hass.bus.async_listen("call_service", record)
    try:
        await configure(
            hass,
            switch,
            ambient_preset="balanced",
            daylight_apply_to_profile=False,
            weather_entity=WEATHER,
        )
        assert endpoints(hass, switch) == (100, 3200)
        await configure(hass, switch, ambient_lux_weight=0)
        assert endpoints(hass, switch) == (80, 3200)
        await configure(hass, switch, ambient_preset="daylight")
        assert endpoints(hass, switch) == (70, 3200)
        await configure(hass, switch, ambient_preset="custom")
        assert endpoints(hass, switch) == (70, 3200)
        assert not calls
    finally:
        remove()
