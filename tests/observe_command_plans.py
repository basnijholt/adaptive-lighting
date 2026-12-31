"""Opt-in command-plan comparison; see the replay recipe in tests/README.md."""

import json
from itertools import product

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes as Axes,
)
from homeassistant.components.light import ColorMode

from .test_command_plans import setup_plan_profile, trace_plan

LIGHTS = {
    "on-off": ((ColorMode.ONOFF,), (2000, 6500)),
    "dimmer": ((ColorMode.BRIGHTNESS,), (2000, 6500)),
    "kelvin": ((ColorMode.COLOR_TEMP,), (2000, 6500)),
    "kelvin-floor": ((ColorMode.COLOR_TEMP,), (4000, 6500)),
    "kelvin-ceiling": ((ColorMode.COLOR_TEMP,), (2000, 3000)),
    "rgb": ((ColorMode.RGB,), (2000, 6500)),
    "dual": ((ColorMode.COLOR_TEMP, ColorMode.RGB), (2000, 6500)),
    "xy": ((ColorMode.XY,), (2000, 6500)),
}

REQUESTS = {
    "defaults": {},
    "brightness-only": {"adapt_color": False, "force": True},
    "color-only": {"adapt_brightness": False, "prefer_rgb_color": False},
    "neither": {"adapt_brightness": False, "adapt_color": False},
    "brightness-applied": {"already_applied": Axes.BRIGHTNESS},
    "color-applied": {"already_applied": Axes.COLOR},
    "all-applied": {"already_applied": Axes.ALL},
    "reported-day-targets": {
        "reported": {"brightness": 128, "color_temp_kelvin": 3500},
    },
    "late-day-kelvin": {"after_first": {"color_temp_kelvin": 3500}},
}

SLEEP_RGB = {"sleep_rgb_or_color_temp": "rgb_color", "sleep_rgb_color": [33, 58, 250]}
PROFILES = {
    "split": {"separate_turn_on_commands": True, "skip_redundant_commands": True},
    "combined-rgb-preferred": {"prefer_rgb_color": True},
    "sleep": SLEEP_RGB,
    "twilight": {
        **SLEEP_RGB,
        "adapt_until_sleep": True,
        "brightness_mode": "linear",
        "brightness_mode_time_light": 5,
        "brightness_mode_time_dark": 5,
        "min_brightness": 20,
        "max_brightness": 80,
    },
}


@pytest.mark.parametrize("profile", list(PROFILES))
async def test_observe_command_plans(hass, monkeypatch, profile):
    switch = await setup_plan_profile(hass, monkeypatch, **PROFILES[profile])
    if profile == "sleep":
        await switch.sleep_mode_switch.async_turn_on()
        await hass.async_block_till_done()
    elif profile == "twilight":
        await switch.async_set_intensity(50, adapt=False)  # Blend toward sleep RGB.

    cases = product(LIGHTS, (False, True), (None, 0, 2), REQUESTS)
    for light, supported, transition, request in cases:
        modes, limits = LIGHTS[light]
        plan = await trace_plan(
            switch,
            modes,
            supports_transition=supported,
            limits=limits,
            transition=transition,
            **REQUESTS[request],
        )
        case = f"{profile}/{light}/transition={supported}:{transition}/{request}"
        row = {"case": case, "plan": plan}
        print(f"\nAL_PLAN {json.dumps(row, sort_keys=True)}")  # noqa: T201
