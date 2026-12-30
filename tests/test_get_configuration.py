"""Exercise the saved settings contract through Home Assistant actions."""

import inspect
import json
from datetime import time

import pytest
from homeassistant.components import adaptive_lighting
from homeassistant.components.adaptive_lighting.const import (
    CONF_AUTORESET_CONTROL,
    CONF_INCLUDE_CONFIG_IN_ATTRIBUTES,
    CONF_INTENSITY_FLOOR,
    CONF_INTERVAL,
    CONF_MANUAL_CONTROL,
    CONF_MAX_BRIGHTNESS,
    CONF_MIN_BRIGHTNESS,
    CONF_SLEEP_RGB_COLOR,
    CONF_SUNRISE_OFFSET,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_TIME,
    CONF_USE_DEFAULTS,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_NAME,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_GET_CONFIGURATION,
    SERVICE_SET_MANUAL_CONTROL,
    VALIDATION_TUPLES,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import SOURCE_IMPORT, SOURCE_USER
from homeassistant.const import ATTR_ENTITY_ID, CONF_LIGHTS, CONF_NAME, SERVICE_TURN_OFF
from homeassistant.core import Context, ServiceRegistry, SupportsResponse
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry
from homeassistant.setup import async_setup_component

from .test_init import INVALID_ERRORS, MockConfigEntry
from .test_switch import (
    ENTITY_INTENSITY_NUMBER,
    ENTITY_LIGHT_1,
    _track_adaptive_light_calls,
    setup_lights_and_switch,
    setup_switch,
)

_RESPONSE_KWARG = (
    "return_response"
    if "return_response" in inspect.signature(ServiceRegistry.async_call).parameters
    else "returning"
)


async def _read(hass, entity_id, *, context=None):
    return await hass.services.async_call(
        DOMAIN,
        SERVICE_GET_CONFIGURATION,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
        context=context,
        **{_RESPONSE_KWARG: True},
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [(SOURCE_IMPORT, 12), (SOURCE_USER, 24)],
)
async def test_get_configuration_saved_settings_only(hass, source, expected):
    """Return public settings with the same source precedence as restoration."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        source=source,
        unique_id="test",
        data={CONF_NAME: "test", CONF_MIN_BRIGHTNESS: 12, "legacy_key": "ignored"},
        options={CONF_MIN_BRIGHTNESS: 24, CONF_INTENSITY_FLOOR: "sleep"},
    )
    entry.add_to_hass(hass)
    config = {DOMAIN: {CONF_NAME: "test", CONF_MIN_BRIGHTNESS: 12}}
    assert await async_setup_component(
        hass,
        DOMAIN,
        config if source == SOURCE_IMPORT else {},
    )
    await hass.async_block_till_done()

    entity_id = "switch.adaptive_lighting_test"
    saved = await _read(hass, entity_id)
    assert set(saved) == {"entity_id", "settings"}
    assert saved["entity_id"] == entity_id
    fixed = {CONF_LIGHTS, CONF_INTERVAL, CONF_NAME}
    assert saved["settings"].keys() == {
        key for key, _, _ in VALIDATION_TUPLES if key not in fixed
    }
    assert saved["settings"][CONF_MIN_BRIGHTNESS] == expected
    assert saved["settings"][CONF_MAX_BRIGHTNESS] == DEFAULT_MAX_BRIGHTNESS
    assert saved["settings"][CONF_INTENSITY_FLOOR] == "sleep"
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: entity_id,
            CONF_USE_DEFAULTS: "configuration",
            CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True,
        },
        blocking=True,
    )
    attrs = hass.states.get(entity_id).attributes["configuration"]
    assert attrs[CONF_MIN_BRIGHTNESS] == expected


@pytest.mark.parametrize("rgb", [[3, 5, 7], (3, 5, 7)])
async def test_get_configuration_returns_detached_json(hass, rgb):
    """Mutating a response cannot change the saved values used for restoration."""
    _, switch = await setup_switch(
        hass,
        {
            CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True,
            CONF_SLEEP_RGB_COLOR: rgb,
            CONF_SUNRISE_OFFSET: -30,
            CONF_SUNRISE_TIME: "None",
            CONF_SUNSET_TIME: "19:30:00",
        },
    )
    saved = await _read(hass, switch.entity_id)
    assert json.loads(json.dumps(saved, allow_nan=False)) == saved
    settings = saved["settings"]
    assert settings[CONF_SUNRISE_TIME] is None
    assert settings[CONF_SUNSET_TIME] == "19:30:00"
    assert settings[CONF_SUNRISE_OFFSET] == -30
    assert settings[CONF_SLEEP_RGB_COLOR] == [3, 5, 7]
    settings[CONF_SLEEP_RGB_COLOR][0] = 99
    reread = await _read(hass, switch.entity_id)
    assert reread["settings"][CONF_SLEEP_RGB_COLOR] == [3, 5, 7]

    for changes in (
        {CONF_SLEEP_RGB_COLOR: [10, 20, 30]},
        {CONF_USE_DEFAULTS: "configuration"},
    ):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {ATTR_ENTITY_ID: switch.entity_id, **changes},
            blocking=True,
        )
    attrs = hass.states.get(switch.entity_id).attributes["configuration"]
    assert attrs[CONF_SLEEP_RGB_COLOR] == rgb
    assert attrs[CONF_SUNSET_TIME] == time(19, 30)
    assert attrs[CONF_SUNRISE_OFFSET] == -30


async def test_get_configuration_does_not_change_an_off_profile(hass):
    """A saved read neither adapts lights nor resets live settings or timers."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_MIN_BRIGHTNESS: 12, CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: False},
    )
    target = {ATTR_ENTITY_ID: switch.entity_id}
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_OFF,
        target,
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            **target,
            CONF_USE_DEFAULTS: "factory",
            CONF_MIN_BRIGHTNESS: 30,
            CONF_AUTORESET_CONTROL: 3600,
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {**target, CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_MANUAL_CONTROL: "brightness"},
        blocking=True,
    )
    await hass.async_block_till_done()
    before = hass.states.get(switch.entity_id)
    assert before.state == "off"
    assert before.attributes["configuration"] == {}
    timers = switch.manager.auto_reset_manual_control_timers
    timer = timers[ENTITY_LIGHT_1]
    manual_control = switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    saved = await _read(hass, switch.entity_id)
    await hass.async_block_till_done()
    assert saved["settings"][CONF_MIN_BRIGHTNESS] == 12
    assert saved["settings"][CONF_AUTORESET_CONTROL] == 0
    assert switch._sun_light_settings.min_brightness == 30
    assert hass.states.get(switch.entity_id) is before
    assert timers[ENTITY_LIGHT_1] is timer
    after = switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    assert after == manual_control
    assert not calls
    timer.cancel()


