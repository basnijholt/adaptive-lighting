"""Validate ambient compensation in YAML and partial settings actions."""

import json

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.config import CONFIG_SCHEMA
from homeassistant.components.adaptive_lighting.const import (
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    DOMAIN,
    NONE_STR,
    change_switch_settings_schema,
)
from homeassistant.components.adaptive_lighting.switch import validate


def test_ambient_defaults_are_opt_in():
    """Older profiles retain their model and gain neutral ambient controls."""
    assert set(AMBIENT_WEIGHT_KEYS) == {
        "sun",
        "cloud",
        "fog",
        "precipitation",
        "north",
        "east",
        "south",
        "west",
        "twilight",
        "morning",
        "midday",
        "evening",
        "lux",
        "uv",
        "elevation",
        "sunrise",
        "sunset",
    }
    assert AMBIENT_COLOR_WEIGHT_KEYS.keys() == AMBIENT_WEIGHT_KEYS.keys()
    for profile in (CONFIG_SCHEMA({DOMAIN: [{}]})[DOMAIN][0], validate(None, {})):
        assert profile["daylight_mode"] == "simple"
        assert profile["ambient_base_brightness"] == 0
        assert profile["ambient_range"] == 20
        assert profile.get("ambient_base_color_temp") is None
        assert profile["ambient_color_range"] == 500
        assert profile["ambient_lux_reference"] == 10000
        assert profile["ambient_lux_smoothing"] == 0
        assert profile["ambient_lux_hysteresis"] == 0
        for signal in AMBIENT_WEIGHT_KEYS:
            assert profile[f"ambient_{signal}_weight"] == 0.0
            assert profile[f"ambient_color_{signal}_weight"] == 0.0


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("ambient_base_brightness", -1),
        ("ambient_base_brightness", "100.01"),
        ("ambient_base_brightness", 80.1),
        ("ambient_range", 101),
        ("ambient_range", False),
        ("ambient_range", "5.5"),
        ("ambient_sun_weight", True),
        ("ambient_cloud_weight", -1.01),
        ("ambient_fog_weight", 1.01),
        ("ambient_precipitation_weight", None),
        ("ambient_north_weight", "None"),
        ("ambient_morning_weight", float("inf")),
        ("ambient_twilight_weight", "nan"),
        ("ambient_base_color_temp", 999),
        ("ambient_base_color_temp", 10001),
        ("ambient_base_color_temp", "3500.5"),
        ("ambient_base_color_temp", True),
        ("ambient_color_range", -1),
        ("ambient_color_range", 9001),
        ("ambient_color_range", 10.5),
        ("ambient_color_range", False),
        ("ambient_color_range", None),
        ("ambient_color_sun_weight", False),
        ("ambient_color_twilight_weight", -1.01),
        ("ambient_color_fog_weight", 1.01),
        ("ambient_color_east_weight", "nan"),
        ("ambient_color_evening_weight", None),
        ("ambient_lux_reference", 99),
        ("ambient_lux_reference", "150001"),
        ("ambient_lux_reference", 100.5),
        ("ambient_lux_smoothing", -1),
        ("ambient_lux_smoothing", 1801),
        ("ambient_lux_smoothing", False),
        ("ambient_lux_hysteresis", -1),
        ("ambient_lux_hysteresis", 26),
        ("ambient_lux_hysteresis", "0.25"),
        ("ambient_lux_weight", float("nan")),
        ("ambient_color_lux_weight", 1.1),
        ("ambient_uv_weight", True),
        ("ambient_color_elevation_weight", -1.1),
        ("ambient_sunrise_weight", None),
        ("ambient_color_sunset_weight", "inf"),
    ],
)
def test_ambient_rejects_invalid_values(key, value):
    """Check input bounds before saving or applying a profile."""
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({DOMAIN: [{key: value}]})
    with pytest.raises(vol.Invalid):
        vol.Schema(change_switch_settings_schema())({key: value})


