"""Exercise the window daylight model through the Adaptive Lighting profile."""

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from homeassistant.core import State, callback
from homeassistant.helpers.restore_state import RestoredExtraData

from .test_intensity import make_settings
from .test_switch import setup_switch

WEATHER = "weather.local"
CONFIG = {
    "weather_entity": WEATHER,
    "daylight_mode": "windows",
    "daylight_facades": "90:0.95:85,180:0.95:95,270:1.2:85",
    "daylight_calibration": -0.15,
    "max_brightness": 90,
}
MIDDAY = datetime(2025, 6, 21, 12, tzinfo=UTC)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
def test_windows_corrects_only_day_endpoint(mode):
    """The full AL curve uses the rounded day endpoint before intensity or sleep."""
    base = make_settings(max_brightness=90, brightness_mode=mode, intensity=70)
    profile = replace(base, daylight_endpoint_factor=lambda: 0.81)
    expected = replace(base, max_brightness=73)
    for hour in (0, 4, 5, 10, 16, 20, 23):
        dt = MIDDAY.replace(hour=hour)
        for sleep in (True, False):
            assert profile.brightness_and_color(
                dt,
                sleep,
            ) == expected.brightness_and_color(dt, sleep)
    # A profile's endpoints are also its limits for this optional compensation.
    assert replace(profile, min_brightness=85).brightness_pct(
        MIDDAY,
        False,
    ) == pytest.approx(85)
    assert replace(profile, min_brightness=90).brightness_pct(MIDDAY, False) == 90


def current_factors(hass, switch):
    """Read the published pair, as a template consumer would."""
    attrs = hass.states.get(switch.entity_id).attributes
    return attrs["daylight_raw_factor"], attrs["daylight_factor"]


async def test_empty_profile_observes_sun_weather_and_only_publishes(hass):
    """An empty compute-only profile observes orientation, weather and sensor outages."""
    _, switch = await setup_switch(hass, {**CONFIG, "daylight_apply_to_profile": False})
    assert current_factors(hass, switch) == (None, 0.85)
    assert (
        switch._sun_light_settings.brightness_pct(MIDDAY.replace(hour=19), False) == 90
    )
    calls = []

    @callback
    def record(event):
        calls.append(event.data["domain"])

    remove = hass.bus.async_listen("call_service", record)
    try:
        hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
        hass.states.async_set(
            "sun.sun",
            "above_horizon",
            {"azimuth": 270, "elevation": 0},
        )
        await hass.async_block_till_done()
        assert current_factors(hass, switch) == (0.749, 0.749)

        hass.states.async_set(WEATHER, "cloudy", {"cloud_coverage": 100})
        await hass.async_block_till_done()
        assert current_factors(hass, switch) == (0.910, 0.797)

        # A wind-only change and repeated AL evaluations must not advance the filter.
        hass.states.async_set(
            WEATHER,
            "cloudy",
            {"cloud_coverage": 100, "wind_speed": 8},
        )
        await hass.async_block_till_done()
        for _ in range(4):
            assert (
                switch._sun_light_settings.brightness_pct(
                    MIDDAY.replace(hour=19),
                    False,
                )
                == 90
            )
        assert current_factors(hass, switch) == (0.910, 0.797)

        # With the profile off, solar updates still track the next turn-on reference.
        await switch.async_turn_off()
        calls.clear()
        hass.states.async_set(
            "sun.sun",
            "below_horizon",
            {"azimuth": 0, "elevation": -5},
        )
        await hass.async_block_till_done()
        assert current_factors(hass, switch) == (0.955, 0.844)

        hass.states.async_set(WEATHER, "unavailable")
        hass.states.async_remove("sun.sun")
        await hass.async_block_till_done()
        assert current_factors(hass, switch) == (0.955, 0.844)
        assert not calls
    finally:
        remove()


@pytest.mark.parametrize("compatible", [False, True])
async def test_window_restore_is_scoped_to_configuration(hass, compatible):
    """Only a compatible source and filter restore while observations are unavailable."""
    _, first = await setup_switch(hass, CONFIG)
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 0})
    await hass.async_block_till_done()
    saved = first.extra_restore_state_data
    assert saved.as_dict()["raw"] == 0.749
    # This is the on-disk signature used before per-signal sliders existed.
    assert saved.as_dict()["window_settings"] == {
        "weather_entity": WEATHER,
        "daylight_facades": CONFIG["daylight_facades"],
        "daylight_calibration": -0.15,
        "daylight_response_up": 30,
        "daylight_response_down": 14,
        "daylight_min_factor": 0.7,
        "daylight_max_factor": 1.0,
    }
    hass.states.async_set(WEATHER, "unavailable")
    await hass.async_block_till_done()
    with (
        patch(
            "homeassistant.helpers.restore_state.RestoreEntity.async_get_last_extra_data",
            return_value=RestoredExtraData(saved.as_dict()),
        ),
        patch(
            "homeassistant.helpers.restore_state.RestoreEntity.async_get_last_state",
            return_value=State("switch.restored", "off"),
        ),
    ):
        _, restored = await setup_switch(
            hass,
            {
                **CONFIG,
                "name": "restored",
                "daylight_calibration": -0.15 if compatible else -0.10,
                "daylight_sun_weight": 0.0,
                "daylight_weather_curve": "linear",
            },
        )
    assert not restored.is_on
    assert current_factors(hass, restored) == (
        (0.749, 0.749) if compatible else (None, 0.85)
    )
    assert restored._sun_light_settings.brightness_pct(
        MIDDAY.replace(hour=19),
        False,
    ) == (67 if compatible else 76)


