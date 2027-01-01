"""Constants for the Adaptive Lighting integration."""

import math
from datetime import timedelta
from enum import Enum
from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.components.light import VALID_TRANSITION
from homeassistant.const import CONF_ENTITY_ID
from homeassistant.helpers import selector

from .window_daylight import parse_facades

ICON_MAIN = "mdi:theme-light-dark"
ICON_BRIGHTNESS = "mdi:brightness-4"
ICON_COLOR_TEMP = "mdi:sun-thermometer"
ICON_SLEEP = "mdi:sleep"
ICON_INTENSITY = "mdi:brightness-percent"

DOMAIN = "adaptive_lighting"

# Use stable light keys because the new enums are unavailable in HA 2026.1.
ATTR_BRIGHTNESS = "brightness"
ATTR_BRIGHTNESS_PCT = "brightness_pct"
ATTR_BRIGHTNESS_STEP = "brightness_step"
ATTR_BRIGHTNESS_STEP_PCT = "brightness_step_pct"
ATTR_COLOR_MODE = "color_mode"
ATTR_COLOR_NAME = "color_name"
ATTR_COLOR_TEMP_KELVIN = "color_temp_kelvin"
ATTR_EFFECT = "effect"
ATTR_FLASH = "flash"
ATTR_HS_COLOR = "hs_color"
ATTR_MAX_COLOR_TEMP_KELVIN = "max_color_temp_kelvin"
ATTR_MIN_COLOR_TEMP_KELVIN = "min_color_temp_kelvin"
ATTR_PROFILE = "profile"
ATTR_RGB_COLOR = "rgb_color"
ATTR_RGBW_COLOR = "rgbw_color"
ATTR_RGBWW_COLOR = "rgbww_color"
ATTR_SUPPORTED_COLOR_MODES = "supported_color_modes"
ATTR_TRANSITION = "transition"
ATTR_WHITE = "white"
ATTR_XY_COLOR = "xy_color"


class TakeOverControlMode(Enum):
    """Modes for pausing adaptation when control of a light is taken over externally."""

    PAUSE_ALL = "pause_all"
    PAUSE_CHANGED = "pause_changed"


DOCS = {CONF_ENTITY_ID: "Entity ID of the switch. 📝"}


CONF_NAME, DEFAULT_NAME = "name", "default"
DOCS[CONF_NAME] = "Display name for this switch. 📝"

CONF_LIGHTS, DEFAULT_LIGHTS = "lights", []
DOCS[CONF_LIGHTS] = "List of light entity_ids to be controlled (may be empty). 🌟"

CONF_DETECT_NON_HA_CHANGES, DEFAULT_DETECT_NON_HA_CHANGES = (
    "detect_non_ha_changes",
    False,
)
DOCS[CONF_DETECT_NON_HA_CHANGES] = (
    "Adapts lights that go from `off` to `on` without a matching Home Assistant "
    "turn-on (`light.turn_on` or `light.toggle` from `off`), unless "
    "`manual_control_on_external_turn_on` is enabled. This can happen with a "
    "physical switch, vendor app, Siri, or Google Assistant. "
    "Reconnecting from `unavailable` is handled separately. "
    "Pauses adaptation and marks manual control when it detects external changes "
    "to an already-on light. "
    "Needs `take_over_control` enabled. 🕵️ "
    "Caution: ⚠️ Some lights might falsely indicate an 'on' state, which could result "
    "in lights turning on unexpectedly. "
    "Note that this calls `homeassistant.update_entity` every `interval`! "
    "Disable this feature if you encounter such issues."
)

CONF_DETECT_COLOR_MODE_CHANGES, DEFAULT_DETECT_COLOR_MODE_CHANGES = (
    "detect_color_mode_changes",
    True,
)
DOCS[CONF_DETECT_COLOR_MODE_CHANGES] = (
    "Treat a reported color-mode change alone as manual control when "
    "`detect_non_ha_changes` is enabled. Disable for lights that report requested "
    "color temperatures as RGB/HS; brightness and meaningful color changes are "
    "still detected. Equivalent-color mode-only changes will then be ignored."
)

CONF_INCLUDE_CONFIG_IN_ATTRIBUTES, DEFAULT_INCLUDE_CONFIG_IN_ATTRIBUTES = (
    "include_config_in_attributes",
    False,
)
DOCS[CONF_INCLUDE_CONFIG_IN_ATTRIBUTES] = (
    "Show all options as attributes on the switch in "
    "Home Assistant when set to `true`. 📝"
)

CONF_INITIAL_TRANSITION, DEFAULT_INITIAL_TRANSITION = "initial_transition", 1
DOCS[CONF_INITIAL_TRANSITION] = (
    "Duration of the first transition when lights turn "
    "from `off` to `on` in seconds. ⏲️"
)

CONF_SLEEP_TRANSITION, DEFAULT_SLEEP_TRANSITION = "sleep_transition", 1
DOCS[CONF_SLEEP_TRANSITION] = (
    'Duration of transition when "sleep mode" is toggled in seconds. 😴'
)

CONF_INTERVAL, DEFAULT_INTERVAL = "interval", 90
MIN_INTERVAL = 1
INTERVAL_MIN_ERROR = f"interval must be at least {MIN_INTERVAL} second"
DOCS[CONF_INTERVAL] = "Frequency to adapt the lights, in seconds. 🔄"

CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS = "max_brightness", 100
DOCS[CONF_MAX_BRIGHTNESS] = "Maximum brightness percentage. 💡"

CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP = "max_color_temp", 5500
DOCS[CONF_MAX_COLOR_TEMP] = "Coldest color temperature in Kelvin. ❄️"

CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS = "min_brightness", 1
DOCS[CONF_MIN_BRIGHTNESS] = "Minimum brightness percentage. 💡"

CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP = "min_color_temp", 2000
DOCS[CONF_MIN_COLOR_TEMP] = "Warmest color temperature in Kelvin. 🔥"

CONF_ONLY_ONCE, DEFAULT_ONLY_ONCE = "only_once", False
DOCS[CONF_ONLY_ONCE] = (
    "Adapt lights only when they are turned on (`true`) or keep adapting them "
    "(`false`). 🔄"
)

CONF_ADAPT_ONLY_ON_BARE_TURN_ON, DEFAULT_ADAPT_ONLY_ON_BARE_TURN_ON = (
    "adapt_only_on_bare_turn_on",
    False,
)
DOCS[CONF_ADAPT_ONLY_ON_BARE_TURN_ON] = (
    "When `true`, brightness or color specified in `light.turn_on` is marked as manually "
    "controlled only if that adaptation is enabled on the profile. This preserves values set "
    "by scenes; with `pause_changed`, other enabled attributes can still adapt. "
    "When `false`, explicit values do not pause adaptation on turn-on. "
    "Requires `take_over_control`. 🕵️"
)

CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON, DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON = (
    "manual_control_on_external_turn_on",
    False,
)
DOCS[CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON] = (
    "Treat turn-ons without a matching Home Assistant `light.turn_on` context as "
    "manual control. Normal manual-control resets apply. Still allows "
    "`detect_non_ha_changes` for already-on lights. Needs `take_over_control` enabled. 🕵️"
)

