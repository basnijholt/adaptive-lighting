"""Tests for Adaptive Lighting integration."""

import asyncio
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

import pytest
import voluptuous.error
from homeassistant.components import adaptive_lighting
from homeassistant.components.adaptive_lighting.const import (
    ATTR_ADAPTIVE_LIGHTING_MANAGER,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_TURN_ON_LIGHTS,
    CONF_USE_DEFAULTS,
    DEFAULT_INTERVAL,
    DEFAULT_NAME,
    SERVICE_APPLY,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_SET_MANUAL_CONTROL,
    UNDO_UPDATE_LISTENER,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import SOURCE_IMPORT, SOURCE_USER, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, CONF_NAME
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry, service
from homeassistant.setup import async_setup_component

# HA 2026.11 moved the test helpers from `tests` into the `pytest_homeassistant` package.
try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    from tests.common import MockConfigEntry

# HA 2026.11 validates service targets with probatio instead of voluptuous.
try:
    from probatio.error import Invalid as ProbatioInvalid

    INVALID_ERRORS: tuple[type[Exception], ...] = (
        voluptuous.error.Invalid,
        ProbatioInvalid,
    )
except ImportError:
    INVALID_ERRORS = (voluptuous.error.Invalid,)


async def test_setup_with_config(hass):
    """Test that we import the config and setup the integration."""
    config = {
        adaptive_lighting.DOMAIN: {
            adaptive_lighting.CONF_NAME: DEFAULT_NAME,
        },
    }
    assert await async_setup_component(hass, adaptive_lighting.DOMAIN, config)
    assert adaptive_lighting.DOMAIN in hass.data


@pytest.mark.parametrize("interval", [0, -1, 0.5, "00:00:00", {"milliseconds": 500}])
async def test_yaml_rejects_short_interval(hass, caplog, interval):
    """Do not import new YAML profiles with intervals below one second."""
    domain = adaptive_lighting.DOMAIN
    assert not await async_setup_component(
        hass,
        domain,
        {domain: {CONF_INTERVAL: interval}},
    )
    assert "interval must be at least 1 second" in caplog.text
    assert not hass.config_entries.async_entries(domain)


@pytest.mark.parametrize(("saved_interval", "yaml_interval"), [(30, 0), (0, 0.5)])
async def test_yaml_rejects_changed_short_interval(
    hass,
    caplog,
    saved_interval,
    yaml_interval,
):
    """An existing profile can keep its legacy interval, but not set a new one."""
    domain = adaptive_lighting.DOMAIN
    entry = MockConfigEntry(
        domain=domain,
        source=SOURCE_IMPORT,
        unique_id=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME, CONF_INTERVAL: saved_interval},
    )
    entry.add_to_hass(hass)

    assert not await async_setup_component(
        hass,
        domain,
        {domain: {CONF_INTERVAL: yaml_interval}},
    )
    assert "interval must be at least 1 second" in caplog.text
    assert entry.data[CONF_INTERVAL] == saved_interval


@pytest.mark.parametrize("interval", [1, "00:00:01", {"seconds": 1}])
def test_yaml_accepts_minimum_interval(interval):
    """Keep accepting HA time period formats at the one-second boundary."""
    domain = adaptive_lighting.DOMAIN
    config = adaptive_lighting.CONFIG_SCHEMA({domain: {CONF_INTERVAL: interval}})
    assert config[domain][0][CONF_INTERVAL] == 1


async def test_successful_config_entry(hass):
    """Test that Adaptive Lighting is configured successfully."""
    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state == ConfigEntryState.LOADED

    assert UNDO_UPDATE_LISTENER in hass.data[adaptive_lighting.DOMAIN][entry.entry_id]


