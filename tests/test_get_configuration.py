"""Exercise saved settings through Home Assistant actions."""

import inspect
import json
from datetime import time

import pytest
from homeassistant.components import adaptive_lighting
from homeassistant.components.adaptive_lighting.const import (
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_GET_CONFIGURATION,
    VALIDATION_TUPLES,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import SOURCE_IMPORT, SOURCE_USER
from homeassistant.const import STATE_OFF
from homeassistant.core import Context, ServiceRegistry, SupportsResponse
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry
from homeassistant.setup import async_setup_component

from .test_init import INVALID_ERRORS, MockConfigEntry
from .test_switch import ENTITY_INTENSITY_NUMBER, ENTITY_SWITCH, setup_switch

_RESPONSE_KWARG = (
    "return_response"
    if "return_response" in inspect.signature(ServiceRegistry.async_call).parameters
    else "returning"
)


async def _read(hass, entity_id, *, context=None, **extra):
    return await hass.services.async_call(
        DOMAIN,
        SERVICE_GET_CONFIGURATION,
        {"entity_id": entity_id, **extra},
        blocking=True,
        context=context,
        **{_RESPONSE_KWARG: True},
    )


async def _change(hass, entity_id, **settings):
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {"entity_id": entity_id, **settings},
        blocking=True,
    )


@pytest.mark.parametrize("source", [SOURCE_IMPORT, SOURCE_USER])
async def test_get_configuration_saved_values_round_trip(hass, source):
    """Read a detached saved baseline, then selectively write normal fields back."""
    data = {
        "name": "test",
        "min_brightness": 12,
        "daylight_calibration": -0.08,
        "daylight_window_north": 0,
        "ambient_cloud_weight": 0,
        "sunset_offset": 62.5,
        "sunset_time": "19:30:00",
        "brightness_mode_time_light": 1800,
        "sleep_rgb_color": [3, 5, 7],
        "initial_transition": 1.25,
        "prefer_rgb_color": True,
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        source=source,
        unique_id="test",
        data={**data, "legacy_key": "ignored"},
        options={"min_brightness": 24},
    )
    entry.add_to_hass(hass)
    config = {DOMAIN: data} if source == SOURCE_IMPORT else {}
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()
    entity_id = "switch.adaptive_lighting_test"
    await hass.services.async_call(
        SWITCH_DOMAIN,
        "turn_off",
        {"entity_id": entity_id},
        blocking=True,
    )
    before = hass.states.get(entity_id)
    assert before.state == STATE_OFF
    assert before.attributes["configuration"] == {}

    saved = await _read(hass, entity_id)
    assert set(saved) == {"entity_id", "settings"}
    assert saved["entity_id"] == entity_id
    assert before is hass.states.get(entity_id)
    assert json.loads(json.dumps(saved, allow_nan=False)) == saved
    settings = saved["settings"]
    fixed = {"lights", "interval", "name"}
    adjustable = {key for key, _, _ in VALIDATION_TUPLES if key not in fixed}
    assert settings.keys() == adjustable
    assert settings["min_brightness"] == (12 if source == SOURCE_IMPORT else 24)
    assert settings["max_brightness"] == 100
    assert settings["daylight_calibration"] == -0.08
    assert settings["daylight_window_north"] == 0
    assert settings["ambient_cloud_weight"] == 0
    assert settings["ambient_base_color_temp"] is None
    assert settings["sunrise_time"] is None
    assert settings["sunset_offset"] == 62.5
    settings["sleep_rgb_color"][0] = 99
    settings = (await _read(hass, entity_id))["settings"]
    assert settings["sleep_rgb_color"] == [3, 5, 7]

    await _change(
        hass,
        entity_id,
        daylight_calibration=0.03,
        daylight_window_north=0.5,
        ambient_cloud_weight=0.5,
        brightness_mode_time_light=600,
        sleep_rgb_color=[10, 20, 30],
    )
    fields = (
        "daylight_calibration",
        "daylight_window_north",
        "ambient_cloud_weight",
        "brightness_mode_time_light",
        "sleep_rgb_color",
        "sunset_time",
        "initial_transition",
        "prefer_rgb_color",
    )
    await _change(
        hass,
        entity_id,
        include_config_in_attributes=True,
        **{key: settings[key] for key in fields},
    )
    attrs = hass.states.get(entity_id).attributes["configuration"]
    assert attrs["daylight_calibration"] == -0.08
    assert attrs["daylight_window_north"] == 0
    assert attrs["ambient_cloud_weight"] == 0
    assert attrs["brightness_mode_time_light"] == 1800
    assert attrs["sleep_rgb_color"] == [3, 5, 7]
    assert attrs["sunset_time"] == time(19, 30)
    assert attrs["initial_transition"] == 1.25
    assert attrs["prefer_rgb_color"] is True
    with pytest.raises(INVALID_ERRORS, match="daylight_window_north"):
        await _change(hass, entity_id, daylight_window_north=15)
    with pytest.raises(INVALID_ERRORS, match="sunset_offset"):
        await _change(hass, entity_id, sunset_offset=settings["sunset_offset"])