async def test_tuning_windows_keeps_previous_filtered_value(hass):
    """Moving calibration uses the up/down response and never discards live history."""
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 0})
    _, switch = await setup_switch(hass, CONFIG)
    assert current_factors(hass, switch) == (0.749, 0.749)

    async def configure(**options):
        await hass.services.async_call(
            "adaptive_lighting",
            "change_switch_settings",
            {"entity_id": switch.entity_id, **options},
            blocking=True,
        )

    listener = switch._remove_weather_listener
    await configure(daylight_calibration=-0.05)
    assert current_factors(hass, switch) == (0.849, 0.779)
    await configure(max_brightness=80)
    assert current_factors(hass, switch) == (0.849, 0.779)
    assert listener is switch._remove_weather_listener
    hass.states.async_set(WEATHER, "unavailable")
    await hass.async_block_till_done()
    await switch.async_turn_off()
    await configure(daylight_min_factor=0.8)
    assert current_factors(hass, switch)[1] == 0.8


async def test_adjusting_gui_options_retains_filter_across_reload(hass):
    """A GUI options save takes one filter step and disconnects the prior profile."""
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 0})
    entry, original = await setup_switch(hass, CONFIG)
    hass.config_entries.async_update_entry(
        entry,
        options={"daylight_calibration": -0.05},
    )
    await hass.async_block_till_done()
    replacement = hass.data["adaptive_lighting"][entry.entry_id]["switch"]
    assert replacement is not original
    assert original._remove_weather_listener is None
    assert current_factors(hass, replacement) == (0.849, 0.779)
    # Saving the same profile a second time must not advance the response again.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert current_factors(hass, replacement) == (0.849, 0.779)
    hass.config_entries.async_update_entry(
        entry,
        options={"weather_entity": "weather.new"},
    )
    await hass.async_block_till_done()
    assert current_factors(hass, replacement) == (None, 0.85)


async def test_service_adds_window_and_retains_it_on_partial_update(hass):
    """A zero slider adds a normal window to a profile with no window list."""
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 0})
    _, switch = await setup_switch(hass, {**CONFIG, "daylight_facades": ""})

    async def configure(**settings):
        await hass.services.async_call(
            "adaptive_lighting",
            "change_switch_settings",
            {"entity_id": switch.entity_id, **settings},
            blocking=True,
        )

    assert current_factors(hass, switch) == (0.794, 0.794)
    await configure(daylight_window_west=0)
    assert current_factors(hass, switch) == (0.758, 0.794)
    await configure(daylight_cloud_weight=-1)
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    assert current_factors(hass, switch) == (0.758, 0.794)
    assert (
        switch.extra_restore_state_data.as_dict()["window_settings"][
            "daylight_window_west"
        ]
        == 0
    )
    await configure(daylight_window_west=-1)
    assert current_factors(hass, switch) == (0.794, 0.794)
    await configure(use_defaults="configuration")
    assert current_factors(hass, switch) == (0.85, 0.811)


@pytest.mark.parametrize(
    ("condition", "setting", "value", "demand_increases"),
    [
        ("sunny", "daylight_sun_weight", -1, True),
        ("sunny", "daylight_cloud_weight", 1, True),
        ("fog", "daylight_fog_weight", -1, False),
        ("rainy", "daylight_precipitation_weight", -1, False),
        ("sunny", "daylight_weather_curve", "logarithmic", True),
        ("sunny", "daylight_weather_curve", "tanh", False),
    ],
)
async def test_signal_sliders_change_profile_demand(
    hass,
    condition,
    setting,
    value,
    demand_increases,
):
    """The chosen input shapes the published lighting demand through the HA action."""
    hass.states.async_set(WEATHER, condition, {"cloud_coverage": 25})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 30})
    _, switch = await setup_switch(
        hass,
        {**CONFIG, "daylight_facades": "", "daylight_min_factor": 0},
    )
    previous, _ = current_factors(hass, switch)
    await hass.services.async_call(
        "adaptive_lighting",
        "change_switch_settings",
        {"entity_id": switch.entity_id, setting: value},
        blocking=True,
    )
    actual, _ = current_factors(hass, switch)
    assert actual != previous
    assert (actual > previous) == demand_increases


async def test_cold_restore_waits_for_valid_startup_sample(hass):
    """An offline startup spends its single filter tick on a real observation."""
    hass.states.async_set(WEATHER, "sunny", {"cloud_coverage": 0})
    hass.states.async_set("sun.sun", "above_horizon", {"azimuth": 270, "elevation": 0})
    _, original = await setup_switch(hass, CONFIG)
    hass.states.async_set(WEATHER, "cloudy", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    saved = RestoredExtraData(original.extra_restore_state_data.as_dict())
    hass.states.async_set(WEATHER, "unavailable")
    await hass.async_block_till_done()
    with patch(
        "homeassistant.helpers.restore_state.RestoreEntity.async_get_last_extra_data",
        return_value=saved,
    ):
        _, restored = await setup_switch(hass, {**CONFIG, "name": "restored"})
    assert current_factors(hass, restored) == (0.910, 0.797)
    hass.states.async_set(WEATHER, "cloudy", {"cloud_coverage": 100})
    await hass.async_block_till_done()
    assert current_factors(hass, restored) == (0.910, 0.831)
    hass.states.async_set(WEATHER, "cloudy", {"cloud_coverage": 100, "wind_speed": 4})
    await hass.async_block_till_done()
    assert current_factors(hass, restored) == (0.910, 0.831)
