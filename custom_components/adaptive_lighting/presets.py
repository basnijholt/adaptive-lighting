"""Apply Virtual daylight presets before the user's explicit overrides."""

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from .const import (
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    CONF_AMBIENT_BASE_BRIGHTNESS,
    CONF_AMBIENT_COLOR_RANGE,
    CONF_AMBIENT_LUX_HYSTERESIS,
    CONF_AMBIENT_LUX_REFERENCE,
    CONF_AMBIENT_LUX_SMOOTHING,
    CONF_AMBIENT_PRESET,
    CONF_AMBIENT_RANGE,
    CONF_DAYLIGHT_MODE,
    CONF_DAYLIGHT_WEATHER_CURVE,
    DEFAULT_AMBIENT_PRESET,
    PRESET_OPTIONS,
)

_BRIGHTNESS = {
    "balanced": {"lux": 1.0, "twilight": -0.5},
    "daylight": {"lux": -1.0},
    "rhythm": {"morning": -0.5, "evening": -1.0},
    "strong_sun": {"lux": 0.5, "twilight": -1.0},
    "weather": {"cloud": 0.25, "fog": 0.25, "precipitation": 0.25},
}
_COLOR = {"fog": 1.0, "twilight": -0.6}


def expand_preset(data: Mapping[str, Any]) -> dict[str, Any]:
    """Expand an explicitly selected preset without modifying the supplied mapping.

    An ordinary partial action must leave the tuned weights alone. A preset
    selection replaces every weight, including those unused by the new preset.
    Hardware, schedules, limits, preview mode, neutral Kelvin and the room's
    weather source and window directions are independent of that selection.
    """
    if not isinstance(data, Mapping):
        msg = "Expected an Adaptive Lighting profile mapping"
        raise vol.Invalid(msg)
    preset = data.get(CONF_AMBIENT_PRESET, DEFAULT_AMBIENT_PRESET)
    if preset == DEFAULT_AMBIENT_PRESET:
        return dict(data)
    if not isinstance(preset, str) or preset not in PRESET_OPTIONS:
        msg = f"Expected one of {', '.join(PRESET_OPTIONS)}"
        raise vol.Invalid(msg, path=[CONF_AMBIENT_PRESET])

    brightness = _BRIGHTNESS[preset]
    color = _COLOR if preset in ("balanced", "strong_sun") else {}
    return {
        CONF_DAYLIGHT_MODE: "virtual",
        CONF_DAYLIGHT_WEATHER_CURVE: "linear",
        CONF_AMBIENT_BASE_BRIGHTNESS: 80 if preset == "balanced" else 90,
        CONF_AMBIENT_RANGE: 20,
        CONF_AMBIENT_COLOR_RANGE: 500,
        CONF_AMBIENT_LUX_REFERENCE: 10000,
        CONF_AMBIENT_LUX_SMOOTHING: 300,
        CONF_AMBIENT_LUX_HYSTERESIS: 2,
        **{key: brightness.get(k, 0.0) for k, key in AMBIENT_WEIGHT_KEYS.items()},
        **{key: color.get(k, 0.0) for k, key in AMBIENT_COLOR_WEIGHT_KEYS.items()},
        **data,
    }