CONF_PREFER_RGB_COLOR, DEFAULT_PREFER_RGB_COLOR = "prefer_rgb_color", False
DOCS[CONF_PREFER_RGB_COLOR] = (
    "Whether to prefer RGB color adjustment over "
    "light color temperature when possible. 🌈"
)

CONF_USE_XY_FOR_COLOR_TEMP, DEFAULT_USE_XY_FOR_COLOR_TEMP = (
    "use_xy_for_color_temp",
    False,
)
DOCS[CONF_USE_XY_FOR_COLOR_TEMP] = (
    "Send CIE `xy_color` on the Planckian locus instead of `rgb_color` for color "
    "temperature adaptation on lights that support `xy` but not `color_temp`. "
    "Ignored when `prefer_rgb_color` is enabled or when using the RGB sleep color."
)

CONF_SEPARATE_TURN_ON_COMMANDS, DEFAULT_SEPARATE_TURN_ON_COMMANDS = (
    "separate_turn_on_commands",
    False,
)
DOCS[CONF_SEPARATE_TURN_ON_COMMANDS] = (
    "Use separate `light.turn_on` calls for color and brightness, needed for "
    "some light types. 🔀"
)

CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS = "sleep_brightness", 1
DOCS[CONF_SLEEP_BRIGHTNESS] = "Brightness percentage of lights in sleep mode. 😴"

CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP = "sleep_color_temp", 1000
DOCS[CONF_SLEEP_COLOR_TEMP] = (
    "Color temperature in sleep mode (used when `sleep_rgb_or_color_temp` is "
    "`color_temp`) in Kelvin. 😴"
)

CONF_SLEEP_RGB_COLOR, DEFAULT_SLEEP_RGB_COLOR = "sleep_rgb_color", [255, 56, 0]
DOCS[CONF_SLEEP_RGB_COLOR] = (
    'RGB color in sleep mode (used when `sleep_rgb_or_color_temp` is "rgb_color"). 🌈'
)

CONF_SLEEP_RGB_OR_COLOR_TEMP, DEFAULT_SLEEP_RGB_OR_COLOR_TEMP = (
    "sleep_rgb_or_color_temp",
    "color_temp",
)
DOCS[CONF_SLEEP_RGB_OR_COLOR_TEMP] = (
    'Use either `"rgb_color"` or `"color_temp"` in sleep mode. 🌙'
)

CONF_SUNRISE_OFFSET, DEFAULT_SUNRISE_OFFSET = "sunrise_offset", 0
DOCS[CONF_SUNRISE_OFFSET] = (
    "Adjust sunrise time with a positive or negative offset in seconds. ⏰"
)

CONF_SUNRISE_TIME = "sunrise_time"
DOCS[CONF_SUNRISE_TIME] = "Set a fixed time (HH:MM:SS) for sunrise. 🌅"

CONF_MIN_SUNRISE_TIME = "min_sunrise_time"
DOCS[CONF_MIN_SUNRISE_TIME] = (
    "Set the earliest virtual sunrise time (HH:MM:SS), allowing for later sunrises. 🌅"
)

CONF_MAX_SUNRISE_TIME = "max_sunrise_time"
DOCS[CONF_MAX_SUNRISE_TIME] = (
    "Set the latest virtual sunrise time (HH:MM:SS), allowing"
    " for earlier sunrises. 🌅"
)

CONF_SUNSET_OFFSET, DEFAULT_SUNSET_OFFSET = "sunset_offset", 0
DOCS[CONF_SUNSET_OFFSET] = (
    "Adjust sunset time with a positive or negative offset in seconds. ⏰"
)

CONF_SUNSET_TIME = "sunset_time"
DOCS[CONF_SUNSET_TIME] = "Set a fixed time (HH:MM:SS) for sunset. 🌇"

CONF_MIN_SUNSET_TIME = "min_sunset_time"
DOCS[CONF_MIN_SUNSET_TIME] = (
    "Set the earliest virtual sunset time (HH:MM:SS), allowing for later sunsets. 🌇"
)

CONF_MAX_SUNSET_TIME = "max_sunset_time"
DOCS[CONF_MAX_SUNSET_TIME] = (
    "Set the latest virtual sunset time (HH:MM:SS), allowing for earlier sunsets. 🌇"
)

CONF_BRIGHTNESS_MODE, DEFAULT_BRIGHTNESS_MODE = "brightness_mode", "default"
DOCS[CONF_BRIGHTNESS_MODE] = (
    "Brightness mode to use. Possible values are `default`, `linear`, and `tanh` "
    "(uses `brightness_mode_time_dark` and `brightness_mode_time_light`). 📈"
)
CONF_BRIGHTNESS_MODE_TIME_DARK, DEFAULT_BRIGHTNESS_MODE_TIME_DARK = (
    "brightness_mode_time_dark",
    900,
)
DOCS[CONF_BRIGHTNESS_MODE_TIME_DARK] = (
    "(Ignored if `brightness_mode='default'`) The duration in seconds to ramp up/down "
    "the brightness before/after sunrise/sunset. 📈📉"
)
CONF_BRIGHTNESS_MODE_TIME_LIGHT, DEFAULT_BRIGHTNESS_MODE_TIME_LIGHT = (
    "brightness_mode_time_light",
    3600,
)
DOCS[CONF_BRIGHTNESS_MODE_TIME_LIGHT] = (
    "(Ignored if `brightness_mode='default'`) The duration in seconds to ramp up/down "
    "the brightness after/before sunrise/sunset. 📈📉."
)

CONF_COLOR_TEMP_MODE, DEFAULT_COLOR_TEMP_MODE = "color_temp_mode", "default"
DOCS[CONF_COLOR_TEMP_MODE] = (
    "Color temperature mode to use. `default` follows the sun's position (coldest only "
    "at solar noon); `linear` and `tanh` ramp between `min_color_temp` and "
    "`max_color_temp` around sunrise/sunset, approaching `max_color_temp` between "
    "the ramps (uses `color_temp_mode_time_dark` and `color_temp_mode_time_light`). 🌡️"
)
CONF_COLOR_TEMP_MODE_TIME_DARK, DEFAULT_COLOR_TEMP_MODE_TIME_DARK = (
    "color_temp_mode_time_dark",
    900,
)
DOCS[CONF_COLOR_TEMP_MODE_TIME_DARK] = (
    "(Ignored if `color_temp_mode='default'`) The duration in seconds to ramp the "
    "color temperature before sunrise/after sunset. 🌡️"
)
CONF_COLOR_TEMP_MODE_TIME_LIGHT, DEFAULT_COLOR_TEMP_MODE_TIME_LIGHT = (
    "color_temp_mode_time_light",
    3600,
)
DOCS[CONF_COLOR_TEMP_MODE_TIME_LIGHT] = (
    "(Ignored if `color_temp_mode='default'`) The duration in seconds to ramp the "
    "color temperature after sunrise/before sunset. 🌡️"
)

CONF_TAKE_OVER_CONTROL, DEFAULT_TAKE_OVER_CONTROL = "take_over_control", True
DOCS[CONF_TAKE_OVER_CONTROL] = (
    "Pause adaptation of individual lights and hand over (manual) control to other sources that "
    "issue `light.turn_on` calls for lights that are on. 🔒"
)

