"""Update strings.json and en.json from const.py."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import yaml

sys.path.append(str(Path(__file__).parent.parent))

from custom_components.adaptive_lighting import const

folder = Path("custom_components") / "adaptive_lighting"
strings_fname = folder / "strings.json"
en_fname = folder / "translations" / "en.json"
translation_fnames = (folder / "translations").glob("*.json")
with strings_fname.open() as f:
    strings = json.load(f)


def _group_options(step):
    """Move translated fields into the same sections as the live options form."""
    old = step.get("sections", {})
    sections = {}
    for section in const.OPTION_SECTIONS:
        if section in old:
            sections[section] = {
                key: value
                for key, value in old[section].items()
                if key not in ("data", "data_description")
            }

    for key in ("data", "data_description"):
        values = {k: v for group in old.values() for k, v in group.get(key, {}).items()}
        values.update(step.get(key, {}))
        step[key] = {
            k: values[k]
            for k, _, _ in const.VALIDATION_TUPLES
            if k in const.BASIC_OPTIONS and k in values
        }
        for section, names in const.OPTION_SECTIONS.items():
            fields = {name: values[name] for name in names if name in values}
            if fields or section in sections:
                sections.setdefault(section, {})[key] = fields
    step["sections"] = sections


# Set "options"
data_description = {k: const.DOCS[k] for k, _, _ in const.VALIDATION_TUPLES}
data_description[const.CONF_AMBIENT_PRESET] = (
    "Saving a different preset loads Virtual daylight settings and replaces the weights. "
    "Your changes on this form and later adjustments take precedence. "
    "Custom keeps the current settings."
)
field_labels = {
    const.CONF_PREFER_RGB_COLOR: "Prefer RGB color",
    const.CONF_USE_XY_FOR_COLOR_TEMP: "Use XY for color temperature",
    const.CONF_SLEEP_RGB_COLOR: "Sleep RGB color",
    const.CONF_SLEEP_RGB_OR_COLOR_TEMP: "Sleep color mode",
    const.CONF_DETECT_NON_HA_CHANGES: "Detect changes outside Home Assistant",
    const.CONF_AUTORESET_CONTROL: "Reset manual control after (seconds)",
    const.CONF_COLOR_TEMP_MODE: "Color temperature curve",
    const.CONF_COLOR_TEMP_MODE_TIME_DARK: "Color temperature transition at night (seconds)",
    const.CONF_COLOR_TEMP_MODE_TIME_LIGHT: "Color temperature transition by day (seconds)",
    const.CONF_BRIGHTNESS_MODE_TIME_DARK: "Brightness transition at night (seconds)",
    const.CONF_BRIGHTNESS_MODE_TIME_LIGHT: "Brightness transition by day (seconds)",
    const.CONF_AMBIENT_PRESET: "Daylight preset",
    const.CONF_ENTITY_ID: "Adaptive Lighting switch",
    const.CONF_USE_DEFAULTS: "Base settings",
    const.CONF_LIGHTS: "Lights",
    const.CONF_INTERVAL: "Update interval (seconds)",
    const.CONF_TRANSITION: "Transition time (seconds)",
    const.CONF_MIN_BRIGHTNESS: "Minimum brightness (%)",
    const.CONF_MAX_BRIGHTNESS: "Maximum brightness (%)",
    const.CONF_MIN_COLOR_TEMP: "Minimum color temperature (K)",
    const.CONF_MAX_COLOR_TEMP: "Maximum color temperature (K)",
    const.CONF_SLEEP_BRIGHTNESS: "Sleep brightness (%)",
    const.CONF_SLEEP_COLOR_TEMP: "Sleep color temperature (K)",
    const.CONF_WEATHER_ENTITY: "Weather source",
    const.CONF_DAYLIGHT_REDUCTION: "Maximum daylight reduction",
    const.CONF_DAYLIGHT_MODE: "Daylight model (ALC)",
    const.CONF_DAYLIGHT_WINDOW_NORTH: "North-facing windows",
    const.CONF_DAYLIGHT_WINDOW_EAST: "East-facing windows",
    const.CONF_DAYLIGHT_WINDOW_SOUTH: "South-facing windows",
    const.CONF_DAYLIGHT_WINDOW_WEST: "West-facing windows",
    const.CONF_DAYLIGHT_SUN_WEIGHT: "Solar elevation weight",
    const.CONF_DAYLIGHT_CLOUD_WEIGHT: "Cloud cover weight",
    const.CONF_DAYLIGHT_FOG_WEIGHT: "Fog weight",
    const.CONF_DAYLIGHT_PRECIPITATION_WEIGHT: "Precipitation weight",
    const.CONF_DAYLIGHT_WEATHER_CURVE: "Cloud cover response curve",
    const.CONF_DAYLIGHT_FACADES: "Window directions",
    const.CONF_DAYLIGHT_CALIBRATION: "Lighting demand offset",
    const.CONF_DAYLIGHT_RESPONSE_UP: "Response when it gets darker",
    const.CONF_DAYLIGHT_RESPONSE_DOWN: "Response when it gets brighter",
    const.CONF_DAYLIGHT_MIN_FACTOR: "Minimum daylight factor",
    const.CONF_DAYLIGHT_MAX_FACTOR: "Maximum daylight factor",
    const.CONF_DAYLIGHT_FALLBACK_FACTOR: "Fallback daylight factor",
    const.CONF_DAYLIGHT_APPLY_TO_PROFILE: "Apply compensation to profile",
    const.CONF_AMBIENT_BASE_BRIGHTNESS: "Ambient · Base brightness",
    const.CONF_AMBIENT_RANGE: "Ambient · Maximum brightness change (percentage points)",
    const.CONF_AMBIENT_BASE_COLOR_TEMP: "Ambient · Base color temperature",
    const.CONF_AMBIENT_COLOR_RANGE: "Ambient · Maximum color temperature change",
    const.CONF_AMBIENT_LUX_REFERENCE: "Virtual · Daylight reference",
    const.CONF_AMBIENT_LUX_SMOOTHING: "Virtual · Smoothing time",
    const.CONF_AMBIENT_LUX_HYSTERESIS: "Virtual · Hysteresis",
}
ambient_labels = {
    "sun": "Sunlight",
    "cloud": "Cloud cover",
    "fog": "Fog",
    "precipitation": "Precipitation",
    "north": "North-facing windows",
    "east": "East-facing windows",
    "south": "South-facing windows",
    "west": "West-facing windows",
    "twilight": "Evening twilight",
    "morning": "Morning",
    "midday": "Midday",
    "evening": "Evening",
    "lux": "Estimated daylight",
    "uv": "UV index",
    "elevation": "Solar elevation",
    "sunrise": "Sunrise",
    "sunset": "Sunset",
}
for channel, weight_keys in (
    ("Brightness", const.AMBIENT_WEIGHT_KEYS),
    ("Color temperature", const.AMBIENT_COLOR_WEIGHT_KEYS),
):
    for signal, key in weight_keys.items():
        model = "Virtual" if signal == "lux" else "Ambient"
        field_labels[key] = f"{model} · {channel} · {ambient_labels[signal]}"


def _label(key):
    """Show readable labels in the options form and action editor."""
    return field_labels.get(key, key.replace("_", " ").capitalize())


options_step = strings["options"]["step"]["init"]
options_step["data"] = {key: _label(key) for key in data_description}
options_step["data_description"] = data_description
_group_options(options_step)

# Set "services"
services_filename = Path("custom_components") / "adaptive_lighting" / "services.yaml"
with open(services_filename) as f:  # noqa: PTH123
    services = yaml.safe_load(f)
services_json = strings["services"]
for service_name in (
    const.SERVICE_APPLY,
    const.SERVICE_SET_MANUAL_CONTROL,
    const.SERVICE_CHANGE_SWITCH_SETTINGS,
):
    dct = services[service_name]
    services_json[service_name] = {
        "name": _label(service_name),
        "description": dct["description"],
        "fields": {},
    }
    for field_name, field in dct["fields"].items():
        services_json[service_name]["fields"][field_name] = {
            "description": field["description"],
            "name": _label(field_name),
        }

# Write changes to strings.json
with strings_fname.open("w") as f:
    json.dump(strings, f, indent=2, ensure_ascii=False)
    f.write("\n")

# Sync changes from strings.json to en.json
with en_fname.open() as f:
    en = json.load(f)

en["config"]["step"]["user"] = strings["config"]["step"]["user"]
en["options"]["step"]["init"] = deepcopy(options_step)
en["services"] = services_json
en["entity"] = strings["entity"]
en["selector"] = strings["selector"]
en["options"]["error"] = strings["options"]["error"]

with en_fname.open("w") as f:
    json.dump(en, f, indent=2, ensure_ascii=False)
    f.write("\n")

# Keep translated labels and descriptions when the options form is rearranged.
for translation_fname in translation_fnames:
    if translation_fname == en_fname:
        continue
    with translation_fname.open() as f:
        translation = json.load(f)
    if "options" not in translation:
        continue
    _group_options(translation["options"]["step"]["init"])
    with translation_fname.open("w") as f:
        json.dump(translation, f, indent=2, ensure_ascii=False)
        f.write("\n")
