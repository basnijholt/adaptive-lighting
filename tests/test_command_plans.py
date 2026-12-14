"""Observe per-light command plans without dispatching them."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes as Axes,
)
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.const import STATE_ON

from .test_switch import setup_switch

LIGHT = "light.command_plan"


async def setup_plan_profile(hass, monkeypatch, **options):
    """Set up a real profile at a fixed time, one second before sunset."""
    now = datetime(2026, 3, 21, 17, 59, 59, tzinfo=ZoneInfo(hass.config.time_zone))
    monkeypatch.setattr(
        "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
        lambda: now,
    )
    _, switch = await setup_switch(
        hass,
        {
            "min_brightness": 50,
            "max_brightness": 50,
            "min_color_temp": 3500,
            "max_color_temp": 3500,
            "sunrise_time": "06:00",
            "sunset_time": "18:00",
            "transition": 6,
            "send_split_delay": 100,
            "adapt_until_sleep": False,
            "use_xy_for_color_temp": True,
            **options,
        },
    )
    return switch


async def trace_plan(
    switch,
    modes=(ColorMode.COLOR_TEMP,),
    *,
    supports_transition=True,
    limits=(2000, 6500),
    reported=None,
    after_first=None,
    **request,
):
    """Drain the real lazy iterator and preserve omissions and command order."""
    feature = LightEntityFeature.TRANSITION if supports_transition else 0
    attrs = {
        "supported_color_modes": list(modes),
        "color_mode": modes[0],
        "supported_features": int(feature),
        "min_color_temp_kelvin": limits[0],
        "max_color_temp_kelvin": limits[1],
        **(reported or {}),
    }
    switch.hass.states.async_set(LIGHT, STATE_ON, attrs)
    plan = await switch.prepare_adaptation_data(LIGHT, **request)
    if plan is None:
        return None
    calls = []
    while (call := await plan.next_service_call_data()) is not None:
        calls.append(call)
        if len(calls) == 1 and after_first is not None:
            switch.hass.states.async_set(LIGHT, STATE_ON, attrs | after_first)
    return {
        "entity_id": plan.entity_id,
        "calls": calls,
        "sleep_time": plan.sleep_time,
        "max_length": plan.max_length,
        "initial_sleep": plan.initial_sleep,
        "axes": plan.attributes.name,
        "force": plan.force,
    }


async def test_split_command_plan(hass, monkeypatch):
    switch = await setup_plan_profile(
        hass,
        monkeypatch,
        separate_turn_on_commands=True,
        skip_redundant_commands=True,
    )
    request = {"transition": 2, "limits": (4000, 6500)}
    brightness = {"entity_id": LIGHT, "brightness": 128, "transition": 1.0}  # 50%
    color = {"entity_id": LIGHT, "color_temp_kelvin": 4000, "transition": 1.0}
    expected = {
        "entity_id": LIGHT,
        "calls": [brightness, color],
        "sleep_time": 1.1,
        "max_length": 2,
        "initial_sleep": False,
        "axes": "ALL",
        "force": False,
    }
    assert await trace_plan(switch, **request) == expected
    assert await trace_plan(switch, **request, already_applied=Axes.BRIGHTNESS) == (
        expected | {"calls": [color], "max_length": 1, "axes": "COLOR"}
    )
    assert await trace_plan(switch, **request, already_applied=Axes.ALL) == (
        expected | {"calls": [], "max_length": 0, "axes": "NONE"}
    )
    assert await trace_plan(
        switch,
        **request,
        reported={"brightness": 128, "color_temp_kelvin": 4000},
    ) == (expected | {"calls": []})
    assert await trace_plan(
        switch,
        **request,
        after_first={"color_temp_kelvin": 4000},
    ) == (expected | {"calls": [brightness]})


async def test_no_command_plan(hass, monkeypatch):
    switch = await setup_plan_profile(hass, monkeypatch)
    assert await trace_plan(switch, adapt_brightness=False, adapt_color=False) is None
    assert await trace_plan(switch, (ColorMode.ONOFF,)) is None


@pytest.mark.parametrize(("supported", "transition"), [(False, 2), (True, 0)])
async def test_native_xy_without_transition(hass, monkeypatch, supported, transition):
    switch = await setup_plan_profile(hass, monkeypatch)
    assert await trace_plan(
        switch,
        (ColorMode.XY,),
        supports_transition=supported,
        transition=transition,
        adapt_brightness=False,
        force=True,
    ) == {
        "entity_id": LIGHT,
        "calls": [{"entity_id": LIGHT, "xy_color": (0.4053, 0.3908)}],
        "sleep_time": 0.1,
        "max_length": 1,
        "initial_sleep": False,
        "axes": "COLOR",
        "force": True,
    }