@pytest.mark.parametrize(
    ("data", "options"),
    [
        pytest.param({}, {CONF_INTERVAL: 0}, id="ui-options"),
        pytest.param({CONF_INTERVAL: 0}, {}, id="ui-data"),
    ],
)
async def test_legacy_zero_interval_uses_default_cadence(hass, data, options):
    """Load saved zero intervals without registering half-second recurring updates."""
    domain = adaptive_lighting.DOMAIN
    entry = MockConfigEntry(
        domain=domain,
        unique_id=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME, **data},
        options=options,
    )
    entry.add_to_hass(hass)
    switch_module = "homeassistant.components.adaptive_lighting.switch"
    with (
        patch(
            f"{switch_module}.AdaptiveSwitch._stagger_offset",
            return_value=timedelta(),
        ),
        patch(f"{switch_module}.async_track_time_interval") as track_interval,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state == ConfigEntryState.LOADED
    track_interval.assert_called_once()
    assert track_interval.call_args.kwargs["interval"] == timedelta(
        seconds=DEFAULT_INTERVAL + 0.5,
    )


@pytest.mark.parametrize("source", [SOURCE_IMPORT, SOURCE_USER])
async def test_legacy_zero_interval_yaml_startup(hass, caplog, source):
    """Keep loading unchanged legacy YAML without overwriting its saved value."""
    domain = adaptive_lighting.DOMAIN
    # An import can update a same-name UI entry's data without changing its source.
    legacy = MockConfigEntry(
        domain=domain,
        source=source,
        unique_id=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME, CONF_INTERVAL: 0},
    )
    legacy.add_to_hass(hass)
    ui = MockConfigEntry(
        domain=domain,
        source=SOURCE_USER,
        unique_id="ui",
        data={CONF_NAME: "ui"},
    )
    ui.add_to_hass(hass)
    config = {
        domain: [{CONF_INTERVAL: "00:00:00"}, {CONF_NAME: "sibling", CONF_INTERVAL: 1}],
    }

    assert await async_setup_component(hass, domain, config)
    await hass.async_block_till_done()

    entries = {
        entry.unique_id: entry for entry in hass.config_entries.async_entries(domain)
    }
    assert entries.keys() == {DEFAULT_NAME, "sibling", "ui"}
    assert entries[DEFAULT_NAME] is legacy
    assert entries["ui"] is ui
    assert all(entry.state == ConfigEntryState.LOADED for entry in entries.values())
    assert legacy.data[CONF_INTERVAL] == 0
    assert hass.data[domain][legacy.entry_id][SWITCH_DOMAIN]._interval == timedelta(
        seconds=DEFAULT_INTERVAL,
    )
    assert entries["sibling"].data[CONF_INTERVAL] == 1
    assert f"'{DEFAULT_NAME}' has YAML interval 0" in caplog.text


async def test_unload_entry(hass):
    """Test removing Adaptive Lighting."""
    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state == ConfigEntryState.NOT_LOADED
    assert adaptive_lighting.DOMAIN not in hass.data


async def test_failed_unload_retains_entry_and_update_listener(hass):
    """A failed platform unload must leave the existing entry active."""
    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    data = hass.data[adaptive_lighting.DOMAIN]
    entry_data = data[entry.entry_id]
    undo_listener = entry_data[UNDO_UPDATE_LISTENER]
    with (
        patch.object(
            hass.config_entries,
            "async_forward_entry_unload",
            return_value=False,
        ),
        patch.dict(
            entry_data,
            {UNDO_UPDATE_LISTENER: lambda: pytest.fail("listener removed")},
        ),
    ):
        assert await adaptive_lighting.async_unload_entry(hass, entry) is False
        assert data[entry.entry_id] is entry_data
    assert entry_data[UNDO_UPDATE_LISTENER] is undo_listener
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_last_unload_disables_manager_after_yaml_import(hass):
    """Disable the old manager but keep the YAML entry reloadable."""
    domain = adaptive_lighting.DOMAIN
    assert await async_setup_component(
        hass,
        domain,
        {domain: {CONF_NAME: DEFAULT_NAME}},
    )
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(domain)
    manager = hass.data[domain][ATTR_ADAPTIVE_LIGHTING_MANAGER]
    number_id = "number.adaptive_lighting_default_intensity"
    registry = entity_registry.async_get(hass)
    assert registry.async_get(number_id).disabled
    assert hass.states.get(number_id) is None
    with patch.object(manager, "disable", wraps=manager.disable) as disable:
        assert await hass.config_entries.async_unload(entry.entry_id)
    disable.assert_called_once()
    assert hass.states.get(number_id) is None
    assert hass.data[domain] == {"__yaml__": {DEFAULT_NAME}}

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state == ConfigEntryState.LOADED
    assert hass.data[domain][ATTR_ADAPTIVE_LIGHTING_MANAGER] is not manager
    assert registry.async_get(number_id).disabled
    assert hass.states.get(number_id) is None


async def test_deleted_yaml_entry_does_not_create_entities(hass):
    """A stale import is removed outside the config entry's setup lock."""
    domain = adaptive_lighting.DOMAIN
    entry = MockConfigEntry(
        domain=domain,
        data={CONF_NAME: DEFAULT_NAME},
        unique_id=DEFAULT_NAME,
        source=SOURCE_IMPORT,
    )
    entry.add_to_hass(hass)
    async with asyncio.timeout(2):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert not hass.config_entries.async_entries(domain)
    assert hass.states.get("number.adaptive_lighting_default_intensity") is None
    assert domain not in hass.data