def test_ambient_partial_updates_and_serialization():
    """Missing keys retain their settings while zero explicitly clears a weight."""
    settings = {
        "daylight_mode": "ambient",
        "weather_entity": "weather.home",
        "daylight_weather_curve": "logarithmic",
        "daylight_apply_to_profile": False,
        "daylight_sun_weight": -0.5,
        "daylight_window_east": 0.25,
        "ambient_base_brightness": "80",
        "ambient_range": 100,
        "ambient_sun_weight": "1",
        "ambient_east_weight": -1,
        "ambient_evening_weight": -0.35,
        "ambient_base_color_temp": "4200",
        "ambient_color_range": 9000,
        "ambient_color_sun_weight": -1,
        "ambient_color_fog_weight": 1,
    }
    profile = CONFIG_SCHEMA({DOMAIN: [settings]})[DOMAIN][0]
    action = vol.Schema(change_switch_settings_schema())
    expected = {
        **settings,
        "ambient_base_brightness": 80,
        "ambient_sun_weight": 1.0,
        "ambient_base_color_temp": 4200,
    }
    for validated in (profile, action(settings)):
        stored = json.loads(json.dumps(validated, allow_nan=False))
        assert {key: stored[key] for key in expected} == expected
    current = validate(None, profile)
    change = action({"ambient_east_weight": 0, "ambient_range": 0})
    assert "ambient_sun_weight" not in change
    updated = validate(None, change, current)
    assert updated["ambient_east_weight"] == 0
    assert updated["ambient_range"] == 0
    assert updated["ambient_sun_weight"] == 1
    assert updated["ambient_base_color_temp"] == 4200
    assert updated["ambient_color_range"] == 9000
    assert updated["ambient_color_sun_weight"] == -1
    assert updated["daylight_window_east"] == 0.25
    assert updated["daylight_sun_weight"] == -0.5
    assert updated["daylight_apply_to_profile"] is False
    assert current["ambient_east_weight"] == -1


@pytest.mark.parametrize("value", [1000, 10000, None, NONE_STR])
def test_ambient_color_base_updates_and_clear(value):
    """YAML and actions accept both limits and an explicit reset to the profile."""
    key = "ambient_base_color_temp"
    action = vol.Schema(change_switch_settings_schema())
    assert key not in action({})
    current = validate(None, {key: 4200, "ambient_fog_weight": -0.5})
    assert validate(None, action({}), current)[key] == 4200
    change = {key: value, "ambient_color_range": 0}
    expected = None if value == NONE_STR else value
    stored = CONFIG_SCHEMA({DOMAIN: [change]})[DOMAIN][0]
    assert validate(None, stored)[key] == expected
    updated = validate(None, action(change), current)
    assert updated[key] == expected
    assert updated["ambient_color_range"] == 0
    assert updated["ambient_fog_weight"] == -0.5


def test_virtual_profile_and_partial_updates_without_weather():
    """Virtual settings are independent of weather and preserve window overrides."""
    settings = {
        "daylight_mode": "virtual",
        "daylight_facades": "90:1:60,270:2:70",
        "daylight_window_west": -1,
        "ambient_lux_reference": 150000,
        "ambient_lux_smoothing": 1800,
        "ambient_lux_hysteresis": 25,
        "ambient_lux_weight": -1,
        "ambient_color_lux_weight": 1,
        "ambient_color_uv_weight": 0.4,
        "ambient_sunrise_weight": -0.1,
        "ambient_color_sunset_weight": -0.3,
        "ambient_elevation_weight": 0.5,
    }
    profile = CONFIG_SCHEMA({DOMAIN: [settings]})[DOMAIN][0]
    action = vol.Schema(change_switch_settings_schema())
    for validated in (profile, action(settings)):
        stored = json.loads(json.dumps(validated, allow_nan=False))
        assert {key: stored[key] for key in settings} == settings
    current = validate(None, profile)
    assert current["weather_entity"] is None
    change = action(
        {
            "ambient_lux_reference": "100",
            "ambient_lux_smoothing": 0,
            "ambient_lux_hysteresis": 0,
        },
    )
    assert "ambient_lux_weight" not in change
    updated = validate(None, change, current)
    assert updated["ambient_lux_reference"] == 100
    assert updated["ambient_lux_smoothing"] == 0
    assert updated["ambient_lux_hysteresis"] == 0
    assert updated["ambient_lux_weight"] == -1
    assert updated["ambient_color_lux_weight"] == 1
    assert updated["daylight_window_west"] == -1
