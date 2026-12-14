"""Verify weather expiration, identical reports and live profile behavior."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.adaptive_lighting.switch import _current_weather
from homeassistant.components.adaptive_lighting.weather_freshness import (
    WEATHER_TIMEOUT,
    async_track_weather,
    weather_status,
)
from homeassistant.core import State
from homeassistant.util import dt as dt_util

try:
    from pytest_homeassistant.common import async_fire_time_changed
except ImportError:
    from tests.common import async_fire_time_changed

from .test_ambient_color_profile import endpoints
from .test_ambient_profile import WEATHER, configure, set_sun
from .test_switch import setup_switch
from .test_virtual_profile import VIRTUAL, daylight
from .test_window_profile import CONFIG as WINDOWS
from .test_window_profile import current_factors


def test_weather_status():
    """Reject missing, restored, unavailable, expired and implausible reports."""
    now = datetime(2026, 6, 21, 12, tzinfo=UTC)
    assert timedelta(hours=3) == WEATHER_TIMEOUT
    assert weather_status(None, now) == "missing"
    assert weather_status(State(WEATHER, "fog", {"restored": True}), now) == "restored"
    for condition in ("unknown", "unavailable", ""):
        assert weather_status(State(WEATHER, condition), now) == "unavailable"
    state = State(WEATHER, "fog")
    for timestamp in (None, now.replace(tzinfo=None), now + timedelta(seconds=1)):
        state.last_reported = timestamp
        assert weather_status(state, now) == "stale"
    state.last_reported = now - WEATHER_TIMEOUT
    assert weather_status(state, now) == "stale"
    state.last_reported += timedelta(microseconds=1)
    assert weather_status(state, now) == "current"
    local_time_zone = ZoneInfo("Europe/Berlin")
    state.last_reported = datetime(2026, 10, 25, 1, 30, tzinfo=local_time_zone)
    assert weather_status(state, state.last_reported.replace(hour=3)) == "stale"


async def test_repeat_report_extends_expiry_and_revives_source(hass, freezer):
    """An identical HA report neither advances the filter nor requires a poll."""
    hass.states.async_set(WEATHER, "fog")
    refresh = Mock()
    remove = async_track_weather(hass, WEATHER, refresh)
    try:
        first = hass.states.get(WEATHER).last_updated
        freezer.tick(timedelta(hours=2))
        hass.states.async_set(WEATHER, "fog")
        await hass.async_block_till_done()
        state = hass.states.get(WEATHER)
        assert state.last_updated == first
        assert state.last_reported == first + timedelta(hours=2)
        for hours in (1, 2):
            freezer.tick(timedelta(hours=hours))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()
            if hours == 1:
                refresh.assert_not_called()
        refresh.assert_called_once_with()
        assert _current_weather(hass, WEATHER) is None
        hass.states.async_set(WEATHER, "fog")
        await hass.async_block_till_done()
        assert refresh.call_count == 2
        assert _current_weather(hass, WEATHER) is state
    finally:
        remove()


@pytest.fixture
def deadline():
    """Advance weather expiry in isolation from the normal AL adaptation timer."""
    with patch(
        "homeassistant.components.adaptive_lighting.weather_freshness.async_track_point_in_utc_time",
    ) as register:
        yield register


def expire(freezer, deadline):
    """Fire the latest registered deadline at its exact scheduled time."""
    _, callback, when = deadline.call_args.args
    freezer.move_to(when)
    callback(dt_util.utcnow())


async def test_ambient_expiry_and_recovery(hass, freezer, deadline):
    """An off preview keeps solar input and updates both channels when weather expires."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "fog", {"restored": True})
    _, switch = await setup_switch(
        hass,
        {
            "weather_entity": WEATHER,
            "daylight_mode": "ambient",
            "ambient_base_brightness": 70,
            "ambient_fog_weight": -0.5,
            "ambient_base_color_temp": 3800,
            "ambient_color_fog_weight": 0.6,
            "daylight_apply_to_profile": False,
        },
    )
    await switch.async_turn_off()
    deadline.assert_not_called()
    assert endpoints(hass, switch) == (70, 3800)
    hass.states.async_set(WEATHER, "fog")
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (60, 4100)
    expire(freezer, deadline)
    assert endpoints(hass, switch) == (70, 3800)
    hass.states.async_set(WEATHER, "fog")
    await hass.async_block_till_done()
    assert endpoints(hass, switch) == (60, 4100)


async def test_virtual_expiry(hass, freezer, deadline):
    """Lux returns to the solar estimate when weather is lost."""
    set_sun(hass, 5)
    hass.states.async_set(WEATHER, "fog")
    _, switch = await setup_switch(hass, {**VIRTUAL, "weather_entity": WEATHER})
    assert daylight(hass, switch) == (714, 0.0714)
    expire(freezer, deadline)
    assert daylight(hass, switch) == (4760, 0.476)
    hass.states.async_set(WEATHER, "fog")
    await hass.async_block_till_done()
    assert daylight(hass, switch) == (714, 0.0714)


async def test_window_expiry(hass, freezer, deadline):
    """Windows retain the last factor until the report is current again."""
    set_sun(hass)
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(hass, WINDOWS)
    initial = current_factors(hass, switch)
    expire(freezer, deadline)
    set_sun(hass, -5)
    await hass.async_block_till_done()
    assert current_factors(hass, switch) == initial
    hass.states.async_set(WEATHER, "sunny")
    await hass.async_block_till_done()
    assert current_factors(hass, switch) != initial


async def test_simple_expiry(hass, freezer, deadline):
    """Simple holds for 15 minutes and fades over 10 before normal recovery."""
    hass.states.async_set(WEATHER, "sunny")
    _, switch = await setup_switch(hass, {"weather_entity": WEATHER})
    assert switch._daylight_factor() == 1
    expire(freezer, deadline)
    freezer.tick(timedelta(minutes=15))
    assert switch._daylight_factor() == 1
    freezer.tick(timedelta(minutes=5))
    assert switch._daylight_factor() == 0.5
    freezer.tick(timedelta(minutes=5))
    assert switch._daylight_factor() == 0
    hass.states.async_set(WEATHER, "sunny")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=10))
    assert switch._daylight_factor() == 1


async def test_rebind_and_unload_cancel_expiry(hass, freezer, deadline):
    """No timers for absent, stale or detached sources."""
    hass.states.async_set(WEATHER, "sunny")
    freezer.tick(WEATHER_TIMEOUT)
    entry, switch = await setup_switch(hass, VIRTUAL)
    await configure(hass, switch, weather_entity=WEATHER)
    deadline.assert_not_called()
    hass.states.async_set(WEATHER, "sunny")
    await hass.async_block_till_done()
    _, previous, when = deadline.call_args.args
    await configure(hass, switch, weather_entity="weather.new")
    deadline.return_value.assert_called_once_with()
    deadline.reset_mock()
    previous(when)
    hass.states.async_set(WEATHER, "sunny")
    await hass.async_block_till_done()
    deadline.assert_not_called()
    hass.states.async_set("weather.new", "fog")
    await hass.async_block_till_done()
    deadline.assert_called_once()
    assert await hass.config_entries.async_unload(entry.entry_id)
    deadline.return_value.assert_called_once_with()