async def test_get_configuration_checks_target_and_access(hass, hass_read_only_user):
    """Resolve a renamed profile through a child only if both are readable."""
    _, switch = await setup_switch(hass, {}, intensity_enabled=True)
    registry = entity_registry.async_get(hass)
    child_id = switch.sleep_mode_switch.entity_id
    canonical = "switch.renamed_adaptive_lighting"
    registry.async_update_entity(switch.entity_id, new_entity_id=canonical)
    foreign = registry.async_get_or_create(SWITCH_DOMAIN, "group", "some_switch")
    await hass.async_block_till_done()

    for invalid in ([child_id], [canonical, child_id], [canonical, "switch.other"]):
        with pytest.raises(INVALID_ERRORS):
            await _read(hass, invalid)
    with pytest.raises(INVALID_ERRORS):
        await _read(hass, canonical, config="live")
    for invalid in (ENTITY_INTENSITY_NUMBER, "switch.unknown", foreign.entity_id):
        with pytest.raises(ServiceValidationError):
            await _read(hass, invalid)

    context = Context(user_id=hass_read_only_user.id)
    for allowed, denied in ((child_id, canonical), (canonical, child_id)):
        hass_read_only_user.mock_policy(
            {"entities": {"entity_ids": {allowed: {"read": True}}}},
        )
        with pytest.raises(Unauthorized) as exc_info:
            await _read(hass, child_id, context=context)
        assert exc_info.value.entity_id == denied
    readable = {entity_id: {"read": True} for entity_id in (child_id, canonical)}
    hass_read_only_user.mock_policy({"entities": {"entity_ids": readable}})
    assert (await _read(hass, child_id, context=context))["entity_id"] == canonical


async def test_get_configuration_waits_for_loaded_entry(hass, monkeypatch):
    """One response-only action rejects departing entries and reads the replacement."""
    assert await async_setup_component(hass, DOMAIN, {})
    registration = hass.services.async_services()[DOMAIN][SERVICE_GET_CONFIGURATION]
    assert registration.supports_response is SupportsResponse.ONLY
    entry, _ = await setup_switch(hass, {"min_brightness": 12})
    assert (await _read(hass, ENTITY_SWITCH))["settings"]["min_brightness"] == 12
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await _read(hass, ENTITY_SWITCH)
    hass.config_entries.async_update_entry(entry, options={"min_brightness": 25})

    setup_entry = adaptive_lighting.async_setup_entry

    async def check_during_setup(hass, config_entry):
        result = await setup_entry(hass, config_entry)
        with pytest.raises(ServiceValidationError, match="not loaded"):
            await _read(hass, ENTITY_SWITCH)
        return result

    monkeypatch.setattr(adaptive_lighting, "async_setup_entry", check_during_setup)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert (await _read(hass, ENTITY_SWITCH))["settings"]["min_brightness"] == 25
    services = hass.services.async_services()[DOMAIN]
    assert services[SERVICE_GET_CONFIGURATION] is registration