async def test_services_survive_entry_unload_and_reload(hass):
    """Test integration services remain registered across entry lifecycle."""
    assert await async_setup_component(hass, adaptive_lighting.DOMAIN, {})
    service_names = (
        SERVICE_APPLY,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        SERVICE_SET_MANUAL_CONTROL,
    )
    services = hass.services.async_services()[adaptive_lighting.DOMAIN]
    assert SERVICE_APPLY in services
    assert SERVICE_SET_MANUAL_CONTROL in services
    if hasattr(service, "async_register_platform_entity_service"):
        assert SERVICE_CHANGE_SWITCH_SETTINGS in services
    else:
        assert SERVICE_CHANGE_SWITCH_SETTINGS not in services

    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    registered = {
        name: hass.services.async_services()[adaptive_lighting.DOMAIN][name]
        for name in service_names
    }
    switch = hass.data[adaptive_lighting.DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert await hass.config_entries.async_unload(entry.entry_id)

    for name in service_names:
        assert (
            hass.services.async_services()[adaptive_lighting.DOMAIN][name]
            is registered[name]
        )

    with pytest.raises(ServiceValidationError, match="No Adaptive Lighting"):
        await hass.services.async_call(
            adaptive_lighting.DOMAIN,
            SERVICE_APPLY,
            {ATTR_ENTITY_ID: switch.entity_id},
            blocking=True,
        )

    assert await hass.config_entries.async_setup(entry.entry_id)
    for name in service_names:
        assert (
            hass.services.async_services()[adaptive_lighting.DOMAIN][name]
            is registered[name]
        )

    await hass.services.async_call(
        adaptive_lighting.DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id},
        blocking=True,
    )


async def test_service_call_without_loaded_entry(hass):
    """Test global services reject calls when no profile is loaded."""
    assert await async_setup_component(hass, adaptive_lighting.DOMAIN, {})

    with pytest.raises(ServiceValidationError, match="No Adaptive Lighting"):
        await hass.services.async_call(
            adaptive_lighting.DOMAIN,
            SERVICE_APPLY,
            {CONF_LIGHTS: ["light.test"]},
            blocking=True,
        )

    pending_entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: "pending"},
    )
    pending_entry.add_to_hass(hass)
    hass.data[adaptive_lighting.DOMAIN] = {pending_entry.entry_id: {}}
    with pytest.raises(ServiceValidationError, match="not found in any switch"):
        await hass.services.async_call(
            adaptive_lighting.DOMAIN,
            SERVICE_APPLY,
            {CONF_LIGHTS: ["light.test"]},
            blocking=True,
        )


async def test_apply_rejects_unknown_light(hass):
    """Test the apply service rejects an unknown light target."""
    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    with pytest.raises(ServiceValidationError, match="not found in any switch"):
        await hass.services.async_call(
            adaptive_lighting.DOMAIN,
            SERVICE_APPLY,
            {CONF_LIGHTS: ["light.does_not_exist"]},
            blocking=True,
        )


async def test_change_switch_settings_requires_entity_target(hass):
    """Test change_switch_settings rejects a missing entity target."""
    entry = MockConfigEntry(
        domain=adaptive_lighting.DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    with pytest.raises(
        INVALID_ERRORS,
        match=r"at least one of .*entity_id.*area_id",
    ):
        await hass.services.async_call(
            adaptive_lighting.DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {},
            blocking=True,
        )


async def test_change_switch_settings_rejects_turn_on_lights(hass):
    """Turning on lights is supported by apply, not change_switch_settings."""
    domain = adaptive_lighting.DOMAIN
    entry = MockConfigEntry(domain=domain, data={CONF_NAME: DEFAULT_NAME})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    switch = hass.data[domain][entry.entry_id][SWITCH_DOMAIN]
    with pytest.raises(INVALID_ERRORS, match=CONF_TURN_ON_LIGHTS):
        await hass.services.async_call(
            domain,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {ATTR_ENTITY_ID: switch.entity_id, CONF_TURN_ON_LIGHTS: True},
            blocking=True,
        )


@pytest.mark.parametrize("bad_value", ["Current", "default", "reset", ""])
async def test_change_switch_settings_rejects_unknown_use_defaults(hass, bad_value):
    """A typo in use_defaults must fail instead of resetting to factory defaults."""
    domain = adaptive_lighting.DOMAIN
    entry = MockConfigEntry(domain=domain, data={CONF_NAME: DEFAULT_NAME})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    switch = hass.data[domain][entry.entry_id][SWITCH_DOMAIN]

    # Move one setting away from its factory default so a silent reset is visible.
    await hass.services.async_call(
        domain,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_MAX_BRIGHTNESS: 50},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 50
    settings_before = deepcopy(switch._current_settings)

    with pytest.raises(INVALID_ERRORS, match=CONF_USE_DEFAULTS):
        await hass.services.async_call(
            domain,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_USE_DEFAULTS: bad_value,
                CONF_MAX_BRIGHTNESS: 80,
            },
            blocking=True,
        )
    await hass.async_block_till_done()

    # Nothing was applied: neither the new value nor a reset to factory defaults.
    assert switch._current_settings == settings_before
    assert switch._sun_light_settings.max_brightness == 50