CONF_TAKE_OVER_CONTROL_MODE, DEFAULT_TAKE_OVER_CONTROL_MODE = (
    "take_over_control_mode",
    TakeOverControlMode.PAUSE_ALL.value,
)
DOCS[CONF_TAKE_OVER_CONTROL_MODE] = (
    "The adaptation pausing mode when other sources change brightness and/or color of lights. "
    "`pause_all` always pauses both brightness and color adaptation. "
    "`pause_changed` pauses the adaptation of only the changed attributes and continues adapting "
    "unchanged attributes, e.g., continues color adaptation when only brightness was changed."
)

CONF_TRANSITION, DEFAULT_TRANSITION = "transition", 45
DOCS[CONF_TRANSITION] = "Duration of transition when lights change, in seconds. 🕑"

CONF_ADAPT_UNTIL_SLEEP, DEFAULT_ADAPT_UNTIL_SLEEP = (
    "transition_until_sleep",
    False,
)
DOCS[CONF_ADAPT_UNTIL_SLEEP] = (
    "Blend nighttime color toward the configured sleep color at solar midnight. "
    "Custom color ramps only blend if the dark ramp leaves room on both sides of "
    "solar midnight. Does not change the unscaled brightness curve. "
    "Forces the `sleep` intensity floor. 🌙"
)

CONF_INTENSITY_FLOOR, DEFAULT_INTENSITY_FLOOR = "intensity_floor", "sleep"
DOCS[CONF_INTENSITY_FLOOR] = (
    "What 0% on the intensity dial means. `sleep` blends towards "
    "`sleep_brightness` and the configured sleep color; `minimum` towards "
    "`min_brightness`/`min_color_temp`. `transition_until_sleep` forces the "
    "sleep endpoint. Lower intensity dims only when the endpoint is below "
    "the current adaptive value. 🎚️"
)

CONF_ADAPT_DELAY, DEFAULT_ADAPT_DELAY = "adapt_delay", 0
DOCS[CONF_ADAPT_DELAY] = (
    "Wait time (seconds) between light turn on and Adaptive Lighting applying "
    "changes. Might help to avoid flickering. ⏲️"
)

CONF_SEND_SPLIT_DELAY, DEFAULT_SEND_SPLIT_DELAY = "send_split_delay", 0
DOCS[CONF_SEND_SPLIT_DELAY] = (
    "Delay (ms) between `separate_turn_on_commands` for lights that don't support "
    "simultaneous brightness and color setting. ⏲️"
)

CONF_AUTORESET_CONTROL, DEFAULT_AUTORESET_CONTROL = "autoreset_control_seconds", 0
DOCS[CONF_AUTORESET_CONTROL] = (
    "Automatically reset the manual control after a number of seconds. "
    "Set to 0 to disable. ⏲️"
)

(
    CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
    DEFAULT_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
) = ("reset_manual_control_on_sleep_mode_change", True)
DOCS[CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE] = (
    "Reset manual control when the sleep mode switch is toggled. "
    "Set to `false` to preserve manual control across sleep mode changes. 😴"
)

CONF_SKIP_REDUNDANT_COMMANDS, DEFAULT_SKIP_REDUNDANT_COMMANDS = (
    "skip_redundant_commands",
    False,
)
DOCS[CONF_SKIP_REDUNDANT_COMMANDS] = (
    "Skip sending adaptation commands whose target state already "
    "equals the light's known state. Minimizes network traffic and improves the "
    "adaptation responsivity in some situations. 📉"
    "Disable if physical light states get out of sync with HA's recorded state."
)

CONF_WEATHER_ENTITY = "weather_entity"
DOCS[CONF_WEATHER_ENTITY] = (
    "Simple and Windows require a weather entity. Ambient and Virtual can use "
    "solar position and time of day without one. Virtual assumes clear skies "
    "for the lux estimate when weather data is missing."
)
CONF_DAYLIGHT_REDUCTION = "daylight_reduction"
DOCS[CONF_DAYLIGHT_REDUCTION] = (
    "Maximum daytime brightness reduction in strong, clear daylight (0-100%). "
    "Used by the simple model when a weather entity is selected."
)

CONF_AMBIENT_PRESET = "ambient_preset"
DEFAULT_AMBIENT_PRESET = "custom"
PRESET_OPTIONS = [
    DEFAULT_AMBIENT_PRESET,
    "balanced",
    "daylight",
    "rhythm",
    "strong_sun",
    "weather",
]
DOCS[CONF_AMBIENT_PRESET] = (
    "Choose a starting point for Virtual daylight. A new preset replaces the "
    "ambient weights and tuning. Custom keeps the current settings. Explicit "
    "YAML or action values override the preset, including zero."
)
CONF_DAYLIGHT_MODE = "daylight_mode"
CONF_DAYLIGHT_FACADES = "daylight_facades"
CONF_DAYLIGHT_WINDOW_NORTH = "daylight_window_north"
CONF_DAYLIGHT_WINDOW_EAST = "daylight_window_east"
CONF_DAYLIGHT_WINDOW_SOUTH = "daylight_window_south"
CONF_DAYLIGHT_WINDOW_WEST = "daylight_window_west"
CONF_DAYLIGHT_SUN_WEIGHT = "daylight_sun_weight"
CONF_DAYLIGHT_CLOUD_WEIGHT = "daylight_cloud_weight"
CONF_DAYLIGHT_FOG_WEIGHT = "daylight_fog_weight"
CONF_DAYLIGHT_PRECIPITATION_WEIGHT = "daylight_precipitation_weight"
CONF_DAYLIGHT_WEATHER_CURVE = "daylight_weather_curve"
DAYLIGHT_WINDOW_BEARINGS = {
    CONF_DAYLIGHT_WINDOW_NORTH: 0,
    CONF_DAYLIGHT_WINDOW_EAST: 90,
    CONF_DAYLIGHT_WINDOW_SOUTH: 180,
    CONF_DAYLIGHT_WINDOW_WEST: 270,
}
DAYLIGHT_WEIGHT_DEFAULTS = {
    CONF_DAYLIGHT_SUN_WEIGHT: 0.0,
    CONF_DAYLIGHT_CLOUD_WEIGHT: 0.0,
    CONF_DAYLIGHT_FOG_WEIGHT: 0.0,
    CONF_DAYLIGHT_PRECIPITATION_WEIGHT: 0.0,
}
CONF_DAYLIGHT_CALIBRATION = "daylight_calibration"
CONF_DAYLIGHT_RESPONSE_UP = "daylight_response_up"
CONF_DAYLIGHT_RESPONSE_DOWN = "daylight_response_down"
CONF_DAYLIGHT_MIN_FACTOR = "daylight_min_factor"
CONF_DAYLIGHT_MAX_FACTOR = "daylight_max_factor"
CONF_DAYLIGHT_FALLBACK_FACTOR = "daylight_fallback_factor"
CONF_DAYLIGHT_APPLY_TO_PROFILE = "daylight_apply_to_profile"
CONF_AMBIENT_BASE_BRIGHTNESS = "ambient_base_brightness"
CONF_AMBIENT_RANGE = "ambient_range"
CONF_AMBIENT_BASE_COLOR_TEMP = "ambient_base_color_temp"
CONF_AMBIENT_COLOR_RANGE = "ambient_color_range"
CONF_AMBIENT_LUX_REFERENCE = "ambient_lux_reference"
CONF_AMBIENT_LUX_SMOOTHING = "ambient_lux_smoothing"
CONF_AMBIENT_LUX_HYSTERESIS = "ambient_lux_hysteresis"

