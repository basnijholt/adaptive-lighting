"""Exercise the read-only simulation service on configured AL profiles."""

from copy import deepcopy
from datetime import datetime

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.const import DOMAIN
from homeassistant.core import Context, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from .test_switch import setup_lights, setup_switch

WEATHER = "weather.local"
SUMMER = "2026-06-21"
VIRTUAL = {
    "daylight_mode": "virtual",
    "ambient_base_brightness": 70,
    "ambient_lux_weight": 1,
    "ambient_base_color_temp": 3000,
    "ambient_color_fog_weight": 1,
}


@pytest.fixture(autouse=True)
async def local_time_zone(hass):
    """Use known solar geometry and a local clock with daylight saving."""
    await hass.config.async_update(
        time_zone="Europe/Berlin",
        latitude=50.0,
        longitude=10.0,
    )


async def simulate(hass, switch, *, context=None, **data):
    """Invoke the real service via Home Assistant's schema and response handling."""
    assert hass.services.supports_response(DOMAIN, "simulate") is SupportsResponse.ONLY
    return await hass.services.async_call(
        DOMAIN,
        "simulate",
        {"entity_id": switch.entity_id, **data},
        blocking=True,
        return_response=True,
        context=context,
    )


async def test_read_only_preview(hass):
    """A virtual preview may exceed fixed AL limits, without touching live state."""
    lights = await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {
            **VIRTUAL,
            "lights": [lights[0].entity_id],
            "daylight_apply_to_profile": False,
            "min_brightness": 50,
            "max_brightness": 50,
            "min_color_temp": 2700,
            "max_color_temp": 2700,
        },
    )
    config = deepcopy(switch._current_settings)
    live = vars(switch._virtual).copy()
    state = hass.states.get(switch.entity_id)
    calls = []

    @callback
    def record(event):
        calls.append((event.data["domain"], event.data["service"]))

    remove = hass.bus.async_listen("call_service", record)
    try:
        result = await simulate(
            hass,
            switch,
            date=SUMMER,
            weather="fog",
            compare_preset="weather",
        )
        await hass.async_block_till_done()
    finally:
        remove()
    assert calls == [(DOMAIN, "simulate")]
    assert switch._current_settings == config
    assert vars(switch._virtual) == live
    assert hass.states.get(switch.entity_id) is state
    noon = result["samples"][13]
    assert noon["profile"]["day_brightness_pct"] == 90
    assert noon["profile"]["day_color_temp_kelvin"] == 3500
    assert noon["comparison"]["day_brightness_pct"] == 100
    assert noon["comparison"]["day_color_temp_kelvin"] == 3000
    for key in ("profile", "comparison"):
        assert noon[key]["brightness_pct"] == 50
        assert noon[key]["color_temp_kelvin"] == 2700


async def test_compare_calibration_and_weather(hass):
    """Use the same outdoor lux but a different room exposure and reference."""
    _, switch = await setup_switch(hass, VIRTUAL)
    result = await simulate(
        hass,
        switch,
        date=SUMMER,
        ambient_lux_reference=150000,
        daylight_facades="0:1:90",
    )
    assert result["date"] == SUMMER
    assert result["step_minutes"] == 60
    assert result["weather"] == "clear"
    assert len(result["samples"]) == 24
    noon = result["samples"][13]
    assert noon["time"] == SUMMER + "T13:00:00+02:00"
    assert 62 < noon["elevation"] < 64
    assert 160 < noon["azimuth"] < 185
    assert noon["rising"] is True
    assert result["samples"][14]["rising"] is False
    original, altered = noon["profile"], noon["comparison"]
    clear = original["estimated_lux"]
    assert clear > 85000
    assert clear == altered["estimated_lux"]
    assert original["light_factor"] == 1
    assert 0.1 < altered["light_factor"] < 0.15
    assert original["brightness_pct"] == 90
    assert altered["brightness_pct"] == altered["day_brightness_pct"] < 75
    previous = clear
    for weather in ("overcast", "rain", "fog"):
        response = await simulate(hass, switch, date=SUMMER, weather=weather)
        sample = response["samples"][13]
        assert "comparison" not in sample
        assert 0 < sample["profile"]["estimated_lux"] < previous
        previous = sample["profile"]["estimated_lux"]


