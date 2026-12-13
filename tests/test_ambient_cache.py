"""Verify per-profile reuse without losing fresh signals or explanations."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.adaptive_lighting import switch as switch_module
from homeassistant.components.adaptive_lighting.ambient import (
    AmbientWeights,
    ambient_adjustment,
)
from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .test_ambient_profile import CONFIG, WEATHER, set_sun
from .test_switch import setup_switch


def _count_calculations():
    return patch.object(switch_module, "ambient_adjustment", wraps=ambient_adjustment)


async def test_repeated_channels_cache_only_the_last_result(hass):
    """Forty endpoint requests need two calculations and forty freshness checks."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "partlycloudy", {"cloud_coverage": 50})
    _, switch = await setup_switch(
        hass,
        {**CONFIG, "ambient_base_color_temp": 4000, "ambient_color_west_weight": -1},
    )
    switch._ambient_cache.clear()
    with (
        _count_calculations() as calc,
        patch.object(switch, "_ambient_inputs", wraps=switch._ambient_inputs) as inputs,
    ):
        for _ in range(20):
            assert switch._ambient_brightness() == 95
            assert switch._ambient_color_temp() == 3750
        assert calc.call_count == 2
        assert inputs.call_count == 40
        details = {"old": 0}
        for _ in range(2):
            weights = switch._ambient_weights.brightness
            assert switch._ambient_adjustment(weights, 20, details=details) == 5
            assert details == {"sun": 5}
            details.clear()
        assert calc.call_count == 4
        assert switch._ambient_brightness() == 95
        assert calc.call_count == 4
        inputs.return_value = (30, 270, False, None)
        assert switch._ambient_brightness() == 90
        assert switch._ambient_color_temp() == 4000
        assert calc.call_count == 6
    assert len(switch._ambient_cache) == 2


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("elevation", 8),
        ("azimuth", 190),
        ("rising", False),
        ("condition", "rainy"),
        ("cloud", 75),
        ("uv_index", 3),
        ("cloud", True),
        ("uv_index", True),
        ("cloud", []),
        ("uv_index", {}),
        ("span", 24),
        ("curve", "tanh"),
        ("light_factor", 0.9),
        ("weights", AmbientWeights(sun=0.25)),
    ],
)
async def test_input_change_refreshes_exact_adjustment(hass, key, value):
    """Include invalid observations and booleans that compare equal to 1."""
    _, switch = await setup_switch(hass, CONFIG)
    data = {
        "weights": AmbientWeights(
            sunrise=0.3,
            west=0.1,
            cloud=-0.2,
            uv=0.5,
            lux=0.2,
        ),
        "span": 20,
        "curve": "linear",
        "elevation": 9,
        "azimuth": 270,
        "rising": True,
        "condition": "partlycloudy",
        "cloud": 1,
        "uv_index": 1,
        "light_factor": 0.2,
        "hour": 0,
    }
    with (
        _count_calculations() as calc,
        patch.object(switch, "_ambient_inputs") as inputs,
    ):
        for count, change in enumerate(({}, {key: value}), 1):
            data.update(change)
            switch._light_factor = data["light_factor"]
            switch._current_settings["daylight_weather_curve"] = data["curve"]
            inputs.return_value = (
                data["elevation"],
                data["azimuth"],
                data["rising"],
                State(
                    WEATHER,
                    data["condition"],
                    {
                        "cloud_coverage": data["cloud"],
                        "uv_index": data["uv_index"],
                    },
                ),
            )
            expected = ambient_adjustment(**data)
            for _ in range(2):
                result = switch._ambient_adjustment(data["weights"], data["span"])
                assert result == expected
            assert calc.call_count == count


@pytest.mark.parametrize("name", ["morning", "midday", "evening"])
async def test_clock_only_invalidates_time_dependent_channels(hass, name):
    """Use the same local hour calculation with whole-second precision."""
    _, switch = await setup_switch(
        hass,
        {**CONFIG, f"ambient_{name}_weight": 0.5, "ambient_color_cloud_weight": 1},
    )
    weights = switch._ambient_weights.brightness
    start = dt_util.now().replace(hour=10, minute=53, second=34, microsecond=0)
    switch._ambient_cache.clear()
    with (
        _count_calculations() as calc,
        patch.object(dt_util, "now") as clock,
    ):
        for elapsed, calls in [(0, 2), (0.99, 2), (1, 3), (2, 4)]:
            now = clock.return_value = start + timedelta(seconds=elapsed)
            expected = ambient_adjustment(
                None,
                None,
                None,
                "",
                None,
                now.hour + now.minute / 60 + now.second / 3600,
                weights=weights,
                span=20,
                curve="linear",
            )
            assert switch._ambient_adjustment(weights, 20) == expected
            switch._ambient_color_temp()
            assert calc.call_count == calls
    assert len(switch._ambient_cache) == 2