_AMBIENT_SIGNALS = {
    "sun": "sunny or partly cloudy skies. Sunlight increases from 0° to 15° elevation and decreases with cloud cover",
    "cloud": "cloud cover using the selected weather curve",
    "fog": "fog",
    "precipitation": "rain, snow or hail",
    **{
        direction: f"sunlight through {direction}-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side"
        for direction in ("north", "east", "south", "west")
    },
    "twilight": "dusk as the sun descends from 0° to -6°. The effect stays at full strength until solar midnight",
    "morning": "the morning, peaking at 8 AM local time",
    "midday": "midday, peaking at 1 PM local time",
    "evening": "the evening, peaking at 6 PM local time",
    "lux": "estimated daylight through the configured windows",
    "uv": "the weather entity's UV index. The effect increases from zero at index 0 to full strength at 8 or higher",
    "elevation": "solar elevation. The effect follows the sine of the angle above the horizon and is zero below it",
    "sunrise": "sunrise. As the sun rises, the effect peaks at 0° and fades to zero at -6° and +15°",
    "sunset": "sunset. As the sun descends, the effect peaks at 0° and fades to zero at +15° and -6°",
}
AMBIENT_WEIGHT_KEYS = {
    signal: f"ambient_{signal}_weight" for signal in _AMBIENT_SIGNALS
}
AMBIENT_COLOR_WEIGHT_KEYS = {
    signal: f"ambient_color_{signal}_weight" for signal in _AMBIENT_SIGNALS
}

DOCS.update(
    {
        CONF_DAYLIGHT_MODE: "Simple uses solar elevation. Windows filters a daylight factor. Ambient adjusts brightness and color temperature independently. Virtual uses the Ambient settings and adds estimated outdoor lux weighted by window direction.",
        CONF_DAYLIGHT_FACADES: "Windows and Virtual modes. Enter comma-separated azimuth:weight:half-width entries in degrees, e.g. 180:1:90. Only Windows uses the cardinal sliders to override these weights.",
        **{
            key: f"Windows only. Set the total weight of windows facing {bearing}°. Use -1 for no contribution, 0 for normal and +1 for double. Clearing uses the configured window directions. A new direction has a 90° half-width."
            for key, bearing in DAYLIGHT_WINDOW_BEARINGS.items()
        },
        CONF_DAYLIGHT_SUN_WEIGHT: "Windows model. Scale the daylight from solar elevation. Use -1 for no contribution, 0 for normal and +1 for double.",
        CONF_DAYLIGHT_CLOUD_WEIGHT: "Windows model. Scale the loss of daylight from cloud cover. Use -1 for no loss, 0 for normal and +1 for double.",
        CONF_DAYLIGHT_FOG_WEIGHT: "Windows model. Scale the loss of daylight in fog. Use -1 for no loss, 0 for normal and +1 for double.",
        CONF_DAYLIGHT_PRECIPITATION_WEIGHT: "Windows model. Scale the loss of daylight from rain, snow and hail. Use -1 for no loss, 0 for normal and +1 for double.",
        CONF_DAYLIGHT_WEATHER_CURVE: "Windows, Ambient and Virtual modes. Shape the response to cloud coverage. Linear treats equal changes equally, logarithmic emphasizes low coverage, and tanh emphasizes the middle of the range. The lux estimate uses its own cloud model.",
        CONF_DAYLIGHT_CALIBRATION: "Windows model. Add this offset to lighting demand before applying the factor limits.",
        CONF_DAYLIGHT_RESPONSE_UP: "Windows model. Percentage of the distance towards a higher lighting demand applied per change in the raw factor.",
        CONF_DAYLIGHT_RESPONSE_DOWN: "Windows model. Percentage of the distance towards a lower lighting demand applied per change in the raw factor.",
        CONF_DAYLIGHT_MIN_FACTOR: "Windows model. Lowest allowed daylight factor (0-1).",
        CONF_DAYLIGHT_MAX_FACTOR: "Windows model. Highest allowed daylight factor (0-1).",
        CONF_DAYLIGHT_FALLBACK_FACTOR: "Windows model. Starting daylight factor when input and a saved factor are unavailable. The configured factor limits still apply.",
        CONF_DAYLIGHT_APPLY_TO_PROFILE: (
            "Apply daytime brightness compensation in Windows, Ambient and Virtual modes. "
            "Ambient and Virtual also adjust color temperature. Turn off to preview the results "
            "in the switch attributes. In Ambient and Virtual modes, look for `ambient_brightness_pct` "
            "and `ambient_color_temp_kelvin`."
        ),
        CONF_AMBIENT_BASE_BRIGHTNESS: "Ambient and Virtual modes. Set the neutral daytime brightness in percent. Zero uses the profile maximum. Choose a lower value to leave room to brighten. The profile limits still apply.",
        CONF_AMBIENT_RANGE: "Ambient and Virtual modes. Set the maximum change in either direction in percentage points. The weights add together before this limit applies.",
        CONF_AMBIENT_LUX_REFERENCE: (
            "Virtual only. Set the lux level for full effect after weighting outdoor light by window direction. "
            "The estimate requires solar elevation from `sun.sun`. See `ambient_estimated_lux` "
            "for outdoor lux and `ambient_light_factor` for the resulting 0-1 signal."
        ),
        CONF_AMBIENT_LUX_SMOOTHING: "Virtual only. Set the time constant in seconds for exponential smoothing of the daylight signal. Zero disables smoothing.",
        CONF_AMBIENT_LUX_HYSTERESIS: "Virtual only. Ignore small changes in the daylight signal. Set the threshold as a percentage of the full signal. Zero disables this filter.",
        **{
            AMBIENT_WEIGHT_KEYS[signal]: (
                f"{'Virtual only' if signal == 'lux' else 'Ambient and Virtual modes'}. "
                f"Adjust brightness for {description}. "
                "Positive values brighten, negative values dim and zero ignores this input."
            )
            for signal, description in _AMBIENT_SIGNALS.items()
        },
        CONF_AMBIENT_BASE_COLOR_TEMP: "Ambient and Virtual modes. Set the neutral daytime color temperature in kelvin. Clear to use the profile maximum. Choose a lower value to leave room for cooler light. The profile limits still apply.",
        CONF_AMBIENT_COLOR_RANGE: "Ambient and Virtual modes. Set the maximum color temperature change in either direction in kelvin. The color weights add together before this limit applies.",
        **{
            AMBIENT_COLOR_WEIGHT_KEYS[signal]: (
                f"{'Virtual only' if signal == 'lux' else 'Ambient and Virtual modes'}. "
                f"Adjust color temperature for {description}. "
                "Positive values make the light cooler, negative values make it warmer and zero ignores this input."
            )
            for signal, description in _AMBIENT_SIGNALS.items()
        },
    },
)


CONF_INTERCEPT, DEFAULT_INTERCEPT = "intercept", True
DOCS[CONF_INTERCEPT] = (
    "Intercept and adapt `light.turn_on` calls to enabling instantaneous color "
    "and brightness adaptation. 🏎️ Disable for lights that do not "
    "support `light.turn_on` with color and brightness."
)

