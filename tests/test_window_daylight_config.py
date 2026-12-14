"""Validate the same window settings in YAML and in runtime service changes."""

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.config import CONFIG_SCHEMA
from homeassistant.components.adaptive_lighting.const import (
    change_switch_settings_schema,
)
from homeassistant.components.adaptive_lighting.switch import validate


@pytest.mark.parametrize(
    "invalid",
    [
        {"daylight_mode": "typo"},
        {"daylight_weather_curve": "invalid"},
        {"daylight_window_west": 1.01},
        {"daylight_window_east": True},
        {"daylight_sun_weight": -1.2},
        {"daylight_precipitation_weight": "nan"},
        {"daylight_facades": "270:x:85"},
        {"daylight_facades": "90:inf:90"},
        {"daylight_calibration": float("nan")},
        {"daylight_fallback_factor": -0.01},
        {"daylight_max_factor": float("inf")},
        {"daylight_response_up": 30.7},
        {"daylight_response_down": -1},
        {"daylight_apply_to_profile": "typo"},
    ],
)
def test_yaml_and_service_reject_invalid_window_settings(invalid):
    """Reject malformed settings even before a profile is active."""
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({"adaptive_lighting": [invalid]})
    with pytest.raises(vol.Invalid):
        vol.Schema(change_switch_settings_schema())(invalid)


def test_window_bounds_after_merge():
    """Changing a single limit validates its existing counterpart."""
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({"adaptive_lighting": [{"daylight_max_factor": 0.60}]})
    current = validate(None, {"daylight_min_factor": 0.8, "daylight_max_factor": 0.9})
    with pytest.raises(vol.Invalid):
        validate(None, {"daylight_min_factor": 0.95}, current)
    assert (
        validate(None, {"daylight_max_factor": 0.8}, current)["daylight_max_factor"]
        == 0.8
    )


def test_window_yaml_keeps_source_settings():
    """A full windows profile round trips to stored serializable values."""
    config = {
        "daylight_mode": "windows",
        "weather_entity": "weather.test",
        "daylight_facades": "45:0.8:70,270:1:85",
        "daylight_window_north": -1.0,
        "daylight_window_east": 0.0,
        "daylight_window_south": -0.05,
        "daylight_window_west": 0.20,
        "daylight_sun_weight": -0.5,
        "daylight_cloud_weight": 0,
        "daylight_fog_weight": 1.0,
        "daylight_precipitation_weight": -1.0,
        "daylight_weather_curve": "logarithmic",
        "daylight_response_up": 35,
        "daylight_response_down": 11,
        "daylight_min_factor": 0.6,
        "daylight_max_factor": 0.9,
        "daylight_fallback_factor": 0.75,
        "daylight_calibration": -0.08,
        "daylight_apply_to_profile": False,
    }
    result = CONFIG_SCHEMA({"adaptive_lighting": [config]})["adaptive_lighting"][0]
    assert {key: result[key] for key in config} == config


def test_window_overrides_can_be_cleared_in_yaml_and_service():
    """Missing, zero and explicit null have distinct meanings in partial updates."""
    key = "daylight_window_west"
    schema = vol.Schema(change_switch_settings_schema())
    assert key not in schema({})
    assert schema({key: 0})[key] == 0.0
    assert schema({key: None})[key] is None
    assert validate(None, {})[key] is None
    current = validate(None, {key: 0})
    assert validate(None, {}, current)[key] == 0
    assert validate(None, {key: None}, current)[key] is None
    assert (
        CONFIG_SCHEMA({"adaptive_lighting": [{key: None}]})["adaptive_lighting"][0][key]
        is None
    )