async def test_get_configuration_requires_one_switch(hass):
    """Reject list, number, group, foreign-switch and obsolete mode inputs."""
    _, switch = await setup_switch(hass, {}, intensity_enabled=True)
    _, other = await setup_switch(hass, {CONF_NAME: "other"})
    registry = entity_registry.async_get(hass)
    foreign = registry.async_get_or_create(SWITCH_DOMAIN, "group", "some_switch")
    for invalid in (
        {},
        {ATTR_ENTITY_ID: [switch.entity_id]},
        {ATTR_ENTITY_ID: [switch.entity_id, switch.sleep_mode_switch.entity_id]},
        {ATTR_ENTITY_ID: [switch.entity_id, other.entity_id]},
        {ATTR_ENTITY_ID: f"{switch.entity_id},{other.entity_id}"},
        {ATTR_ENTITY_ID: switch.entity_id, "config": "live"},
        {"area_id": "bedroom"},
    ):
        with pytest.raises(INVALID_ERRORS):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_GET_CONFIGURATION,
                invalid,
                blocking=True,
                **{_RESPONSE_KWARG: True},
            )
    for entity_id in (
        ENTITY_INTENSITY_NUMBER,
        "group.switches",
        "switch.unknown",
        foreign.entity_id,
    ):
        with pytest.raises(ServiceValidationError):
            await _read(hass, entity_id)


async def test_get_configuration_checks_read_access(hass, hass_read_only_user):
    """Child targets resolve to the renamed main switch without bypassing permissions."""
    _, switch = await setup_switch(hass, {})
    registry = entity_registry.async_get(hass)
    child_id = switch.sleep_mode_switch.entity_id
    canonical = "switch.renamed_adaptive_lighting"
    registry.async_update_entity(switch.entity_id, new_entity_id=canonical)
    await hass.async_block_till_done()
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
    """The same response-only action rejects an unloaded or still-setting-up profile."""
    assert await async_setup_component(hass, DOMAIN, {})
    service = hass.services.async_services()[DOMAIN][SERVICE_GET_CONFIGURATION]
    assert service.supports_response is SupportsResponse.ONLY
    entity_id = f"switch.adaptive_lighting_{DEFAULT_NAME}"
    with pytest.raises(ServiceValidationError):
        await _read(hass, entity_id)
    entry, _ = await setup_switch(hass, {CONF_MIN_BRIGHTNESS: 12})
    assert (await _read(hass, entity_id))["settings"][CONF_MIN_BRIGHTNESS] == 12
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await _read(hass, entity_id)
    hass.config_entries.async_update_entry(entry, options={CONF_MIN_BRIGHTNESS: 25})

    setup_entry = adaptive_lighting.async_setup_entry

    async def check_during_setup(hass, config_entry):
        result = await setup_entry(hass, config_entry)
        with pytest.raises(ServiceValidationError, match="not loaded"):
            await _read(hass, entity_id)
        return result

    monkeypatch.setattr(adaptive_lighting, "async_setup_entry", check_during_setup)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert (await _read(hass, entity_id))["settings"][CONF_MIN_BRIGHTNESS] == 25
    assert hass.services.async_services()[DOMAIN][SERVICE_GET_CONFIGURATION] is service