async def test_simulation_resolution_does_not_change_filter(hass):
    """The output step must not alter the smoothing or hysteresis history."""
    _, switch = await setup_switch(
        hass,
        {**VIRTUAL, "ambient_lux_smoothing": 300, "ambient_lux_hysteresis": 2},
    )
    fine = await simulate(hass, switch, date=SUMMER, step_minutes="15")
    coarse = await simulate(hass, switch, date=SUMMER, step_minutes=120)
    assert len(fine["samples"]) == 96
    assert fine["samples"][::8] == coarse["samples"]


async def test_windows_and_simple_profiles(hass):
    """Simulated reports also exercise the two original weather modes."""
    _, simple = await setup_switch(hass, {"weather_entity": WEATHER})
    _, windows = await setup_switch(
        hass,
        {
            "name": "Windows",
            "daylight_mode": "windows",
            "weather_entity": WEATHER,
            "daylight_facades": "180:1:90",
        },
    )
    previous = vars(windows._window).copy()
    result = await simulate(
        hass,
        simple,
        date=SUMMER,
        compare_entity_id=windows.entity_id,
    )
    noon = result["samples"][13]
    assert noon["profile"]["brightness_pct"] == pytest.approx(70)
    assert noon["profile"]["estimated_lux"] is None
    other = noon["comparison"]
    assert 0.7 <= other["light_factor"] < 1
    assert other["brightness_pct"] == round(100 * other["light_factor"])
    assert vars(windows._window) == previous


async def test_use_current_rgb_sleep_or_preview_awake(hass):
    """When sleep is omitted, use the switch state, including its RGB color."""
    _, switch = await setup_switch(
        hass,
        {
            **VIRTUAL,
            "sleep_rgb_or_color_temp": "rgb_color",
            "sleep_rgb_color": [255, 20, 10],
        },
    )
    await switch.sleep_mode_switch.async_turn_on()
    sleeping = await simulate(hass, switch, date=SUMMER)
    assert sleeping["samples"][13]["profile"]["rgb_color"] == [255, 20, 10]
    awake = await simulate(hass, switch, date=SUMMER, sleep=False)
    assert "rgb_color" not in awake["samples"][13]["profile"]
    assert awake["samples"][13]["profile"]["brightness_pct"] == 90
    assert switch.sleep_mode_switch.is_on


async def test_compare_another_profile_with_intensity_and_sleep(hass):
    """Use the actual AL ramp and dial, and respect a per-profile sleep override."""
    _, primary = await setup_switch(hass, VIRTUAL)
    _, other = await setup_switch(
        hass,
        {
            "name": "Other",
            "brightness_mode": "linear",
            "color_temp_mode": "tanh",
            "max_brightness": 80,
            "sleep_brightness": 10,
            "sleep_color_temp": 2200,
        },
    )
    await other.async_set_intensity(50, adapt=False)
    result = await simulate(
        hass,
        primary,
        date=SUMMER,
        compare_entity_id=other.entity_id,
    )
    for sample in result["samples"]:
        expected = other._sun_light_settings.brightness_and_color(
            datetime.fromisoformat(sample["time"]),
            False,
        )
        for key in ("brightness_pct", "color_temp_kelvin"):
            assert sample["comparison"][key] == expected[key]
    noon = result["samples"][13]
    assert noon["profile"]["brightness_pct"] == 90
    assert noon["comparison"]["brightness_pct"] == 45
    sleeping = await simulate(hass, other, date=SUMMER, sleep=True)
    for sample in sleeping["samples"]:
        assert sample["profile"]["brightness_pct"] == 10
        assert sample["profile"]["color_temp_kelvin"] == 2200
    assert not other.sleep_mode_switch.is_on


