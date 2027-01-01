"""Exercise weather compensation through the AL curve and profile lifecycle."""

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.config import CONFIG_SCHEMA
from homeassistant.components.adaptive_lighting.daylight import (
    WeatherDaylight,
    sky_transmission,
)
from homeassistant.core import callback

from .test_intensity import make_settings
from .test_switch import setup_switch

NOON = datetime(2026, 6, 21, 12, tzinfo=UTC)


def test_yaml_weather_settings():
    """A weather entity is optional; invalid sources and percentages are rejected."""

    def profile(**settings):
        return CONFIG_SCHEMA({"adaptive_lighting": [settings]})["adaptive_lighting"][0]

    assert "weather_entity" not in profile()
    assert (
        profile(weather_entity="weather.forecast", daylight_reduction=0)[
            "daylight_reduction"
        ]
        == 0
    )
    for invalid in ({"weather_entity": "light.porch"}, {"daylight_reduction": 101}):
        with pytest.raises(vol.Invalid):
            profile(**invalid)


@pytest.mark.parametrize(
    ("condition", "cloud", "expected"),
    [
        ("sunny", 0, 1.0),
        ("partlycloudy", "50", 0.6),
        ("cloudy", 100, 0.2),
        ("rainy", None, 0.35),
        ("rainy", 100, 0.2),
        ("fog", 0, 0.05),
        ("pouring", 30, 0.1),
        ("clear-night", None, 0),
        ("cloudy", "invalid", 0.2),
        ("partlycloudy", float("nan"), 0.6),
        ("partlycloudy", True, 0.6),
        ("windy", 51, 0.592),
        ("exceptional", -1, None),
        ("unavailable", 0, None),
        ("unknown", 80, None),
    ],
)
def test_weather_conditions(condition, cloud, expected):
    """Use valid coverage, fall back to conditions and apply a single weather cap."""
    result = sky_transmission(condition, cloud)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_weather_timing():
    """Cloud changes interpolate and an outage holds before fading to ordinary AL."""
    signal = WeatherDaylight()
    assert signal.value(NOON) == 0
    signal.update(1.0, NOON)
    signal.update(0.2, NOON)
    later = NOON + timedelta(minutes=5)
    assert signal.value(later) == pytest.approx(0.6)
    signal.update(0.2, later)  # A temperature-only report does not restart the ramp.
    assert signal.value(NOON + timedelta(minutes=10)) == pytest.approx(0.2)
    signal.update(None, later)
    assert signal.value(later + timedelta(minutes=15)) == pytest.approx(0.6)
    signal.update(None, later + timedelta(minutes=16))
    assert signal.value(later + timedelta(minutes=20)) == pytest.approx(0.3)
    assert signal.value(later + timedelta(minutes=25)) == 0
    signal.update(1.0, later + timedelta(minutes=26))
    assert signal.value(later + timedelta(minutes=31)) == pytest.approx(0.5)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
def test_weather_curve_and_intensity(mode):
    """Compensation precedes intensity and preserves all color outputs."""
    base = make_settings(max_brightness=90, brightness_mode=mode)
    weather = replace(base, daylight_factor=lambda: 1.0, daylight_reduction=30)
    plain = base.brightness_and_color(NOON, False)
    actual = weather.brightness_and_color(NOON, False)
    assert actual == {**plain, "brightness_pct": pytest.approx(63)}
    assert (
        replace(weather, daylight_reduction=0).brightness_and_color(NOON, False)
        == plain
    )
    assert replace(weather, min_brightness=75).brightness_pct(NOON, False) == 75
    assert weather.brightness_and_color(NOON, True) == base.brightness_and_color(
        NOON,
        True,
    )
    intensity = replace(weather, intensity=50, intensity_floor="minimum")
    assert intensity.brightness_and_color(NOON, False)[
        "brightness_pct"
    ] == pytest.approx((63 + base.min_brightness) / 2)


def test_real_horizon_and_season():
    """Low winter sun reduces the effect even with a virtual daytime schedule."""
    base = make_settings(
        max_brightness=90,
        sunrise_time=time(0, 1),
        sunset_time=time(23, 59),
    )
    weather = replace(base, daylight_factor=lambda: 1.0, daylight_reduction=30)
    winter = NOON.replace(month=12)
    assert 63 < weather.brightness_pct(winter, False) < 90
    night = winter.replace(hour=21)
    assert (
        weather.brightness_pct(night, False) == base.brightness_pct(night, False) == 90
    )


async def test_profile_source_lifecycle(hass):
    """Weather events only update the estimate, including a change of entity or unload."""
    first, second = "weather.test_one", "weather.test_two"
    hass.states.async_set(first, "sunny", {"cloud_coverage": 0})
    hass.states.async_set(second, "fog")
    with patch("astral.sun.elevation", return_value=60):
        entry, switch = await setup_switch(
            hass,
            {
                "weather_entity": first,
                "max_brightness": 90,
                "sunrise_time": "00:01",
                "sunset_time": "23:59",
            },
        )
        calls = []

        @callback
        def record(event):
            calls.append(event.data["domain"])

        remove = hass.bus.async_listen("call_service", record)
        try:
            assert switch._sun_light_settings.brightness_pct(
                NOON,
                False,
            ) == pytest.approx(63)
            hass.states.async_set(first, "sunny", {"cloud_coverage": 100})
            await hass.async_block_till_done()
            assert switch._weather.value(
                datetime.now(UTC) + timedelta(minutes=11),
            ) == pytest.approx(0.2)
            hass.states.async_set(first, "rainy")
            await hass.async_block_till_done()
            assert switch._weather.value(
                datetime.now(UTC) + timedelta(minutes=11),
            ) == pytest.approx(0.35)
            assert calls == []
            await hass.services.async_call(
                "adaptive_lighting",
                "change_switch_settings",
                {"entity_id": switch.entity_id, "weather_entity": second},
                blocking=True,
            )
            assert switch._sun_light_settings.brightness_pct(
                NOON,
                False,
            ) == pytest.approx(88.65)
            hass.states.async_remove(first)
            await hass.async_block_till_done()
            assert switch._weather.value(
                datetime.now(UTC) + timedelta(hours=1),
            ) == pytest.approx(0.05)
            assert await hass.config_entries.async_unload(entry.entry_id)
            assert switch._remove_weather_listener is None
        finally:
            remove()