CONF_MULTI_LIGHT_INTERCEPT, DEFAULT_MULTI_LIGHT_INTERCEPT = (
    "multi_light_intercept",
    True,
)
DOCS[CONF_MULTI_LIGHT_INTERCEPT] = (
    "Intercept and adapt `light.turn_on` calls that target multiple lights. ➗"
    "⚠️ This might result in splitting up a single `light.turn_on` call "
    "into multiple calls, e.g., when lights are in different switches. "
    "Requires `intercept` to be enabled."
)

CONF_EXPAND_LIGHT_GROUPS, DEFAULT_EXPAND_LIGHT_GROUPS = "expand_light_groups", True
DOCS[CONF_EXPAND_LIGHT_GROUPS] = (
    "Expand light groups to their members (`true`, default). Set `false` to send "
    "commands to the group and track manual control for the group. Explicit member "
    "targets in services stay individual targets."
)


SLEEP_MODE_SWITCH = "sleep_mode_switch"
ADAPT_COLOR_SWITCH = "adapt_color_switch"
ADAPT_BRIGHTNESS_SWITCH = "adapt_brightness_switch"
INTENSITY_NUMBER = "intensity_number"
DEFAULT_INTENSITY = 100.0
ATTR_ADAPTIVE_LIGHTING_MANAGER = "manager"
UNDO_UPDATE_LISTENER = "undo_update_listener"
NONE_STR = "None"
ATTR_ADAPT_COLOR = "adapt_color"
DOCS[ATTR_ADAPT_COLOR] = "Whether to adapt the color on supporting lights. 🌈"
ATTR_ADAPT_BRIGHTNESS = "adapt_brightness"
DOCS[ATTR_ADAPT_BRIGHTNESS] = "Whether to adapt the brightness of the light. 🌞"

SERVICE_GET_CONFIGURATION = "get_configuration"
SERVICE_SET_MANUAL_CONTROL = "set_manual_control"
CONF_MANUAL_CONTROL = "manual_control"
DOCS[CONF_MANUAL_CONTROL] = "Whether to manually control the lights. 🔒"
SERVICE_APPLY = "apply"
CONF_TURN_ON_LIGHTS = "turn_on_lights"
DOCS[CONF_TURN_ON_LIGHTS] = "Whether to turn on lights that are currently off. 🔆"
SERVICE_CHANGE_SWITCH_SETTINGS = "change_switch_settings"
CONF_USE_DEFAULTS = "use_defaults"
DOCS[CONF_USE_DEFAULTS] = (
    "Sets the default values not specified in this service call. Options: "
    '"current" (default, retains current values), "factory" (resets to '
    'documented defaults), or "configuration" (reverts to switch config defaults). ⚙️'
)

TURNING_OFF_DELAY = 5

DOCS_MANUAL_CONTROL = {
    CONF_ENTITY_ID: "The `entity_id` of the switch in which to (un)mark the "
    "light as being `manually controlled`. 📝",
    CONF_LIGHTS: "entity_id(s) of lights, if not specified, all lights in the "
    "switch are selected. 💡",
    CONF_MANUAL_CONTROL: 'Whether to add ("true") or remove ("false") all '
    'adapted attributes of the light from the "manual_control" list, or the '
    "name of an attribute for selective addition. 🔒",
}

DOCS_APPLY = {
    CONF_ENTITY_ID: "The `entity_id` of the switch with the settings to apply. 📝",
    CONF_LIGHTS: "A light (or list of lights) to apply the settings to. 💡",
    CONF_PREFER_RGB_COLOR: (
        "Whether to prefer RGB color over color temperature for this call only "
        "(defaults to `false`). Use `adaptive_lighting.change_switch_settings` to "
        "change it for subsequent automatic adaptations. 🌈"
    ),
}


def _weight_fields(*signals: str) -> tuple[str, ...]:
    """Keep brightness and color weights for each input next to one another."""
    return tuple(
        keys[signal]
        for signal in signals
        for keys in (AMBIENT_WEIGHT_KEYS, AMBIENT_COLOR_WEIGHT_KEYS)
    )


# Section order and field order in the UI. Unlisted options stay at the top level.
OPTION_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "sleep": (
        "Sleep mode",
        (
            CONF_SLEEP_BRIGHTNESS,
            CONF_SLEEP_COLOR_TEMP,
            CONF_ADAPT_UNTIL_SLEEP,
            CONF_INTENSITY_FLOOR,
            CONF_SLEEP_TRANSITION,
            CONF_SLEEP_RGB_OR_COLOR_TEMP,
            CONF_SLEEP_RGB_COLOR,
        ),
    ),
    "sunrise": (
        "Sunrise",
        (
            CONF_SUNRISE_TIME,
            CONF_MIN_SUNRISE_TIME,
            CONF_MAX_SUNRISE_TIME,
            CONF_SUNRISE_OFFSET,
        ),
    ),
    "sunset": (
        "Sunset",
        (
            CONF_SUNSET_TIME,
            CONF_MIN_SUNSET_TIME,
            CONF_MAX_SUNSET_TIME,
            CONF_SUNSET_OFFSET,
        ),
    ),
    "transition": (
        "Transition",
        (
            CONF_INITIAL_TRANSITION,
            CONF_TRANSITION,
            CONF_BRIGHTNESS_MODE,
            CONF_BRIGHTNESS_MODE_TIME_DARK,
            CONF_BRIGHTNESS_MODE_TIME_LIGHT,
            CONF_COLOR_TEMP_MODE,
            CONF_COLOR_TEMP_MODE_TIME_DARK,
            CONF_COLOR_TEMP_MODE_TIME_LIGHT,
        ),
    ),
    "virtual_daylight": (
        "Virtual daylight",
        (
            CONF_DAYLIGHT_FACADES,
            CONF_AMBIENT_LUX_REFERENCE,
            CONF_AMBIENT_LUX_SMOOTHING,
            CONF_AMBIENT_LUX_HYSTERESIS,
            *_weight_fields("lux"),
        ),
    ),
    "sun_weather": (
        "Sun and weather",
        (
            CONF_DAYLIGHT_WEATHER_CURVE,
            *_weight_fields(
                "sun",
                "cloud",
                "fog",
                "precipitation",
                "uv",
                "elevation",
                "sunrise",
                "sunset",
                "twilight",
            ),
        ),
    ),
    "window_exposure": (
        "Sunlight through windows",
        _weight_fields("north", "east", "south", "west"),
    ),
    "time_of_day": (
        "Time of day",
        _weight_fields("morning", "midday", "evening"),
    ),
    "windows_model": (
        "Window model",
        (
            *DAYLIGHT_WINDOW_BEARINGS,
            *DAYLIGHT_WEIGHT_DEFAULTS,
            CONF_DAYLIGHT_CALIBRATION,
            CONF_DAYLIGHT_RESPONSE_UP,
            CONF_DAYLIGHT_RESPONSE_DOWN,
            CONF_DAYLIGHT_MIN_FACTOR,
            CONF_DAYLIGHT_MAX_FACTOR,
            CONF_DAYLIGHT_FALLBACK_FACTOR,
        ),
    ),
    "misc": (
        "Advanced settings",
        (
            CONF_PREFER_RGB_COLOR,
            CONF_USE_XY_FOR_COLOR_TEMP,
            CONF_INTERVAL,
            CONF_TAKE_OVER_CONTROL,
            CONF_TAKE_OVER_CONTROL_MODE,
            CONF_DETECT_NON_HA_CHANGES,
            CONF_DETECT_COLOR_MODE_CHANGES,
            CONF_AUTORESET_CONTROL,
            CONF_ONLY_ONCE,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON,
            CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
            CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
            CONF_SEPARATE_TURN_ON_COMMANDS,
            CONF_SEND_SPLIT_DELAY,
            CONF_ADAPT_DELAY,
            CONF_SKIP_REDUNDANT_COMMANDS,
            CONF_INTERCEPT,
            CONF_MULTI_LIGHT_INTERCEPT,
            CONF_INCLUDE_CONFIG_IN_ATTRIBUTES,
            CONF_EXPAND_LIGHT_GROUPS,
        ),
    ),
}