@pytest.mark.parametrize(
    ("day", "offsets"),
    [("2026-03-29", []), ("2026-10-25", ["+02:00", "+01:00"])],
)
async def test_local_daylight_saving_time(hass, day, offsets):
    """The skipped or repeated hour must follow the configured timezone."""
    _, switch = await setup_switch(hass, VIRTUAL)
    result = await simulate(hass, switch, date=day)
    times = [s["time"] for s in result["samples"]]
    assert len(times) == 23 + len(offsets)
    assert [t[-6:] for t in times if t[11:13] == "02"] == offsets
    assert all(t.startswith(day) for t in times)


@pytest.mark.parametrize(
    ("latitude", "season", "day", "positive"),
    [
        (70.0, "summer", "06-21", True),
        (70.0, "winter", "12-21", False),
        (-70.0, "summer", "12-21", True),
        (-70.0, "winter", "06-21", False),
    ],
)
async def test_seasons_and_polar_days(hass, latitude, season, day, positive):
    """Season shortcuts follow the hemisphere even without sunrise or sunset."""
    await hass.config.async_update(latitude=latitude, longitude=20.0)
    _, switch = await setup_switch(hass, VIRTUAL)
    result = await simulate(hass, switch, season=season)
    assert result["date"].endswith(day)
    assert len(result["samples"]) == 24
    assert all((s["elevation"] > 0) == positive for s in result["samples"])


async def test_weather_read_permissions(hass, hass_read_only_user):
    """Counterfactual skies do not require access to provider data."""
    hass.states.async_set(WEATHER, "fog", {"cloud_coverage": 90, "uv_index": 4})
    _, switch = await setup_switch(
        hass,
        {
            **VIRTUAL,
            "daylight_mode": "ambient",
            "ambient_uv_weight": 1,
            "weather_entity": WEATHER,
        },
    )
    context = Context(user_id=hass_read_only_user.id)
    hass_read_only_user.mock_policy(
        {"entities": {"entity_ids": {switch.entity_id: True}}},
    )
    clear = await simulate(hass, switch, date=SUMMER, context=context)
    assert clear["samples"][13]["profile"]["day_brightness_pct"] == 70
    with pytest.raises(Unauthorized) as error:
        await simulate(hass, switch, weather="current", context=context)
    assert error.value.entity_id == WEATHER
    result = await simulate(hass, switch, date=SUMMER, weather="current")
    noon = result["samples"][13]["profile"]
    assert noon["day_brightness_pct"] == 80
    assert noon["day_color_temp_kelvin"] == 3500
    hass.states.async_set(WEATHER, "unavailable")
    with pytest.raises(ServiceValidationError):
        await simulate(hass, switch, weather="current")


async def test_profile_read_permissions(hass, hass_read_only_user):
    """Only readable AL main switches can be simulated or compared."""
    _, primary = await setup_switch(hass, VIRTUAL)
    _, other = await setup_switch(hass, {"name": "Restricted"})
    context = Context(user_id=hass_read_only_user.id)
    hass_read_only_user.mock_policy(
        {"entities": {"entity_ids": {primary.entity_id: True}}},
    )
    with pytest.raises(Unauthorized):
        await simulate(hass, other, context=context)
    with pytest.raises(Unauthorized):
        await simulate(
            hass,
            primary,
            context=context,
            compare_entity_id=other.entity_id,
        )
    with pytest.raises(ServiceValidationError):
        await simulate(hass, primary.sleep_mode_switch)


async def test_invalid_inputs(hass):
    """Reject contradictory, ambiguous, unbounded or inapplicable options."""
    _, switch = await setup_switch(hass, {})
    for data in (
        {"date": SUMMER, "season": "spring"},
        {"compare_entity_id": switch.entity_id, "compare_preset": "weather"},
        {"compare_preset": "custom"},
        {"weather": "forecast"},
        {"step_minutes": 0},
        {"ambient_lux_reference": 99},
        {"ambient_lux_reference": float("nan")},
        {"daylight_facades": "360:1:0"},
    ):
        with pytest.raises(vol.Invalid):
            await simulate(hass, switch, **data)
    for data in (
        {"date": "0001-01-01"},
        {"weather": "current"},
        {"daylight_facades": "90:1:90"},
        {"ambient_lux_reference": 1000},
    ):
        with pytest.raises(ServiceValidationError):
            await simulate(hass, switch, **data)
