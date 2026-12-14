"""Test profile settings for redundant brightness and external manual control."""

import pytest
import voluptuous as vol
from homeassistant.components.adaptive_lighting.config import CONFIG_SCHEMA
from homeassistant.components.adaptive_lighting.const import (
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_INCLUDE_CONFIG_IN_ATTRIBUTES,
    CONF_MANUAL_BRIGHTNESS_THRESHOLD,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_SET_MANUAL_CONTROL,
    change_switch_settings_schema,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, CONF_LIGHTS, CONF_NAME, STATE_OFF
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.setup import async_setup_component

try:
    from probatio import Invalid as ProbatioInvalid
    from probatio import to_field_list
except ImportError:
    from voluptuous_serialize import convert as to_field_list

    INVALID_SERVICE_DATA = (vol.Invalid,)
else:
    INVALID_SERVICE_DATA = (vol.Invalid, ProbatioInvalid)

try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    from tests.common import MockConfigEntry


BRIGHTNESS_SETTINGS = (
    (CONF_BRIGHTNESS_TOLERANCE, 10, 2),
    (CONF_MANUAL_BRIGHTNESS_THRESHOLD, 50, 25),
)
PROFILE_NAME = "Brightness settings"


async def _load_profile(hass, *, data=None, options=None):
    """Load a profile and expose its configuration in the switch attributes."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=PROFILE_NAME,
        unique_id=PROFILE_NAME,
        data={
            CONF_NAME: PROFILE_NAME,
            CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True,
            **(data or {}),
        },
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def _load_yaml_profile(hass, settings):
    """Import the settings and load the YAML-managed switch."""
    assert await async_setup_component(
        hass,
        DOMAIN,
        {
            DOMAIN: {
                CONF_NAME: PROFILE_NAME,
                CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True,
                **settings,
            },
        },
    )
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.source == SOURCE_IMPORT
    assert entry.state is ConfigEntryState.LOADED
    return entry


def _switch(hass, entry):
    """Find the main switch by its loaded config entry."""
    return hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]


def _assert_brightness_settings(values, tolerance, threshold):
    """Check both settings are present as actual integers."""
    assert type(values[CONF_BRIGHTNESS_TOLERANCE]) is int
    assert type(values[CONF_MANUAL_BRIGHTNESS_THRESHOLD]) is int
    assert values[CONF_BRIGHTNESS_TOLERANCE] == tolerance
    assert values[CONF_MANUAL_BRIGHTNESS_THRESHOLD] == threshold


def _assert_configuration(hass, entry, tolerance, threshold):
    switch = _switch(hass, entry)
    assert switch._brightness_tolerance == tolerance
    assert switch._manual_brightness_threshold == threshold
    state = hass.states.get(switch.entity_id)
    assert state is not None
    _assert_brightness_settings(state.attributes["configuration"], tolerance, threshold)


def _advanced_fields(result):
    fields = to_field_list(
        result["data_schema"],
        custom_serializer=cv.custom_serializer,
    )
    advanced = next(field for field in fields if field["name"] == "advanced")
    assert advanced["type"] == "expandable"
    assert advanced["expanded"] is False
    return {field["name"]: field for field in advanced["schema"]}


async def test_yaml_import_applies_brightness_settings(hass):
    """Use canonical integers in a real YAML-managed profile."""
    entry = await _load_yaml_profile(
        hass,
        {
            CONF_BRIGHTNESS_TOLERANCE: "10",
            CONF_MANUAL_BRIGHTNESS_THRESHOLD: 0.0,
        },
    )
    _assert_brightness_settings(entry.data, 10, 0)
    _assert_configuration(hass, entry, 10, 0)
    assert (await hass.config_entries.options.async_init(entry.entry_id)).get(
        "data_schema",
    ) is None


async def test_legacy_profile_sliders_and_options_round_trip(hass):
    """Restore defaults for older profiles and persist distinct slider values."""
    entry = await _load_profile(hass)
    _assert_configuration(hass, entry, 2, 25)
    assert all(
        key not in entry.data and key not in entry.options
        for key, _, _ in BRIGHTNESS_SETTINGS
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    fields = _advanced_fields(result)
    for key, maximum, default in BRIGHTNESS_SETTINGS:
        assert fields[key]["default"] == default
        assert fields[key]["selector"]["number"] == {
            "min": 0,
            "max": maximum,
            "step": 1,
            "mode": "slider",
        }

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            "advanced": {
                CONF_BRIGHTNESS_TOLERANCE: 4.0,
                CONF_MANUAL_BRIGHTNESS_THRESHOLD: "50",
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert "advanced" not in entry.options
    _assert_brightness_settings(entry.options, 4, 50)
    await hass.async_block_till_done()
    _assert_configuration(hass, entry, 4, 50)
    reopened = await hass.config_entries.options.async_init(entry.entry_id)
    reopened_fields = _advanced_fields(reopened)
    assert reopened_fields[CONF_BRIGHTNESS_TOLERANCE]["default"] == 4
    assert reopened_fields[CONF_MANUAL_BRIGHTNESS_THRESHOLD]["default"] == 50


@pytest.mark.parametrize("source", ["ui_options", "legacy_data", "yaml"])
async def test_duplicate_profile_copies_brightness_options(hass, source):
    """Copy the effective brightness settings from any profile source."""
    settings = {
        CONF_BRIGHTNESS_TOLERANCE: 0,
        CONF_MANUAL_BRIGHTNESS_THRESHOLD: 37,
    }
    stale_settings = {
        CONF_BRIGHTNESS_TOLERANCE: 9,
        CONF_MANUAL_BRIGHTNESS_THRESHOLD: 3,
    }
    if source == "yaml":
        entry = await _load_yaml_profile(hass, settings)
        hass.config_entries.async_update_entry(entry, options=stale_settings)
        await hass.async_block_till_done()
    elif source == "legacy_data":
        entry = await _load_profile(hass, data=settings)
    else:
        entry = await _load_profile(
            hass,
            data=stale_settings,
            options=settings,
        )
    _assert_configuration(hass, entry, 0, 37)
    original_options = dict(entry.options)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    assert result["step_id"] == "menu"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"action": entry.entry_id},
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: "Duplicate Brightness"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cloned_entry = result["result"]
    assert cloned_entry.entry_id != entry.entry_id
    assert cloned_entry.source != SOURCE_IMPORT
    assert cloned_entry.options == settings
    assert entry.options == original_options
    clone = _switch(hass, cloned_entry)
    assert clone._brightness_tolerance == 0
    assert clone._manual_brightness_threshold == 37


@pytest.mark.parametrize(
    ("key", "maximum"),
    [(key, maximum) for key, maximum, _ in BRIGHTNESS_SETTINGS],
)
@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param(-1, id="negative"),
        pytest.param("above_maximum", id="above-maximum"),
        pytest.param(3.5, id="fraction"),
        pytest.param(True, id="boolean"),
        pytest.param(None, id="null"),
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("inf"), id="infinity"),
        pytest.param("1e0", id="exponent-string"),
        pytest.param("1.0", id="decimal-point-string"),
        pytest.param("None", id="optional-time-sentinel"),
    ],
)
async def test_brightness_settings_reject_invalid_input(
    hass,
    key,
    maximum,
    invalid,
):
    """Reject each malformed value in YAML, a service payload, and the GUI."""
    value = maximum + 1 if invalid == "above_maximum" else invalid
    payload = {key: value}
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({DOMAIN: payload})
    with pytest.raises(vol.Invalid):
        vol.Schema(change_switch_settings_schema())(payload)

    entry = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: PROFILE_NAME})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with pytest.raises(InvalidData) as error:
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={"advanced": payload},
        )
    assert key in error.value.path
    assert not entry.options


async def test_change_switch_settings_preserves_manual_control(hass):
    """Apply partial updates and restore configured and factory defaults."""
    light = "light.brightness_settings"
    hass.states.async_set(light, STATE_OFF)
    configured = {
        CONF_BRIGHTNESS_TOLERANCE: 4,
        CONF_MANUAL_BRIGHTNESS_THRESHOLD: 30,
    }
    entry = await _load_profile(hass, data={CONF_LIGHTS: [light]}, options=configured)
    entity_id = _switch(hass, entry).entity_id
    descriptions = await async_get_all_descriptions(hass)
    fields = descriptions[DOMAIN][SERVICE_CHANGE_SWITCH_SETTINGS]["fields"]
    for key, maximum, _ in BRIGHTNESS_SETTINGS:
        assert fields[key]["selector"]["number"] == {
            "min": 0,
            "max": maximum,
            "step": 1,
            "mode": "slider",
        }
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: entity_id, "manual_control": "brightness"},
        blocking=True,
    )

    async def change(**settings):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {ATTR_ENTITY_ID: entity_id, **settings},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert hass.states.get(entity_id).attributes["manual_control_brightness"] == [
            light,
        ]

    _assert_configuration(hass, entry, 4, 30)
    await change(**{CONF_BRIGHTNESS_TOLERANCE: "0"})
    _assert_configuration(hass, entry, 0, 30)
    await change(use_defaults="current", **{CONF_MANUAL_BRIGHTNESS_THRESHOLD: 50.0})
    _assert_configuration(hass, entry, 0, 50)
    with pytest.raises(INVALID_SERVICE_DATA):
        await change(
            **{CONF_BRIGHTNESS_TOLERANCE: 10, CONF_MANUAL_BRIGHTNESS_THRESHOLD: True},
        )
    _assert_configuration(hass, entry, 0, 50)
    await change(use_defaults="configuration")
    _assert_configuration(hass, entry, 4, 30)
    await change(use_defaults="factory", **{CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True})
    _assert_configuration(hass, entry, 2, 25)
    assert entry.options == configured