def partition_options[T](
    values: dict[str, T],
) -> tuple[dict[str, T], dict[str, dict[str, T]]]:
    """Split option values into top-level fields and ordered sections."""
    sections = {
        section: {key: values[key] for key in fields if key in values}
        for section, (_, fields) in OPTION_SECTIONS.items()
    }
    section_fields = {key for fields in sections.values() for key in fields}
    top = {key: value for key, value in values.items() if key not in section_fields}
    return top, sections


def int_between(min_int: int, max_int: int) -> vol.All:
    """Return an integer between 'min_int' and 'max_int'."""
    return vol.All(vol.Coerce(int), vol.Range(min=min_int, max=max_int))


def validate_daylight_bounds(profile: dict[str, Any]) -> dict[str, Any]:
    """Validate the effective pair, including settings retained by a partial update."""
    if profile[CONF_DAYLIGHT_MIN_FACTOR] > profile[CONF_DAYLIGHT_MAX_FACTOR]:
        msg = "Minimum daylight factor exceeds the maximum"
        raise vol.Invalid(msg, path=[CONF_DAYLIGHT_MIN_FACTOR])
    return profile


def validate_facade_spec(value: str) -> str:
    """Validate window directions and keep the original string in storage."""
    try:
        parse_facades(value)
    except ValueError as err:
        raise vol.Invalid(str(err)) from err
    return value.strip()


def _finite_number(value: float | str) -> float:
    """Accept finite numeric settings."""
    if isinstance(value, bool):
        msg = "Expected a number"
        raise vol.Invalid(msg)
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError) as err:
        msg = "Expected a number"
        raise vol.Invalid(msg) from err
    if not math.isfinite(number):
        msg = "Expected a finite number"
        raise vol.Invalid(msg)
    return number


def _whole_number(value: float) -> int:
    """Require a whole value before converting it to an integer."""
    if not value.is_integer():
        msg = "Expected a whole number"
        raise vol.Invalid(msg)
    return int(value)


class ProfileSlider(selector.NumberSelector):
    """Reject booleans and non-finite numbers before the UI coerces them."""

    def __call__(self, data: Any) -> float:
        """Require whole numbers for sliders with a step of one."""
        value = super().__call__(_finite_number(data))
        return _whole_number(value) if self.config.get("step") == 1 else value


PROFILE_SLIDERS = {
    **dict.fromkeys(
        (
            *DAYLIGHT_WINDOW_BEARINGS,
            *DAYLIGHT_WEIGHT_DEFAULTS,
            *AMBIENT_WEIGHT_KEYS.values(),
            *AMBIENT_COLOR_WEIGHT_KEYS.values(),
        ),
        (-1, 1, 0.01),
    ),
    CONF_DAYLIGHT_CALIBRATION: (-0.15, 0.15, 0.01),
    CONF_DAYLIGHT_RESPONSE_UP: (0, 100, 1),
    CONF_DAYLIGHT_RESPONSE_DOWN: (0, 100, 1),
    CONF_DAYLIGHT_MIN_FACTOR: (0, 1, 0.01),
    CONF_DAYLIGHT_MAX_FACTOR: (0, 1, 0.01),
    CONF_DAYLIGHT_FALLBACK_FACTOR: (0, 1, 0.01),
    CONF_AMBIENT_BASE_BRIGHTNESS: (0, 100, 1),
    CONF_AMBIENT_RANGE: (0, 100, 1),
    CONF_AMBIENT_BASE_COLOR_TEMP: (1000, 10000, 1),
    CONF_AMBIENT_COLOR_RANGE: (0, 9000, 1),
    CONF_AMBIENT_LUX_REFERENCE: (100, 150000, 1),
    CONF_AMBIENT_LUX_SMOOTHING: (0, 1800, 1),
    CONF_AMBIENT_LUX_HYSTERESIS: (0, 25, 1),
}

_SLIDER_VALIDATORS: dict[str, vol.All | vol.Any] = {
    name: vol.All(
        _finite_number,
        vol.Range(min=low, max=high),
        _whole_number if step == 1 else float,
    )
    for name, (low, high, step) in PROFILE_SLIDERS.items()
}

# Clear an optional slider with YAML null or the marker used by the options flow.
for _key in (*DAYLIGHT_WINDOW_BEARINGS, CONF_AMBIENT_BASE_COLOR_TEMP):
    _SLIDER_VALIDATORS[_key] = vol.Any(None, NONE_STR, _SLIDER_VALIDATORS[_key])


VALID_WEATHER_ENTITY = vol.Any(NONE_STR, cv.entity_domain("weather"))


