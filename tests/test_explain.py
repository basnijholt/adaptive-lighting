"""Validate the read-only lighting explanation through Home Assistant."""

import json

import pytest
from homeassistant.core import Context, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser

from .test_ambient_profile import CONFIG, WEATHER, attributes, configure, set_sun
from .test_switch import setup_switch


async def explain(hass, entity_id, context=None):
    """Invoke the registered action, including its entity validation."""
    assert (
        hass.services.supports_response("adaptive_lighting", "explain")
        is SupportsResponse.ONLY
    )
    return await hass.services.async_call(
        "adaptive_lighting",
        "explain",
        {"entity_id": entity_id},
        blocking=True,
        return_response=True,
        context=context,
    )


async def test_signed_contributions_and_limits(hass):
    """Report both the span cap and the configured profile cap without acting."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(
        hass,
        {**CONFIG, "max_brightness": 94, "ambient_west_weight": 1},
    )
    calls = []

    @callback
    def observe(event):
        calls.append(event.data["domain"])

    unsub = hass.bus.async_listen("call_service", observe)
    state = hass.states.get(switch.entity_id)
    try:
        result = await explain(hass, switch.entity_id)
        await hass.async_block_till_done()
    finally:
        unsub()
    assert state is hass.states.get(switch.entity_id)
    assert "light" not in calls
    assert result["brightness_pct"] == {
        "base": 90,
        "contributions": {"sun": 10, "west": 20},
        "sum": 30,
        "range": 20,
        "adjustment": 20,
        "rounded": 110,
        "minimum": 1,
        "maximum": 94,
        "day_target": 94,
        "applied_to_curve": True,
    }
    assert result["color_temp_kelvin"]["contributions"] == {}
    assert not result["color_temp_kelvin"]["applied_to_curve"]
    assert WEATHER not in json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("preview", [True, False])
async def test_virtual_preview_and_fixed_white(hass, preview):
    """Separate potential white target, AL curve limits and the current output."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(
        hass,
        {
            "ambient_base_color_temp": 2700,
            "min_color_temp": 2700,
            "max_color_temp": 2700,
            "weather_entity": WEATHER,
            "daylight_apply_to_profile": not preview,
        },
    )
    await configure(hass, switch, ambient_preset="balanced")
    result = await explain(hass, switch.entity_id)
    assert result["preview"] is preview
    assert result["weather"] == "fog"
    color = result["color_temp_kelvin"]
    assert color["contributions"] == {"fog": 500}
    assert color["day_target"] == (3200 if preview else 2700)
    assert color["applied_to_curve"] is not preview
    assert result["current_target"]["color_temp_kelvin"] == 2700
    assert result["light_factor"] == attributes(hass, switch)["ambient_light_factor"]
    assert result["estimated_lux"] == attributes(hass, switch)["ambient_estimated_lux"]
    assert (
        result["brightness_pct"]["day_target"]
        == attributes(hass, switch)["ambient_brightness_pct"]
    )


@pytest.mark.parametrize("mode", ["windows", "simple"])
async def test_existing_daylight_modes(hass, mode):
    """Legacy factors are separate from the weighted channels."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(
        hass,
        {"daylight_mode": mode, "weather_entity": WEATHER},
    )
    result = await explain(hass, switch.entity_id)
    assert result["mode"] == mode
    assert "daylight_factor" in result
    assert "brightness_pct" not in result
    assert "brightness_pct" in result["current_target"]


async def test_access(hass, hass_read_only_user):
    """Do not expose another profile, a hidden source or a removed user."""
    _, switch = await setup_switch(hass, CONFIG)
    with pytest.raises(ServiceValidationError):
        await explain(hass, switch.sleep_mode_switch.entity_id)
    with pytest.raises(UnknownUser):
        await explain(hass, switch.entity_id, Context(user_id="missing"))
    context = Context(user_id=hass_read_only_user.id)
    for allowed, denied in (
        ({}, switch.entity_id),
        ({switch.entity_id: True}, WEATHER),
        ({switch.entity_id: True, WEATHER: True}, "sun.sun"),
    ):
        hass_read_only_user.mock_policy({"entities": {"entity_ids": allowed}})
        with pytest.raises(Unauthorized) as error:
            await explain(hass, switch.entity_id, context)
        assert error.value.entity_id == denied