DAYLIGHT_VALIDATION_TUPLES: list[tuple[str, Any, Any]] = [
    (
        CONF_AMBIENT_PRESET,
        DEFAULT_AMBIENT_PRESET,
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=PRESET_OPTIONS,
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_AMBIENT_PRESET,
            ),
        ),
    ),
    (CONF_WEATHER_ENTITY, NONE_STR, VALID_WEATHER_ENTITY),
    (CONF_DAYLIGHT_REDUCTION, 30, int_between(0, 100)),
    (
        CONF_DAYLIGHT_MODE,
        "simple",
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["simple", "windows", "ambient", "virtual"],
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_DAYLIGHT_MODE,
            ),
        ),
    ),
    (CONF_DAYLIGHT_FACADES, "", validate_facade_spec),
    *((key, NONE_STR, _SLIDER_VALIDATORS[key]) for key in DAYLIGHT_WINDOW_BEARINGS),
    *(
        (key, default, _SLIDER_VALIDATORS[key])
        for key, default in DAYLIGHT_WEIGHT_DEFAULTS.items()
    ),
    (
        CONF_DAYLIGHT_WEATHER_CURVE,
        "linear",
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["linear", "logarithmic", "tanh"],
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_DAYLIGHT_WEATHER_CURVE,
            ),
        ),
    ),
    (CONF_DAYLIGHT_CALIBRATION, 0.0, _SLIDER_VALIDATORS[CONF_DAYLIGHT_CALIBRATION]),
    (CONF_DAYLIGHT_RESPONSE_UP, 30, _SLIDER_VALIDATORS[CONF_DAYLIGHT_RESPONSE_UP]),
    (
        CONF_DAYLIGHT_RESPONSE_DOWN,
        14,
        _SLIDER_VALIDATORS[CONF_DAYLIGHT_RESPONSE_DOWN],
    ),
    (CONF_DAYLIGHT_MIN_FACTOR, 0.70, _SLIDER_VALIDATORS[CONF_DAYLIGHT_MIN_FACTOR]),
    (CONF_DAYLIGHT_MAX_FACTOR, 1.0, _SLIDER_VALIDATORS[CONF_DAYLIGHT_MAX_FACTOR]),
    (
        CONF_DAYLIGHT_FALLBACK_FACTOR,
        0.85,
        _SLIDER_VALIDATORS[CONF_DAYLIGHT_FALLBACK_FACTOR],
    ),
    (CONF_DAYLIGHT_APPLY_TO_PROFILE, True, cv.boolean),
    (
        CONF_AMBIENT_BASE_BRIGHTNESS,
        0,
        _SLIDER_VALIDATORS[CONF_AMBIENT_BASE_BRIGHTNESS],
    ),
    (CONF_AMBIENT_RANGE, 20, _SLIDER_VALIDATORS[CONF_AMBIENT_RANGE]),
    *((key, 0.0, _SLIDER_VALIDATORS[key]) for key in AMBIENT_WEIGHT_KEYS.values()),
    (
        CONF_AMBIENT_BASE_COLOR_TEMP,
        NONE_STR,
        _SLIDER_VALIDATORS[CONF_AMBIENT_BASE_COLOR_TEMP],
    ),
    (CONF_AMBIENT_COLOR_RANGE, 500, _SLIDER_VALIDATORS[CONF_AMBIENT_COLOR_RANGE]),
    *(
        (key, 0.0, _SLIDER_VALIDATORS[key])
        for key in AMBIENT_COLOR_WEIGHT_KEYS.values()
    ),
    (CONF_AMBIENT_LUX_REFERENCE, 10000, _SLIDER_VALIDATORS[CONF_AMBIENT_LUX_REFERENCE]),
    (CONF_AMBIENT_LUX_SMOOTHING, 0, _SLIDER_VALIDATORS[CONF_AMBIENT_LUX_SMOOTHING]),
    (CONF_AMBIENT_LUX_HYSTERESIS, 0, _SLIDER_VALIDATORS[CONF_AMBIENT_LUX_HYSTERESIS]),
]

VALIDATION_TUPLES: list[tuple[str, Any, Any]] = [
    *DAYLIGHT_VALIDATION_TUPLES,
    (CONF_LIGHTS, DEFAULT_LIGHTS, cv.entity_ids),  # type: ignore[arg-type]
    (
        CONF_INTERVAL,
        DEFAULT_INTERVAL,
        vol.All(vol.Coerce(int), vol.Range(min=MIN_INTERVAL)),
    ),
    (CONF_TRANSITION, DEFAULT_TRANSITION, VALID_TRANSITION),
    (CONF_INITIAL_TRANSITION, DEFAULT_INITIAL_TRANSITION, VALID_TRANSITION),
    (CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS, int_between(1, 100)),
    (CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS, int_between(1, 100)),
    (CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP, int_between(1000, 10000)),
    (CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP, int_between(1000, 10000)),
    (CONF_PREFER_RGB_COLOR, DEFAULT_PREFER_RGB_COLOR, bool),
    (CONF_USE_XY_FOR_COLOR_TEMP, DEFAULT_USE_XY_FOR_COLOR_TEMP, bool),
    (CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS, int_between(1, 100)),
    (
        CONF_SLEEP_RGB_OR_COLOR_TEMP,
        DEFAULT_SLEEP_RGB_OR_COLOR_TEMP,
        selector.SelectSelector(  # type: ignore[arg-type]
            selector.SelectSelectorConfig(
                options=["color_temp", "rgb_color"],
                multiple=False,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    ),
    (CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP, int_between(1000, 10000)),
    (
        CONF_SLEEP_RGB_COLOR,
        DEFAULT_SLEEP_RGB_COLOR,
        selector.ColorRGBSelector(selector.ColorRGBSelectorConfig()),  # type: ignore[arg-type]
    ),
    (CONF_SLEEP_TRANSITION, DEFAULT_SLEEP_TRANSITION, VALID_TRANSITION),
    (CONF_ADAPT_UNTIL_SLEEP, DEFAULT_ADAPT_UNTIL_SLEEP, bool),
    (
        CONF_INTENSITY_FLOOR,
        DEFAULT_INTENSITY_FLOOR,
        selector.SelectSelector(  # type: ignore[arg-type]
            selector.SelectSelectorConfig(
                options=["sleep", "minimum"],
                multiple=False,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    ),
    (CONF_SUNRISE_TIME, NONE_STR, str),
    (CONF_MIN_SUNRISE_TIME, NONE_STR, str),
    (CONF_MAX_SUNRISE_TIME, NONE_STR, str),
    (CONF_SUNRISE_OFFSET, DEFAULT_SUNRISE_OFFSET, int),
    (CONF_SUNSET_TIME, NONE_STR, str),
    (CONF_MIN_SUNSET_TIME, NONE_STR, str),
    (CONF_MAX_SUNSET_TIME, NONE_STR, str),
    (CONF_SUNSET_OFFSET, DEFAULT_SUNSET_OFFSET, int),
    (
        CONF_BRIGHTNESS_MODE,
        DEFAULT_BRIGHTNESS_MODE,
        selector.SelectSelector(  # type: ignore[arg-type]
            selector.SelectSelectorConfig(
                options=["default", "linear", "tanh"],
                multiple=False,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    ),
    (CONF_BRIGHTNESS_MODE_TIME_DARK, DEFAULT_BRIGHTNESS_MODE_TIME_DARK, int),
    (CONF_BRIGHTNESS_MODE_TIME_LIGHT, DEFAULT_BRIGHTNESS_MODE_TIME_LIGHT, int),
    (
        CONF_COLOR_TEMP_MODE,
        DEFAULT_COLOR_TEMP_MODE,
        selector.SelectSelector(  # type: ignore[arg-type]
            selector.SelectSelectorConfig(
                options=["default", "linear", "tanh"],
                multiple=False,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    ),
    (CONF_COLOR_TEMP_MODE_TIME_DARK, DEFAULT_COLOR_TEMP_MODE_TIME_DARK, int),
    (CONF_COLOR_TEMP_MODE_TIME_LIGHT, DEFAULT_COLOR_TEMP_MODE_TIME_LIGHT, int),
    (CONF_TAKE_OVER_CONTROL, DEFAULT_TAKE_OVER_CONTROL, bool),
    (
        CONF_TAKE_OVER_CONTROL_MODE,
        DEFAULT_TAKE_OVER_CONTROL_MODE,
        selector.SelectSelector(  # type: ignore[arg-type]
            selector.SelectSelectorConfig(
                options=[
                    TakeOverControlMode.PAUSE_ALL.value,
                    TakeOverControlMode.PAUSE_CHANGED.value,
                ],
                multiple=False,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    ),
    (CONF_DETECT_NON_HA_CHANGES, DEFAULT_DETECT_NON_HA_CHANGES, bool),
    (CONF_DETECT_COLOR_MODE_CHANGES, DEFAULT_DETECT_COLOR_MODE_CHANGES, bool),
    (
        CONF_AUTORESET_CONTROL,
        DEFAULT_AUTORESET_CONTROL,
        int_between(0, 365 * 24 * 60 * 60),  # 1 year max
    ),
    (CONF_ONLY_ONCE, DEFAULT_ONLY_ONCE, bool),
    (CONF_ADAPT_ONLY_ON_BARE_TURN_ON, DEFAULT_ADAPT_ONLY_ON_BARE_TURN_ON, bool),
    (
        CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
        DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
        bool,
    ),
    (
        CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
        DEFAULT_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
        bool,
    ),
    (CONF_SEPARATE_TURN_ON_COMMANDS, DEFAULT_SEPARATE_TURN_ON_COMMANDS, bool),
    (CONF_SEND_SPLIT_DELAY, DEFAULT_SEND_SPLIT_DELAY, int_between(0, 10000)),
    (CONF_ADAPT_DELAY, DEFAULT_ADAPT_DELAY, cv.positive_float),
    (
        CONF_SKIP_REDUNDANT_COMMANDS,
        DEFAULT_SKIP_REDUNDANT_COMMANDS,
        bool,
    ),
    (CONF_INTERCEPT, DEFAULT_INTERCEPT, bool),
    (CONF_MULTI_LIGHT_INTERCEPT, DEFAULT_MULTI_LIGHT_INTERCEPT, bool),
    (CONF_INCLUDE_CONFIG_IN_ATTRIBUTES, DEFAULT_INCLUDE_CONFIG_IN_ATTRIBUTES, bool),
    (CONF_EXPAND_LIGHT_GROUPS, DEFAULT_EXPAND_LIGHT_GROUPS, bool),
]


# The documented profile options that can be modified after setup.
CHANGEABLE_SETTINGS_VALIDATORS = {
    key: validator
    for key, _, validator in VALIDATION_TUPLES
    if key not in (CONF_INTERVAL, CONF_NAME, CONF_LIGHTS)
}


def timedelta_as_int(value: timedelta) -> float:
    """Convert a `datetime.timedelta` object to an integer.

    This integer can be serialized to json but a timedelta cannot.
    """
    return value.total_seconds()


def validate_interval(value: Any, *, fallback_to_default: bool = False) -> timedelta:
    """Require at least one second, with a safe fallback for saved entries."""
    interval = cv.time_period(value)
    if interval >= timedelta(seconds=MIN_INTERVAL):
        return interval
    if fallback_to_default:
        return timedelta(seconds=DEFAULT_INTERVAL)
    raise vol.Invalid(INTERVAL_MIN_ERROR)


# conf_option: (validator, coerce) tuples
# these validators cannot be serialized but can be serialized when coerced by coerce.
EXTRA_VALIDATION: dict[str, tuple[Any, Any]] = {
    CONF_WEATHER_ENTITY: (VALID_WEATHER_ENTITY, str),
    CONF_DAYLIGHT_FACADES: (validate_facade_spec, str),
    **{name: (check, None) for name, check in _SLIDER_VALIDATORS.items()},
    CONF_INTERVAL: (validate_interval, timedelta_as_int),
    CONF_SUNRISE_OFFSET: (cv.time_period, timedelta_as_int),
    CONF_SUNRISE_TIME: (cv.time, str),
    CONF_MIN_SUNRISE_TIME: (cv.time, str),
    CONF_MAX_SUNRISE_TIME: (cv.time, str),
    CONF_SUNSET_OFFSET: (cv.time_period, timedelta_as_int),
    CONF_SUNSET_TIME: (cv.time, str),
    CONF_MIN_SUNSET_TIME: (cv.time, str),
    CONF_MAX_SUNSET_TIME: (cv.time, str),
    CONF_BRIGHTNESS_MODE_TIME_LIGHT: (cv.time_period, timedelta_as_int),
    CONF_BRIGHTNESS_MODE_TIME_DARK: (cv.time_period, timedelta_as_int),
    CONF_COLOR_TEMP_MODE_TIME_LIGHT: (cv.positive_time_period, timedelta_as_int),
    CONF_COLOR_TEMP_MODE_TIME_DARK: (cv.positive_time_period, timedelta_as_int),
}


def maybe_coerce(key: str, validation: Any) -> vol.All | Any:
    """Coerce the validation into a json serializable type."""
    validation, coerce = EXTRA_VALIDATION.get(key, (validation, None))
    if coerce is not None:
        return vol.All(validation, vol.Coerce(coerce))
    return validation


def replace_none_str(value: Any, replace_with: Any | None = None) -> Any:
    """Replace "None" -> replace_with."""
    return value if value != NONE_STR else replace_with


_yaml_validation_tuples = [
    (key, default, maybe_coerce(key, validation))
    for key, default, validation in VALIDATION_TUPLES
    if key != CONF_INTERVAL
] + [
    (CONF_NAME, DEFAULT_NAME, cv.string),
    # The YAML validator checks the minimum separately, once the name is known.
    (CONF_INTERVAL, DEFAULT_INTERVAL, vol.All(cv.time_period, timedelta_as_int)),
]

_DOMAIN_SCHEMA = vol.Schema(
    {
        vol.Optional(key, default=replace_none_str(default, vol.UNDEFINED)): validation
        for key, default, validation in _yaml_validation_tuples
    },
)


def apply_service_schema() -> vol.Schema:
    """Return the schema for the apply service."""
    return vol.Schema(
        {
            vol.Optional(CONF_ENTITY_ID): cv.entity_ids,  # type: ignore[arg-type]
            vol.Optional(CONF_LIGHTS, default=[]): cv.entity_ids,  # type: ignore[arg-type]
            vol.Optional(CONF_TRANSITION): VALID_TRANSITION,
            vol.Optional(ATTR_ADAPT_BRIGHTNESS, default=True): cv.boolean,
            vol.Optional(ATTR_ADAPT_COLOR, default=True): cv.boolean,
            vol.Optional(CONF_PREFER_RGB_COLOR, default=False): cv.boolean,
            vol.Optional(CONF_TURN_ON_LIGHTS, default=False): cv.boolean,
        },
    )


def change_switch_settings_schema() -> dict[vol.Marker, Any]:
    """Return the schema for the change_switch_settings service."""
    args: dict[vol.Marker, Any] = {
        vol.Optional(CONF_USE_DEFAULTS, default="current"): cv.string,
    }
    args.update(
        (vol.Optional(key), validator)
        for key, validator in CHANGEABLE_SETTINGS_VALIDATORS.items()
    )
    return args


# Require a scalar ID before adapting it to the shared service resolver's list input.
GET_CONFIGURATION_SCHEMA = vol.Schema(
    {vol.Required(CONF_ENTITY_ID): vol.All(cv.entity_id, cv.ensure_list)},
)


SET_MANUAL_CONTROL_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_ENTITY_ID): cv.entity_ids,  # type: ignore[arg-type]
        vol.Optional(CONF_LIGHTS, default=[]): cv.entity_ids,  # type: ignore[arg-type]
        vol.Optional(CONF_MANUAL_CONTROL, default=True): vol.Any(
            cv.boolean,
            vol.In(["brightness", "color"]),
        ),
    },
)
