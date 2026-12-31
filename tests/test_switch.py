"""Tests for Adaptive Lighting switches."""

# pylint: disable=protected-access
import asyncio
import contextlib
import datetime
import logging
from copy import deepcopy
from random import randint
from typing import Any
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import homeassistant.util.dt as dt_util
import pytest
import ulid_transform
import voluptuous.error
from flaky import flaky
from homeassistant import core
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    AdaptationData,
    LightControlAttributes,
    _create_service_call_data_iterator,
)
from homeassistant.components.adaptive_lighting.color_and_brightness import (
    color_temperature_to_planckian_xy,
    lerp_color_hsv,
)
from homeassistant.components.adaptive_lighting.const import (
    ADAPT_BRIGHTNESS_SWITCH,
    ADAPT_COLOR_SWITCH,
    ATTR_ADAPT_BRIGHTNESS,
    ATTR_ADAPT_COLOR,
    ATTR_ADAPTIVE_LIGHTING_MANAGER,
    ATTR_SETTINGS_OVERRIDE_UNTIL,
    CONF_ADAPT_DELAY,
    CONF_ADAPT_ONLY_ON_BARE_TURN_ON,
    CONF_ADAPT_UNTIL_SLEEP,
    CONF_AUTORESET_CONTROL,
    CONF_BRIGHTNESS_MODE,
    CONF_BRIGHTNESS_MODE_TIME_DARK,
    CONF_BRIGHTNESS_MODE_TIME_LIGHT,
    CONF_COLOR_TEMP_MODE,
    CONF_COLOR_TEMP_MODE_TIME_DARK,
    CONF_COLOR_TEMP_MODE_TIME_LIGHT,
    CONF_DETECT_COLOR_MODE_CHANGES,
    CONF_DETECT_NON_HA_CHANGES,
    CONF_DURATION,
    CONF_EXPAND_LIGHT_GROUPS,
    CONF_INCLUDE_CONFIG_IN_ATTRIBUTES,
    CONF_INITIAL_TRANSITION,
    CONF_INTERVAL,
    CONF_MANUAL_CONTROL,
    CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MIN_SUNRISE_TIME,
    CONF_MULTI_LIGHT_INTERCEPT,
    CONF_ONLY_ONCE,
    CONF_PREFER_RGB_COLOR,
    CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE,
    CONF_SEND_SPLIT_DELAY,
    CONF_SEPARATE_TURN_ON_COMMANDS,
    CONF_SKIP_REDUNDANT_COMMANDS,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SLEEP_RGB_COLOR,
    CONF_SLEEP_RGB_OR_COLOR_TEMP,
    CONF_SLEEP_TRANSITION,
    CONF_SUNRISE_OFFSET,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_TIME,
    CONF_TAKE_OVER_CONTROL,
    CONF_TAKE_OVER_CONTROL_MODE,
    CONF_TRANSITION,
    CONF_TURN_ON_LIGHTS,
    CONF_USE_DEFAULTS,
    CONF_USE_XY_FOR_COLOR_TEMP,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_NAME,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SLEEP_RGB_COLOR,
    DOMAIN,
    INTENSITY_NUMBER,
    SERVICE_APPLY,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_SET_MANUAL_CONTROL,
    SLEEP_MODE_SWITCH,
    TURNING_OFF_DELAY,
    UNDO_UPDATE_LISTENER,
    TakeOverControlMode,
)
from homeassistant.components.adaptive_lighting.hass_utils import (
    setup_service_call_interceptor,
)
from homeassistant.components.adaptive_lighting.switch import (
    CONF_INTERCEPT,
    AdaptiveLightingManager,
    AdaptiveSwitch,
    SimpleSwitch,
    _AsyncSingleShotTimer,
    _attributes_have_changed,
    _expand_light_groups,
    _turn_off_transition,
    color_difference_redmean,
    create_context,
    is_our_context,
    is_our_context_id,
    short_hash,
    validate,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    SERVICE_TURN_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
    preprocess_turn_on_alternatives,
)
from homeassistant.components.light import DATA_COMPONENT as LIGHT_COMPONENT
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.template import light as template_light
from homeassistant.components.template.light import StateLightEntity as LightTemplate
from homeassistant.config_entries import SOURCE_IMPORT, SOURCE_USER, ConfigEntryState
from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    ATTR_SERVICE_DATA,
    ATTR_SUPPORTED_FEATURES,
    CONF_LIGHTS,
    CONF_NAME,
    CONF_PARAMS,
    EVENT_CALL_SERVICE,
    EVENT_STATE_CHANGED,
    SERVICE_TOGGLE,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCategory,
)
from homeassistant.core import (
    Context,
    CoreState,
    Event,
    HomeAssistant,
    ServiceCall,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry
from homeassistant.helpers import target as target_helper
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.setup import async_setup_component
from homeassistant.util.color import (
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
    color_temperature_to_hs,
    color_temperature_to_rgb,
    color_xy_to_hs,
)

# HA 2026.11 moved the test helpers from `tests` into the `pytest_homeassistant` package.
try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_time_changed,
        async_mock_service,
        mock_restore_cache,
    )
except ImportError:
    from tests.common import (
        MockConfigEntry,
        async_fire_time_changed,
        async_mock_service,
        mock_restore_cache,
    )

# HA 2026.6 removed the legacy `light: platform: template` YAML format
# (home-assistant/core#169615); use the modern `template:` format there.
LEGACY_TEMPLATE_LIGHTS = hasattr(template_light, "PLATFORM_SCHEMA")

# HA 2026.11 added an `exclude` block to service call targets.
TARGET_EXCLUDE = hasattr(target_helper, "async_extract_excluded_entity_ids")

_LOGGER = logging.getLogger(__name__)

SUNRISE = datetime.datetime(
    year=2020,
    month=10,
    day=17,
    hour=6,
)
SUNSET = datetime.datetime(
    year=2020,
    month=10,
    day=17,
    hour=22,
)

LAT_LONG_TZS = [
    (39, -1, "Europe/Madrid"),
    (60, 50, "GMT"),
    (55, 13, "Europe/Copenhagen"),
    (52.379189, 4.899431, "Europe/Amsterdam"),
    (32.87336, -117.22743, "US/Pacific"),
]

ENTITY_LIGHT_1 = "light.light_1"
ENTITY_LIGHT_2 = "light.light_2"
ENTITY_LIGHT_3 = "light.light_3"
_SWITCH_FMT = f"{SWITCH_DOMAIN}.{DOMAIN}"
ENTITY_SWITCH = f"{_SWITCH_FMT}_{DEFAULT_NAME}"
ENTITY_SLEEP_MODE_SWITCH = f"{_SWITCH_FMT}_{DEFAULT_NAME}_sleep_mode"
ENTITY_ADAPT_BRIGHTNESS_SWITCH = f"{_SWITCH_FMT}_{DEFAULT_NAME}_adapt_brightness"
ENTITY_ADAPT_COLOR_SWITCH = f"{_SWITCH_FMT}_{DEFAULT_NAME}_adapt_color"
ENTITY_INTENSITY_NUMBER = f"{NUMBER_DOMAIN}.{DOMAIN}_{DEFAULT_NAME}_intensity"

ORIG_TIMEZONE = dt_util.DEFAULT_TIME_ZONE


def create_random_context() -> str:
    return Context(id=ulid_transform.ulid_now(), parent_id=None)


@pytest.fixture
def reset_time_zone():
    """Reset time zone."""
    yield
    dt_util.DEFAULT_TIME_ZONE = ORIG_TIMEZONE


@pytest.fixture
async def cleanup(hass):
    yield
    manager: AdaptiveLightingManager = hass.data[DOMAIN][ATTR_ADAPTIVE_LIGHTING_MANAGER]
    for timer in manager.auto_reset_manual_control_timers.values():
        timer.cancel()
    for timer in manager.transition_timers.values():
        timer.cancel()
    for task in manager.adaptation_tasks:
        task.cancel()


def enable_intensity_entity(hass, entry: MockConfigEntry) -> None:
    """Enable the number in the registry before setting up or reloading a profile."""
    registry = entity_registry.async_get(hass)
    name = entry.data[CONF_NAME]
    number = registry.async_get_or_create(
        NUMBER_DOMAIN,
        DOMAIN,
        f"{name}_intensity",
        config_entry=entry,
        suggested_object_id=f"{DOMAIN}_{name}_intensity",
    )
    if number.disabled:
        registry.async_update_entity(number.entity_id, disabled_by=None)


async def setup_switch(
    hass,
    extra_data,
    *,
    intensity_enabled: bool = False,
) -> tuple[MockConfigEntry, AdaptiveSwitch]:
    """Create the switch entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_NAME: DEFAULT_NAME,
            CONF_INTERCEPT: False,
            **extra_data,
        },
    )
    entry.add_to_hass(hass)
    if intensity_enabled:
        enable_intensity_entity(hass, entry)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    switch = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    return entry, switch


async def setup_lights(hass: HomeAssistant, with_group: bool = False):
    """Set up 3 light entities using the 'template' platform."""
    n = 3 if not with_group else 5  # last 2 will be put in a group

    group_platform = {
        "platform": "group",
        "entities": ["light.light_4", "light.light_5"],
        "name": "Light Group",
        "unique_id": "light_group",
        "all": "false",
    }

    if LEGACY_TEMPLATE_LIGHTS:
        template_lights = {
            f"light_{i}": {
                "unique_id": f"light_{i}",
                "friendly_name": f"light_{i}",
                "turn_on": None,
                "turn_off": None,
                "set_level": None,
                "set_temperature": None,
                "set_color": None,
            }
            for i in range(1, n + 1)
        }
        template_lights["light_3"]["supports_transition_template"] = True
        platforms = [{"platform": "template", "lights": template_lights}]
        if with_group:
            platforms.append(group_platform)
        await async_setup_component(
            hass,
            LIGHT_DOMAIN,
            {LIGHT_DOMAIN: platforms},
        )
    else:
        if with_group:
            # Setting up `template` below also sets up the `light` domain,
            # after which `async_setup_component(hass, LIGHT_DOMAIN, ...)`
            # would be a no-op, so the group platform must be set up first.
            await async_setup_component(
                hass,
                LIGHT_DOMAIN,
                {LIGHT_DOMAIN: [group_platform]},
            )
        modern_lights = [
            {
                "name": f"light_{i}",
                "unique_id": f"light_{i}",
                "turn_on": None,
                "turn_off": None,
                "set_level": None,
                "set_temperature": None,
                "set_hs": None,
            }
            for i in range(1, n + 1)
        ]
        modern_lights[2]["supports_transition"] = "{{ true }}"
        await async_setup_component(
            hass,
            "template",
            {"template": {"light": modern_lights}},
        )
    await hass.async_block_till_done()

    if with_group:
        state = hass.states.get("light.light_group")
        assert state.attributes["entity_id"] == ["light.light_4", "light.light_5"]

    platform = async_get_platforms(hass, "template")
    lights = list(platform[0].entities.values())

    await lights[0].async_turn_on()
    await lights[1].async_turn_on()
    for light in lights[2:]:
        await light.async_turn_off()

    for light in lights:
        set_light_brightness(light, 255)
        light._attr_color_temp = 250
        light.async_write_ha_state()

    assert all(hass.states.get(light.entity_id) is not None for light in lights)
    return lights


def set_light_brightness(light: LightTemplate, brightness: int) -> None:
    """Set brightness across Home Assistant template light internals."""
    if hasattr(light, "_brightness"):
        light._brightness = brightness
    light._attr_brightness = brightness


def set_light_color_mode(light: LightTemplate, mode: ColorMode) -> None:
    """Set a template light's sole supported color mode."""
    if hasattr(light, "_supported_color_modes"):
        light._supported_color_modes = {mode}
        light._color_mode = mode
    else:
        light._attr_supported_color_modes = {mode}
        light._attr_color_mode = mode
    light.async_write_ha_state()


async def setup_lights_and_switch(
    hass,
    extra_conf=None,
    all_lights: bool = False,
) -> tuple[AdaptiveSwitch, list[LightTemplate]]:
    """Create switch and demo lights."""
    # Setup demo lights and turn on
    lights_instances = await setup_lights(hass)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )

    # Setup switch
    lights = [
        ENTITY_LIGHT_1,
        ENTITY_LIGHT_2,
    ]

    if all_lights:
        lights.append(ENTITY_LIGHT_3)

    assert all(hass.states.get(light) is not None for light in lights)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: lights,
            CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
            CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_PREFER_RGB_COLOR: False,
            CONF_MIN_COLOR_TEMP: 2500,  # to not coincide with sleep_color_temp
            **(extra_conf or {}),
        },
    )
    await hass.async_block_till_done()
    return switch, lights_instances


# see https://github.com/home-assistant/core/blob/dev/homeassistant/scripts/benchmark/__init__.py
# basically just search the repo for EVENT_STATE_CHANGED look for how it's fired.
def create_transition_events(
    light: str,
    state: State,
    last: dict | None = None,
    current: dict | None = None,
    total_events: int = 4,
) -> list[dict]:
    assert light is not None
    all_events = []
    for i in range(1, total_events):
        # Build basic event data.
        attributes = {}

        # The first state change always has the context from our integration.
        # That one will not be in all_events.
        # It's very possible it stores the parent_id though.
        # If it stores the parent_id in all situations, there's a great improvement
        # that could added in future updates.

        # Simulate the events the bulb would send to HASS.
        last_brightness = last.get(ATTR_BRIGHTNESS) or state[ATTR_BRIGHTNESS]
        current_brightness = current.get(ATTR_BRIGHTNESS)
        if (
            last_brightness
            and current_brightness
            and last_brightness != current_brightness
        ):
            diff = (current_brightness - last_brightness) * (i / total_events)
            attributes[ATTR_BRIGHTNESS] = last_brightness + diff
        elif current_brightness:
            attributes[ATTR_BRIGHTNESS] = current_brightness
        current_kelvin = current.get(ATTR_COLOR_TEMP_KELVIN)
        last_kelvin = last.get(ATTR_COLOR_TEMP_KELVIN) or state[ATTR_COLOR_TEMP_KELVIN]
        if last_kelvin and current_kelvin and last_kelvin != current_kelvin:
            diff = (current_kelvin - last_kelvin) * (i / total_events)
            attributes[ATTR_COLOR_TEMP_KELVIN] = last_kelvin + diff
        elif current_kelvin:
            attributes[ATTR_COLOR_TEMP_KELVIN] = current_kelvin

        # Pack event
        event_data = {
            ATTR_ENTITY_ID: light,
            "old_state": State(light, "on", attributes=last),
            "new_state": State(
                light,
                "on",
                attributes=attributes,
                context=create_random_context(),
            ),
        }
        all_events.append(event_data)
    return all_events


async def test_adaptive_lighting_switches(hass):
    """Test switches created for adaptive_lighting integration."""
    entry, switch = await setup_switch(hass, {})

    assert len(hass.states.async_entity_ids(SWITCH_DOMAIN)) == 4
    assert set(hass.states.async_entity_ids(SWITCH_DOMAIN)) == {
        switch.entity_id,
        switch.sleep_mode_switch.entity_id,
        switch.adapt_color_switch.entity_id,
        switch.adapt_brightness_switch.entity_id,
    }
    assert ATTR_ADAPTIVE_LIGHTING_MANAGER in hass.data[DOMAIN]
    assert entry.entry_id in hass.data[DOMAIN]
    assert len(hass.data[DOMAIN].keys()) == 2

    data = hass.data[DOMAIN][entry.entry_id]
    assert SLEEP_MODE_SWITCH in data
    assert SWITCH_DOMAIN in data
    assert ADAPT_COLOR_SWITCH in data
    assert ADAPT_BRIGHTNESS_SWITCH in data
    assert UNDO_UPDATE_LISTENER in data
    assert INTENSITY_NUMBER not in data
    assert len(data) == 5


async def test_simple_switch_names_are_translatable(hass):
    """The Sleep Mode / Adapt Color / Adapt Brightness names come from translations."""
    await setup_switch(hass, {})
    registry = entity_registry.async_get(hass)
    for entity_id, key, name in (
        (ENTITY_SLEEP_MODE_SWITCH, "sleep_mode", "Sleep Mode"),
        (ENTITY_ADAPT_COLOR_SWITCH, "adapt_color", "Adapt Color"),
        (ENTITY_ADAPT_BRIGHTNESS_SWITCH, "adapt_brightness", "Adapt Brightness"),
    ):
        assert registry.async_get(entity_id).translation_key == key
        friendly_name = hass.states.get(entity_id).attributes["friendly_name"]
        assert friendly_name.endswith(f" {name}")


def async_process_ha_core_config(hass, config):
    """Set up the Home Assistant configuration."""
    try:
        # ha >= "2023.11.0"
        from homeassistant.core_config import async_process_ha_core_config

        return async_process_ha_core_config(hass, config)
    except ModuleNotFoundError:
        import homeassistant.config as config_util

        return config_util.async_process_ha_core_config(hass, config)


@pytest.mark.parametrize(("lat", "long", "timezone"), LAT_LONG_TZS)
async def test_adaptive_lighting_time_zones_with_default_settings(
    hass,
    lat,
    long,
    timezone,
    reset_time_zone,  # pylint: disable=redefined-outer-name
):
    """Test setting up the Adaptive Lighting switches with different timezones."""
    await async_process_ha_core_config(
        hass,
        {"latitude": lat, "longitude": long, "time_zone": timezone, "country": "US"},
    )
    _, switch = await setup_switch(hass, {})
    # Shouldn't raise an exception ever
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
    )


@pytest.mark.parametrize(("lat", "long", "timezone"), LAT_LONG_TZS)
async def test_adaptive_lighting_time_zones_and_sun_settings(
    hass,
    lat,
    long,
    timezone,
    reset_time_zone,  # pylint: disable=redefined-outer-name
):
    """Test setting up the Adaptive Lighting switches with different timezones.

    Also test the (sleep) brightness and color temperature settings.
    """
    await async_process_ha_core_config(
        hass,
        {"latitude": lat, "longitude": long, "time_zone": timezone, "country": "US"},
    )
    _, switch = await setup_switch(
        hass,
        {
            CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
            CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
        },
    )

    context = switch.create_context("test")  # needs to be passed to update method
    min_color_temp = switch._sun_light_settings.min_color_temp

    sunset = SUNSET.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)

    before_sunset = sunset - datetime.timedelta(hours=1)
    after_sunset = sunset + datetime.timedelta(hours=1)
    sunrise = SUNRISE.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunrise = sunrise - datetime.timedelta(hours=1)
    after_sunrise = sunrise + datetime.timedelta(hours=1)

    async def patch_time_and_update(time):
        with patch(
            "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
            return_value=time,
        ):
            await switch._update_attrs_and_maybe_adapt_lights(context=context)
            await hass.async_block_till_done()

    # At sunset the brightness should be max and color_temp at the smallest value
    await patch_time_and_update(sunset)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp

    # One hour before sunset the brightness should be max and color_temp
    # not at the smallest value yet.
    await patch_time_and_update(before_sunset)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] > min_color_temp

    # One hour after sunset the brightness should be down
    await patch_time_and_update(after_sunset)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] < DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp

    # At sunrise the brightness should be max and color_temp at the smallest value
    await patch_time_and_update(sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp

    # One hour before sunrise the brightness should smaller than max
    # and color_temp at the min value.
    await patch_time_and_update(before_sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] < DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp

    # One hour after sunrise the brightness should be up
    await patch_time_and_update(after_sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] > min_color_temp

    # Turn on sleep mode which make the brightness and color_temp
    # deterministic regardless of the time
    await switch.sleep_mode_switch.async_turn_on()
    await switch._update_attrs_and_maybe_adapt_lights(context=context)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_SLEEP_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == DEFAULT_SLEEP_COLOR_TEMP


async def test_light_settings(hass):
    """Test that light settings are correctly applied."""
    switch, _ = await setup_lights_and_switch(hass)
    lights = switch.lights

    # Turn on "sleep mode"
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    light_states = [hass.states.get(light) for light in lights]
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] == round(
            255 * switch._settings[ATTR_BRIGHTNESS_PCT] / 100,
        )
        last_service_data = switch.manager.last_service_data[state.entity_id]
        assert state.attributes[ATTR_BRIGHTNESS] == last_service_data[ATTR_BRIGHTNESS]
        assert (
            state.attributes[ATTR_COLOR_TEMP_KELVIN]
            == last_service_data[ATTR_COLOR_TEMP_KELVIN]
        )

    # Turn off "sleep mode"
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Test with different times
    sunset = SUNSET.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunset = sunset - datetime.timedelta(hours=1)
    after_sunset = sunset + datetime.timedelta(hours=1)
    sunrise = SUNRISE.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunrise = sunrise - datetime.timedelta(hours=1)
    after_sunrise = sunrise + datetime.timedelta(hours=1)

    context = switch.create_context("test")  # needs to be passed to update method

    async def patch_time_and_get_updated_states(time):
        with patch(
            "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
            return_value=time,
        ):
            await switch._update_attrs_and_maybe_adapt_lights(
                context=context,
                transition=0,
                force=True,
            )
            await hass.async_block_till_done()
            return [hass.states.get(light) for light in lights]

    def assert_expected_color_temp(state):
        last_service_data = switch.manager.last_service_data[state.entity_id]
        assert (
            state.attributes[ATTR_COLOR_TEMP_KELVIN]
            == last_service_data[ATTR_COLOR_TEMP_KELVIN]
        )

    # At sunset the brightness should be max and color_temp at the smallest value
    light_states = await patch_time_and_get_updated_states(sunset)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] == 255
        assert_expected_color_temp(state)

    # One hour before sunset the brightness should be max and color_temp
    # not at the smallest value yet.
    light_states = await patch_time_and_get_updated_states(before_sunset)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] == 255
        assert_expected_color_temp(state)

    # One hour after sunset the brightness should be down
    light_states = await patch_time_and_get_updated_states(after_sunset)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] < 255
        assert_expected_color_temp(state)

    # At sunrise the brightness should be max and color_temp at the smallest value
    light_states = await patch_time_and_get_updated_states(sunrise)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] == 255
        assert_expected_color_temp(state)

    # One hour before sunrise the brightness should smaller than max
    # and color_temp at the min value.
    light_states = await patch_time_and_get_updated_states(before_sunrise)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] < 255
        assert_expected_color_temp(state)

    # One hour after sunrise the brightness should be up
    light_states = await patch_time_and_get_updated_states(after_sunrise)
    for state in light_states:
        assert state.attributes[ATTR_BRIGHTNESS] == 255
        assert_expected_color_temp(state)


async def test_manager_not_tracking_untracked_lights(hass):
    """Test that lights that are not in a Adaptive Lighting switch aren't tracked."""
    switch, _ = await setup_lights_and_switch(hass)
    light = ENTITY_LIGHT_3
    assert light not in switch.lights
    for state in [True, False]:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: light},
            blocking=True,
        )
        await switch._update_attrs_and_maybe_adapt_lights(
            context=switch.create_context("test"),
        )
        await hass.async_block_till_done()
    assert light not in switch.manager.lights


@pytest.mark.parametrize("adapt_only_on_bare_turn_on", [True, False])
@pytest.mark.parametrize("proactive_service_call_adaptation", [True, False])
async def test_manual_control(
    hass,
    adapt_only_on_bare_turn_on,
    proactive_service_call_adaptation,
):
    """Test the 'manual control' tracking."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: adapt_only_on_bare_turn_on,
            CONF_INTERCEPT: proactive_service_call_adaptation,
        },
    )
    assert switch._take_over_control
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON

    context = switch.create_context("test")  # needs to be passed to update method
    manual_control = switch.manager.manual_control

    async def update():
        await switch._update_attrs_and_maybe_adapt_lights(context=context, transition=0)
        await hass.async_block_till_done()

    async def turn_light(state, **kwargs):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_1, **kwargs},
            blocking=True,
        )
        _LOGGER.debug("Turn light %s, to %s", "on" if state else "off", kwargs)
        await hass.async_block_till_done()
        await update()

    async def turn_switch(state, entity_id):
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()

    async def change_manual_control(set_to, extra_service_data=None):
        if extra_service_data is None:
            extra_service_data = {CONF_LIGHTS: [ENTITY_LIGHT_1]}
        _LOGGER.debug(f"{switch.manager.manual_control=}")
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_MANUAL_CONTROL: set_to,
                **extra_service_data,
            },
            blocking=True,
        )
        _LOGGER.debug(f"{switch.manager.manual_control=}")
        _LOGGER.debug("Called set_manual_control with %s", set_to)
        await hass.async_block_till_done()
        await update()
        _LOGGER.debug("End of change_manual_control")

    def increased_brightness():
        return max(1, (light._attr_brightness + 100) % 255)

    def increased_color_temp():
        return max(
            (light._attr_color_temp + 100) % light.max_color_temp_kelvin,
            light.min_color_temp_kelvin,
        )

    # Nothing is manually controlled
    await update()
    assert not manual_control[ENTITY_LIGHT_1]
    # Call light.turn_on for ENTITY_LIGHT_1
    await turn_light(True, brightness=increased_brightness())
    # Check that ENTITY_LIGHT_1 is manually controlled
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.BRIGHTNESS
    # Per-attribute state attributes should reflect this
    state_attrs = hass.states.get(switch.entity_id).attributes
    assert ENTITY_LIGHT_1 in state_attrs["manual_control"]
    assert ENTITY_LIGHT_1 in state_attrs["manual_control_brightness"]
    assert ENTITY_LIGHT_1 not in state_attrs["manual_control_color"]
    # Test adaptive_lighting.set_manual_control
    await change_manual_control(False)
    # Check that ENTITY_LIGHT_1 is not manually controlled
    assert not manual_control[ENTITY_LIGHT_1]
    state_attrs = hass.states.get(switch.entity_id).attributes
    assert ENTITY_LIGHT_1 not in state_attrs["manual_control"]
    assert ENTITY_LIGHT_1 not in state_attrs["manual_control_brightness"]
    assert ENTITY_LIGHT_1 not in state_attrs["manual_control_color"]

    # Check that toggling light off to on resets manual control
    await change_manual_control(True)
    assert manual_control[ENTITY_LIGHT_1]
    await turn_light(False)
    assert not manual_control[ENTITY_LIGHT_1], manual_control
    await turn_light(True, brightness=increased_brightness())
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    # Turning on from OFF with brightness:
    # - With adapt_only_on_bare_turn_on=True: SHOULD mark as manually controlled (to preserve scenes)
    # - With adapt_only_on_bare_turn_on=False: should NOT mark (fix for issue #1378)
    if adapt_only_on_bare_turn_on:
        assert (
            manual_control[ENTITY_LIGHT_1] == LightControlAttributes.BRIGHTNESS
        ), manual_control
    else:
        assert not manual_control[ENTITY_LIGHT_1], manual_control
    # Reset for next test
    await turn_light(False)
    await turn_light(True)
    assert not manual_control[ENTITY_LIGHT_1], manual_control
    # Now change brightness while ON - this should always be manual control
    await turn_light(True, brightness=increased_brightness())
    assert (
        manual_control[ENTITY_LIGHT_1] == LightControlAttributes.BRIGHTNESS
    ), manual_control

    # Toggling the main or sleep switch resets manual control by default.
    for entity_id in [switch.entity_id, switch.sleep_mode_switch.entity_id]:
        await change_manual_control(True)
        assert manual_control[ENTITY_LIGHT_1]
        await turn_switch(False, entity_id)
        await turn_switch(True, entity_id)
        assert not manual_control[ENTITY_LIGHT_1]

    # Check that manual control is still enabled if set while bulb is off.
    # Test issue #37
    await turn_light(False)
    await change_manual_control(True)
    await turn_light(True)
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.ALL

    # Check that when 'adapt_brightness' is off, changing the brightness
    # doesn't mark it as manually controlled but changing color_temp
    # does
    await turn_light(False)
    await turn_light(True)  # reset manually controlled status
    assert not manual_control[ENTITY_LIGHT_1]
    await switch.adapt_brightness_switch.async_turn_off()
    await turn_light(True, brightness=increased_brightness())
    assert not manual_control[ENTITY_LIGHT_1]
    mired_range = (light.min_color_temp_kelvin, light.max_color_temp_kelvin)
    kelvin_range = (
        color_temperature_mired_to_kelvin(mired_range[1]),
        color_temperature_mired_to_kelvin(mired_range[0]),
    )
    ptp_kelvin = kelvin_range[1] - kelvin_range[0]
    await turn_light(
        True,
        color_temp_kelvin=(light._attr_color_temp + 100) % ptp_kelvin,
    )
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.COLOR
    await switch.adapt_brightness_switch.async_turn_on()  # turn on again

    # Check that when 'adapt_color' is off, changing the color
    # doesn't mark it as manually controlled but changing brightness
    # does
    await turn_light(False)  # reset manually controlled status
    await turn_light(True)
    assert not manual_control[ENTITY_LIGHT_1]
    await switch.adapt_color_switch.async_turn_off()
    await turn_light(True, color_temp_kelvin=increased_color_temp())
    assert not manual_control[ENTITY_LIGHT_1]
    await turn_light(True, brightness=increased_brightness())
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.BRIGHTNESS

    # Check that when 'adapt_color' adapt_brightness are both off
    # nothing marks it as manually controlled
    await turn_light(False)  # reset manually controlled status
    await turn_light(True)
    await switch.adapt_color_switch.async_turn_off()
    await switch.adapt_brightness_switch.async_turn_off()
    assert not manual_control[ENTITY_LIGHT_1]
    await turn_light(True, color_temp_kelvin=increased_color_temp())
    await turn_light(True, brightness=increased_brightness())
    await turn_light(
        True,
        color_temp_kelvin=increased_color_temp(),
        brightness=increased_brightness(),
    )
    assert not manual_control[ENTITY_LIGHT_1]
    # Turn switches on again
    await switch.adapt_color_switch.async_turn_on()
    await switch.adapt_brightness_switch.async_turn_on()

    # Check that when no lights are specified, all are reset
    await change_manual_control(True, {CONF_LIGHTS: switch.lights})
    assert all(manual_control[eid] for eid in switch.lights)
    # do not pass "lights" so reset all
    await change_manual_control(False, {})
    assert all(not manual_control[eid] for eid in switch.lights)

    # Turn off light and turn on using adaptive_lighting.apply
    await turn_light(False)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_TURN_ON_LIGHTS: True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    assert not manual_control[ENTITY_LIGHT_1]

    # Check that manual control `True` sets all attributes
    await change_manual_control(False)
    assert not manual_control[ENTITY_LIGHT_1]
    await change_manual_control(True)
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.ALL
    state_attrs = hass.states.get(switch.entity_id).attributes
    assert state_attrs["manual_control_brightness"] == [ENTITY_LIGHT_1]
    assert state_attrs["manual_control_color"] == [ENTITY_LIGHT_1]

    # Check that manual control `False` unsets all attributes
    await change_manual_control(False)
    assert not manual_control[ENTITY_LIGHT_1]

    # Check that manual control attributes can be selectively set
    await change_manual_control("brightness")
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.BRIGHTNESS
    await change_manual_control("color")
    assert manual_control[ENTITY_LIGHT_1] == LightControlAttributes.COLOR
    state_attrs = hass.states.get(switch.entity_id).attributes
    assert state_attrs["manual_control_brightness"] == []
    assert state_attrs["manual_control_color"] == [ENTITY_LIGHT_1]


async def test_sleep_mode_does_not_emit_manual_control_event(hass):
    """Sleep adaptation is internal; only an external change emits manual control."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_INTERCEPT: True,
            CONF_SLEEP_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    events = []
    remove_listener = hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    for service, brightness in [(SERVICE_TURN_ON, 3), (SERVICE_TURN_OFF, 128)]:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == brightness
        assert hass.states.get(switch.entity_id).attributes["manual_control"] == []
        assert events == []

    # Positive control: the same live listener must see a real manual change.
    context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_BRIGHTNESS: 77},
        context=context,
        blocking=True,
    )
    await hass.async_block_till_done()
    remove_listener()
    assert len(events) == 1
    assert events[0].context == context
    assert events[0].data == {
        ATTR_ENTITY_ID: ENTITY_LIGHT_1,
        SWITCH_DOMAIN: switch.entity_id,
        CONF_MANUAL_CONTROL: LightControlAttributes.BRIGHTNESS,
    }


@pytest.mark.parametrize("shared", [False, True], ids=["exclusive", "shared"])
async def test_reload_keeps_manual_control_and_timer(hass, cleanup, freezer, shared):
    """Reloading an on profile is not a user toggle, even for a shared light."""
    await setup_lights(hass)
    settings = {
        CONF_LIGHTS: [ENTITY_LIGHT_1],
        CONF_AUTORESET_CONTROL: 60,
        CONF_INITIAL_TRANSITION: 0,
        CONF_TRANSITION: 0,
        CONF_MIN_BRIGHTNESS: 50,
        CONF_MAX_BRIGHTNESS: 50,
        CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_ALL,
    }
    entry, switch = await setup_switch(hass, settings)
    profiles = []
    if shared:
        _, sibling = await setup_switch(hass, {**settings, CONF_NAME: "sibling"})
        profiles.append(sibling)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_BRIGHTNESS: 77},
        blocking=True,
    )
    await hass.async_block_till_done()
    timer = switch.manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    task = timer.task
    freezer.tick(10)
    calls = _track_adaptive_light_calls(hass)

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    reloaded = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert reloaded is not switch
    for profile in [reloaded, *profiles]:
        state = hass.states.get(profile.entity_id)
        assert state.state == STATE_ON
        assert state.attributes["manual_control_brightness"] == [ENTITY_LIGHT_1]
        assert state.attributes["manual_control_color"] == []
    assert hass.states.get(reloaded.entity_id).attributes[
        "autoreset_time_remaining"
    ] == {ENTITY_LIGHT_1: 50}
    assert reloaded.manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1] is timer
    assert timer.task is task
    assert timer.is_running()
    assert not calls
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 77

    # Explicit toggles must still release manual control and adapt the light.
    for service in (SERVICE_TURN_OFF, SERVICE_TURN_ON):
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {ATTR_ENTITY_ID: reloaded.entity_id},
            blocking=True,
        )
    await hass.async_block_till_done()
    state = hass.states.get(reloaded.entity_id)
    assert state.attributes["manual_control"] == []
    assert state.attributes["autoreset_time_remaining"] == {}
    assert not timer.is_running()
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize("mode", list(TakeOverControlMode))
async def test_reload_keeps_physical_change_detection(hass, cleanup, freezer, mode):
    """A paused light should still renew its timeout on a new physical change."""
    light, *_ = await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [light.entity_id],
            CONF_AUTORESET_CONTROL: 60,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
        },
    )
    set_light_brightness(light, 77)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert switch.extra_state_attributes["manual_control_brightness"] == [
        light.entity_id,
    ]
    assert switch.extra_state_attributes["autoreset_time_remaining"] == {
        light.entity_id: 60,
    }

    freezer.tick(10)
    assert await hass.config_entries.async_reload(entry.entry_id)
    reloaded = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    await reloaded._async_update_at_interval_action()
    assert reloaded.extra_state_attributes["autoreset_time_remaining"] == {
        light.entity_id: 50,
    }

    set_light_brightness(light, 35)
    light.async_write_ha_state()
    await reloaded._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert reloaded.extra_state_attributes["autoreset_time_remaining"] == {
        light.entity_id: 60,
    }
    assert light.brightness == 35


@pytest.mark.parametrize(
    ("sibling_takeover", "sibling_on"),
    [(True, True), (False, True), (True, False)],
    ids=["sibling-takeover", "last-takeover", "sibling-off"],
)
async def test_options_reload_disabling_takeover(hass, sibling_takeover, sibling_on):
    """Release a pause only if no other active profile has takeover enabled."""
    await setup_lights(hass)
    settings = {
        CONF_INITIAL_TRANSITION: 0,
        CONF_TRANSITION: 0,
        CONF_MIN_BRIGHTNESS: 50,
        CONF_MAX_BRIGHTNESS: 50,
    }
    entry, switch = await setup_switch(
        hass,
        {**settings, CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2]},
    )
    _, sibling = await setup_switch(
        hass,
        {
            **settings,
            CONF_NAME: "sibling",
            CONF_LIGHTS: [ENTITY_LIGHT_2],
            CONF_TAKE_OVER_CONTROL: sibling_takeover,
        },
    )
    if not sibling_on:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: sibling.entity_id},
            blocking=True,
        )
    for light in (ENTITY_LIGHT_1, ENTITY_LIGHT_2):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light, ATTR_BRIGHTNESS: 77},
            blocking=True,
        )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes["manual_control_brightness"] == [
        ENTITY_LIGHT_1,
        ENTITY_LIGHT_2,
    ]

    hass.config_entries.async_update_entry(
        entry,
        options={CONF_TAKE_OVER_CONTROL: False},
    )
    await hass.async_block_till_done()

    reloaded = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert reloaded is not switch
    keep_pause = sibling_takeover and sibling_on
    expected_manual = [ENTITY_LIGHT_2] if keep_pause else []
    for profile in (reloaded, sibling):
        if profile.is_on:
            assert (
                profile.extra_state_attributes["manual_control_brightness"]
                == expected_manual
            )
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.get(ENTITY_LIGHT_2).attributes[ATTR_BRIGHTNESS] == (
        77 if keep_pause else 128
    )


@pytest.mark.parametrize(("old_delay", "new_delay"), [(60, 60), (60, 0), (0, 0)])
async def test_options_reload_drops_removed_light(hass, cleanup, old_delay, new_delay):
    """Only retained lights keep their flags and any still-enabled auto-reset."""
    await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2],
            CONF_AUTORESET_CONTROL: old_delay,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
        },
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_MANUAL_CONTROL: "color"},
        blocking=True,
    )
    timers = dict(switch.manager.auto_reset_manual_control_timers)

    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_AUTORESET_CONTROL: new_delay,
            CONF_MIN_BRIGHTNESS: 40,
            CONF_MAX_BRIGHTNESS: 40,
        },
    )
    await hass.async_block_till_done()

    reloaded = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert reloaded is not switch
    attrs = hass.states.get(reloaded.entity_id).attributes
    assert attrs["manual_control_brightness"] == []
    assert attrs["manual_control_color"] == [ENTITY_LIGHT_1]
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 102
    assert hass.states.get(ENTITY_LIGHT_2).attributes[ATTR_BRIGHTNESS] == 128
    assert reloaded.manager.lights == {ENTITY_LIGHT_1}
    assert ENTITY_LIGHT_2 not in reloaded.manager.manual_control
    assert ENTITY_LIGHT_2 not in reloaded.manager.auto_reset_manual_control_times
    expected_timers = {ENTITY_LIGHT_1: timers[ENTITY_LIGHT_1]} if new_delay else {}
    assert reloaded.manager.auto_reset_manual_control_timers == expected_timers
    if old_delay:
        assert not timers[ENTITY_LIGHT_2].is_running()
        assert timers[ENTITY_LIGHT_1].is_running() == bool(new_delay)


@pytest.mark.parametrize("sibling_delay", [0, 3600])
async def test_options_reload_removing_shared_light_reconciles_timer(
    hass,
    cleanup,
    monkeypatch,
    sibling_delay,
):
    """A shared light's old deadline only applies if a remaining owner enables it."""
    await setup_lights(hass)
    delay = 3600
    deadline = asyncio.Event()
    original_sleep = asyncio.sleep

    async def sleep_until_deadline(seconds, *args, **kwargs):
        if seconds == delay:
            await deadline.wait()
        else:
            await original_sleep(seconds, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", sleep_until_deadline)
    settings = {
        CONF_INITIAL_TRANSITION: 0,
        CONF_TRANSITION: 0,
        CONF_MIN_BRIGHTNESS: 50,
        CONF_MAX_BRIGHTNESS: 50,
    }
    shared = ENTITY_LIGHT_2
    entry, switch = await setup_switch(
        hass,
        {
            **settings,
            CONF_LIGHTS: [ENTITY_LIGHT_1, shared],
            CONF_AUTORESET_CONTROL: delay,
        },
    )
    _, sibling = await setup_switch(
        hass,
        {
            **settings,
            CONF_NAME: "sibling",
            CONF_LIGHTS: [shared],
            CONF_AUTORESET_CONTROL: sibling_delay,
        },
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: shared, ATTR_BRIGHTNESS: 77},
        blocking=True,
    )
    await hass.async_block_till_done()
    manager = switch.manager
    timer = manager.auto_reset_manual_control_timers[shared]
    task = timer.task
    assert timer.is_running()
    assert task is not None

    hass.config_entries.async_update_entry(
        entry,
        options={CONF_LIGHTS: [ENTITY_LIGHT_1]},
    )
    await hass.async_block_till_done()
    assert sibling.extra_state_attributes["manual_control_brightness"] == [shared]
    if sibling_delay:
        assert manager.auto_reset_manual_control_timers[shared] is timer
        assert timer.task is task

    deadline.set()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    await hass.async_block_till_done()

    assert sibling.extra_state_attributes["manual_control_brightness"] == (
        [] if sibling_delay else [shared]
    )
    assert hass.states.get(shared).attributes[ATTR_BRIGHTNESS] == (
        128 if sibling_delay else 77
    )
    assert shared not in manager.auto_reset_manual_control_timers
    if not sibling_delay:
        assert task.cancelled()
        assert shared not in manager.auto_reset_manual_control_times
        assert not sibling.extra_state_attributes["autoreset_time_remaining"]


@pytest.mark.parametrize("sibling_delay", [0, 600])
async def test_reload_off_profile_preserves_shared_light_timer(
    hass,
    cleanup,
    sibling_delay,
):
    """Reload an off profile without restarting the active sibling's shared timer."""
    await setup_lights(hass)
    _, sibling = await setup_switch(
        hass,
        {
            CONF_NAME: "sibling",
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_AUTORESET_CONTROL: sibling_delay,
        },
    )
    entry, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_AUTORESET_CONTROL: 3600},
    )
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: switch.entity_id},
        blocking=True,
    )
    manager = sibling.manager
    assert not manager.auto_reset_manual_control_timers
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: sibling.entity_id, CONF_MANUAL_CONTROL: "brightness"},
        blocking=True,
    )
    timer = manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    assert timer.is_running()
    task = timer.task
    start_time = timer.start_time
    assert timer.delay == 3600

    events = []
    remove_listener = hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    forward_setups = hass.config_entries.async_forward_entry_setups

    async def refresh_sibling_before_setup(entry, platforms):
        # A sibling's interval can tick while the resetting profile is absent.
        await sibling._async_update_at_interval_action()
        await forward_setups(entry, platforms)

    with patch.object(
        hass.config_entries,
        "async_forward_entry_setups",
        side_effect=refresh_sibling_before_setup,
    ):
        assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    remove_listener()

    assert hass.states.get(switch.entity_id).state == STATE_OFF
    state = hass.states.get(sibling.entity_id)
    assert state.state == STATE_ON
    assert state.attributes["manual_control_brightness"] == [ENTITY_LIGHT_1]
    assert state.attributes["manual_control_color"] == []
    assert not events
    assert manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1] is timer
    assert timer.task is task
    assert timer.start_time == start_time
    assert timer.is_running()
    assert timer.delay == 3600
    assert state.attributes["autoreset_time_remaining"][ENTITY_LIGHT_1] > 600

    # A routine refresh of the sibling's unchanged group membership must not rearm the timer.
    await sibling._async_update_at_interval_action()
    assert timer.task is task
    assert timer.start_time == start_time
    assert timer.delay == 3600


async def test_manual_control_expiry_does_not_adapt_disabled_profile(hass):
    """Expiry clears ownership without sending light commands for a disabled profile."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_AUTORESET_CONTROL: 1},
    )
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: switch.entity_id},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_MANUAL_CONTROL: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    light_before = hass.states.get(ENTITY_LIGHT_1)
    calls = []
    remove_listener = hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    timer = switch.manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    await timer.task
    await hass.async_block_till_done()
    remove_listener()
    assert not timer.is_running()
    assert hass.states.get(switch.entity_id).state == STATE_OFF
    assert not switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    assert hass.states.get(ENTITY_LIGHT_1) == light_before
    assert not [event for event in calls if event.data["domain"] == LIGHT_DOMAIN]


@pytest.mark.parametrize("reset_on_sleep", [None, True, False])
async def test_sleep_mode_manual_control_reset(hass, reset_on_sleep):
    """Keep the old default and preserve manual brightness only when opted out."""
    options = {CONF_MIN_BRIGHTNESS: 50, CONF_MAX_BRIGHTNESS: 50}
    if reset_on_sleep is not None:
        options[CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE] = reset_on_sleep
    switch, (light, *_) = await setup_lights_and_switch(hass, options)

    for service, adapted_brightness in [(SERVICE_TURN_ON, 3), (SERVICE_TURN_OFF, 128)]:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light.entity_id, ATTR_BRIGHTNESS: 200},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert switch.manager.get_manual_control_attributes(light.entity_id)
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()
        if reset_on_sleep is False:
            assert switch.manager.get_manual_control_attributes(light.entity_id)
            assert hass.states.get(light.entity_id).attributes[ATTR_BRIGHTNESS] == 200
        else:
            assert not switch.manager.get_manual_control_attributes(light.entity_id)
            assert (
                hass.states.get(light.entity_id).attributes[ATTR_BRIGHTNESS]
                == adapted_brightness
            )


async def test_sleep_mode_preserves_manual_control_and_cancels_old_adaptation(hass):
    """A queued pre-sleep command must not overwrite a preserved manual setting."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE: False},
    )
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def pending_service_data():
        waiting.set()
        await release.wait()
        yield {ATTR_ENTITY_ID: light.entity_id, ATTR_BRIGHTNESS: 1}

    data = AdaptationData(
        light.entity_id,
        switch.create_context("test"),
        0,
        pending_service_data(),
        force=False,
        max_length=1,
        attributes=LightControlAttributes.BRIGHTNESS,
    )
    task = asyncio.create_task(switch.execute_cancellable_adaptation_calls(data))
    await waiting.wait()
    try:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light.entity_id, ATTR_BRIGHTNESS: 200},
            blocking=True,
        )
        await hass.async_block_till_done()
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()
    finally:
        release.set()
        await task
    await hass.async_block_till_done()
    assert switch.manager.get_manual_control_attributes(light.entity_id)
    assert hass.states.get(light.entity_id).attributes[ATTR_BRIGHTNESS] == 200


@flaky(max_runs=3, min_passes=1)
@pytest.mark.parametrize("mode", list(TakeOverControlMode))
async def test_auto_reset_manual_control(hass, mode):
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_AUTORESET_CONTROL: 0.1, CONF_TAKE_OVER_CONTROL_MODE: mode},
    )
    context = switch.create_context("test")  # needs to be passed to update method
    manual_control = switch.manager.manual_control

    async def update():
        await switch._update_attrs_and_maybe_adapt_lights(context=context, transition=0)
        await hass.async_block_till_done()

    async def turn_light(state, **kwargs):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: light.entity_id, **kwargs},
            blocking=True,
        )
        await hass.async_block_till_done()
        await update()
        _LOGGER.debug(
            "Turn light %s to state %s, to %s",
            light.entity_id,
            state,
            kwargs,
        )

    _LOGGER.debug("Start test auto reset manual control")
    await turn_light(True, brightness=1)
    await turn_light(True, brightness=10)
    assert manual_control[light.entity_id] == LightControlAttributes.BRIGHTNESS
    assert (
        switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id] > 0
    )
    await update()
    # The auto reset must also re-adapt the light right away, not only clear the
    # flag. Collect the 'light.turn_on' calls made with the 'autoreset' context.
    autoreset_calls: list[Event] = []

    async def _on_call_service(event: Event) -> None:
        if (
            event.data.get("domain") == LIGHT_DOMAIN
            and event.data.get("service") == SERVICE_TURN_ON
            and is_our_context(event.context, "autoreset")
        ):
            autoreset_calls.append(event)

    remove_listener = hass.bus.async_listen(EVENT_CALL_SERVICE, _on_call_service)
    await asyncio.sleep(0.3)  # Should be enough time for auto reset
    await hass.async_block_till_done()
    remove_listener()
    assert not manual_control[light.entity_id], (light, manual_control)
    assert (
        light.entity_id not in switch.extra_state_attributes["autoreset_time_remaining"]
    )
    assert autoreset_calls, "auto reset did not re-adapt the light"

    # Do a couple of quick changes and check that light is not reset
    for i in range(3):
        _LOGGER.debug("Quick change %s", i)
        await turn_light(True, brightness=(i + 1) * 20)
        await asyncio.sleep(0.05)  # Less than 0.1
        assert manual_control[light.entity_id]

    await update()
    await asyncio.sleep(0.3)  # Wait the auto reset time
    assert not manual_control[light.entity_id]


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize("mode", list(TakeOverControlMode))
@pytest.mark.parametrize(
    ("attribute", "value", "next_value", "manual_attributes"),
    [
        (ATTR_BRIGHTNESS, 10, 20, LightControlAttributes.BRIGHTNESS),
        (ATTR_COLOR_TEMP_KELVIN, 2000, 2200, LightControlAttributes.COLOR),
    ],
)
async def test_interval_adaptation_preserves_manual_control_timeout(
    hass,
    freezer,
    cleanup,
    intercept,
    mode,
    attribute,
    value,
    next_value,
    manual_attributes,
):
    """Adaptation must not postpone auto reset; another manual change must."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 7200,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_INTERCEPT: intercept,
        },
    )

    async def change_manually(value):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light.entity_id, attribute: value},
            blocking=True,
        )
        await hass.async_block_till_done()

    for manual_value in (value, next_value):
        # A new external change to the already-manual axis restarts the timer.
        await change_manually(manual_value)
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7200
        )
        for elapsed in (90, 180):
            freezer.tick(90)
            await switch._async_update_at_interval_action()
            await hass.async_block_till_done()
            assert (
                switch.manager.get_manual_control_attributes(light.entity_id)
                == manual_attributes
            )
            assert (
                switch.extra_state_attributes["autoreset_time_remaining"][
                    light.entity_id
                ]
                == 7200 - elapsed
            )

    # An external bare turn-on also keeps its existing timer restart behavior.
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert (
        switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
        == 7200
    )


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize("mode", list(TakeOverControlMode))
@pytest.mark.parametrize(
    "manual_attribute",
    [LightControlAttributes.BRIGHTNESS, LightControlAttributes.COLOR],
)
async def test_tracked_change_seeds_non_ha_baseline(
    hass,
    freezer,
    cleanup,
    intercept,
    mode,
    manual_attribute,
):
    """A tracked service change must not be detected again by the next poll."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 7200,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: intercept,
        },
    )
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
        force=True,
        transition=0,
    )
    await hass.async_block_till_done()

    if manual_attribute == LightControlAttributes.BRIGHTNESS:
        adaptive_value = light.brightness
        attribute = ATTR_BRIGHTNESS
        difference = 120
    else:
        adaptive_value = light.color_temp_kelvin
        attribute = ATTR_COLOR_TEMP_KELVIN
        difference = 500
    assert adaptive_value is not None
    manual_value = (
        adaptive_value - difference
        if adaptive_value > difference
        else adaptive_value + difference
    )

    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    service_context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light.entity_id, attribute: manual_value},
        blocking=True,
        context=service_context,
    )
    await hass.async_block_till_done()
    assert (
        switch.manager.get_manual_control_attributes(light.entity_id)
        == manual_attribute
    )
    assert len(events) == 1

    freezer.tick(90)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert (
        switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
        == 7110
    )
    assert len(events) == 1

    if manual_attribute == LightControlAttributes.BRIGHTNESS:
        set_light_brightness(light, adaptive_value)
    else:
        light._attr_color_temp_kelvin = adaptive_value
        if hasattr(light, "_temperature"):
            light._temperature = color_temperature_kelvin_to_mired(adaptive_value)
    light.async_set_context(service_context)
    light.async_write_ha_state()
    await hass.async_block_till_done()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert (
        switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
        == 7200
    )
    assert len(events) == 2


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize("mode", list(TakeOverControlMode))
@pytest.mark.parametrize(
    ("first_manual_attribute", "second_manual_attribute"),
    [
        (LightControlAttributes.BRIGHTNESS, LightControlAttributes.COLOR),
        (LightControlAttributes.COLOR, LightControlAttributes.BRIGHTNESS),
    ],
)
async def test_unchanged_non_ha_change_preserves_manual_control_timeout(
    hass,
    freezer,
    cleanup,
    intercept,
    mode,
    first_manual_attribute,
    second_manual_attribute,
):
    """An unchanged physical state must not renew its manual-control timeout."""
    switch, lights = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 7200,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: intercept,
        },
    )
    light = lights[0]
    lights_by_entity = {item.entity_id: item for item in lights}
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
        force=True,
        transition=0,
    )
    await hass.async_block_till_done()

    adaptive_brightness = light.brightness
    assert adaptive_brightness is not None
    adaptive_color_temp = light.color_temp_kelvin
    assert adaptive_color_temp is not None
    manual_values = {
        LightControlAttributes.BRIGHTNESS: (
            adaptive_brightness - 120
            if adaptive_brightness > 120
            else adaptive_brightness + 120
        ),
        LightControlAttributes.COLOR: (
            adaptive_color_temp - 500
            if adaptive_color_temp >= 2500
            else adaptive_color_temp + 500
        ),
    }

    def set_physical_state(attribute):
        if attribute == LightControlAttributes.BRIGHTNESS:
            set_light_brightness(light, manual_values[attribute])
        else:
            color_temp_kelvin = manual_values[attribute]
            light._attr_color_temp_kelvin = color_temp_kelvin
            if hasattr(light, "_temperature"):
                light._temperature = color_temperature_kelvin_to_mired(
                    color_temp_kelvin,
                )

    async def flush_physical_state(hass, entity_id):
        lights_by_entity[entity_id].async_write_ha_state()

    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_update_entity",
        new=AsyncMock(side_effect=flush_physical_state),
    ):
        set_physical_state(first_manual_attribute)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.manager.get_manual_control_attributes(light.entity_id)
            == first_manual_attribute
        )
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7200
        )

        freezer.tick(90)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.manager.get_manual_control_attributes(light.entity_id)
            == first_manual_attribute
        )
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7110
        )

        freezer.tick(90)
        set_physical_state(second_manual_attribute)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.manager.get_manual_control_attributes(light.entity_id)
            == LightControlAttributes.ALL
        )
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7200
        )


@pytest.mark.parametrize("manual_before_recovery", [False, True])
async def test_unapplied_color_command(hass, cleanup, manual_before_recovery):
    """Only an observed color change should pause the next regular adaptation."""
    switch, lights = await setup_lights_and_switch(
        hass,
        {
            CONF_MIN_COLOR_TEMP: 4500,
            CONF_MAX_COLOR_TEMP: 4500,
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
        },
    )
    light = lights[0]
    turn_on = light.async_turn_on
    await turn_on(color_temp_kelvin=2800, brightness=80)
    light.async_write_ha_state()
    await hass.async_block_till_done()
    startup_color = light.color_temp_kelvin
    assert startup_color == pytest.approx(2800, abs=25)
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)

    async def apply_only_brightness(**kwargs):
        await turn_on(brightness=kwargs[ATTR_BRIGHTNESS])

    with patch.object(light, "async_turn_on", side_effect=apply_only_brightness):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {ATTR_ENTITY_ID: switch.entity_id, CONF_LIGHTS: [light.entity_id]},
            blocking=True,
        )
        await hass.async_block_till_done()
    assert light.color_temp_kelvin == startup_color
    assert light.brightness == 255

    if manual_before_recovery:
        await turn_on(color_temp_kelvin=3300)
    else:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert not events
        assert light.color_temp_kelvin == pytest.approx(4500, abs=25)
        # Returning to the exact startup color after a successful command is manual.
        await turn_on(color_temp_kelvin=2800)
    light.async_write_ha_state()
    await hass.async_block_till_done()
    manual_color = light.color_temp_kelvin
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert switch.extra_state_attributes["manual_control_color"] == [light.entity_id]
    assert light.color_temp_kelvin == manual_color
    assert len(events) == 1


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize("mode", list(TakeOverControlMode))
@pytest.mark.parametrize(
    "manual_attribute",
    [LightControlAttributes.BRIGHTNESS, LightControlAttributes.COLOR],
)
async def test_apply_updates_non_ha_change_baseline(
    hass,
    freezer,
    cleanup,
    intercept,
    mode,
    manual_attribute,
):
    """An adaptive apply must become the baseline for later physical changes."""
    switch, lights = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 7200,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: intercept,
        },
    )
    light = lights[0]
    lights_by_entity = {item.entity_id: item for item in lights}
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
        force=True,
        transition=0,
    )
    await hass.async_block_till_done()

    adaptive_value = (
        light.brightness
        if manual_attribute == LightControlAttributes.BRIGHTNESS
        else light.color_temp_kelvin
    )
    assert adaptive_value is not None
    difference = 120 if manual_attribute == LightControlAttributes.BRIGHTNESS else 500
    manual_value = (
        adaptive_value - difference
        if adaptive_value > difference
        else adaptive_value + difference
    )

    def set_physical_state(value=manual_value):
        if manual_attribute == LightControlAttributes.BRIGHTNESS:
            set_light_brightness(light, value)
        else:
            light._attr_color_temp_kelvin = value
            if hasattr(light, "_temperature"):
                light._temperature = color_temperature_kelvin_to_mired(value)

    async def flush_physical_state(hass, entity_id):
        lights_by_entity[entity_id].async_write_ha_state()

    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_update_entity",
        new=AsyncMock(side_effect=flush_physical_state),
    ):
        set_physical_state()
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.manager.get_manual_control_attributes(light.entity_id)
            == manual_attribute
        )

        direction = 1 if manual_value < adaptive_value else -1
        # Legacy template lights round via mireds; 70 K keeps one reported step
        # below 100 K and two steps above it across the configured range.
        small_change = (
            15 if manual_attribute == LightControlAttributes.BRIGHTNESS else 70
        )
        freezer.tick(90)
        set_physical_state(manual_value + direction * small_change)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7110
        )

        adapt_brightness = manual_attribute == LightControlAttributes.COLOR
        adapt_color = manual_attribute == LightControlAttributes.BRIGHTNESS
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_LIGHTS: [light.entity_id],
                ATTR_ADAPT_BRIGHTNESS: adapt_brightness,
                ATTR_ADAPT_COLOR: adapt_color,
            },
            blocking=True,
        )
        await hass.async_block_till_done()
        assert (
            switch.manager.get_manual_control_attributes(light.entity_id)
            == manual_attribute
        )

        freezer.tick(90)
        pre_apply_value = manual_value + direction * small_change * 2
        set_physical_state(pre_apply_value)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7200
        )

        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_LIGHTS: [light.entity_id],
                ATTR_ADAPT_BRIGHTNESS: not adapt_brightness,
                ATTR_ADAPT_COLOR: not adapt_color,
            },
            blocking=True,
        )
        await hass.async_block_till_done()
        applied_value = (
            light.brightness
            if manual_attribute == LightControlAttributes.BRIGHTNESS
            else light.color_temp_kelvin
        )
        assert applied_value != pre_apply_value

        freezer.tick(90)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7110
        )

        set_physical_state(pre_apply_value)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert (
            switch.extra_state_attributes["autoreset_time_remaining"][light.entity_id]
            == 7200
        )


@pytest.mark.parametrize("mode", list(TakeOverControlMode))
@pytest.mark.parametrize("service_data", [{}, {ATTR_BRIGHTNESS: 20}])
async def test_mixed_turn_on_restarts_manual_control_timeout(
    hass,
    freezer,
    cleanup,
    mode,
    service_data,
):
    """A mixed-target request must renew manual control on its skipped light."""
    switch, (manual_light, _, off_light) = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 7200,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_INTERCEPT: True,
        },
        all_lights=True,
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: manual_light.entity_id, ATTR_BRIGHTNESS: 10},
        blocking=True,
    )
    await hass.async_block_till_done()
    freezer.tick(90)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: [manual_light.entity_id, off_light.entity_id],
            **service_data,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # HA dispatches the original external event before interception. It renews
    # manual control even though the skipped target is replayed in our context.
    assert hass.states.is_state(off_light.entity_id, STATE_ON)
    assert is_our_context(
        switch.manager.turn_on_event[manual_light.entity_id].context,
        "skipped",
    )
    assert (
        switch.manager.get_manual_control_attributes(manual_light.entity_id)
        == LightControlAttributes.BRIGHTNESS
    )
    assert (
        switch.extra_state_attributes["autoreset_time_remaining"][
            manual_light.entity_id
        ]
        == 7200
    )


@pytest.mark.parametrize("intercept", [True, False])
@pytest.mark.parametrize(
    ("service_data", "brightness", "color"),
    [
        ({ATTR_BRIGHTNESS: 200}, True, False),
        ({"brightness_step": 5}, True, False),
        ({ATTR_COLOR_TEMP_KELVIN: 4000}, False, True),
        ({ATTR_BRIGHTNESS: 200, ATTR_COLOR_TEMP_KELVIN: 4000}, True, True),
    ],
)
async def test_manual_control_state_updates_without_adaptation(
    hass,
    intercept,
    service_data,
    brightness,
    color,
):
    """Publish manual state on service changes and resets, without an interval tick."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: intercept,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light.entity_id, **service_data},
        blocking=True,
        context=Context(),
    )
    await hass.async_block_till_done()
    attrs = hass.states.get(switch.entity_id).attributes
    assert attrs["manual_control"] == [light.entity_id]
    assert attrs["manual_control_brightness"] == (
        [light.entity_id] if brightness else []
    )
    assert attrs["manual_control_color"] == ([light.entity_id] if color else [])
    assert len(events) == 1

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: light.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    attrs = hass.states.get(switch.entity_id).attributes
    assert attrs["manual_control"] == []
    assert attrs["manual_control_brightness"] == []
    assert attrs["manual_control_color"] == []


async def test_manual_control_event_reports_accumulated_axes(hass):
    """The second manual adjustment reports both now-paused axes."""
    _, (light, *_) = await setup_lights_and_switch(hass)
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await _call_light(hass, SERVICE_TURN_ON, light.entity_id, brightness=77)
    await hass.async_block_till_done()
    await _call_light(hass, SERVICE_TURN_ON, light.entity_id, color_temp_kelvin=3000)
    await hass.async_block_till_done()
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.BRIGHTNESS,
        LightControlAttributes.ALL,
    ]


async def test_manual_control_state_updates_shared_switches(hass):
    """Publish shared state on both profiles when one receives a service call."""
    switch, (light, *_) = await setup_lights_and_switch(hass)
    _, other = await setup_switch(
        hass,
        {CONF_NAME: "other", CONF_LIGHTS: [light.entity_id]},
    )
    await hass.async_block_till_done()

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [light.entity_id],
            CONF_MANUAL_CONTROL: "brightness",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    for profile in (switch, other):
        attrs = hass.states.get(profile.entity_id).attributes
        assert attrs["manual_control"] == [light.entity_id]
        assert attrs["manual_control_brightness"] == [light.entity_id]
        assert attrs["manual_control_color"] == []

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: other.entity_id, CONF_MANUAL_CONTROL: False},
        blocking=True,
    )
    await hass.async_block_till_done()
    for profile in (switch, other):
        attrs = hass.states.get(profile.entity_id).attributes
        assert attrs["manual_control"] == []
        assert attrs["manual_control_brightness"] == []
        assert attrs["manual_control_color"] == []


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize(
    (
        "brightness_takeover",
        "color_takeover",
        "color_enabled",
        "color_mode",
        "expected_brightness",
        "expected_color_calls",
        "event_profiles",
    ),
    [
        (
            True,
            True,
            True,
            TakeOverControlMode.PAUSE_CHANGED,
            77,
            1,
            ["brightness"],
        ),
        (
            True,
            True,
            True,
            TakeOverControlMode.PAUSE_ALL,
            77,
            1,
            ["brightness"],
        ),
        (False, True, True, TakeOverControlMode.PAUSE_CHANGED, 128, 1, []),
        (True, False, True, TakeOverControlMode.PAUSE_CHANGED, 77, 1, ["brightness"]),
        (False, False, True, TakeOverControlMode.PAUSE_CHANGED, 128, 1, []),
        (False, True, False, TakeOverControlMode.PAUSE_CHANGED, 128, 0, []),
        (True, True, False, TakeOverControlMode.PAUSE_CHANGED, 77, 0, ["brightness"]),
    ],
)
async def test_shared_profiles_track_manual_brightness(
    hass,
    intercept,
    brightness_takeover,
    color_takeover,
    color_enabled,
    color_mode,
    expected_brightness,
    expected_color_calls,
    event_profiles,
):
    """Shared owners track manual service calls and apply each profile's pause mode."""
    await setup_lights(hass)
    profiles = {}
    for name, takeover, mode in (
        ("brightness", brightness_takeover, TakeOverControlMode.PAUSE_CHANGED),
        ("color", color_takeover, color_mode),
    ):
        _, switch = await setup_switch(
            hass,
            {
                CONF_NAME: name,
                CONF_LIGHTS: [ENTITY_LIGHT_1],
                CONF_INTERCEPT: intercept,
                CONF_TAKE_OVER_CONTROL: takeover,
                CONF_TAKE_OVER_CONTROL_MODE: mode,
                CONF_DETECT_NON_HA_CHANGES: False,
                CONF_INITIAL_TRANSITION: 0,
                CONF_TRANSITION: 0,
                CONF_MIN_BRIGHTNESS: 50,
                CONF_MAX_BRIGHTNESS: 50,
                CONF_MIN_COLOR_TEMP: 4000,
                CONF_MAX_COLOR_TEMP: 4000,
            },
        )
        other_axis = (
            switch.adapt_color_switch
            if name == "brightness"
            else switch.adapt_brightness_switch
        )
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: other_axis.entity_id},
            blocking=True,
        )
        profiles[name] = switch
    if not color_enabled:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: profiles["color"].entity_id},
            blocking=True,
        )
    await hass.async_block_till_done()

    events = []
    remove_events = hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_BRIGHTNESS: 77},
        context=context,
        blocking=True,
    )
    await hass.async_block_till_done()
    calls = []
    remove_calls = hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    for switch in profiles.values():
        if switch.is_on:
            await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    remove_calls()

    light_calls = [
        event.data["service_data"]
        for event in calls
        if event.data["domain"] == LIGHT_DOMAIN
        and event.data["service"] == SERVICE_TURN_ON
    ]
    assert (
        sum(ATTR_COLOR_TEMP_KELVIN in call for call in light_calls)
        == expected_color_calls
    )
    assert sum(ATTR_BRIGHTNESS in call for call in light_calls) == (
        expected_brightness == 128
    )
    assert (
        hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS]
        == expected_brightness
    )
    assert [event.data[SWITCH_DOMAIN] for event in events] == [
        profiles[name].entity_id for name in event_profiles
    ]
    assert all(event.context == context for event in events)
    assert all(
        event.data[CONF_MANUAL_CONTROL] == LightControlAttributes.BRIGHTNESS
        for event in events
    )
    for switch in profiles.values():
        if not switch.is_on:
            continue
        attrs = hass.states.get(switch.entity_id).attributes
        assert attrs["manual_control_brightness"] == (
            [ENTITY_LIGHT_1] if event_profiles else []
        )
        assert attrs["manual_control_color"] == []

    if brightness_takeover and color_takeover and color_enabled:
        events.clear()
        await _call_light(
            hass,
            SERVICE_TURN_ON,
            ENTITY_LIGHT_1,
            brightness=80,
            color_temp_kelvin=3000,
        )
        await hass.async_block_till_done()
        assert len(events) == 2
        assert {
            event.data[SWITCH_DOMAIN]: event.data[CONF_MANUAL_CONTROL]
            for event in events
        } == {
            profiles["brightness"].entity_id: LightControlAttributes.BRIGHTNESS,
            profiles["color"].entity_id: LightControlAttributes.COLOR,
        }
    remove_events()


async def test_shared_brightness_change_notifies_each_eligible_profile(hass):
    """Two brightness profiles see the event, but shared tracking is updated once."""
    switch, (light, *_) = await setup_lights_and_switch(hass)
    _, sibling = await setup_switch(
        hass,
        {CONF_NAME: "sibling", CONF_LIGHTS: [light.entity_id]},
    )
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    manager = switch.manager
    with patch.object(
        manager,
        "add_manual_control_attributes",
        wraps=manager.add_manual_control_attributes,
    ) as add_manual:
        await _call_light(hass, SERVICE_TURN_ON, light.entity_id, brightness=77)
        await hass.async_block_till_done()
    add_manual.assert_called_once_with(
        light.entity_id,
        LightControlAttributes.BRIGHTNESS,
    )
    assert len(events) == 2
    assert {event.data[SWITCH_DOMAIN] for event in events} == {
        switch.entity_id,
        sibling.entity_id,
    }
    assert all(
        event.data[CONF_MANUAL_CONTROL] == LightControlAttributes.BRIGHTNESS
        for event in events
    )


@pytest.mark.parametrize("disabled_axis", ["brightness", "color"])
async def test_pause_all_ignores_manual_flag_for_disabled_axis(hass, disabled_axis):
    """An explicit flag remains visible, but cannot pause the enabled axis."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_ALL},
    )
    await getattr(switch, f"adapt_{disabled_axis}_switch").async_turn_off()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [light.entity_id],
            CONF_MANUAL_CONTROL: disabled_axis,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    manual_lights = switch.extra_state_attributes[f"manual_control_{disabled_axis}"]
    assert manual_lights == [light.entity_id]
    enabled = LightControlAttributes.ALL ^ LightControlAttributes[disabled_axis.upper()]
    assert (
        switch.manager.get_adaption_control_attributes(switch, light.entity_id)
        == enabled
    )


async def test_ignored_brightness_neither_pauses_nor_renews(hass, freezer, cleanup):
    """A disabled-axis command is not a manual change or a timer keepalive."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_ALL,
            CONF_AUTORESET_CONTROL: 3600,
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
    )
    await switch.adapt_brightness_switch.async_turn_off()
    eid = light.entity_id
    manager = switch.manager
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await light.async_turn_on(color_temp_kelvin=2600)
    light.async_write_ha_state()
    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert light.brightness == 77
    assert light.color_temp_kelvin == pytest.approx(4000, abs=25)
    assert not manager.get_manual_control_attributes(eid)
    assert eid not in manager.auto_reset_manual_control_timers
    assert eid not in manager.last_manual_control_state
    assert eid not in manager.pending_manual_control_state
    assert not events

    await _call_light(hass, SERVICE_TURN_ON, eid, color_temp_kelvin=3000)
    await hass.async_block_till_done()
    timer = manager.auto_reset_manual_control_timers[eid]
    task = timer.task
    freezer.tick(30)
    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=99)
    await hass.async_block_till_done()
    assert timer.task is task
    assert manager.get_manual_control_attributes(eid) == LightControlAttributes.COLOR
    assert len(events) == 1


@pytest.mark.parametrize("already_on", [True, False])
async def test_explicit_pause_timeout_renewal(hass, freezer, cleanup, already_on):
    """Only a requested, enabled axis renews an explicit pause."""
    switch, lights = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 60,
            CONF_TAKE_OVER_CONTROL: not already_on,
            CONF_DETECT_NON_HA_CHANGES: False,
        },
        all_lights=True,
    )
    eid = lights[0 if already_on else 2].entity_id
    if not already_on:
        await switch.adapt_brightness_switch.async_turn_off()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [eid],
            CONF_MANUAL_CONTROL: True if already_on else "color",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    timer = switch.manager.auto_reset_manual_control_timers[eid]
    freezer.tick(40)
    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()
    assert timer.remaining_time() == (60 if already_on else 20)


async def test_polled_manual_event_reports_only_enabled_axes(hass):
    """Polling scopes the event payload without altering the shared manual flags."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_MIN_COLOR_TEMP: 4000, CONF_MAX_COLOR_TEMP: 4000},
    )
    eid = light.entity_id
    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()
    await switch.adapt_brightness_switch.async_turn_off()
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await light.async_turn_on(color_temp_kelvin=3000)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.COLOR,
    ]
    assert (
        switch.manager.get_manual_control_attributes(eid) == LightControlAttributes.ALL
    )
    attrs = hass.states.get(switch.entity_id).attributes
    assert attrs["manual_control_brightness"] == attrs["manual_control_color"] == [eid]


async def test_physical_brightness_changes_ignored_until_axis_is_reenabled(hass):
    """Resume brightness without comparing it to pre-disable targets."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
    )
    manager = switch.manager
    eid = light.entity_id
    assert manager.last_service_data[eid][ATTR_BRIGHTNESS] == 128
    await switch.adapt_brightness_switch.async_turn_off()
    set_light_brightness(light, 77)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not manager.get_manual_control_attributes(eid)
    assert light.brightness == 77

    await light.async_turn_on(color_temp_kelvin=3000)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert manager.get_manual_control_attributes(eid) == LightControlAttributes.COLOR

    await switch.adapt_brightness_switch.async_turn_on()
    assert manager.last_service_data[eid][ATTR_COLOR_TEMP_KELVIN] == 4000
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert manager.get_manual_control_attributes(eid) == LightControlAttributes.COLOR
    assert light.brightness == 128


async def test_reenabling_adaptation_keeps_sibling_brightness_baseline(hass):
    """Do not discard an axis a sibling kept adapting while it was off here."""
    switch, (light, *_) = await setup_lights_and_switch(hass)
    await switch.adapt_brightness_switch.async_turn_off()
    _, sibling = await setup_switch(
        hass,
        {
            CONF_NAME: "sibling",
            CONF_LIGHTS: [light.entity_id],
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.adapt_brightness_switch.entity_id},
        blocking=True,
    )
    assert sibling.manager.last_service_data[light.entity_id][ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("dim_while_disabled", [False, True])
async def test_reenable_brightness_preserves_manual_timeout(
    hass,
    freezer,
    cleanup,
    explicit,
    dim_while_disabled,
):
    """A paused axis renews its timer only for changes after re-enable."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_AUTORESET_CONTROL: 3600,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    eid = light.entity_id
    if explicit:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_LIGHTS: [eid],
                CONF_MANUAL_CONTROL: "brightness",
            },
            blocking=True,
        )
    else:
        await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()
    manager = switch.manager
    timer = manager.auto_reset_manual_control_timers[eid]
    original_task = timer.task
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await switch.adapt_brightness_switch.async_turn_off()
    freezer.tick(90)
    if dim_while_disabled:
        set_light_brightness(light, 77 if explicit else 40)
        light.async_write_ha_state()
        await hass.async_block_till_done()

    await switch.adapt_brightness_switch.async_turn_on()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not events
    assert timer.task is original_task
    assert timer.remaining_time() == 3510

    set_light_brightness(light, 40 if explicit and dim_while_disabled else 200)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert (
        manager.get_manual_control_attributes(eid) == LightControlAttributes.BRIGHTNESS
    )
    assert timer.remaining_time() == 3600
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.BRIGHTNESS,
    ]


@pytest.mark.parametrize(
    "change",
    [None, "color_target", "while_disabled", "after_reenable"],
)
async def test_reenable_brightness_detects_subsequent_changes(hass, change):
    """Detect changes after re-enable, even before the next interval."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
    )
    eid = light.entity_id
    await switch.adapt_brightness_switch.async_turn_off()
    if change == "color_target":
        _mock_sun_light_settings(
            switch,
            {
                ATTR_BRIGHTNESS_PCT: 50,
                ATTR_COLOR_TEMP_KELVIN: 3125,
                "force_rgb_color": False,
            },
        )
    elif change == "while_disabled":
        set_light_brightness(light, 77)
        light.async_write_ha_state()
    await switch.adapt_brightness_switch.async_turn_on()
    manager = switch.manager

    calls = _track_adaptive_light_calls(hass)
    if change != "after_reenable":
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert len(calls) == (change is not None)
        assert any(ATTR_BRIGHTNESS in call for call in calls) == (
            change == "while_disabled"
        )
        assert not manager.get_manual_control_attributes(eid)
        assert light.brightness == 128
        calls.clear()

    set_light_brightness(light, 77)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert (
        manager.get_manual_control_attributes(eid) == LightControlAttributes.BRIGHTNESS
    )
    assert light.brightness == 77
    assert not any(ATTR_BRIGHTNESS in call for call in calls)


async def test_reenable_brightness_during_color_transition(hass):
    """A color fade must not prevent rebasing a stale brightness target."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
    )
    manager = switch.manager
    eid = light.entity_id
    context = switch.create_context("adapt")
    manager.record_adaptation_command(
        {ATTR_ENTITY_ID: eid, ATTR_BRIGHTNESS: 220},
        context.id,
        transition_grace=0,
    )
    set_light_brightness(light, 220)
    light.async_write_ha_state()
    await switch.adapt_brightness_switch.async_turn_off()
    set_light_brightness(light, 40)
    light.async_write_ha_state()

    manager.record_adaptation_command(
        {ATTR_ENTITY_ID: eid, ATTR_COLOR_TEMP_KELVIN: 3000, ATTR_TRANSITION: 45},
        context.id,
        transition_grace=0,
    )
    assert manager.is_transition_timer_running(eid)
    await switch.adapt_brightness_switch.async_turn_on()

    await light.async_turn_on(color_temp_kelvin=3000)
    light.async_write_ha_state()
    manager._cancel_transition_timer(eid)  # Simulate the end of the fade.
    assert (
        await manager.significant_change(switch, eid, context)
        == LightControlAttributes.NONE
    )


async def test_manual_control_state_ignores_incomplete_entries(hass):
    """An entry awaiting platform setup must not break another profile's updates."""
    switch, (light, *_) = await setup_lights_and_switch(hass)
    pending = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: "pending"})
    pending.add_to_hass(hass)
    hass.data[DOMAIN][pending.entry_id] = {}

    switch.manager.set_manual_control_attributes(light.entity_id)
    await hass.async_block_till_done()
    assert hass.states.get(switch.entity_id).attributes["manual_control"] == [
        light.entity_id,
    ]


async def test_adaptation_attribute_selection(hass):
    """Test the 'manual control' tracking."""
    switch, (light, *_) = await setup_lights_and_switch(hass)

    # Assert default settings
    assert switch._take_over_control
    assert switch._take_over_control_mode == TakeOverControlMode.PAUSE_ALL

    # Check that PAUSE_ALL leads to adaptation of all attributes when none are manually controlled
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.ALL
    )

    # Check that PAUSE_ALL leads to no adaptation when a single attribute is manually controlled
    switch.manager.add_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.BRIGHTNESS,
    )
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.BRIGHTNESS
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )

    # Check that PAUSE_ALL leads to no adaptation when all attributes are manually controlled
    switch.manager.add_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.COLOR,
    )
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.ALL
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )

    switch._take_over_control_mode = TakeOverControlMode.PAUSE_CHANGED
    switch.manager.set_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.NONE,
    )

    # Check that PAUSE_CHANGED leads to adaptation of all attributes when none are manually controlled
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.ALL
    )

    # Check that PAUSE_CHANGED leads to adaptation of the remaining non-manual attributes
    switch.manager.add_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.BRIGHTNESS,
    )
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.BRIGHTNESS
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.COLOR
    )

    # Check that PAUSE_CHANGED leads to no adaptation when all attributes are manually controlled
    switch.manager.add_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.COLOR,
    )
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.ALL
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )

    await switch.adapt_brightness_switch.async_turn_off()

    # Check that with adapt_brightness off and PAUSE_CHANGED, only color is adapted when none are manually controlled
    switch._take_over_control_mode = TakeOverControlMode.PAUSE_CHANGED
    switch.manager.set_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.NONE,
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.COLOR
    )

    # Check that with adapt_brightness off and PAUSE_CHANGED, nothing is adapted when color is manually controlled
    switch._take_over_control_mode = TakeOverControlMode.PAUSE_CHANGED
    switch.manager.set_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.COLOR,
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )

    # Check that with adapt_brightness off and PAUSE_ALL, only color is adapted when none are manually controlled
    switch._take_over_control_mode = TakeOverControlMode.PAUSE_ALL
    switch.manager.set_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.NONE,
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.COLOR
    )

    # Check that with adapt_brightness off and PAUSE_ALL, nothing is adapted when color is manually controlled
    switch._take_over_control_mode = TakeOverControlMode.PAUSE_ALL
    switch.manager.set_manual_control_attributes(
        ENTITY_LIGHT_1,
        LightControlAttributes.COLOR,
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )


async def test_apply_service(hass):
    """Test adaptive_lighting.apply service."""
    switch, (_, _, light) = await setup_lights_and_switch(hass)
    entity_id = light.entity_id
    assert entity_id not in switch.lights

    def increased_brightness():
        return max(1, (light._attr_brightness + 100) % 255)

    def increased_color_temp():
        return max(
            (light._attr_color_temp + 100) % light.max_color_temp_kelvin,
            light.min_color_temp_kelvin,
        )

    async def change_light():
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {
                ATTR_ENTITY_ID: entity_id,
                ATTR_BRIGHTNESS: increased_brightness(),
                ATTR_COLOR_TEMP_KELVIN: increased_color_temp(),
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    async def apply(**kwargs):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_LIGHTS: [entity_id],
                CONF_TURN_ON_LIGHTS: True,
                **kwargs,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    # Test turn on with defaults
    assert hass.states.get(entity_id).state == STATE_OFF
    await apply()
    assert hass.states.get(entity_id).state == STATE_ON
    await change_light()

    # Test only changing color
    old_state = hass.states.get(entity_id).attributes
    await apply(adapt_color=True, adapt_brightness=False)
    new_state = hass.states.get(entity_id).attributes
    assert old_state[ATTR_BRIGHTNESS] == new_state[ATTR_BRIGHTNESS]
    assert old_state[ATTR_COLOR_TEMP_KELVIN] != new_state[ATTR_COLOR_TEMP_KELVIN]

    # Test only changing brightness
    await change_light()
    old_state = hass.states.get(entity_id).attributes
    await apply(adapt_color=False, adapt_brightness=True)
    new_state = hass.states.get(entity_id).attributes
    assert old_state[ATTR_BRIGHTNESS] != new_state[ATTR_BRIGHTNESS]
    assert old_state[ATTR_COLOR_TEMP_KELVIN] == new_state[ATTR_COLOR_TEMP_KELVIN]


async def test_apply_service_finds_renamed_switch_by_light(hass, monkeypatch):
    """A registry rename must keep the profile discoverable by its light."""
    # CI imports Adaptive Lighting as a core component. Use its installed
    # module name so HA exercises the custom integration's re-add path.
    monkeypatch.setattr(
        AdaptiveSwitch,
        "__module__",
        "custom_components.adaptive_lighting.switch",
    )
    await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_3], CONF_INITIAL_TRANSITION: 0},
    )
    new_entity_id = "switch.adaptive_lighting_renamed"
    entity_registry.async_get(hass).async_update_entity(
        switch.entity_id,
        new_entity_id=new_entity_id,
    )
    await hass.async_block_till_done()
    assert switch.entity_id == new_entity_id

    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_OFF
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {CONF_LIGHTS: [ENTITY_LIGHT_3], CONF_TURN_ON_LIGHTS: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_ON
    assert switch._removed is False


async def test_apply_service_uses_each_switch_transition(hass):
    """Test global apply resolves omitted transition for each profile."""
    await setup_lights(hass)
    _, switch_1 = await setup_switch(
        hass,
        {
            CONF_NAME: "switch 1",
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_INITIAL_TRANSITION: 3,
        },
    )
    _, switch_2 = await setup_switch(
        hass,
        {
            CONF_NAME: "switch 2",
            CONF_LIGHTS: [ENTITY_LIGHT_2],
            CONF_INITIAL_TRANSITION: 7,
        },
    )

    with (
        patch.object(switch_1, "_adapt_light", new=AsyncMock()) as adapt_1,
        patch.object(switch_2, "_adapt_light", new=AsyncMock()) as adapt_2,
    ):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {ATTR_ENTITY_ID: [switch_1.entity_id, switch_2.entity_id]},
            blocking=True,
        )
        assert adapt_1.await_args.kwargs["transition"] == 3
        assert adapt_2.await_args.kwargs["transition"] == 7

        adapt_1.reset_mock()
        adapt_2.reset_mock()
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {
                ATTR_ENTITY_ID: [switch_1.entity_id, switch_2.entity_id],
                CONF_TRANSITION: 0,
            },
            blocking=True,
        )
        assert adapt_1.await_args.kwargs["transition"] == 0
        assert adapt_2.await_args.kwargs["transition"] == 0


async def test_switch_off_on_off(hass):
    """Test switch rapid off_on_off."""

    async def turn_light(state, **kwargs):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_1, **kwargs},
            blocking=True,
        )
        await hass.async_block_till_done()

    async def update():
        await switch._update_attrs_and_maybe_adapt_lights(
            context=switch.create_context("test"),
            transition=0,
        )
        await hass.async_block_till_done()

    switch, _ = await setup_lights_and_switch(hass)

    for turn_light_state_at_end in [True, False]:
        # Turn light on
        await turn_light(True)
        # Turn light off with transition
        await turn_light(False, transition=1)

        assert not switch.manager.manual_control[ENTITY_LIGHT_1]
        # Set state to on after a second (like happens IRL)
        await asyncio.sleep(1e-3)
        hass.states.async_set(ENTITY_LIGHT_1, STATE_ON)
        # Set state to off after a second (like happens IRL)
        await asyncio.sleep(1e-3)
        hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF)

        # Now we test whether the sleep task is there
        assert ENTITY_LIGHT_1 in switch.manager.sleep_tasks
        sleep_task = switch.manager.sleep_tasks[ENTITY_LIGHT_1]
        assert not sleep_task.cancelled()

        # A 'light.turn_on' event should cancel that task
        await turn_light(turn_light_state_at_end)
        await update()
        state = hass.states.get(ENTITY_LIGHT_1).state
        if turn_light_state_at_end:
            assert sleep_task.cancelled()
            assert state == STATE_ON
        else:
            assert state == STATE_OFF


def test_color_difference_redmean():
    """Test color_difference_redmean function."""
    for _ in range(10):
        rgb_1 = (randint(0, 255), randint(0, 255), randint(0, 255))
        rgb_2 = (randint(0, 255), randint(0, 255), randint(0, 255))
        color_difference_redmean(rgb_1, rgb_2)
    color_difference_redmean((0, 0, 0), (255, 255, 255))


def test_attributes_have_changed():
    """Test _attributes_have_changed function."""
    attributes_1 = {
        ATTR_BRIGHTNESS: 1,
        ATTR_RGB_COLOR: (0, 0, 0),
        ATTR_COLOR_TEMP_KELVIN: 100,
    }
    attributes_2 = {
        ATTR_BRIGHTNESS: 100,
        ATTR_RGB_COLOR: (255, 0, 0),
        ATTR_COLOR_TEMP_KELVIN: 300,
    }
    kwargs = {
        "light": "light.test",
        "context": Context(),
    }
    assert not _attributes_have_changed(
        old_attributes=attributes_1,
        new_attributes=attributes_1,
        **kwargs,
    )
    for key, value in attributes_2.items():
        attrs = dict(attributes_1)
        attrs[key] = value
        assert _attributes_have_changed(
            old_attributes=attributes_1,
            new_attributes=attrs,
            **kwargs,
        )
    # Test color mode switches - feature added to detect external changes
    # (e.g., when Hue scenes change light from color_temp to RGB mode)
    # See: https://github.com/basnijholt/adaptive-lighting/issues/1275
    #
    # All mode switches are now detected bidirectionally by checking original
    # attributes BEFORE conversion in _has_color_mode_changed().
    _LOGGER.debug(
        "Test switch from color_temp to rgb_color - should detect mode change",
    )
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 1, ATTR_COLOR_TEMP_KELVIN: 2702},
        new_attributes={ATTR_BRIGHTNESS: 1, ATTR_RGB_COLOR: (255, 166, 87)},
        **kwargs,
    )
    _LOGGER.debug(
        "Test switch from rgb_color to color_temp - should detect mode change",
    )
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 1, ATTR_RGB_COLOR: (255, 166, 87)},
        new_attributes={ATTR_BRIGHTNESS: 1, ATTR_COLOR_TEMP_KELVIN: 2702},
        **kwargs,
    )
    _LOGGER.debug("Test switch from color_temp to color_xy - should detect mode change")
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 1, ATTR_COLOR_TEMP_KELVIN: 2702},
        new_attributes={ATTR_BRIGHTNESS: 1, ATTR_XY_COLOR: (0.526, 0.387)},
        **kwargs,
    )
    _LOGGER.debug("Test switch from color_xy to color_temp - should detect mode change")
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 1, ATTR_XY_COLOR: (0.526, 0.387)},
        new_attributes={ATTR_BRIGHTNESS: 1, ATTR_COLOR_TEMP_KELVIN: 2702},
        **kwargs,
    )


@pytest.mark.parametrize("attrs", [{}, {ATTR_BRIGHTNESS: None}], ids=["absent", "none"])
def test_missing_brightness_is_not_a_manual_change(attrs):
    """Neither a missing baseline nor a missing readback is a zero reading."""
    context = Context()
    measured = {ATTR_BRIGHTNESS: 128}
    assert not _attributes_have_changed("light.test", measured, attrs, context)
    assert not _attributes_have_changed("light.test", attrs, measured, context)


async def test_state_change_handlers(hass):
    """Test AdaptiveLightingManager's EVENT_STATE_CHANGED listener.
    ===============

    Sequence of events:
    1. Transition from sleep mode to normal.
    2. Create simulated transition events for that adapt.
    3. Fire all simulated transition events.
    4. Assert all possible problems that would result.
    Also tests significant changes.
    """
    # Keep adaptive brightness distinct from the manual values 20, 40, and 50.
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_MIN_BRIGHTNESS: 50, CONF_MAX_BRIGHTNESS: 50},
    )
    context = switch.create_context("test")  # needs to be passed to update method

    # [Config options]:
    transition_used = 2
    total_events = 5

    async def set_brightness(val: int):
        # 'Unsafe' set but we know what we're doing.
        hass.states.async_set(
            ENTITY_LIGHT_1,
            "on",
            {ATTR_BRIGHTNESS: val, ATTR_SUPPORTED_FEATURES: 1},
        )
        await hass.async_block_till_done()
        # Call code in AdaptiveLightingManager
        hass.bus.async_fire(
            EVENT_STATE_CHANGED,
            {
                "new_state": {
                    ATTR_ENTITY_ID: ENTITY_LIGHT_1,
                    "state": "on",
                    ATTR_BRIGHTNESS: val,
                },
            },
        )
        await hass.async_block_till_done()

    async def turn_light(state, **kwargs):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_1, **kwargs},
            blocking=True,
        )
        await hass.async_block_till_done()

    async def update(force: bool = False):
        await switch._update_attrs_and_maybe_adapt_lights(
            context=context,
            force=force,
            transition=0,
        )
        await hass.async_block_till_done()

    # 1. Adapt to sleep without a transition.
    # Should only be one state change.
    _LOGGER.debug('test_state_change_handling: Turn on "sleep mode"')
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.manager.our_last_state_on_change.get(ENTITY_LIGHT_1)
    assert len(switch.manager.our_last_state_on_change[ENTITY_LIGHT_1]) == 1
    assert not switch.manager.transition_timers.get(ENTITY_LIGHT_1)
    last_service_data = deepcopy(switch.manager.last_service_data)
    assert last_service_data.get(ENTITY_LIGHT_1)

    # 2 Adapt from sleep with a 'transition'.
    await switch.sleep_mode_switch.async_turn_off()
    await switch._update_attrs_and_maybe_adapt_lights(
        context=context,
        force=False,
        transition=0,
    )
    await hass.async_block_till_done()
    current_service_data = switch.manager.last_service_data
    assert current_service_data != last_service_data

    for light in switch.lights:
        # current_service_data should have changed after the last update.
        assert current_service_data.get(light)
        assert last_service_data.get(light)
        assert current_service_data[light] != last_service_data[light]

        # Test same context id events.
        current_service_data[light][ATTR_TRANSITION] = transition_used
        hass.bus.async_fire(
            EVENT_STATE_CHANGED,
            {
                ATTR_ENTITY_ID: light,
                "old_state": State(light, "on", attributes=last_service_data),
                "new_state": State(
                    light,
                    "on",
                    attributes=current_service_data,
                    context=context,
                ),
            },
        )
        assert not switch.manager.transition_timers.get(light)

        # 2.3 Refire and overwrite the original state_changed event with our 'transition'
        hass.bus.async_fire(
            EVENT_STATE_CHANGED,
            {
                ATTR_ENTITY_ID: light,
                "old_state": State(light, "on", attributes=last_service_data),
                "new_state": State(
                    light,
                    "on",
                    attributes=current_service_data,
                    # We need to overwrite the old context_id
                    context=switch.create_context("test"),
                ),
            },
        )
        await hass.async_block_till_done()
        # Assert our transition timer was created.
        assert switch.manager.transition_timers.get(light)
        # 2.5 Simulate a transition. There's no other way to do this in the demo.
        events = create_transition_events(
            light=light,
            state=hass.states.get(light),
            last=last_service_data[light],
            current=current_service_data[light],
            total_events=total_events,
        )
        # 3. Fire simulated events for our AdaptiveLightingManager
        for event in events:
            _LOGGER.debug("Test EVENT_STATE_CHANGED listener")
            hass.bus.async_fire(EVENT_STATE_CHANGED, event)
            await hass.async_block_till_done()
            # On real systems HA fires transition state changes every ~3 seconds.
            # asyncio.sleep(3)
    # 4. Assert the transition timer started and everything was filled.
    listener = switch.manager
    assert listener.our_last_state_on_change.get(ENTITY_LIGHT_1)
    assert len(listener.our_last_state_on_change[ENTITY_LIGHT_1]) == total_events
    assert listener.transition_timers.get(ENTITY_LIGHT_1)

    # 5. Execute some checks during a transition
    _LOGGER.debug("Test detect_non_ha_changes:")
    switch._take_over_control = True
    assert switch._take_over_control
    switch._detect_non_ha_changes = True
    assert switch._detect_non_ha_changes
    await asyncio.sleep(transition_used / 3)
    # Ensure the timer still exists
    timer = listener.transition_timers.get(ENTITY_LIGHT_1)
    assert timer
    assert timer.is_running()
    last_service_data = deepcopy(current_service_data)
    await update()
    assert not switch.manager.manual_control[ENTITY_LIGHT_1]
    await update()
    assert not switch.manager.manual_control[ENTITY_LIGHT_1]
    timer = listener.transition_timers.get(ENTITY_LIGHT_1)
    assert timer
    assert timer.is_running()
    # Ensure the light did not adapt during the transition.
    assert last_service_data == current_service_data

    # 6. Assert everything after the transition finishes.
    await asyncio.sleep(transition_used)
    assert listener.our_last_state_on_change.get(ENTITY_LIGHT_1)
    assert len(listener.our_last_state_on_change[ENTITY_LIGHT_1]) == total_events
    # Timer should be done and reset now.
    # This is the assert that I can't fix.
    timer = listener.transition_timers.get(ENTITY_LIGHT_1)
    assert not timer or not timer.is_running()

    # build last service data
    await update(force=False)

    # force=True should not reset manual control.
    await turn_light(True, brightness=40)
    await turn_light(True, brightness=20)
    await update(force=False)
    assert (
        switch.manager.manual_control[ENTITY_LIGHT_1]
        == LightControlAttributes.BRIGHTNESS
    )
    await update(force=True)
    assert (
        switch.manager.manual_control[ENTITY_LIGHT_1]
        == LightControlAttributes.BRIGHTNESS
    )

    # turn light off then on should reset manual control.
    await turn_light(False)
    await turn_light(True)
    assert not switch.manager.manual_control[ENTITY_LIGHT_1]

    await turn_light(True, brightness=50)
    _LOGGER.debug("Test: Brightness set to %s", 50)

    # On next update ENTITY_LIGHT_1 should be marked as manually controlled
    await update(force=False)
    assert switch.manager.last_service_data.get(ENTITY_LIGHT_1) is not None
    assert switch.manager.our_last_state_on_change.get(ENTITY_LIGHT_1) is not None
    assert (
        switch.manager.manual_control[ENTITY_LIGHT_1]
        == LightControlAttributes.BRIGHTNESS
    )


def test_is_our_context():
    """Test is_our_context function."""
    context = create_context(DOMAIN, "test", 0)
    assert is_our_context(context)
    assert not is_our_context(None)
    assert not is_our_context(Context())


async def test_unload_switch(hass):
    """Test removing Adaptive Lighting."""
    entry, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_AUTORESET_CONTROL: 60},
    )
    switch.manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    timer = switch.manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    assert timer.is_running()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass.data
    assert not timer.is_running()


async def test_unload_cancels_pending_light_transition(hass):
    """A real transition must not keep its timer alive after last profile unload."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INITIAL_TRANSITION: 60,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    calls = []
    remove_listener = hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
    )
    await hass.async_block_till_done()
    transition_calls = [
        event.data["service_data"]
        for event in calls
        if event.data["domain"] == LIGHT_DOMAIN
        and event.data["service"] == SERVICE_TURN_ON
        and ATTR_TRANSITION in event.data["service_data"]
    ]
    assert len(transition_calls) == 1
    assert transition_calls[0][ATTR_TRANSITION] == 60
    timer = switch.manager.transition_timers[ENTITY_LIGHT_3]
    assert timer.is_running()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    try:
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert DOMAIN not in hass.data
        assert not timer.is_running()
        assert not switch.manager.transition_timers
        state = hass.states.get(ENTITY_LIGHT_3)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_BRIGHTNESS] == 128
    finally:
        remove_listener()
        timer.cancel()
        await asyncio.gather(timer.task, return_exceptions=True)


class _TransitionClock:
    """Simulated clock for the transition timers, controlled by the test.

    The timers stay real (``start``, ``is_running`` and ``cancel`` are
    untouched, and so is the callback that runs when they end), but instead
    of sleeping they wait until ``advance`` moves this clock past their end.
    """

    def __init__(self) -> None:
        """Initialize the clock at 0 seconds without timers."""
        self.now = 0.0
        self.delays: list[float] = []  # Delay of every timer start, in order
        self._timers: list[tuple[float, asyncio.Event, asyncio.Task]] = []

    def start(self, timer: _AsyncSingleShotTimer, real_start) -> None:
        """Wrap ``_AsyncSingleShotTimer.start`` to record the delay it starts with."""
        self.delays.append(timer.delay)
        real_start(timer)

    async def run(self, timer: _AsyncSingleShotTimer) -> None:
        """Replace ``_AsyncSingleShotTimer._run``, sleeping on this clock."""
        done = asyncio.Event()
        self._timers.append(
            (self.now + timer.delay, done, asyncio.current_task()),
        )
        await done.wait()
        if timer.callback:
            await timer.callback()

    async def advance(self, seconds: float) -> None:
        """Move the clock forward and end the timers that are due."""
        self.now += seconds
        due = [
            (done, task) for ends_at, done, task in self._timers if ends_at <= self.now
        ]
        for done, _ in due:
            done.set()
        await asyncio.gather(*(task for _, task in due), return_exceptions=True)


@contextlib.asynccontextmanager
async def _control_transition_clock():
    """Control timer deadlines without waiting for real transitions."""
    clock = _TransitionClock()

    async def run(timer):
        await clock.run(timer)

    real_start = _AsyncSingleShotTimer.start

    def start(timer):
        clock.start(timer, real_start)

    with (
        patch.object(_AsyncSingleShotTimer, "_run", run),
        patch.object(_AsyncSingleShotTimer, "start", start),
    ):
        try:
            yield clock
        finally:
            for _, _, task in clock._timers:
                task.cancel()
            await asyncio.gather(
                *(task for _, _, task in clock._timers),
                return_exceptions=True,
            )


@contextlib.asynccontextmanager
async def _turn_on_light_with_transition(hass, *, reports_late, reported_color=4000):
    """Turn on a light with a 1 second transition and control its timers.

    The timers are controlled before the adaptation is sent, because the
    transition timer starts when it is sent, see #1655. The light either
    reports the adaptation (right away) or not yet (when ``reports_late``).
    """
    async with _control_transition_clock() as clock:
        switch, lights = await setup_lights_and_switch(
            hass,
            {
                CONF_LIGHTS: [ENTITY_LIGHT_3],
                CONF_INITIAL_TRANSITION: 1,
                CONF_MIN_BRIGHTNESS: 50,
                CONF_MAX_BRIGHTNESS: 50,
                CONF_MIN_COLOR_TEMP: 2500,
                CONF_MAX_COLOR_TEMP: 2500,
                CONF_DETECT_NON_HA_CHANGES: True,
                CONF_TAKE_OVER_CONTROL: True,
                CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_ALL,
            },
        )
        light = lights[2]
        assert light.entity_id == ENTITY_LIGHT_3
        assert hass.states.get(ENTITY_LIGHT_3).state == STATE_OFF
        sent = []
        original_turn_on = light.async_turn_on

        async def turn_on(**kwargs):
            # Real lights (e.g., Hue) can report a command a second or so
            # later, so drop the adaptation without updating the light's state.
            if reports_late and is_our_context(light._context):
                sent.append(kwargs)
                return
            if is_our_context(light._context):
                sent.append(kwargs)
            await original_turn_on(**kwargs)

        with patch.object(light, "async_turn_on", side_effect=turn_on):
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {
                    ATTR_ENTITY_ID: ENTITY_LIGHT_3,
                    ATTR_BRIGHTNESS: 255,
                    ATTR_COLOR_TEMP_KELVIN: reported_color,
                },
                blocking=True,
            )
            await hass.async_block_till_done()
            assert len(sent) == 1
            assert sent[0][ATTR_TRANSITION] == 1
            assert sent[0][ATTR_BRIGHTNESS] == 128
            assert sent[0][ATTR_COLOR_TEMP_KELVIN] == 2500
            state = hass.states.get(ENTITY_LIGHT_3)
            assert state.state == STATE_ON
            if reports_late:
                assert state.attributes[ATTR_BRIGHTNESS] == 255
                assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == reported_color
            yield switch, sent, clock


async def test_transition_timer_lasts_transition_plus_grace_when_sent(hass, cleanup):
    """The timer starts with extra time when sent, and without it on a report."""
    async with _turn_on_light_with_transition(hass, reports_late=False) as (
        switch,
        sent,
        clock,
    ):
        # Started when the adaptation was sent: the 1 second transition plus the
        # extra second, then restarted when the light reported it: the transition.
        assert clock.delays == [2, 1]
        assert switch.manager.transition_timers[ENTITY_LIGHT_3].is_running()


async def test_transition_timer_lasts_transition_plus_grace_without_report(
    hass,
    cleanup,
):
    """A light that doesn't report keeps the timer of the extra second."""
    async with _turn_on_light_with_transition(hass, reports_late=True) as (
        switch,
        sent,
        clock,
    ):
        assert clock.delays == [2]
        assert switch.manager.transition_timers[ENTITY_LIGHT_3].is_running()


@pytest.mark.parametrize(
    "error_type",
    [HomeAssistantError, asyncio.CancelledError],
    ids=["dispatch-error", "cancellation"],
)
@pytest.mark.parametrize("restart_timer", [False, True], ids=["original", "restarted"])
async def test_interrupted_dispatch_only_cancels_its_own_timer(
    hass,
    cleanup,
    error_type,
    restart_timer,
):
    """Dispatch errors and cancellation roll back only the timer started by that call."""
    _, switch = await setup_switch(hass, {})
    manager = switch.manager
    light = ENTITY_LIGHT_3
    hass.states.async_set(light, STATE_ON, {ATTR_BRIGHTNESS: 255})
    service_data = {ATTR_ENTITY_ID: light, ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 1}
    data = AdaptationData(
        light,
        switch.create_context("test"),
        0,
        _create_service_call_data_iterator(hass, [service_data], False),
        force=False,
        max_length=1,
        attributes=LightControlAttributes.BRIGHTNESS,
    )
    entered = asyncio.Event()
    result = asyncio.get_running_loop().create_future()

    async def dispatch(_registry, domain, service, *_args, blocking=False, **_kwargs):
        assert (domain, service) == (LIGHT_DOMAIN, SERVICE_TURN_ON)
        assert not blocking
        entered.set()
        await result

    async with _control_transition_clock():
        with patch.object(type(hass.services), "async_call", new=dispatch):
            task = asyncio.create_task(switch._execute_adaptation_calls(data))
            try:
                await asyncio.wait_for(entered.wait(), timeout=2)
                timer = manager.transition_timers[light]
                started_task = timer.task
                assert started_task is not None
                assert timer.is_running()
                assert manager.pending_transition_context_ids[light] == data.context.id
                if restart_timer:
                    manager.start_transition_timer(light)
                active_task = timer.task

                if error_type is asyncio.CancelledError:
                    task.cancel()
                else:
                    result.set_exception(HomeAssistantError("Light dispatch failed"))
                with pytest.raises(error_type):
                    await task

                assert started_task.cancelled()
                assert light not in manager.pending_transition_context_ids
                if restart_timer:
                    assert active_task is not started_task
                    assert manager.transition_timers[light].task is active_task
                    assert timer.is_running()
                else:
                    assert light not in manager.transition_timers
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def test_redundant_xy_color_command_starts_no_transition_timer(hass, cleanup):
    """Send a redundant RGB command to an XY light without starting a timer."""
    _, switch = await setup_switch(
        hass,
        {
            CONF_SKIP_REDUNDANT_COMMANDS: False,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
            CONF_SLEEP_RGB_COLOR: [255, 38, 0],
        },
    )
    await switch.sleep_mode_switch.async_turn_on()
    light = ENTITY_LIGHT_3
    hass.states.async_set(
        light,
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.XY,
            ATTR_SUPPORTED_COLOR_MODES: [ColorMode.XY],
            ATTR_SUPPORTED_FEATURES: LightEntityFeature.TRANSITION,
            ATTR_RGB_COLOR: (255, 42, 3),
            ATTR_XY_COLOR: (0.691, 0.307),
        },
    )
    calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    async with _control_transition_clock() as clock:
        await switch._adapt_light(
            light,
            switch.create_context("test"),
            transition=1,
            adapt_brightness=False,
        )
        await hass.async_block_till_done()
        assert [call.data for call in calls] == [
            {ATTR_ENTITY_ID: light, ATTR_RGB_COLOR: [255, 38, 0], ATTR_TRANSITION: 1},
        ]
        assert not clock.delays


async def test_adaptation_without_transition_starts_no_transition_timer(
    hass,
    cleanup,
):
    """A command without a transition doesn't reuse the transition of an old one."""
    async with _turn_on_light_with_transition(hass, reports_late=True) as (
        switch,
        sent,
        clock,
    ):
        timer = switch.manager.transition_timers[ENTITY_LIGHT_3]
        await clock.advance(2)  # The timer of the 1 second transition ends.
        assert not timer.is_running()
        assert clock.delays == [2]
        await switch._adapt_light(
            ENTITY_LIGHT_3,
            switch.create_context("test"),
            0,
            force=True,
        )
        await hass.async_block_till_done()
        assert len(sent) == 2
        assert ATTR_TRANSITION not in sent[1]
        assert clock.delays == [2]
        assert not timer.is_running()


async def test_interval_update_before_light_reports_adaptation(hass, cleanup):
    """An adaptation the light hasn't reported yet is not a manual change."""
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    async with _turn_on_light_with_transition(hass, reports_late=True) as (
        switch,
        sent,
        clock,
    ):
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert len(sent) == 1
        # The light is slower than its 1 second transition, but reports within
        # the extra second the timer allows for that.
        await clock.advance(1.4)
        assert switch.manager.transition_timers[ENTITY_LIGHT_3].is_running()
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert len(sent) == 1
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_3)
        == LightControlAttributes.NONE
    )
    assert not events


async def test_interval_update_after_transition_detects_unreported_adaptation(
    hass,
    cleanup,
):
    """Unreported brightness pauses both axes under PAUSE_ALL."""
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    async with _turn_on_light_with_transition(
        hass,
        reports_late=True,
        reported_color=2500,
    ) as (
        switch,
        sent,
        clock,
    ):
        timer = switch.manager.transition_timers[ENTITY_LIGHT_3]
        await clock.advance(2)  # The transition and the extra second end.
        assert not timer.is_running()
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert len(sent) == 1
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_3)
        == LightControlAttributes.BRIGHTNESS
    )
    assert (
        switch.manager.get_adaption_control_attributes(switch, ENTITY_LIGHT_3)
        == LightControlAttributes.NONE
    )
    assert len(events) == 1
    assert events[0].data[ATTR_ENTITY_ID] == ENTITY_LIGHT_3


async def _call_light_3(hass, service):
    await hass.services.async_call(
        LIGHT_DOMAIN,
        service,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
    )
    await hass.async_block_till_done()


@pytest.fixture
async def transition_switch(hass, cleanup):
    """A profile with a brightness target and a light that reports separately."""
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    return switch


_TRANSITION_LIGHT_ATTRS = {
    ATTR_BRIGHTNESS: 255,
    ATTR_SUPPORTED_COLOR_MODES: [ColorMode.BRIGHTNESS],
    ATTR_SUPPORTED_FEATURES: LightEntityFeature.TRANSITION,
}


@pytest.mark.parametrize(
    ("initial_state", "confirmed"),
    [(STATE_ON, False), (STATE_OFF, False), (STATE_ON, True)],
    ids=["on-unconfirmed", "off-unconfirmed", "on-confirmed"],
)
async def test_unavailable_cancels_only_unconfirmed_transitions(
    hass,
    transition_switch,
    initial_state,
    confirmed,
):
    """Only a reported fade survives a disconnect; explicit off still ends it."""
    light = ENTITY_LIGHT_3
    manager = transition_switch.manager
    context = transition_switch.create_context("test")
    attrs = _TRANSITION_LIGHT_ATTRS
    hass.states.async_set(light, initial_state, attrs)
    await hass.async_block_till_done()
    async with _control_transition_clock():
        await transition_switch._adapt_light(light, context, 300, force=True)
        await hass.async_block_till_done()
        timer = manager.transition_timers[light]
        assert timer.is_running()
        if confirmed:
            attrs = {**attrs, ATTR_BRIGHTNESS: 128}
            hass.states.async_set(light, STATE_ON, attrs, context=context)
            await hass.async_block_till_done()

        hass.states.async_set(light, STATE_UNAVAILABLE, attrs)
        await hass.async_block_till_done()
        assert manager.is_transition_timer_running(light) is confirmed
        assert light not in manager.pending_transition_context_ids
        if initial_state == STATE_ON:
            hass.states.async_set(light, STATE_ON, attrs)
            await hass.async_block_till_done()
            assert manager.is_transition_timer_running(light) is confirmed
        hass.states.async_set(light, STATE_OFF, attrs)
        await hass.async_block_till_done()
        assert not timer.is_running()
        assert light not in manager.transition_timers


async def test_late_report_preserves_newer_pending_timer(hass, transition_switch):
    """An older report leaves the newer send timer and its deadline in place."""
    light = ENTITY_LIGHT_3
    attrs = _TRANSITION_LIGHT_ATTRS
    hass.states.async_set(light, STATE_ON, attrs)
    manager = transition_switch.manager
    older = transition_switch.create_context("test")
    newer = transition_switch.create_context("test")
    async with _control_transition_clock() as clock:
        await transition_switch._adapt_light(light, older, 10)
        await transition_switch._adapt_light(light, newer, 30)
        await hass.async_block_till_done()
        task = manager.transition_timers[light].task

        report = {**attrs, ATTR_BRIGHTNESS: 128}
        hass.states.async_set(light, STATE_ON, report, context=older)
        await hass.async_block_till_done()
        assert manager.transition_timers[light].task is task
        assert manager.pending_transition_context_ids[light] == newer.id
        await clock.advance(30)
        assert manager.transition_timers[light].is_running()
        await clock.advance(1)
        assert not manager.transition_timers[light].is_running()
        assert light not in manager.pending_transition_context_ids


async def test_disabling_profile_preserves_shared_light_transition(hass, cleanup):
    """Turning off a profile does not interrupt another profile's transition."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_TRANSITION: 300,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_DETECT_NON_HA_CHANGES: False,
        },
    )
    await _call_light_3(hass, SERVICE_TURN_ON)
    _, other = await setup_switch(
        hass,
        {
            CONF_NAME: "other",
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
        },
    )
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    timer = switch.manager.transition_timers[ENTITY_LIGHT_3]
    assert timer.delay == 300
    assert timer.is_running()

    assert other.is_on
    await other.async_turn_off()
    with patch.object(light, "async_turn_on", wraps=light.async_turn_on) as sent:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
    sent.assert_not_awaited()
    assert timer.is_running()


async def test_redundant_brightness_does_not_starve_color_profile(hass, cleanup):
    """A redundant brightness command doesn't block the staggered color tick."""
    _, _, light = await setup_lights(hass)
    await _call_light_3(hass, SERVICE_TURN_ON)
    shared = {
        CONF_LIGHTS: [ENTITY_LIGHT_3],
        CONF_INITIAL_TRANSITION: 0,
        CONF_SKIP_REDUNDANT_COMMANDS: False,
    }
    _, brightness = await setup_switch(
        hass,
        {
            **shared,
            CONF_NAME: "bedroom_brightness",
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    _, color = await setup_switch(
        hass,
        {
            **shared,
            CONF_NAME: "bedroom_color",
            CONF_MIN_COLOR_TEMP: 2500,
            CONF_MAX_COLOR_TEMP: 2500,
        },
    )
    await brightness.adapt_color_switch.async_turn_off()
    await color.adapt_brightness_switch.async_turn_off()
    set_light_brightness(light, 128)
    await light.async_turn_on(color_temp_kelvin=4000)
    light.async_write_ha_state()
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_LIGHT_3)
    assert state.attributes[ATTR_BRIGHTNESS] == 128
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 4000

    async with _control_transition_clock() as clock:
        with patch.object(light, "async_turn_on", wraps=light.async_turn_on) as sent:
            await brightness._async_update_at_interval_action()
            await hass.async_block_till_done()
            sent.assert_awaited_once_with(brightness=128, transition=45)

            await clock.advance(16)  # Relative stagger at the default interval.
            await color._async_update_at_interval_action()
            await hass.async_block_till_done()
            assert sent.await_count == 2
            kwargs = sent.await_args.kwargs
            assert kwargs[ATTR_COLOR_TEMP_KELVIN] == 2500
            assert kwargs[ATTR_TRANSITION] == 45
            assert ATTR_BRIGHTNESS not in kwargs

    state = hass.states.get(ENTITY_LIGHT_3)
    assert state.attributes[ATTR_BRIGHTNESS] == 128
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 2500


@pytest.mark.parametrize("starting_color", [4000, 2500], ids=["changes", "unchanged"])
async def test_split_transition_keeps_interval_cadence(hass, cleanup, starting_color):
    """Both split calls fit the interval even if the color call reports nothing."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INTERVAL: 30,
            CONF_TRANSITION: 30,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 250,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MAX_COLOR_TEMP: 2500,
            CONF_DETECT_NON_HA_CHANGES: False,
        },
    )
    await _call_light_3(hass, SERVICE_TURN_ON)
    set_light_brightness(light, 255)
    await light.async_turn_on(color_temp_kelvin=starting_color)
    light.async_write_ha_state()
    await hass.async_block_till_done()

    brightness_reported = asyncio.Event()
    reported_colors = []
    pending_color_contexts = []
    manager = switch.manager

    async def record_report(event):
        state = event.data["new_state"]
        if (
            event.data[ATTR_ENTITY_ID] == ENTITY_LIGHT_3
            and state is not None
            and is_our_context(state.context, "interval")
        ):
            reported_colors.append(state.attributes[ATTR_COLOR_TEMP_KELVIN])
            brightness_reported.set()

    hass.bus.async_listen(EVENT_STATE_CHANGED, record_report)
    real_sleep = asyncio.sleep
    original_turn_on = light.async_turn_on

    async def turn_on(**kwargs):
        if ATTR_COLOR_TEMP_KELVIN in kwargs and starting_color != 2500:
            pending_color_contexts.append(
                (
                    manager.pending_transition_context_ids.get(ENTITY_LIGHT_3),
                    light._context.id,
                ),
            )
        await original_turn_on(**kwargs)

    async with _control_transition_clock() as clock:

        async def sleep(delay, *args, **kwargs):
            if delay == 15.25:
                await brightness_reported.wait()
                await clock.advance(delay)
            else:
                await real_sleep(delay, *args, **kwargs)

        with (
            patch.object(asyncio, "sleep", new=sleep),
            patch.object(light, "async_turn_on", side_effect=turn_on) as sent,
        ):
            await switch._async_update_at_interval_action()
            await hass.async_block_till_done()
            assert sent.await_count == 2
            assert reported_colors == [starting_color] + (
                [2500] if starting_color != 2500 else []
            )
            if starting_color != 2500:
                [(pending, reported)] = pending_color_contexts
                assert pending == reported
                assert ENTITY_LIGHT_3 not in manager.pending_transition_context_ids
                assert clock.delays == [16, 15, 15]
                attrs = hass.states.get(ENTITY_LIGHT_3).attributes
                hass.states.async_set(ENTITY_LIGHT_3, STATE_UNAVAILABLE, attrs)
                await hass.async_block_till_done()
                assert manager.transition_timers[ENTITY_LIGHT_3].is_running()
                hass.states.async_set(ENTITY_LIGHT_3, STATE_ON, attrs)
                await hass.async_block_till_done()

            # Next tick: 30 s interval + 0.25 s split delay + 0.5 s overhead.
            await clock.advance(15.5)
            await switch._async_update_at_interval_action()
            await hass.async_block_till_done()
            assert sent.await_count == 4


@pytest.mark.parametrize("state", [STATE_ON, STATE_OFF, None])
async def test_restore_off_state(hass, state):
    """Test that the 'off' and 'on' states are propoperly restored."""
    with patch(
        "homeassistant.helpers.restore_state.RestoreEntity.async_get_last_state",
        return_value=State(ENTITY_SWITCH, state) if state is not None else None,
    ):
        await hass.async_start()
        await hass.async_block_till_done()
        _, switch = await setup_switch(hass, {})
        if state == STATE_ON:
            assert switch.is_on
        elif state == STATE_OFF:
            assert not switch.is_on
        elif state is None:
            assert switch.is_on

        for _switch, initial_state in [
            (switch.sleep_mode_switch, False),
            (switch.adapt_brightness_switch, True),
            (switch.adapt_color_switch, True),
        ]:
            if state == STATE_ON:
                assert _switch.is_on
            elif state == STATE_OFF:
                assert not _switch.is_on
            elif state is None:
                if initial_state:
                    assert _switch.is_on
                else:
                    assert not _switch.is_on


async def test_restore_color_only_profile_with_light_already_on(hass):
    """The first adaptation uses the restored axis switches, not their defaults."""
    await setup_lights(hass)
    mock_restore_cache(
        hass,
        [
            State(ENTITY_SWITCH, STATE_ON),
            State(ENTITY_ADAPT_BRIGHTNESS_SWITCH, STATE_OFF),
        ],
    )
    calls = _track_adaptive_light_calls(hass)
    _, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_INITIAL_TRANSITION: 0},
    )
    assert switch.is_on
    assert not switch.adapt_brightness_switch.is_on
    assert calls
    assert ATTR_COLOR_TEMP_KELVIN in calls[0]
    assert all(ATTR_BRIGHTNESS not in call for call in calls)


async def test_offset_too_large(hass):
    """Test that update fails when the sunrise offset is too large.

    A 12-hour offset causes sun events to be out of order (e.g., sunrise after sunset),
    which makes the adaptive lighting algorithm fail with a ValueError.
    """
    _, switch = await setup_switch(hass, {CONF_SUNRISE_OFFSET: 3600 * 12})
    with pytest.raises(ValueError, match=r"sun events.*not in the expected order"):
        await switch._update_attrs_and_maybe_adapt_lights(
            context=switch.create_context("test"),
        )
    await hass.async_block_till_done()


async def test_turn_on_and_off_when_already_at_that_state(hass):
    """Test 'switch.turn_on/off' when switch is on/off."""
    _, switch = await setup_switch(hass, {})

    await switch.async_turn_on()
    await hass.async_block_till_done()
    await switch.async_turn_on()
    await hass.async_block_till_done()

    await switch.async_turn_off()
    await hass.async_block_till_done()
    await switch.async_turn_off()
    await hass.async_block_till_done()


async def test_async_update_at_interval_action(hass):
    """Test '_async_update_at_interval_action' method."""
    _, switch = await setup_switch(hass, {})
    await switch._async_update_at_interval_action()


async def test_stagger_offset_deterministic_and_bounded(hass):
    """Test switches get stable relative delays within the interval."""
    interval = datetime.timedelta(seconds=90)

    _, switch_a = await setup_switch(hass, {CONF_NAME: "switch_a"})
    _, switch_b = await setup_switch(hass, {CONF_NAME: "switch_b"})

    offset_a_1 = switch_a._stagger_offset(interval)
    offset_a_2 = switch_a._stagger_offset(interval)
    assert offset_a_1 == offset_a_2

    offset_b = switch_b._stagger_offset(interval)
    assert offset_a_1 != offset_b

    for offset in (offset_a_1, offset_b):
        assert datetime.timedelta(0) <= offset < interval


async def test_disable_cancels_pending_stagger(hass):
    """Test disabling the switch cancels delayed interval registration."""
    switch_module = "homeassistant.components.adaptive_lighting.switch"
    with (
        patch(
            f"{switch_module}.AdaptiveSwitch._stagger_offset",
            return_value=datetime.timedelta(seconds=10),
        ) as mock_offset,
        patch(
            f"{switch_module}.async_track_time_interval",
            return_value=lambda: None,
        ) as mock_track_interval,
    ):
        _, switch = await setup_switch(hass, {})
        mock_offset.return_value = datetime.timedelta(seconds=0.05)
        switch._update_time_interval_listener()
        await switch.async_turn_off()
        await asyncio.sleep(0.1)

    mock_track_interval.assert_not_called()


async def test_reconfigure_replaces_stagger_and_preserves_interval(hass):
    """Test the replacement starts at offset + interval and keeps its cadence."""
    calls: list[float] = []
    two_calls = asyncio.Event()
    loop = asyncio.get_running_loop()
    stagger = datetime.timedelta(seconds=0.2)

    async def record_interval(_now=None):
        calls.append(loop.time())
        if len(calls) == 2:
            two_calls.set()

    with patch(
        "homeassistant.components.adaptive_lighting.switch.AdaptiveSwitch._stagger_offset",
        return_value=datetime.timedelta(seconds=10),
    ) as mock_offset:
        _, switch = await setup_switch(hass, {})
        switch._interval = datetime.timedelta(0)
        mock_offset.return_value = stagger
        effective_interval = (
            switch._interval
            + datetime.timedelta(milliseconds=switch._send_split_delay)
            + datetime.timedelta(seconds=0.5)
        )

        with patch.object(
            switch,
            "_async_update_at_interval_action",
            side_effect=record_interval,
        ):
            switch._update_time_interval_listener()
            await asyncio.sleep(0.02)

            replacement_started = loop.time()
            switch._update_time_interval_listener()
            await asyncio.wait_for(two_calls.wait(), timeout=2)
            await switch.async_turn_off()

    first_delay = calls[0] - replacement_started
    interval_seconds = effective_interval.total_seconds()
    expected_first_delay = interval_seconds + stagger.total_seconds()
    assert expected_first_delay - 0.1 <= first_delay < expected_first_delay + 0.5
    assert interval_seconds - 0.1 <= calls[1] - calls[0] < interval_seconds + 0.5


@pytest.mark.parametrize("separate_turn_on_commands", (True, False))
async def test_separate_turn_on_commands(hass, separate_turn_on_commands):
    """Test 'separate_turn_on_commands' argument."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_SEPARATE_TURN_ON_COMMANDS: separate_turn_on_commands,
            # Keep normal brightness distinct from sleep mode at any time of day.
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    # We just turn sleep mode on and off which should change the
    # brightness and color. We don't test whether the number are exactly
    # what we expect because we do this in other tests already, we merely
    # check whether the brightness and color_temp change.
    context = switch.create_context("test")  # needs to be passed to update method
    brightness = light.brightness
    color_temp = light.color_temp_kelvin
    await switch.sleep_mode_switch.async_turn_on()
    await switch._update_attrs_and_maybe_adapt_lights(context=context)
    await hass.async_block_till_done()

    # TODO: figure out why `light.brightness` is not updating
    attrs = hass.states.get(light.entity_id).attributes
    sleep_brightness = attrs["brightness"]
    sleep_color_temp = attrs["color_temp_kelvin"]

    assert sleep_brightness != brightness
    assert sleep_color_temp != color_temp

    await switch.sleep_mode_switch.async_turn_off()
    await switch._update_attrs_and_maybe_adapt_lights(context=context)
    await hass.async_block_till_done()

    attrs = hass.states.get(light.entity_id).attributes
    brightness = attrs["brightness"]
    color_temp = attrs["color_temp_kelvin"]

    assert sleep_brightness != brightness
    assert sleep_color_temp != color_temp


@pytest.fixture
def test_area(area_registry: ar.AreaRegistry) -> ar.AreaEntry:
    """Create a real area without depending on registry internals."""
    return area_registry.async_create("Test Area")


async def test_light_switch_in_specific_area(hass, test_area):
    switch, (light, *_) = await setup_lights_and_switch(hass)

    entity = entity_registry.async_get(hass).async_get_or_create(
        LIGHT_DOMAIN,
        "template",
        light.unique_id,
    )
    entity = entity_registry.async_get(hass).async_update_entity(
        entity.entity_id,
        area_id=test_area.id,
    )
    _LOGGER.debug("test-area entity: %s", entity)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_AREA_ID: entity.area_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert light.entity_id in switch.manager.last_service_data
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_AREA_ID: entity.area_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    _LOGGER.debug(
        "switch.manager.last_service_data: %s",
        switch.manager.last_service_data,
    )
    assert light.entity_id not in switch.manager.last_service_data


async def test_change_switch_settings_service(hass):
    """Test adaptive_lighting.change_switch_settings service."""
    switch, (_, _, light) = await setup_lights_and_switch(hass)
    entity_id = light.entity_id
    assert entity_id not in switch.lights

    async def change_switch_settings(**kwargs):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                **kwargs,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    # Test changing sunrise offset
    assert switch._sun_light_settings.sunrise_offset.total_seconds() == 0
    await change_switch_settings(**{CONF_SUNRISE_OFFSET: 10})
    assert switch._sun_light_settings.sunrise_offset.total_seconds() == 10

    await change_switch_settings(
        **{
            CONF_COLOR_TEMP_MODE: "linear",
            CONF_COLOR_TEMP_MODE_TIME_DARK: 0,
            CONF_COLOR_TEMP_MODE_TIME_LIGHT: 7200,
        },
    )
    settings = switch._sun_light_settings
    assert settings.color_temp_mode == "linear"
    assert settings.color_temp_mode_time_dark.total_seconds() == 0
    assert settings.color_temp_mode_time_light.total_seconds() == 7200

    # Test changing max brightness
    assert switch._sun_light_settings.max_brightness == 100
    await change_switch_settings(**{CONF_MAX_BRIGHTNESS: 50})
    assert switch._sun_light_settings.max_brightness == 50

    # Test changing to illegal max brightness
    with pytest.raises(
        voluptuous.error.MultipleInvalid,
        match="value must be at most 100",
    ):
        await change_switch_settings(**{CONF_MAX_BRIGHTNESS: 5000})

    # Change CONF_MIN_COLOR_TEMP, the factory default is 2000, but setup_lights_and_switch
    # sets it to 2500
    assert switch._sun_light_settings.min_color_temp == 2500

    # testing with "factory" should change it to 2000
    await change_switch_settings(**{CONF_USE_DEFAULTS: "factory"})
    assert switch._sun_light_settings.min_color_temp == 2000

    # testing with "current" should not change things
    await change_switch_settings(**{CONF_USE_DEFAULTS: "current"})
    assert switch._sun_light_settings.min_color_temp == 2000

    # testing with "configuration" and setting a new value
    await change_switch_settings(
        **{CONF_USE_DEFAULTS: "configuration", CONF_MIN_COLOR_TEMP: 3000},
    )
    assert switch._sun_light_settings.min_color_temp == 3000

    # testing with "configuration" should revert back to 2500
    await change_switch_settings(**{CONF_USE_DEFAULTS: "configuration"})
    assert switch._sun_light_settings.min_color_temp == 2500


@pytest.mark.parametrize("target", ["entity", "area", "device", "all"])
async def test_change_switch_settings_entity_targets(
    hass,
    device_registry,
    test_area,
    target,
):
    """Test settings changes through Home Assistant entity targets."""
    _, switch = await setup_switch(hass, {})
    registry_entry = entity_registry.async_get(hass).async_get(switch.entity_id)
    assert registry_entry is not None
    assert registry_entry.device_id is not None
    device_registry.async_update_device(
        registry_entry.device_id,
        area_id=test_area.id,
    )
    service_data = {
        "entity": {ATTR_ENTITY_ID: switch.entity_id},
        "area": {ATTR_AREA_ID: test_area.id},
        "device": {ATTR_DEVICE_ID: registry_entry.device_id},
        "all": {ATTR_ENTITY_ID: "all"},
    }[target]

    with patch.object(
        switch,
        "_set_changeable_settings",
        wraps=switch._set_changeable_settings,
    ) as set_settings:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {**service_data, CONF_MAX_BRIGHTNESS: 50},
            blocking=True,
        )

    set_settings.assert_called_once()
    assert switch._sun_light_settings.max_brightness == 50


async def test_change_switch_settings_ignores_unknown_entity(hass):
    """Test an unknown entity target does not change a loaded profile."""
    _, switch = await setup_switch(hass, {})

    with patch.object(switch, "_set_changeable_settings") as set_settings:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: "switch.does_not_exist",
                CONF_MAX_BRIGHTNESS: 50,
            },
            blocking=True,
        )

    set_settings.assert_not_called()


async def test_change_switch_settings_checks_entity_permissions(
    hass,
    hass_read_only_user,
):
    """Test settings changes require permission to control the target entity."""
    _, switch = await setup_switch(hass, {})

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_MAX_BRIGHTNESS: 50,
            },
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    assert switch._sun_light_settings.max_brightness == DEFAULT_MAX_BRIGHTNESS


@pytest.mark.parametrize(
    "duration_input",
    ["00:30:00", 1800, {"minutes": 30}],
)
async def test_change_switch_settings_duration_reverts_and_adapts(
    hass,
    freezer,
    duration_input,
):
    """Timed overrides revert only modified fields after duration and re-adapt lights."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    switch, (light, _, _) = await setup_lights_and_switch(
        hass,
        extra_conf={CONF_INCLUDE_CONFIG_IN_ATTRIBUTES: True},
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    assert switch._sun_light_settings.max_brightness == 100
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch._sun_light_settings.sunrise_time == datetime.time(6, 0)
    assert switch._sun_light_settings.min_sunrise_time is None

    expected_until = (dt_util.utcnow() + datetime.timedelta(minutes=30)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 40,
            CONF_MAX_COLOR_TEMP: 2700,
            CONF_SUNRISE_TIME: "07:30:00",
            CONF_MIN_SUNRISE_TIME: "05:30:00",
            CONF_DURATION: duration_input,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    assert switch._sun_light_settings.max_brightness == 40
    assert switch._sun_light_settings.max_color_temp == 2700
    assert switch._sun_light_settings.sunrise_time == datetime.time(7, 30)
    assert switch._sun_light_settings.min_sunrise_time == datetime.time(5, 30)
    assert CONF_DURATION not in switch._current_settings
    assert CONF_DURATION not in switch.extra_state_attributes["configuration"]
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == expected_until
    state = hass.states.get(switch.entity_id)
    assert state is not None
    assert state.attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == expected_until

    # Just before expiry, the override is still active.
    freezer.tick(datetime.timedelta(minutes=29, seconds=59))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 40
    assert switch._sun_light_settings.max_color_temp == 2700
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == expected_until

    turn_on_calls = []

    @callback
    def _record_call(event: Event) -> None:
        if (
            event.data.get("domain") == LIGHT_DOMAIN
            and event.data.get("service") == SERVICE_TURN_ON
        ):
            turn_on_calls.append(event)

    unsub = hass.bus.async_listen(EVENT_CALL_SERVICE, _record_call)
    try:
        freezer.tick(datetime.timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    finally:
        unsub()

    assert switch._sun_light_settings.max_brightness == 100
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch._sun_light_settings.sunrise_time == datetime.time(6, 0)
    assert switch._sun_light_settings.min_sunrise_time is None
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    state = hass.states.get(switch.entity_id)
    assert state is not None
    assert state.attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    assert any(is_our_context(event.context, "revert") for event in turn_on_calls)


async def test_change_switch_settings_duration_preserves_other_automation_changes(
    hass,
    freezer,
):
    """Reverting a timed override keeps unrelated runtime changes made meanwhile."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    switch, _ = await setup_lights_and_switch(hass)
    assert switch._sun_light_settings.max_brightness == 100
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch._sun_light_settings.min_color_temp == 2500
    assert switch._sun_light_settings.sleep_brightness == 1

    expected_until = (dt_util.utcnow() + datetime.timedelta(hours=1)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 35,
            CONF_MAX_COLOR_TEMP: 2800,
            CONF_DURATION: {"hours": 1},
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # Another automation modifies different fields without a duration.
    freezer.tick(datetime.timedelta(minutes=20))
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MIN_COLOR_TEMP: 2200,
            CONF_SLEEP_BRIGHTNESS: 15,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == expected_until

    freezer.tick(datetime.timedelta(minutes=40))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert switch._sun_light_settings.max_brightness == 100
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch._sun_light_settings.min_color_temp == 2200
    assert switch._sun_light_settings.sleep_brightness == 15
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None


async def test_change_switch_settings_duration_restarts_timer_and_preserves_baseline(
    hass,
    freezer,
):
    """Repeated calls with duration restart the timer and keep original baselines."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    switch, _ = await setup_lights_and_switch(hass)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 40,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # 15 minutes later, tighten max_brightness and add max_color_temp for another 30 min.
    freezer.tick(datetime.timedelta(minutes=15))
    restarted_until = (dt_util.utcnow() + datetime.timedelta(minutes=30)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 20,
            CONF_MAX_COLOR_TEMP: 2700,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert (
        switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == restarted_until
    )

    # Passing the original 30-minute deadline must not revert anything.
    freezer.tick(datetime.timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 20
    assert switch._sun_light_settings.max_color_temp == 2700
    assert (
        switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == restarted_until
    )

    # Calling with only duration extends the active override timer.
    freezer.tick(datetime.timedelta(minutes=10))
    extended_until = (dt_util.utcnow() + datetime.timedelta(minutes=20)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_DURATION: "00:20:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == extended_until

    # Previous restarted deadline does not revert either.
    freezer.tick(datetime.timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 20
    assert switch._sun_light_settings.max_color_temp == 2700

    # At the extended deadline, both fields revert to their pre-override baselines.
    freezer.tick(datetime.timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 100
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None


async def test_change_switch_settings_duration_permanent_updates_and_use_defaults(
    hass,
    freezer,
):
    """Permanent updates drop overwritten fields; use_defaults resets or snapshots cleanly."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    switch, _ = await setup_lights_and_switch(hass)

    # 1. Partial permanent override removes only that field from the pending revert.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 40,
            CONF_MAX_COLOR_TEMP: 2700,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 75,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is not None

    freezer.tick(datetime.timedelta(minutes=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 75
    assert switch._sun_light_settings.max_color_temp == 5500
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None

    # 2. Permanently updating all overridden fields cancels the timer immediately.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 30,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 80,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    freezer.tick(datetime.timedelta(minutes=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 80

    # 3. Permanent use_defaults="configuration" cancels an active timed override.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 45,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_USE_DEFAULTS: "configuration",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch._sun_light_settings.max_brightness == 100
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None

    # 4. Timed use_defaults="configuration" snapshots settings reset by use_defaults too.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MIN_COLOR_TEMP: 2200,
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_USE_DEFAULTS: "configuration",
            CONF_MAX_BRIGHTNESS: 40,
            CONF_DURATION: "00:10:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch._sun_light_settings.min_color_temp == 2500
    assert switch._sun_light_settings.max_brightness == 40

    freezer.tick(datetime.timedelta(minutes=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert switch._sun_light_settings.min_color_temp == 2200
    assert switch._sun_light_settings.max_brightness == 100
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None


@pytest.mark.parametrize(
    "bad_duration",
    [0, "00:00:00", {"seconds": 0}, -10, {"minutes": -5}],
)
async def test_change_switch_settings_duration_rejects_non_positive(
    hass,
    bad_duration,
):
    """Non-positive duration values fail schema validation."""
    _, switch = await setup_switch(hass, {})
    with pytest.raises(voluptuous.error.MultipleInvalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_MAX_BRIGHTNESS: 50,
                CONF_DURATION: bad_duration,
            },
            blocking=True,
        )
    assert switch._sun_light_settings.max_brightness == DEFAULT_MAX_BRIGHTNESS
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None


async def test_change_switch_settings_duration_noop_without_fields(hass):
    """Calling with duration alone when no override is active does not start a timer."""
    _, switch = await setup_switch(hass, {})
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_DURATION: "00:10:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    assert switch._cancel_settings_override is None


async def test_change_switch_settings_duration_while_switch_off(hass, freezer):
    """Timed overrides update state and revert even while the main switch is off."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    switch, (light, _, _) = await setup_lights_and_switch(hass)
    await switch.async_turn_off()
    await hass.async_block_till_done()

    turn_on_calls = []

    @callback
    def _record_call(event: Event) -> None:
        if (
            event.data.get("domain") == LIGHT_DOMAIN
            and event.data.get("service") == SERVICE_TURN_ON
            and light.entity_id in str(event.data.get(ATTR_SERVICE_DATA, {}))
        ):
            turn_on_calls.append(event)

    unsub = hass.bus.async_listen(EVENT_CALL_SERVICE, _record_call)
    try:
        expected_until = (dt_util.utcnow() + datetime.timedelta(minutes=10)).isoformat()
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_MAX_BRIGHTNESS: 40,
                CONF_DURATION: "00:10:00",
            },
            blocking=True,
        )
        await hass.async_block_till_done()
        assert switch._sun_light_settings.max_brightness == 40
        state = hass.states.get(switch.entity_id)
        assert state is not None
        assert state.attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] == expected_until

        freezer.tick(datetime.timedelta(minutes=10))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    finally:
        unsub()

    assert switch._sun_light_settings.max_brightness == 100
    state = hass.states.get(switch.entity_id)
    assert state is not None
    assert state.attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is None
    assert turn_on_calls == []


async def test_change_switch_settings_duration_cancelled_on_unload(hass, freezer):
    """Unloading the integration cancels any pending timed override cleanly."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    config_entry, switch = await setup_switch(hass, {})
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 40,
            CONF_DURATION: "00:30:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch._cancel_settings_override is not None
    assert switch.extra_state_attributes[ATTR_SETTINGS_OVERRIDE_UNTIL] is not None

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert switch._cancel_settings_override is None
    assert switch._settings_override_until is None
    assert switch._settings_override_previous == {}

    with patch.object(switch, "_set_changeable_settings") as set_settings:
        freezer.tick(datetime.timedelta(minutes=30))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    set_settings.assert_not_called()


async def test_change_switch_settings_duration_preserves_manual_baseline_on_expiry(
    hass,
    freezer,
):
    """Expiring a timed override preserves last_service_data for manually paused lights."""
    freezer.move_to(datetime.datetime(2026, 6, 15, 12, 0, 0, tzinfo=datetime.UTC))
    light_entity = "light.test_manual_baseline"
    hass.states.async_set(
        light_entity,
        "on",
        {
            "brightness": 200,
            "color_temp_kelvin": 4000,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
            "min_color_temp_kelvin": 2000,
            "max_color_temp_kelvin": 6500,
        },
    )
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [light_entity],
            CONF_AUTORESET_CONTROL: 600,
        },
    )
    switch.manager.last_service_data[light_entity] = {
        "entity_id": light_entity,
        "brightness": 200,
        "color_temp_kelvin": 4000,
    }
    switch.manager.set_manual_control_attributes(light_entity)
    assert (
        switch.manager.get_manual_control_attributes(light_entity)
        == LightControlAttributes.ALL
    )
    assert light_entity in switch.manager.last_service_data

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_MAX_BRIGHTNESS: 40,
            CONF_DURATION: "00:05:00",
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # Seed baseline while paused, then verify timed override expiry preserves it.
    switch.manager.last_service_data[light_entity] = {
        "entity_id": light_entity,
        "brightness": 200,
        "color_temp_kelvin": 4000,
    }
    freezer.tick(datetime.timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert switch._sun_light_settings.max_brightness == 100
    assert (
        switch.manager.get_manual_control_attributes(light_entity)
        == LightControlAttributes.ALL
    )
    assert light_entity in switch.manager.last_service_data


async def test_cancellable_service_calls_task(hass):
    """Test the creation and execution of the task that wraps adaptation service calls."""
    light, *_ = await setup_lights(hass)
    _, switch = await setup_switch(hass, {CONF_SEPARATE_TURN_ON_COMMANDS: True})
    context = switch.create_context("test")

    assert switch.manager.adaptation_tasks_color.get(light.entity_id) is None

    service_data = {
        ATTR_BRIGHTNESS: 10,
        ATTR_COLOR_TEMP_KELVIN: 10,
        ATTR_ENTITY_ID: light.entity_id,
    }
    adaptation_data = AdaptationData(
        light.entity_id,
        context,
        0,
        _create_service_call_data_iterator(hass, [service_data], False),
        force=False,
        max_length=1,
        attributes=LightControlAttributes.ALL,
    )
    await switch.execute_cancellable_adaptation_calls(adaptation_data)

    task = switch.manager.adaptation_tasks_brightness.get(light.entity_id)
    task2 = switch.manager.adaptation_tasks_color.get(light.entity_id)
    assert task is task2
    assert task is not None
    assert task.done()


async def test_service_calls_task_cancellation(hass):
    """Tests if the task that wraps ongoing adaptation service calls gets cancelled."""
    _, switch = await setup_switch(hass, {})
    entity_id = "test_id"

    task = asyncio.ensure_future(asyncio.sleep(1))
    switch.manager.adaptation_tasks_brightness[entity_id] = task

    switch.manager.cancel_ongoing_adaptation_calls(entity_id)

    with contextlib.suppress(asyncio.CancelledError):
        await task

    assert task.cancelled()


async def _turn_on_and_track_event_contexts(
    hass: HomeAssistant,
    context_id: str | Context,
    entity_id,
    return_full_events: bool = False,
    **service_data,
):
    context = context_id if isinstance(context_id, Context) else Context(id=context_id)
    event_context_ids = []
    events = []

    async def turn_on_off_event_listener(event: Event) -> None:
        event_context_ids.append(event.context.id)
        events.append(event)

    hass.bus.async_listen(EVENT_CALL_SERVICE, turn_on_off_event_listener)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: entity_id, **service_data},
        blocking=True,
        context=context,
    )
    await hass.async_block_till_done()
    if return_full_events:
        return events
    return event_context_ids


async def _admin_context(hass: HomeAssistant, context_id: str) -> Context:
    """Create a user-originated context accepted by entity service checks."""
    user = await hass.auth.async_create_user(context_id, group_ids=[GROUP_ID_ADMIN])
    return Context(
        id=context_id,
        parent_id="automation_origin",
        user_id=user.id,
    )


async def test_apply_service_context_links_to_origin(hass):
    """The apply service links its light call to the originating service call."""
    switch, (_, _, light) = await setup_lights_and_switch(hass)
    origin = await _admin_context(hass, "apply_origin")
    events: list[Event] = []

    async def listener(event: Event) -> None:
        if (
            event.data.get("domain") == LIGHT_DOMAIN
            and event.data.get("service") == SERVICE_TURN_ON
        ):
            events.append(event)

    remove_listener = hass.bus.async_listen(EVENT_CALL_SERVICE, listener)
    try:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {
                ATTR_ENTITY_ID: switch.entity_id,
                CONF_LIGHTS: [light.entity_id],
                CONF_TURN_ON_LIGHTS: True,
            },
            blocking=True,
            context=origin,
        )
        await hass.async_block_till_done()
    finally:
        remove_listener()

    assert len(events) == 1
    assert events[0].context.parent_id == origin.id
    assert events[0].context.user_id is None


async def test_single_light_intercept_keeps_origin_context(hass):
    """A directly intercepted call keeps the original context unchanged."""
    await setup_lights_and_switch(hass, {CONF_INTERCEPT: True}, True)
    origin = await _admin_context(hass, "single_intercept_origin")

    events = await _turn_on_and_track_event_contexts(
        hass,
        origin,
        ENTITY_LIGHT_3,
        return_full_events=True,
    )

    assert len(events) == 1
    assert events[0].context.id == origin.id
    assert events[0].context.parent_id == origin.parent_id
    assert events[0].context.user_id == origin.user_id


async def test_multi_profile_intercept_context_links_to_origin(hass):
    """A secondary profile adaptation links its new call to the origin."""
    lights, _, _ = await setup_proactive_multiple_lights_two_switches(hass)
    origin = await _admin_context(hass, "multi_profile_origin")

    events = await _turn_on_and_track_event_contexts(
        hass,
        origin,
        lights[:2],
        return_full_events=True,
    )
    secondary_events = [event for event in events if ":ntrc:" in event.context.id]

    assert len(secondary_events) == 1
    assert secondary_events[0].context.parent_id == origin.id
    assert secondary_events[0].context.user_id is None


async def test_skipped_light_context_links_to_origin(hass):
    """A replay keeps the caller and an Adaptive Lighting context linked to the origin."""
    lights, _, _ = await setup_proactive_multiple_lights_two_switches(hass)
    origin = await _admin_context(hass, "skipped_light_origin")

    events = await _turn_on_and_track_event_contexts(
        hass,
        origin,
        [lights[0], lights[2]],
        return_full_events=True,
    )
    skipped_events = [
        event for event in events if is_our_context(event.context, "skipped")
    ]

    assert len(skipped_events) == 1
    replay_context = skipped_events[0].context
    assert replay_context.parent_id == origin.id
    assert replay_context.user_id == origin.user_id
    state = hass.states.get(lights[2])
    assert state.state == STATE_ON
    assert state.context.id == replay_context.id


def _mock_sun_light_settings(switch: AdaptiveSwitch, settings: dict[str, Any]):
    sun_light_settings_mock = Mock()
    sun_light_settings_mock.get_settings = Mock(return_value=settings)
    switch._sun_light_settings = sun_light_settings_mock


@pytest.mark.parametrize("initial_state", [STATE_OFF, STATE_UNKNOWN])
async def test_proactive_adaptation(hass, initial_state):
    """Adapt the original call even before the light reports its power state."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_ONLY_ONCE: True},
        all_lights=True,
    )
    state = hass.states.get(ENTITY_LIGHT_3)
    hass.states.async_set(ENTITY_LIGHT_3, initial_state, state.attributes)

    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )

    event_context_ids = await _turn_on_and_track_event_contexts(
        hass,
        "test_context",
        ENTITY_LIGHT_3,
    )

    # Expect a single service call
    assert len(event_context_ids) == 1
    assert event_context_ids == ["test_context"]

    # Expect adapted light state
    state = hass.states.get(ENTITY_LIGHT_3)
    assert state.state == STATE_ON
    # Sun light settings use %, state only contains absolute
    assert state.attributes[ATTR_BRIGHTNESS] == 171  # == 67%
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 3448


@pytest.mark.parametrize(
    ("service", "expected_on_light_state"),
    [(SERVICE_TURN_ON, STATE_ON), (SERVICE_TOGGLE, STATE_OFF)],
)
async def test_unavailable_light_does_not_block_interception(
    hass,
    service,
    expected_on_light_state,
):
    """Adapt the off target while preserving the service for skipped targets."""
    switch, (_, unavailable, _) = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_MULTI_LIGHT_INTERCEPT: False},
        all_lights=True,
    )
    unavailable._attr_available = False
    unavailable.async_write_ha_state()
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        service,
        {ATTR_ENTITY_ID: [ENTITY_LIGHT_3, ENTITY_LIGHT_1, ENTITY_LIGHT_2]},
        blocking=True,
        context=context,
    )
    await hass.async_block_till_done()

    assert switch.manager.is_proactively_adapting(context.id, ENTITY_LIGHT_3)
    adapted = hass.states.get(ENTITY_LIGHT_3)
    assert adapted.state == STATE_ON
    assert adapted.attributes[ATTR_BRIGHTNESS] == 171
    assert hass.states.is_state(ENTITY_LIGHT_1, expected_on_light_state)
    assert hass.states.is_state(ENTITY_LIGHT_2, STATE_UNAVAILABLE)
    assert not switch.manager.get_manual_control_attributes(ENTITY_LIGHT_2)


@pytest.mark.parametrize(
    "denied_light",
    [ENTITY_LIGHT_1, ENTITY_LIGHT_3],
    ids=["skipped", "intercepted"],
)
async def test_mixed_toggle_denies_all_targets_if_one_is_unauthorized(
    hass,
    hass_read_only_user,
    denied_light,
):
    """A denied target prevents both the replay and the original toggle."""
    switch, (_, unavailable, _) = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_MULTI_LIGHT_INTERCEPT: False},
        all_lights=True,
    )
    unavailable._attr_available = False
    unavailable.async_write_ha_state()
    await hass.async_block_till_done()

    targets = [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3]
    hass_read_only_user.mock_policy(
        {
            "entities": {
                "entity_ids": {
                    target: True for target in targets if target != denied_light
                },
            },
        },
    )
    context = Context(user_id=hass_read_only_user.id)
    before = [hass.states.get(target) for target in targets]
    assert [state.state for state in before] == [STATE_ON, STATE_UNAVAILABLE, STATE_OFF]

    with pytest.raises(Unauthorized) as exc_info:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TOGGLE,
            {ATTR_ENTITY_ID: targets},
            blocking=True,
            context=context,
        )
    assert exc_info.value.entity_id == denied_light
    assert exc_info.value.context is context
    await hass.async_block_till_done()

    assert [hass.states.get(target) for target in targets] == before
    assert all(
        not switch.manager.is_proactively_adapting(context.id, target)
        for target in targets
    )


@pytest.mark.parametrize("service", [SERVICE_TURN_ON, SERVICE_TOGGLE])
async def test_intercept_area_ignores_non_light_permissions(
    hass,
    hass_read_only_user,
    test_area,
    service,
):
    """An area light call doesn't require permission to control its switches."""
    await setup_lights(hass)
    registry = entity_registry.async_get(hass)
    fan = registry.async_get_or_create(
        SWITCH_DOMAIN,
        "test",
        "room_fan",
        suggested_object_id="room_fan",
    )
    for entity_id in (ENTITY_LIGHT_1, fan.entity_id):
        registry.async_update_entity(entity_id, area_id=test_area.id)
    hass.states.async_set(fan.entity_id, STATE_OFF)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )
    await hass.async_block_till_done()
    await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    assert hass.states.is_state(ENTITY_LIGHT_1, STATE_OFF)
    hass_read_only_user.mock_policy(
        {"entities": {"entity_ids": {ENTITY_LIGHT_1: True}}},
    )

    await hass.services.async_call(
        LIGHT_DOMAIN,
        service,
        {ATTR_AREA_ID: test_area.id},
        blocking=True,
        context=Context(user_id=hass_read_only_user.id),
    )
    await hass.async_block_till_done()

    adapted = hass.states.get(ENTITY_LIGHT_1)
    assert adapted.state == STATE_ON
    assert adapted.attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.is_state(fan.entity_id, STATE_OFF)


async def test_non_bare_turn_on_does_not_mark_unavailable_light_manual(hass):
    """An explicit brightness and color request doesn't mark an unavailable light."""
    switch, (_, unavailable, _) = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True},
    )
    unavailable._attr_available = False
    unavailable.async_write_ha_state()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: ENTITY_LIGHT_2,
            ATTR_BRIGHTNESS: 200,
            ATTR_COLOR_TEMP_KELVIN: 3000,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    assert not switch.manager.get_manual_control_attributes(ENTITY_LIGHT_2)


@pytest.mark.parametrize("missing_state", [False, True], ids=["unavailable", "missing"])
async def test_unready_light_turn_on_passes_through(hass, missing_state, cleanup):
    """A bare call leaves both adaptation history and service parameters intact."""
    *_, light = await setup_lights(hass)
    forwarded = []
    setup_service_call_interceptor(
        hass,
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        lambda _call, data: forwarded.append(data[CONF_PARAMS]),
    )
    config = {CONF_LIGHTS: [ENTITY_LIGHT_3], CONF_INTERCEPT: True}
    _, switch = await setup_switch(hass, config)
    light._attr_available = False
    light.async_write_ha_state()
    if missing_state:
        hass.states.async_remove(ENTITY_LIGHT_3)
    last_data = {ATTR_BRIGHTNESS: 42}
    switch.manager.last_service_data[ENTITY_LIGHT_3] = last_data
    context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
        context=context,
    )
    await hass.async_block_till_done()

    assert switch.manager.last_service_data.get(ENTITY_LIGHT_3) == last_data
    assert not switch.manager.is_proactively_adapting(context.id, ENTITY_LIGHT_3)
    assert forwarded == [{}]


async def test_proactive_adaptation_with_separate_commands(hass):
    """Validate that a split proactive adaptation yields one additional service call."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
        },
        True,
    )

    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )

    origin = await _admin_context(hass, "separate_commands_origin")
    events = await _turn_on_and_track_event_contexts(
        hass,
        origin,
        ENTITY_LIGHT_3,
        return_full_events=True,
    )
    # Wait for all adaptation tasks to complete
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    event_context_ids = [event.context.id for event in events]

    # Expect two service calls
    assert len(event_context_ids) == 2, event_context_ids
    assert event_context_ids[0] == origin.id
    assert is_our_context_id(event_context_ids[1])
    assert events[1].context.parent_id == origin.id
    assert events[1].context.user_id is None

    # Expect adapted light state
    state = hass.states.get(ENTITY_LIGHT_3)
    assert state.attributes[ATTR_BRIGHTNESS] == 171
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 3448


async def test_proactive_adaptation_toggle(hass):
    """Validate that a proactive adaptation updates service calls which toggle a light on,
    but not those which toggle off.

    This test is based on the fact that contexts of proactive adaptations are recorded.
    """
    switch, _ = await setup_lights_and_switch(hass, {CONF_INTERCEPT: True}, True)

    # Toggle ON
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
        context=Context(id="test1"),
    )

    assert switch.manager.is_proactively_adapting("test1", ENTITY_LIGHT_3)

    # Toggle OFF
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
        context=Context(id="test2"),
    )

    assert not switch.manager.is_proactively_adapting("test2", ENTITY_LIGHT_3)


async def test_proactive_adaptation_transition_override(hass):
    """Validate that transitions in service calls are preferred over the default transition."""
    switch, (_, _, light3) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 123,
        },
        True,
    )
    with patch.object(
        light3,
        "async_turn_on",
        wraps=light3.async_turn_on,
    ) as patched_async_turn_on:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
            blocking=True,
        )

        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_3, ATTR_TRANSITION: 456},
            blocking=True,
        )
        await hass.async_block_till_done()

    # Assert that default is used when no transition is specified in service call
    assert patched_async_turn_on.call_args_list, patched_async_turn_on.call_args_list
    kwargs = patched_async_turn_on.call_args_list[0].kwargs
    assert set({ATTR_TRANSITION: 123}.items()).issubset(kwargs.items())

    # Assert that specified service call transition takes precedence over default
    kwargs = patched_async_turn_on.call_args_list[1].kwargs
    assert set({ATTR_TRANSITION: 456}.items()).issubset(kwargs.items())

    # Cleanup
    switch.manager.cancel_ongoing_adaptation_calls(ENTITY_LIGHT_3)


async def setup_proactive_multiple_lights_two_switches(hass):
    await setup_lights(hass)
    # Setup switches
    lights = [
        ENTITY_LIGHT_1,
        ENTITY_LIGHT_2,
        ENTITY_LIGHT_3,
    ]
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: lights},
        blocking=True,
    )
    defaults = {
        CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
        CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
        CONF_INITIAL_TRANSITION: 0,
        CONF_TRANSITION: 0,
        CONF_DETECT_NON_HA_CHANGES: True,
        CONF_PREFER_RGB_COLOR: False,
        CONF_MIN_COLOR_TEMP: 2500,  # to not coincide with sleep_color_temp}
        CONF_INTERCEPT: True,
    }
    _, switch1 = await setup_switch(
        hass,
        {CONF_NAME: "switch1", CONF_LIGHTS: [ENTITY_LIGHT_1], **defaults},
    )
    _, switch2 = await setup_switch(
        hass,
        {CONF_NAME: "switch2", CONF_LIGHTS: [ENTITY_LIGHT_2], **defaults},
    )
    assert hass.states.get(switch1.entity_id).state == STATE_ON
    assert hass.states.get(switch2.entity_id).state == STATE_ON
    assert all(hass.states.get(light).state == STATE_OFF for light in lights)
    return lights, switch1, switch2


async def test_proactive_multiple_lights_all_at_once(hass):
    """Create switch and demo lights."""
    lights, switch1, switch2 = await setup_proactive_multiple_lights_two_switches(hass)
    _LOGGER.debug("Start test_proactive_multiple_lights_all_at_once")
    # Setup demo lights and turn on
    events = await _turn_on_and_track_event_contexts(
        hass,
        "test1",
        lights,
        return_full_events=True,
    )
    assert len(events) == 3, events

    # Original turn_on call that is intercepted
    assert events[0].context.id == "test1"
    assert events[0].data["service_data"][ATTR_ENTITY_ID] == lights

    # The `has_intercepted` path
    assert events[1].data["service_data"][ATTR_ENTITY_ID] == ENTITY_LIGHT_2
    assert ":ntrc:" in events[1].context.id

    # The skipped lights, the one not in a switch
    assert events[2].data["service_data"][ATTR_ENTITY_ID] == [ENTITY_LIGHT_3]
    assert ":skpp:" in events[2].context.id

    manager = switch1.manager
    assert manager.is_proactively_adapting("test1", ENTITY_LIGHT_1)
    assert not manager.is_proactively_adapting("test1", ENTITY_LIGHT_3)
    assert not manager.is_proactively_adapting("test1", ENTITY_LIGHT_2)
    assert manager.is_proactively_adapting(events[1].context.id, ENTITY_LIGHT_2)

    await hass.async_block_till_done()

    assert all(hass.states.get(light).state == STATE_ON for light in lights)

    # Turn on second time even though already on
    events = await _turn_on_and_track_event_contexts(
        hass,
        "test2",
        lights,
        return_full_events=True,
    )
    assert len(events) == 1, events
    assert events[0].context.id == "test2"


async def test_proactive_multiple_lights_turn_on_non_managed_light(hass):
    """Create switch and demo lights."""
    lights, switch1, switch2 = await setup_proactive_multiple_lights_two_switches(hass)
    turn_ons = await _turn_on_and_track_event_contexts(hass, "test1", lights)
    assert len(turn_ons) == 3, turn_ons
    await hass.async_block_till_done()
    assert all(hass.states.get(light).state == STATE_ON for light in lights)

    # Turn off ENTITY_LIGHT_3 (which is not in a switch), leaving the other two on
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
        blocking=True,
        context=Context(id="test2"),
    )

    # Now turn on all lights again, which means the code gets to "if skipped: if not has_intercepted:"
    turn_ons = await _turn_on_and_track_event_contexts(hass, "test2", ENTITY_LIGHT_3)
    assert len(turn_ons) == 1, turn_ons


async def test_proactive_multiple_lights_turn_on_managed_lights_only(hass):
    """Create switch and demo lights."""
    lights, switch1, switch2 = await setup_proactive_multiple_lights_two_switches(hass)
    _LOGGER.debug("Start test_proactive_multiple_lights_all_at_once")
    # Setup demo lights and turn on
    events = await _turn_on_and_track_event_contexts(
        hass,
        "test1",
        lights[:-1],
        return_full_events=True,
    )
    assert len(events) == 2, events

    # Original turn_on call that is intercepted
    assert events[0].context.id == "test1"
    assert events[0].data["service_data"][ATTR_ENTITY_ID] == lights[:-1]

    # The `has_intercepted` path
    assert events[1].data["service_data"][ATTR_ENTITY_ID] == ENTITY_LIGHT_2
    assert ":ntrc:" in events[1].context.id
    assert ATTR_BRIGHTNESS in events[1].data["service_data"]


async def test_proactive_multiple_lights_one_switch_and_one_skipped(hass):
    """Create switch and demo lights."""
    lights, switch1, _ = await setup_proactive_multiple_lights_two_switches(hass)
    two_lights = [lights[0], lights[-1]]
    _LOGGER.debug("Start test_proactive_multiple_lights_all_at_once")
    # Setup demo lights and turn on
    events = await _turn_on_and_track_event_contexts(
        hass,
        "test1",
        two_lights,
        return_full_events=True,
    )
    assert len(events) == 2, events

    # Original turn_on call that is intercepted
    assert events[0].context.id == "test1"
    assert events[0].data["service_data"][ATTR_ENTITY_ID] == two_lights

    # The skipped lights, the one not in a switch
    assert events[1].data["service_data"][ATTR_ENTITY_ID] == [ENTITY_LIGHT_3]
    assert ":skpp:" in events[1].context.id

    manager = switch1.manager
    assert manager.is_proactively_adapting("test1", ENTITY_LIGHT_1)
    assert not manager.is_proactively_adapting("test1", ENTITY_LIGHT_3)
    assert not manager.is_proactively_adapting("test1", ENTITY_LIGHT_2)

    await hass.async_block_till_done()

    assert all(hass.states.get(light).state == STATE_ON for light in two_lights)


async def test_proactive_multiple_lights_skipped_replay_kelvin(hass):
    """Replay the original Kelvin value without the legacy mired key (#1442)."""
    lights, _, _ = await setup_proactive_multiple_lights_two_switches(hass)
    two_lights = [lights[0], lights[-1]]
    kelvin = 3500
    origin = Context()
    injected = False

    def add_legacy_color_temp(call, data):
        nonlocal injected
        if call.context.id == origin.id:
            params = data[CONF_PARAMS]
            params["color_temp"] = color_temperature_kelvin_to_mired(
                params[ATTR_COLOR_TEMP_KELVIN],
            )
            injected = True

    # Mimic older HA after schema validation, before Adaptive Lighting copies the data.
    remove_interceptor = setup_service_call_interceptor(
        hass,
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        add_legacy_color_temp,
    )
    try:
        events = await _turn_on_and_track_event_contexts(
            hass,
            origin,
            two_lights,
            return_full_events=True,
            color_temp_kelvin=kelvin,
        )
    finally:
        remove_interceptor()

    assert injected, "Legacy color_temp was not injected into the original call"
    replays = [event for event in events if ":skpp:" in event.context.id]
    assert len(replays) == 1, events
    replay_data = replays[0].data[ATTR_SERVICE_DATA]
    assert replay_data[ATTR_ENTITY_ID] == [ENTITY_LIGHT_3]
    assert replay_data[ATTR_COLOR_TEMP_KELVIN] == kelvin
    assert "color_temp" not in replay_data
    assert all(hass.states.is_state(light, STATE_ON) for light in two_lights)


async def test_two_switches_for_single_light(hass):
    """Test the case where someone has two switches for a single light.

    One switch for brightness and another for color.
    """
    extra_conf = {CONF_INTERCEPT: True}
    switch1, (light1, *_) = await setup_lights_and_switch(
        hass,
        extra_conf | {CONF_NAME: "switch1"},
        all_lights=True,
    )
    switch2, (light2, *_) = await setup_lights_and_switch(
        hass,
        extra_conf | {CONF_NAME: "switch2"},
        all_lights=True,
    )
    assert light1.entity_id == light2.entity_id

    # One switch controls brightness the other color
    await switch1.adapt_color_switch.async_turn_off()
    await switch2.adapt_brightness_switch.async_turn_off()

    assert switch1.adapt_brightness_switch.is_on
    assert switch2.adapt_color_switch.is_on

    async def turn_light(state, **kwargs):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON if state else SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_1, **kwargs},
            blocking=True,
        )
        await hass.async_block_till_done()
        _LOGGER.debug("Turn light %s, to %s", state, kwargs)

    def increased_brightness():
        return max(1, (light1._attr_brightness + 100) % 255)

    def increased_color_temp():
        return max(
            (light1._attr_color_temp + 100) % light1.max_color_temp_kelvin,
            light1.min_color_temp_kelvin,
        )

    assert light1.is_on
    await turn_light(True, brightness=increased_brightness())
    await turn_light(True, color_temp_kelvin=increased_color_temp())

    attrs = hass.states.get(light1.entity_id).attributes
    before_brightness = attrs[ATTR_BRIGHTNESS]
    before_color_temp = attrs[ATTR_COLOR_TEMP_KELVIN]

    # Turn off "light1"
    await turn_light(False)

    # Turn on "light1"
    await turn_light(True)

    # Assert that the brightness and color temp have changed
    attrs = hass.states.get(light1.entity_id).attributes
    after_brightness = attrs[ATTR_BRIGHTNESS]
    after_color_temp = attrs[ATTR_COLOR_TEMP_KELVIN]
    assert before_brightness != after_brightness
    assert before_color_temp != after_color_temp


async def test_adapt_until_sleep_and_rgb_colors(hass):
    """Test setting up the Adaptive Lighting switches with different timezones.

    Also test the (sleep) brightness and color temperature settings.
    """
    lat, long, timezone = (32.87336, -117.22743, "US/Pacific")
    await async_process_ha_core_config(
        hass,
        {"latitude": lat, "longitude": long, "time_zone": timezone, "country": "US"},
    )
    switch, lights = await setup_lights_and_switch(
        hass,
        {
            CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
            CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
            CONF_ADAPT_UNTIL_SLEEP: True,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
        },
    )

    context = switch.create_context("test")  # needs to be passed to update method
    min_color_temp = switch._sun_light_settings.min_color_temp

    sunset = SUNSET.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunset = sunset - datetime.timedelta(hours=1)
    after_sunset = sunset + datetime.timedelta(hours=1)
    sunrise = SUNRISE.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunrise = sunrise - datetime.timedelta(hours=1)
    after_sunrise = sunrise + datetime.timedelta(hours=1)

    async def patch_time_and_update(time):
        with patch(
            "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
            return_value=time,
        ):
            await switch._update_attrs_and_maybe_adapt_lights(context=context)
            await hass.async_block_till_done()

    # At sunset the brightness should be max and color_temp at the smallest value
    await patch_time_and_update(sunset)
    assert not switch._settings["force_rgb_color"]
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp

    # One hour before sunset the brightness should be max and color_temp
    # not at the smallest value yet.
    await patch_time_and_update(before_sunset)
    assert not switch._settings["force_rgb_color"]
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] > min_color_temp
    assert "color_temp_kelvin" in switch.manager.last_service_data[ENTITY_LIGHT_1]

    # One hour after sunset the brightness should be down and use RGB
    await patch_time_and_update(after_sunset)
    assert switch._settings["force_rgb_color"]
    assert switch._settings[ATTR_BRIGHTNESS_PCT] < DEFAULT_MAX_BRIGHTNESS
    assert "rgb_color" in switch.manager.last_service_data[ENTITY_LIGHT_1]

    # At sunrise the brightness should be max and use Kelvin
    await patch_time_and_update(sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] == min_color_temp
    assert "color_temp_kelvin" in switch.manager.last_service_data[ENTITY_LIGHT_1]

    # One hour before sunrise the brightness should smaller than max
    # and use RGB
    await patch_time_and_update(before_sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] < DEFAULT_MAX_BRIGHTNESS
    assert "rgb_color" in switch.manager.last_service_data[ENTITY_LIGHT_1]

    # One hour after sunrise the brightness should be up and it should use Kelvin
    await patch_time_and_update(after_sunrise)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_MAX_BRIGHTNESS
    assert switch._settings["color_temp_kelvin"] > min_color_temp
    assert "color_temp_kelvin" in switch.manager.last_service_data[ENTITY_LIGHT_1]

    # Turn on sleep mode which make the brightness and color_temp
    # deterministic regardless of the time
    await switch.sleep_mode_switch.async_turn_on()
    await switch._update_attrs_and_maybe_adapt_lights(context=context)
    assert switch._settings[ATTR_BRIGHTNESS_PCT] == DEFAULT_SLEEP_BRIGHTNESS
    assert switch._settings["rgb_color"] == DEFAULT_SLEEP_RGB_COLOR


def test_lerp_color_hsv():
    assert lerp_color_hsv((255, 0, 0), (0, 255, 0), 0) == (255, 0, 0)
    assert lerp_color_hsv((255, 0, 0), (0, 255, 0), 1) == (0, 255, 0)
    assert lerp_color_hsv((255, 0, 0), (0, 255, 0), 0.5) == (255, 255, 0)
    for grey, expected in [
        ((255, 255, 255), (128, 128, 255)),
        ((64, 64, 64), (80, 80, 160)),
        ((0, 0, 0), (64, 64, 128)),
    ]:
        assert lerp_color_hsv((0, 0, 255), grey, 0.5) == expected
        assert lerp_color_hsv(grey, (0, 0, 255), 0.5) == expected
    assert lerp_color_hsv((42, 70, 90), (42, 70, 90), 0.5) == (42, 70, 90)

    red, cyan = (255, 0, 0), (0, 255, 255)
    assert lerp_color_hsv(red, cyan, 0.5) == lerp_color_hsv(cyan, red, 0.5)

    # Orange to pink should pass through red, not cyan.
    mid = lerp_color_hsv((255, 140, 40), (255, 0, 128), 0.5)
    assert mid[0] == 255
    assert mid[1] < 140

    # Tests that the interpolation is consistent
    for t in [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]:
        color = lerp_color_hsv((255, 0, 0), (0, 255, 0), t)
        inverted_color = lerp_color_hsv((0, 255, 0), (255, 0, 0), 1 - t)
        assert color == inverted_color

    with pytest.raises(AssertionError):
        lerp_color_hsv((255, 0, 0), (0, 255, 0), 1.1)


async def test_expand_light_groups_waits_for_group_state(hass):
    """Test expansion waits until a light group's state is available."""
    await setup_switch(hass, {})
    group = "light.pending_group"
    members = ["light.light_1", "light.light_2"]

    assert _expand_light_groups(hass, [group]) == [group]

    hass.states.async_set(group, STATE_ON, {ATTR_ENTITY_ID: members})

    assert _expand_light_groups(hass, [group]) == members


async def test_group_created_during_startup_tracks_manual_member_changes(hass):
    """A profile loaded before its group must track members once HA starts."""
    hass.set_state(CoreState.not_running)
    await setup_lights(hass)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: ["light.light_group"],
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    group_entry = MockConfigEntry(
        domain="group",
        title="Light Group",
        data={},
        options={"group_type": "light", "entities": [ENTITY_LIGHT_2, ENTITY_LIGHT_3]},
    )
    group_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(group_entry.entry_id)
    await hass.async_start()
    await hass.async_block_till_done()

    # Target the member directly. A still-unexpanded group would miss this call.
    member = ENTITY_LIGHT_3
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: member},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(member).attributes[ATTR_BRIGHTNESS] == 128

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: member, ATTR_BRIGHTNESS: 77},
        blocking=True,
    )
    await hass.async_block_till_done()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert hass.states.get(member).attributes[ATTR_BRIGHTNESS] == 77
    assert hass.states.get(switch.entity_id).attributes[
        "manual_control_brightness"
    ] == [member]


@pytest.mark.parametrize("proactive_service_call_adaptation", [True, False])
@pytest.mark.parametrize("take_over_control", [True, False])
@pytest.mark.parametrize("multi_light_intercept", [True, False])
async def test_light_group(
    hass,
    proactive_service_call_adaptation,
    take_over_control,
    multi_light_intercept,
    cleanup,
):
    lights = await setup_lights(hass, with_group=True)
    all_entity_ids = [light.entity_id for light in lights]
    entity_ids = all_entity_ids[:3]  # the last two are in the group
    entity_ids.append("light.light_group")
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: entity_ids,
            CONF_INTERCEPT: proactive_service_call_adaptation,
            CONF_TAKE_OVER_CONTROL: take_over_control,
            CONF_MULTI_LIGHT_INTERCEPT: multi_light_intercept,
        },
    )
    await hass.async_block_till_done()
    assert switch.is_on
    assert all(eid in switch.lights for eid in all_entity_ids)

    # Set the brightness of the group twice, once to turn it on and once to
    # trigger manual control
    for _ in range(2):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "light.light_group", ATTR_BRIGHTNESS_PCT: 50},
            blocking=True,
        )
        await hass.async_block_till_done()

    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
    )
    await hass.async_block_till_done()

    if take_over_control:
        assert switch.manager.manual_control["light.light_4"]
        assert switch.manager.manual_control["light.light_5"]
    else:
        assert not switch.manager.manual_control["light.light_4"]
        assert not switch.manager.manual_control["light.light_5"]

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: "light.light_group"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert not switch.manager.manual_control["light.light_4"]
    assert not switch.manager.manual_control["light.light_5"]
    events = await _turn_on_and_track_event_contexts(
        hass,
        "testing",
        "light.light_group",
        return_full_events=True,
    )
    if proactive_service_call_adaptation and multi_light_intercept:
        await asyncio.gather(*switch.manager.adaptation_tasks)
        # Both lights should be adapted via interception, so with the original context
        # [
        #     "testing",  # original call light 4
        #     "testing",  # original call light 5
        # ]

        assert events[0].data["service_data"][ATTR_ENTITY_ID] == "light.light_group"
        assert events[0].context.id == "testing"
        assert events[1].data["service_data"][ATTR_ENTITY_ID] == [
            "light.light_4",
            "light.light_5",
        ]
        assert events[1].context.id == "testing"
    else:
        assert events[0].data["service_data"][ATTR_ENTITY_ID] == "light.light_group"
        assert events[0].context.id == "testing"
        assert events[1].data["service_data"][ATTR_ENTITY_ID] == [
            "light.light_4",
            "light.light_5",
        ]
        assert events[1].context.id == "testing"
        e1 = events[2].data["service_data"][ATTR_ENTITY_ID]
        e2 = events[3].data["service_data"][ATTR_ENTITY_ID]
        assert (e1 == "light.light_4" and e2 == "light.light_5") or (
            e1 == "light.light_5" and e2 == "light.light_4"
        )
        assert ":lght:" in events[2].context.id
        assert ":lght:" in events[3].context.id
        assert len(events) == 4
        for event in events[:2]:
            for light in ("light.light_4", "light.light_5"):
                assert not switch.manager.is_proactively_adapting(
                    event.context.id,
                    light,
                )

    # Turn off all lights, and then turn on all lights
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: all_entity_ids},
        blocking=True,
    )
    await hass.async_block_till_done()

    # This turns on light_1, light_2, light_3, light_group (which is light_4 and light_5)
    # This should result in the intercepted adaptation of light_1, light_2, light_3
    # and skip the light_group first. Then on a second light.turn_on where the
    # light_group is expanded, with a :skpp: context_id, this goes trhough another iteration,
    # and then the light_group is adapted.
    events = await _turn_on_and_track_event_contexts(
        hass,
        "testing",
        entity_ids,
        return_full_events=True,
    )
    if proactive_service_call_adaptation and multi_light_intercept:
        await asyncio.gather(*switch.manager.adaptation_tasks)
        # Original call
        assert events[0].data["service_data"][ATTR_ENTITY_ID] == [
            "light.light_1",
            "light.light_2",
            "light.light_3",
            "light.light_group",
        ]
        assert events[0].context.id == "testing"
        # Skipped call with light_group
        assert events[1].data["service_data"][ATTR_ENTITY_ID] == ["light.light_group"]
        assert ":skpp:" in events[1].context.id
        # HA automatically forwarded call with light_group expanded with same context
        assert events[2].data["service_data"][ATTR_ENTITY_ID] == [
            "light.light_4",
            "light.light_5",
        ]
        assert ":skpp:" in events[2].context.id
        assert len(events) == 3


def _track_adaptive_light_calls(hass, *, ours_only=True):
    """Capture commands emitted by Adaptive Lighting at the HA service boundary."""
    calls = []

    # Record the event inline, before the caller can reach the split delay.
    @callback
    def track(event):
        if (
            event.data["domain"] == LIGHT_DOMAIN
            and event.data["service"] == SERVICE_TURN_ON
            and (not ours_only or is_our_context(event.context))
        ):
            calls.append(event.data["service_data"])

    hass.bus.async_listen(EVENT_CALL_SERVICE, track)
    return calls


async def _setup_group_switch(hass, **settings):
    return await setup_switch(
        hass,
        {
            CONF_LIGHTS: ["light.light_group"],
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            **settings,
        },
    )


@pytest.mark.parametrize("intercept", [False, True])
async def test_light_group_expand_disabled_off_to_on(hass, intercept, cleanup):
    """Group adaptation reaches members through the group on both turn-on paths."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(
        hass,
        expand_light_groups=False,
        intercept=intercept,
    )
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "light.light_group"},
        blocking=True,
    )
    await hass.async_block_till_done()
    await asyncio.gather(*switch.manager.adaptation_tasks)
    # HA emits the original service event before the interceptor changes its data.
    # The group forwards the injected values to its real member entities.
    expected_target = (
        ["light.light_4", "light.light_5"] if intercept else "light.light_group"
    )
    assert any(
        call[ATTR_ENTITY_ID] == expected_target and call.get(ATTR_BRIGHTNESS) == 128
        for call in calls
    ), calls
    for member in ["light.light_4", "light.light_5"]:
        assert hass.states.get(member).attributes[ATTR_BRIGHTNESS] == 128

    calls.clear()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert any(call[ATTR_ENTITY_ID] == "light.light_group" for call in calls)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "light.light_group", ATTR_BRIGHTNESS: 77},
        blocking=True,
    )
    await hass.async_block_till_done()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert hass.states.get(switch.entity_id).attributes["manual_control"] == [
        "light.light_group",
    ]
    for member in ["light.light_4", "light.light_5"]:
        assert hass.states.get(member).attributes[ATTR_BRIGHTNESS] == 77


@pytest.mark.parametrize("expand", [False, True])
@pytest.mark.parametrize("explicit_member", [False, True])
async def test_group_apply_respects_target_policy(
    hass,
    expand,
    explicit_member,
    cleanup,
):
    """Apply obeys profile expansion without widening an explicit member request."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(hass, expand_light_groups=expand)
    calls = _track_adaptive_light_calls(hass)
    target = "light.light_4" if explicit_member else "light.light_group"
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [target],
            CONF_TURN_ON_LIGHTS: True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    expected = (
        ["light.light_4"]
        if explicit_member
        else (["light.light_4", "light.light_5"] if expand else ["light.light_group"])
    )
    # HA also emits forwarded member calls; AL's own commands use a scalar target.
    assert (
        sorted(
            {
                call[ATTR_ENTITY_ID]
                for call in calls
                if isinstance(call[ATTR_ENTITY_ID], str)
            },
        )
        == expected
    )
    assert hass.states.get("light.light_4").attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.get("light.light_5").state == (
        STATE_OFF if explicit_member else STATE_ON
    )


@pytest.mark.parametrize("expand", [False, True])
async def test_group_manual_control_service(hass, expand, cleanup):
    """Group lookup and manual service use the same target policy, including reset."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(hass, expand_light_groups=expand)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {CONF_LIGHTS: ["light.light_group"], CONF_MANUAL_CONTROL: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    expected = ["light.light_4", "light.light_5"] if expand else ["light.light_group"]
    assert hass.states.get(switch.entity_id).attributes["manual_control"] == expected
    for target in expected:
        assert switch.manager.manual_control[target] == LightControlAttributes.ALL
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {CONF_LIGHTS: ["light.light_group"], CONF_MANUAL_CONTROL: False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(switch.entity_id).attributes["manual_control"] == []


@pytest.mark.parametrize("shared_member", [False, True])
async def test_group_runtime_expansion_restores_targets(hass, shared_member, cleanup):
    """Changing expansion back and forth restores groups and retires member timers."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(hass, autoreset_control_seconds=60)
    if shared_member:
        _, other = await _setup_group_switch(
            hass,
            name="member",
            lights=["light.light_4"],
            autoreset_control_seconds=60,
        )
        await other.async_turn_off()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_TURN_ON_LIGHTS: True},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: ["light.light_group"],
            CONF_MANUAL_CONTROL: True,
        },
        blocking=True,
    )
    manager = switch.manager
    old_timers = dict(manager.auto_reset_manual_control_timers)
    assert len(old_timers) == 2
    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_EXPAND_LIGHT_GROUPS: False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.lights == ["light.light_group"]
    retained = {"light.light_4"} if shared_member else set()
    assert manager.lights == {"light.light_group"} | retained
    assert set(manager.auto_reset_manual_control_timers) == retained
    for light, timer in old_timers.items():
        assert timer.is_running() == (light in retained)
    assert (
        manager.manual_control.get("light.light_5", LightControlAttributes.NONE)
        == LightControlAttributes.NONE
    )
    assert any(call[ATTR_ENTITY_ID] == "light.light_group" for call in calls)
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_EXPAND_LIGHT_GROUPS: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert switch.lights == ["light.light_4", "light.light_5"]
    assert manager.lights == {"light.light_4", "light.light_5"}
    expected = (
        ["light.light_5"] if shared_member else ["light.light_4", "light.light_5"]
    )
    assert sorted({call[ATTR_ENTITY_ID] for call in calls}) == expected
    if shared_member:
        assert manager.manual_control["light.light_4"] == LightControlAttributes.ALL


async def test_disabling_group_expansion_and_autoreset_clears_timer(hass, cleanup):
    """A zero-delay sibling does not keep a retired member's auto-reset timer."""
    await setup_lights(hass, with_group=True)
    member = "light.light_4"
    _, group = await _setup_group_switch(hass, autoreset_control_seconds=3600)
    _, sibling = await _setup_group_switch(
        hass,
        name="member",
        lights=[member],
        autoreset_control_seconds=0,
    )
    manager = group.manager
    assert manager.auto_reset_manual_control_times[member] == 3600
    manager.set_manual_control_attributes(member)
    task = manager.auto_reset_manual_control_timers[member].task
    await hass.async_block_till_done()
    state = hass.states.get(sibling.entity_id)
    assert state.attributes["autoreset_time_remaining"][member] > 0

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {
            ATTR_ENTITY_ID: group.entity_id,
            CONF_AUTORESET_CONTROL: 0,
            CONF_EXPAND_LIGHT_GROUPS: False,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    assert group.lights == ["light.light_group"]
    assert member not in manager.auto_reset_manual_control_times
    assert member not in manager.auto_reset_manual_control_timers
    assert task.cancelled()
    state = hass.states.get(sibling.entity_id)
    assert state.attributes["autoreset_time_remaining"] == {}


async def test_shrinking_zero_delay_group_preserves_shared_timer(hass, cleanup):
    """Removing a shared member from a zero-delay group leaves its timer alone."""
    await setup_lights(hass, with_group=True)
    member = "light.light_4"
    _, long = await _setup_group_switch(hass, name="long", lights=[member])
    await _setup_group_switch(
        hass,
        name="short",
        lights=[member],
        autoreset_control_seconds=600,
    )
    _, group = await _setup_group_switch(hass)
    assert member in group.lights
    # Apply the longer delay after setup, despite the short profile loading later.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: long.entity_id, CONF_AUTORESET_CONTROL: 3600},
        blocking=True,
    )
    manager = long.manager
    assert manager.auto_reset_manual_control_times[member] == 3600
    manager.set_manual_control_attributes(member)
    timer = manager.auto_reset_manual_control_timers[member]
    assert timer.is_running()
    task = timer.task
    start_time = timer.start_time
    assert timer.delay == 3600

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: group.entity_id, CONF_EXPAND_LIGHT_GROUPS: False},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert group.lights == ["light.light_group"]
    assert manager.auto_reset_manual_control_times[member] == 3600
    assert manager.auto_reset_manual_control_timers[member] is timer
    assert timer.task is task
    assert timer.start_time == start_time
    assert timer.delay == 3600
    assert timer.is_running()


@pytest.mark.parametrize("expand", [False, True])
@pytest.mark.parametrize("shared_target", [False, True])
async def test_group_runtime_change_retires_delayed_events(
    hass,
    expand,
    shared_target,
    cleanup,
):
    """Delayed reactive handlers must not command targets this profile retired."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(
        hass,
        expand_light_groups=expand,
        adapt_delay=0.1234,
    )
    retired_targets = (
        {"light.light_4", "light.light_5"} if expand else {"light.light_group"}
    )
    retained_target = "light.light_4" if expand else "light.light_group"
    if shared_target:
        _, other = await _setup_group_switch(
            hass,
            name="retained",
            lights=[retained_target],
            expand_light_groups=False,
        )
        await other.async_turn_off()

    entered, release = asyncio.Event(), asyncio.Event()
    original_sleep = asyncio.sleep
    delayed_count = 0

    async def controlled_sleep(delay, *args, **kwargs):
        nonlocal delayed_count
        if delay == 0.1234:
            delayed_count += 1
            if delayed_count == (2 if expand else 1):
                entered.set()
            await release.wait()
        else:
            await original_sleep(delay, *args, **kwargs)

    calls = _track_adaptive_light_calls(hass)
    with patch.object(asyncio, "sleep", controlled_sleep):
        try:
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: "light.light_group"},
                blocking=True,
            )
            await asyncio.wait_for(entered.wait(), timeout=2)
            await hass.services.async_call(
                DOMAIN,
                SERVICE_CHANGE_SWITCH_SETTINGS,
                {
                    ATTR_ENTITY_ID: switch.entity_id,
                    CONF_EXPAND_LIGHT_GROUPS: not expand,
                },
                blocking=True,
            )
            expected = (
                ["light.light_group"] if expand else ["light.light_4", "light.light_5"]
            )
            assert switch.lights == expected
            assert switch.manager.lights == set(expected) | (
                {retained_target} if shared_target else set()
            )
            calls.clear()
        finally:
            release.set()
            await hass.async_block_till_done()

    retired_calls = [
        call
        for call in calls
        if isinstance(call[ATTR_ENTITY_ID], str)
        and call[ATTR_ENTITY_ID] in retired_targets
    ]
    assert (
        not retired_calls
    ), f"Retired reactive handlers issued commands: {retired_calls}"
    for member in ["light.light_4", "light.light_5"]:
        assert hass.states.get(member).attributes[ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize("trigger", ["turn_on", "autoreset"])
async def test_group_mixed_profiles_preserve_tracking(hass, trigger, cleanup):
    """Expanding one profile must not remove another profile's group tracking."""
    await setup_lights(hass, with_group=True)
    _, proxy = await _setup_group_switch(
        hass,
        expand_light_groups=False,
        autoreset_control_seconds=60,
        detect_non_ha_changes=True,
    )
    _, expanded = await _setup_group_switch(
        hass,
        name="expanded",
        min_brightness=70,
        max_brightness=70,
        detect_non_ha_changes=True,
    )
    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {
            ATTR_ENTITY_ID: expanded.entity_id,
            CONF_LIGHTS: ["light.light_group"],
            CONF_TURN_ON_LIGHTS: True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert "light.light_group" in proxy.manager.lights
    calls.clear()
    if trigger == "turn_on":
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: "light.light_group"},
            blocking=True,
        )
        await hass.async_block_till_done()
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "light.light_group"},
            blocking=True,
        )
    else:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {
                ATTR_ENTITY_ID: proxy.entity_id,
                CONF_LIGHTS: ["light.light_group"],
                CONF_MANUAL_CONTROL: True,
            },
            blocking=True,
        )
        timer = proxy.manager.auto_reset_manual_control_timers["light.light_group"]
        timer.delay = 0
        timer.start()
        await timer.task
    await hass.async_block_till_done()
    # Only the proxy profile may command the group; the expanded profile uses members.
    assert {
        call[ATTR_BRIGHTNESS]
        for call in calls
        if call[ATTR_ENTITY_ID] == "light.light_group" and ATTR_BRIGHTNESS in call
    } == {128}


async def test_nested_group_apply_targets_leaves(hass, cleanup):
    """Default expansion reaches nested leaves without sending commands to subgroups."""
    await setup_lights(hass, with_group=True)
    hass.states.async_set(
        "light.outer",
        STATE_OFF,
        {ATTR_ENTITY_ID: ["light.light_group", "light.light_3"]},
    )
    _, switch = await _setup_group_switch(hass, lights=["light.outer"])
    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {CONF_LIGHTS: ["light.outer"], CONF_TURN_ON_LIGHTS: True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert sorted({call[ATTR_ENTITY_ID] for call in calls}) == [
        "light.light_3",
        "light.light_4",
        "light.light_5",
    ]
    assert switch.lights == ["light.light_3", "light.light_4", "light.light_5"]


def _state_changed_event(entity_id: str, ts: float, context: Context) -> Event:
    return Event(
        EVENT_STATE_CHANGED,
        {"entity_id": entity_id},
        time_fired_timestamp=ts,
        context=context,
    )


def _turn_on_service_event(entity_ids: list[str], ts: float, context: Context) -> Event:
    return Event(
        EVENT_CALL_SERVICE,
        {
            "domain": LIGHT_DOMAIN,
            "service": SERVICE_TURN_ON,
            "service_data": {ATTR_ENTITY_ID: entity_ids},
        },
        time_fired_timestamp=ts,
        context=context,
    )


def _turn_off_service_event(
    entity_ids: list[str],
    ts: float,
    context: Context,
    transition: float | str | None,
) -> Event:
    service_data = {ATTR_ENTITY_ID: entity_ids}
    if transition is not None:
        service_data[ATTR_TRANSITION] = transition
    return Event(
        EVENT_CALL_SERVICE,
        {
            "domain": LIGHT_DOMAIN,
            "service": SERVICE_TURN_OFF,
            "service_data": service_data,
        },
        time_fired_timestamp=ts,
        context=context,
    )


async def _turn_off_but_still_report_on(hass, light, **service_data):
    """Send 'light.turn_off' while the light keeps reporting 'on'.

    Some devices (e.g. Matter lights) report 'off' only seconds after the command.
    """
    with patch.object(light, "async_turn_off", new=AsyncMock()):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: light.entity_id, **service_data},
            blocking=True,
        )
    await hass.async_block_till_done()
    assert hass.states.get(light.entity_id).state == STATE_ON


def _calls_for(calls, entity_id):
    return [call for call in calls if entity_id in str(call.get(ATTR_ENTITY_ID))]


async def _force_adapt(hass, switch, trigger):
    if trigger == "change_switch_settings":
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            {ATTR_ENTITY_ID: switch.entity_id, CONF_MAX_BRIGHTNESS: 50},
            blocking=True,
        )
    else:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
            blocking=True,
        )
    await hass.async_block_till_done()
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()


@pytest.mark.parametrize("trigger", ["change_switch_settings", "sleep_mode"])
async def test_forced_adaptation_skips_light_still_turning_off(
    hass,
    freezer,
    trigger,
):
    """A forced adaptation must not turn on a light that is turning off (#1654)."""
    switch, lights = await setup_lights_and_switch(hass)
    light = lights[0]
    assert light.entity_id == ENTITY_LIGHT_1
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    freezer.tick(1)  # the 'on' state must be older than the 'light.turn_off'
    await _turn_off_but_still_report_on(hass, light, **{ATTR_TRANSITION: 2})

    calls = _track_adaptive_light_calls(hass)
    await _force_adapt(hass, switch, trigger)
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    # The protection ends with the turn-off window, max(transition, delay).
    freezer.tick(TURNING_OFF_DELAY + 1)
    if trigger == "sleep_mode":
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()
        calls.clear()
    await _force_adapt(hass, switch, trigger)
    assert _calls_for(calls, ENTITY_LIGHT_1)


@pytest.mark.parametrize("detect_non_ha_changes", [False, True])
async def test_interval_adaptation_skips_light_still_turning_off(
    hass,
    freezer,
    detect_non_ha_changes,
):
    """An interval update must not turn on a light that is turning off (#1759)."""
    switch, lights = await setup_lights_and_switch(
        hass,
        {CONF_DETECT_NON_HA_CHANGES: detect_non_ha_changes},
    )
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    freezer.tick(1)  # the 'on' state must be older than the 'light.turn_off'
    await _turn_off_but_still_report_on(hass, lights[0])

    calls = _track_adaptive_light_calls(hass)
    freezer.tick(1)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    # With 'detect_non_ha_changes', a light that stays on is adapted again after the
    # turn-off window. Without it, the light waits for a new turn-on, see #726.
    freezer.tick(TURNING_OFF_DELAY + 1)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert bool(_calls_for(calls, ENTITY_LIGHT_1)) is detect_non_ha_changes


async def test_interval_adaptation_skips_turn_off_during_refresh(hass, freezer):
    """An off command during polling must stop the interval from turning it back on."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
        },
    )
    calls = _track_adaptive_light_calls(hass)
    entered, release = asyncio.Event(), asyncio.Event()

    async def refresh(_hass, entity_id):
        assert entity_id == light.entity_id
        entered.set()
        await release.wait()

    freezer.tick(1)  # The stale 'on' report predates the off command.
    with patch(UPDATE_ENTITY, new=refresh):
        interval = asyncio.create_task(switch._async_update_at_interval_action())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            await _turn_off_but_still_report_on(hass, light)
        finally:
            release.set()
            await interval
    await hass.async_block_till_done()
    assert not calls

    # A missed off command should not block adaptation after the fade window.
    freezer.tick(TURNING_OFF_DELAY + 1)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert _calls_for(calls, light.entity_id)


async def test_profile_reload_keeps_an_exclusive_light_fading_off(hass, freezer):
    """Startup and the first interval after reload respect a pending fade."""
    lights = await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_INTERVAL: 10},
    )
    _, other = await setup_switch(
        hass,
        {CONF_NAME: "other", CONF_LIGHTS: [ENTITY_LIGHT_2]},
    )
    assert other.manager is switch.manager
    freezer.tick(1)
    await _turn_off_but_still_report_on(hass, lights[0], **{ATTR_TRANSITION: 60})
    calls = _track_adaptive_light_calls(hass)
    hass.config_entries.async_update_entry(entry, options={CONF_MAX_BRIGHTNESS: 50})
    await hass.async_block_till_done()

    reloaded = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert reloaded is not switch
    assert reloaded.manager is other.manager
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    freezer.tick(10)
    await reloaded._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    freezer.tick(51)
    hass.config_entries.async_update_entry(entry, options={CONF_MAX_BRIGHTNESS: 60})
    await hass.async_block_till_done()
    assert _calls_for(calls, ENTITY_LIGHT_1)


async def test_profile_reload_filters_a_fade_polling_artifact(hass, freezer):
    """A reloaded profile still recognizes a false off/on report during a fade."""
    lights = await setup_lights(hass)
    entry, _ = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1], CONF_DETECT_NON_HA_CHANGES: True},
    )
    await setup_switch(hass, {CONF_NAME: "other", CONF_LIGHTS: [ENTITY_LIGHT_2]})
    freezer.tick(1)
    await _turn_off_but_still_report_on(hass, lights[0], **{ATTR_TRANSITION: 60})

    # Some integrations reuse their cached context for both state reports
    # instead of propagating the turn-off service context.
    cached_context = Context()
    attrs = hass.states.get(ENTITY_LIGHT_1).attributes
    freezer.tick(1)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, attrs, context=cached_context)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    calls = _track_adaptive_light_calls(hass)
    freezer.tick(10)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, attrs, context=cached_context)
    await hass.async_block_till_done()
    assert not _calls_for(calls, ENTITY_LIGHT_1)


async def test_forced_adaptation_adapts_light_turned_on_after_turn_off(hass):
    """A 'light.turn_on' after the 'light.turn_off' ends the protection (#1654)."""
    switch, lights = await setup_lights_and_switch(hass)
    await _turn_off_but_still_report_on(hass, lights[0])
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not switch.manager.turn_off_in_progress(ENTITY_LIGHT_1)

    calls = _track_adaptive_light_calls(hass)
    await _force_adapt(hass, switch, "change_switch_settings")
    assert _calls_for(calls, ENTITY_LIGHT_1)


async def test_turn_off_in_progress_ends_when_light_reports_new_state(hass, freezer):
    """The protection only covers the state from before the 'light.turn_off'."""
    switch, lights = await setup_lights_and_switch(hass)
    manager = switch.manager
    entity_id = lights[0].entity_id
    freezer.tick(1)
    await _turn_off_but_still_report_on(hass, lights[0])
    assert manager.turn_off_in_progress(entity_id)

    freezer.tick(1)  # Still inside the turn-off window.
    attributes = hass.states.get(entity_id).attributes
    # Block reactive adaptation and its polling delay, not the state changes.
    with patch.object(manager, "just_turned_off", return_value=True):
        hass.states.async_set(entity_id, STATE_OFF, attributes)
        hass.states.async_set(entity_id, STATE_ON, attributes)
        await hass.async_block_till_done()

    assert (
        manager.turn_on_event[entity_id].time_fired
        < manager.turn_off_event[entity_id].time_fired
    )
    assert not manager.turn_off_in_progress(entity_id)


async def test_turn_off_in_progress_uses_longer_transition(hass, freezer):
    """A longer turn-off transition extends the protection past the default delay."""
    switch, lights = await setup_lights_and_switch(hass)
    light = lights[0]
    transition = 10
    freezer.tick(1)
    await _turn_off_but_still_report_on(hass, light, **{ATTR_TRANSITION: transition})

    freezer.tick(transition)
    assert switch.manager.turn_off_in_progress(light.entity_id)

    freezer.tick(1)
    assert not switch.manager.turn_off_in_progress(light.entity_id)


async def test_just_turned_off_group_context_reuse(hass, cleanup):
    """Group 'off' → 'on' with a reused 'turn_off' context must still adapt.

    When a member of a light group is turned on (e.g., by a motion sensor
    automation) while the group is off, the group turns on as a side effect,
    but Home Assistant may reuse the context of the earlier 'turn_off' call
    for the group's state change. `just_turned_off` used to treat this as a
    polling artifact and cancel adaptation.

    Regression test for https://github.com/basnijholt/adaptive-lighting/issues/1378
    """
    await setup_lights(hass, with_group=True)
    _, switch = await setup_switch(hass, {CONF_LIGHTS: ["light.light_group"]})
    await hass.async_block_till_done()
    manager = switch.manager

    group = "light.light_group"
    member = "light.light_4"
    now = dt_util.utcnow().timestamp()
    turn_off_context = Context()

    # The group was turned off 2 seconds ago...
    manager.on_to_off_event[group] = _state_changed_event(
        group,
        now - 2,
        turn_off_context,
    )
    # ...then an automation turned on a member light with a fresh context...
    manager.turn_on_event[member] = _turn_on_service_event(
        [member],
        now - 0.5,
        Context(),
    )
    # ...which turned the group back on, but HA reused the old turn_off context.
    manager.off_to_on_event[group] = _state_changed_event(
        group,
        now,
        turn_off_context,
    )

    # The member's turn_on explains the group's turn-on: adaptation must proceed.
    assert not await manager.just_turned_off(group)

    # A member turn_on from *before* the group was turned off does not explain
    # the group's turn-on: this must still be treated as a polling artifact.
    manager.turn_on_event[member] = _turn_on_service_event(
        [member],
        now - 10,
        Context(),
    )
    assert await manager.just_turned_off(group)

    # Without any member turn_on event, the matching context IDs must still be
    # treated as a polling artifact.
    del manager.turn_on_event[member]
    assert await manager.just_turned_off(group)


def _register_mixed_target_lights(
    hass,
    device_registry,
    floor_registry,
    label_registry,
):
    """Assign the three test lights to mixed indirect HA targets."""
    floor = floor_registry.async_create("Upstairs")
    area_registry = ar.async_get(hass)
    upstairs_area = area_registry.async_create(
        "Upstairs room",
        floor_id=floor.floor_id,
    )
    hall_area = area_registry.async_create("Hall")

    config_entry = MockConfigEntry(domain="test")
    config_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={("test", "device-target")},
    )
    label = label_registry.async_create("Skipped light")

    registry = entity_registry.async_get(hass)
    registry.async_update_entity(ENTITY_LIGHT_1, area_id=upstairs_area.id)
    registry.async_update_entity(ENTITY_LIGHT_2, area_id=hall_area.id)
    registry.async_update_entity(
        ENTITY_LIGHT_3,
        device_id=device.id,
        labels={label.label_id},
    )
    return {
        ATTR_FLOOR_ID: floor.floor_id,
        ATTR_AREA_ID: hall_area.id,
        ATTR_DEVICE_ID: device.id,
        ATTR_LABEL_ID: label.label_id,
    }


async def test_mixed_turn_off_targets_do_not_readapt_off_device_light(
    hass,
    device_registry,
    floor_registry,
    label_registry,
    cleanup,
):
    """A mixed-target turn-off must cover an already-off device light (#1069)."""
    await setup_lights(hass)
    targets = _register_mixed_target_lights(
        hass,
        device_registry,
        floor_registry,
        label_registry,
    )
    targets.pop(ATTR_LABEL_ID)

    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3],
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
        },
    )
    assert hass.states.is_state(ENTITY_LIGHT_3, STATE_OFF)

    turn_off_context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {
            **targets,
            ATTR_TRANSITION: 10,
        },
        blocking=True,
        context=turn_off_context,
    )
    await hass.async_block_till_done()

    calls = _track_adaptive_light_calls(hass)
    off_state = hass.states.get(ENTITY_LIGHT_3)
    assert off_state is not None
    hass.states.async_set(
        ENTITY_LIGHT_3,
        STATE_ON,
        off_state.attributes,
        context=turn_off_context,
    )
    await hass.async_block_till_done()

    assert not calls


async def test_intercept_replaces_all_mixed_target_selectors(
    hass,
    device_registry,
    floor_registry,
    label_registry,
    cleanup,
):
    """A narrowed intercepted call must not retain indirect target selectors."""
    lights = await setup_lights(hass)
    targets = _register_mixed_target_lights(
        hass,
        device_registry,
        floor_registry,
        label_registry,
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {
            ATTR_ENTITY_ID: [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3],
        },
        blocking=True,
    )
    await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2],
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )

    with patch.object(
        lights[2],
        "async_turn_on",
        wraps=lights[2].async_turn_on,
    ) as skipped_turn_on:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {**targets, ATTR_BRIGHTNESS: 200},
            blocking=True,
        )
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.get(ENTITY_LIGHT_2).attributes[ATTR_BRIGHTNESS] == 128
    skipped_turn_on.assert_awaited_once()
    assert skipped_turn_on.call_args.kwargs[ATTR_BRIGHTNESS] == 200


async def test_just_turned_off_same_automation_context(hass, cleanup):
    """'turn_off' and 'turn_on' from one automation share a context.

    An automation calling 'light.turn_off' and later 'light.turn_on' reuses
    its own context for both service calls, so the 'on' → 'off' and
    'off' → 'on' state changes have matching context IDs. The turn_on service
    call must take precedence over the matching-context polling-artifact check.
    """
    await setup_lights(hass)
    _, switch = await setup_switch(hass, {CONF_LIGHTS: [ENTITY_LIGHT_1]})
    await hass.async_block_till_done()
    manager = switch.manager

    now = dt_util.utcnow().timestamp()
    automation_context = Context()

    manager.turn_off_event[ENTITY_LIGHT_1] = _turn_off_service_event(
        [ENTITY_LIGHT_1],
        now - 2,
        automation_context,
        transition=10,
    )
    manager.on_to_off_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now - 2,
        automation_context,
    )
    manager.turn_on_event[ENTITY_LIGHT_1] = _turn_on_service_event(
        [ENTITY_LIGHT_1],
        now - 0.5,
        automation_context,
    )
    manager.off_to_on_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now,
        automation_context,
    )
    assert not await manager.just_turned_off(ENTITY_LIGHT_1)

    # A stale turn_on with an unrelated context does not explain the
    # 'off' → 'on' state change: still a polling artifact.
    manager.turn_on_event[ENTITY_LIGHT_1] = _turn_on_service_event(
        [ENTITY_LIGHT_1],
        now - 10,
        Context(),
    )
    assert await manager.just_turned_off(ENTITY_LIGHT_1)

    # A stale turn_on *sharing the automation's context* but fired before the
    # 'on' → 'off' state change (i.e., 'turn_on' → delay → 'turn_off' in one
    # automation run) does not explain the 'off' → 'on' state change either:
    # `turn_on_event` entries are never cleaned up, so without the time bounds
    # this would defeat the polling-artifact detection.
    manager.turn_on_event[ENTITY_LIGHT_1] = _turn_on_service_event(
        [ENTITY_LIGHT_1],
        now - 10,
        automation_context,
    )
    assert await manager.just_turned_off(ENTITY_LIGHT_1)

    # A later physical turn-on has a fresh context and must not remain blocked by
    # the old turn-off record after its transition window has elapsed.
    manager.on_to_off_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now - 20,
        automation_context,
    )
    manager.turn_off_event[ENTITY_LIGHT_1] = _turn_off_service_event(
        [ENTITY_LIGHT_1],
        now - 20,
        automation_context,
        transition=10,
    )
    manager.off_to_on_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now,
        Context(),
    )
    assert not await manager.just_turned_off(ENTITY_LIGHT_1)


@pytest.mark.parametrize(
    ("transition", "window"),
    [(10, 10), (10.0, 10), ("10", 10), ("10000", 6553), ("inf", 6553), (None, 5)],
)
async def test_just_turned_off_normalized_transition(hass, cleanup, transition, window):
    """Both turn-off guards use coerced and clamped transition windows."""
    await setup_lights(hass)
    _, switch = await setup_switch(hass, {CONF_LIGHTS: [ENTITY_LIGHT_1]})
    await hass.async_block_till_done()
    manager = switch.manager

    now = dt_util.utcnow().timestamp()
    context = Context()
    other_context = Context()

    # Setting up the switch turns the light on, and that 'turn_on' would be read
    # as the legitimate explanation for the 'off' → 'on' state changes below.
    manager.turn_on_event.pop(ENTITY_LIGHT_1, None)

    def set_events(turn_off_ts: float, off_to_on_context: Context) -> None:
        manager.turn_off_event[ENTITY_LIGHT_1] = _turn_off_service_event(
            [ENTITY_LIGHT_1],
            turn_off_ts,
            context,
            transition=transition,
        )
        manager.on_to_off_event[ENTITY_LIGHT_1] = _state_changed_event(
            ENTITY_LIGHT_1,
            turn_off_ts,
            other_context,
        )
        manager.off_to_on_event[ENTITY_LIGHT_1] = _state_changed_event(
            ENTITY_LIGHT_1,
            now,
            off_to_on_context,
        )

    # A matching context is ignored within the normalized transition window.
    set_events(now - window + 1, context)
    assert await manager.just_turned_off(ENTITY_LIGHT_1)

    # Past that window the same shape must stop matching.
    set_events(now - window - 1, context)
    assert not await manager.just_turned_off(ENTITY_LIGHT_1)

    # `just_turned_off`'s own `max(transition, TURNING_OFF_DELAY)`: reached when
    # the 'off' → 'on' state change carries a fresh context, so the check above
    # returns early and the delay is computed from the 'on' → 'off' change.
    manager.turn_off_event[ENTITY_LIGHT_1] = _turn_off_service_event(
        [ENTITY_LIGHT_1],
        now - window - 1,
        context,
        transition=transition,
    )
    manager.on_to_off_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now - window - 1,
        context,
    )
    manager.off_to_on_event[ENTITY_LIGHT_1] = _state_changed_event(
        ENTITY_LIGHT_1,
        now,
        Context(),
    )
    assert not await manager.just_turned_off(ENTITY_LIGHT_1)


@pytest.mark.parametrize(
    ("transition", "expected"),
    [("2", 2.0), ("10000", 6553), ("inf", 6553), ("-2", 0), (None, None)],
)
async def test_turn_off_event_keeps_raw_transition(hass, cleanup, transition, expected):
    """Normalize raw event data to the same transition used by the light service."""
    await setup_lights(hass)
    _, switch = await setup_switch(hass, {CONF_LIGHTS: [ENTITY_LIGHT_1]})
    await hass.async_block_till_done()
    manager = switch.manager

    service_data = {ATTR_ENTITY_ID: ENTITY_LIGHT_1}
    if transition is not None:
        service_data[ATTR_TRANSITION] = transition
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        service_data,
        blocking=True,
    )
    await hass.async_block_till_done()

    event = manager.turn_off_event[ENTITY_LIGHT_1]
    assert event.data[ATTR_SERVICE_DATA].get(ATTR_TRANSITION) == transition
    assert _turn_off_transition(event) == expected

    # A 'transition' that cannot be coerced is rejected by the schema, so it
    # never reaches the listener.
    manager.turn_off_event.pop(ENTITY_LIGHT_1)
    with pytest.raises(voluptuous.error.MultipleInvalid):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_TRANSITION: "not-a-number"},
            blocking=True,
        )
    await hass.async_block_till_done()
    assert ENTITY_LIGHT_1 not in manager.turn_off_event


async def test_just_turned_off_group_context_reuse_end_to_end(hass, cleanup):
    """A tracked member turn-on explains a group's reused OFF context (#1378)."""
    await setup_lights(hass, with_group=True)
    _, switch = await _setup_group_switch(
        hass,
        lights=["light.light_group", "light.light_4"],
        expand_light_groups=False,
        detect_non_ha_changes=True,
    )
    await hass.async_block_till_done()
    manager = switch.manager

    group = "light.light_group"
    member = "light.light_4"
    assert member in manager.lights
    assert group in manager.lights

    turn_off_context = Context()
    # The group was turned off...
    hass.bus.async_fire(
        EVENT_STATE_CHANGED,
        {
            "entity_id": group,
            "old_state": State(group, STATE_ON),
            "new_state": State(group, STATE_OFF),
        },
        context=turn_off_context,
    )
    await hass.async_block_till_done()
    assert group in manager.on_to_off_event

    # ...then an automation turned on a member light with a fresh context...
    hass.bus.async_fire(
        EVENT_CALL_SERVICE,
        {
            "domain": LIGHT_DOMAIN,
            "service": SERVICE_TURN_ON,
            "service_data": {ATTR_ENTITY_ID: [member]},
        },
        context=Context(),
    )
    await hass.async_block_till_done()
    assert member in manager.turn_on_event

    # ...which turned the group back on, but HA reused the old turn_off context.
    calls = _track_adaptive_light_calls(hass)
    state = hass.states.get(group)
    hass.states.async_set(group, STATE_ON, state.attributes, context=turn_off_context)
    await hass.async_block_till_done()

    # The real group command must survive polling-artifact detection.
    assert any(
        call[ATTR_ENTITY_ID] == group and call.get(ATTR_BRIGHTNESS) == 128
        for call in calls
    )
    for entity_id in ["light.light_4", "light.light_5"]:
        assert hass.states.get(entity_id).attributes[ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize("brightness_mode", ["linear", "tanh"])
@pytest.mark.parametrize(("dark", "light"), ([900, 1800], [1800, 900], [1800, 1800]))
async def test_brightness_mode(hass, brightness_mode, dark, light):
    """Test brightness mode.

    We are not testing the "default" mode because that is tested in all other tests.
    """
    is_symmetric = dark == light
    _, switch = await setup_switch(
        hass,
        {
            CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
            CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
            CONF_BRIGHTNESS_MODE: brightness_mode,
            CONF_BRIGHTNESS_MODE_TIME_DARK: datetime.timedelta(seconds=dark),
            CONF_BRIGHTNESS_MODE_TIME_LIGHT: datetime.timedelta(seconds=light),
        },
    )

    context = switch.create_context("test")  # needs to be passed to update method
    min_brightness = switch._sun_light_settings.min_brightness
    max_brightness = switch._sun_light_settings.max_brightness
    brightness_range = max_brightness - min_brightness
    brightness_event = min_brightness + brightness_range / 2
    dark = switch._sun_light_settings.brightness_mode_time_dark
    light = switch._sun_light_settings.brightness_mode_time_light

    sunset = SUNSET.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunset = sunset - light
    after_sunset = sunset + dark
    sunrise = SUNRISE.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    before_sunrise = sunrise - dark
    after_sunrise = sunrise + light

    light_brightness = (
        max_brightness
        if brightness_mode == "linear"
        else 0.95 * brightness_range + min_brightness
    )
    dark_brightness = (
        min_brightness
        if brightness_mode == "linear"
        else 0.05 * brightness_range + min_brightness
    )

    def is_approx_equal(a, b):
        return abs(a - b) < 0.01

    async def patch_time_and_update(time):
        with patch(
            "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
            return_value=time,
        ):
            await switch._update_attrs_and_maybe_adapt_lights(context=context)
            await hass.async_block_till_done()

    if is_symmetric:
        # At sunset the brightness should be 50%
        await patch_time_and_update(sunset)
        assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], brightness_event)

    # Before sunset the brightness should be max
    await patch_time_and_update(before_sunset)
    assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], light_brightness)

    # After sunset the brightness should be dark_brightness
    await patch_time_and_update(after_sunset)
    assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], dark_brightness)

    if is_symmetric:
        # At sunrise the brightness should be 50%
        await patch_time_and_update(sunrise)
        assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], brightness_event)

    # Before sunrise the brightness should be min
    await patch_time_and_update(before_sunrise)
    assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], dark_brightness)

    # After sunrise the brightness should be light_brightness
    await patch_time_and_update(after_sunrise)
    assert is_approx_equal(switch._settings[ATTR_BRIGHTNESS_PCT], light_brightness)


async def test_simple_switch_initial_state_not_none(hass):
    """Test that SimpleSwitch._state is not None after __init__.

    Regression test for https://github.com/basnijholt/adaptive-lighting/issues/1264

    When an entity is disabled in Home Assistant, async_added_to_hass() is never
    called. Previously, SimpleSwitch._state was initialized to None and only set
    to True/False in async_added_to_hass(). This caused an infinite loop in
    AdaptiveSwitch._setup_listeners() which waits for all SimpleSwitch._state
    to be not None.

    The fix is to initialize _state to the initial_state value in __init__.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: DEFAULT_NAME})
    entry.add_to_hass(hass)

    # Create a SimpleSwitch without calling async_added_to_hass
    # (simulating a disabled entity)
    switch = SimpleSwitch(
        which="Test",
        initial_state=True,
        hass=hass,
        config_entry=entry,
        icon="mdi:test",
    )

    # Before the fix: _state would be None, causing infinite loop
    # After the fix: _state should be the initial_state value
    assert switch._state is not None, (
        "SimpleSwitch._state should not be None after __init__. "
        "This would cause an infinite loop in _setup_listeners when the entity is disabled."
    )
    assert switch._state is True  # Should be the initial_state value


async def test_simple_switch_state_after_async_added_to_hass(hass):
    """Test that SimpleSwitch._state is properly set after async_added_to_hass.

    This ensures the fix for #1264 doesn't break normal entity initialization.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: DEFAULT_NAME})
    entry.add_to_hass(hass)

    # Create switches with different initial states
    switch_true = SimpleSwitch(
        which="Test True",
        initial_state=True,
        hass=hass,
        config_entry=entry,
        icon="mdi:test",
    )
    switch_false = SimpleSwitch(
        which="Test False",
        initial_state=False,
        hass=hass,
        config_entry=entry,
        icon="mdi:test",
    )

    # Verify initial state is set correctly
    assert switch_true._state is True
    assert switch_false._state is False

    # Call async_added_to_hass (simulating normal entity setup)
    # Since there's no last state, it should use the initial_state
    await switch_true.async_added_to_hass()
    await switch_false.async_added_to_hass()

    # State should still be correct after async_added_to_hass
    assert switch_true._state is True
    assert switch_false._state is False


def test_attributes_have_changed_light_mode_switch():
    """Test detection of external light mode changes (color_temp vs rgb vs xy).

    Regression test for https://github.com/basnijholt/adaptive-lighting/issues/1275

    When a user activates a Hue Scene (or similar) via an external app, the light
    may switch from color_temp mode to RGB/XY mode (or vice versa). This should be
    detected as an external change so AL doesn't immediately override it.

    The _has_color_mode_changed() function checks the original attributes BEFORE
    any conversion, enabling bidirectional mode change detection.
    """
    context = Context()
    base_kwargs = {
        "light": "light.test",
        "context": context,
    }
    kwargs_adapt_color = base_kwargs

    # color_temp → RGB
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        **kwargs_adapt_color,
    ), "Should detect color_temp → RGB mode switch"

    # color_temp → XY
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        **kwargs_adapt_color,
    ), "Should detect color_temp → XY mode switch"

    # RGB → color_temp
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        **kwargs_adapt_color,
    ), "Should detect RGB → color_temp mode switch"

    # RGB → XY
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        **kwargs_adapt_color,
    ), "Should detect RGB → XY mode switch"

    # XY → color_temp
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        **kwargs_adapt_color,
    ), "Should detect XY → color_temp mode switch"

    # XY → RGB
    assert _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        **kwargs_adapt_color,
    ), "Should detect XY → RGB mode switch"

    # No mode change - same type with same values shouldn't be detected
    assert not _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_COLOR_TEMP_KELVIN: 4000},
        **kwargs_adapt_color,
    ), "Same color_temp should not be detected as change"

    assert not _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_RGB_COLOR: (255, 0, 0)},
        **kwargs_adapt_color,
    ), "Same RGB should not be detected as change"

    assert not _attributes_have_changed(
        old_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        new_attributes={ATTR_BRIGHTNESS: 128, ATTR_XY_COLOR: (0.64, 0.33)},
        **kwargs_adapt_color,
    ), "Same XY should not be detected as change"


# Regression tests for bugs found in PR #1348 by @protyposis
# See: https://github.com/basnijholt/adaptive-lighting/pull/1348


async def test_multi_light_intercept_prepares_adaptation_for_first_entity(hass):
    """Test that adaptation data is prepared for the first entity, not the last.

    Regression test for a bug where `entity_id` from a for-loop was used after
    the loop ended, causing `prepare_adaptation_data` to be called with only
    the last entity's ID instead of the first.

    In `_service_interceptor_turn_on_single_light_handler`:
    ```python
    for entity_id in entity_ids:
        self.clear_proactively_adapting_for_light(entity_id)

    adaptation_data = await switch.prepare_adaptation_data(
        entity_id,  # BUG: This uses the last entity_id from the loop!
        transition,
    )
    ```

    The adaptation data should be prepared for the first entity in the list since
    that's the one whose service call is being intercepted and modified.

    See: https://github.com/basnijholt/adaptive-lighting/pull/1348
    """
    switch, _ = await setup_lights_and_switch(hass, {CONF_INTERCEPT: True}, True)

    # Turn off all lights first
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3]},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Mock prepare_adaptation_data to track which entity_id it's called with
    original_prepare = switch.prepare_adaptation_data
    called_with_entities = []

    async def mock_prepare_adaptation_data(light, *args, **kwargs):
        called_with_entities.append(light)
        return await original_prepare(light, *args, **kwargs)

    switch.prepare_adaptation_data = mock_prepare_adaptation_data

    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )

    # Turn on multiple lights at once - this triggers the interceptor
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: [ENTITY_LIGHT_1, ENTITY_LIGHT_2]},
        blocking=True,
    )
    await hass.async_block_till_done()

    # The bug causes prepare_adaptation_data to be called with the LAST entity
    # (ENTITY_LIGHT_2) instead of the FIRST entity (ENTITY_LIGHT_1)
    assert len(called_with_entities) >= 1, "prepare_adaptation_data should be called"

    # The first call should be for ENTITY_LIGHT_1 (the first entity in the list)
    # since the intercepted service call will apply to all entities in entity_ids
    # BUG: Currently this fails because entity_id is ENTITY_LIGHT_2 (the last one)
    assert called_with_entities[0] == ENTITY_LIGHT_1, (
        f"prepare_adaptation_data should be called with the first entity "
        f"({ENTITY_LIGHT_1}), but was called with {called_with_entities[0]}. "
        f"This indicates the bug where the last entity from the for-loop is used."
    )


async def test_skipped_lights_context_not_from_arbitrary_switch(hass):
    """Test that context for skipped lights uses manager, not an arbitrary switch.

    Regression test for a bug where the context for skipped lights was created
    using `switch.create_context("skipped")` where `switch` was from the last
    iteration of a for-loop, which had no relationship to the skipped lights.

    The fix uses `self.create_context("skipped")` on the AdaptiveLightingManager
    instead, which uses "manager" as the context name.

    See: https://github.com/basnijholt/adaptive-lighting/pull/1348
    """
    # Setup two switches with different lights
    lights, switch1, switch2 = await setup_proactive_multiple_lights_two_switches(hass)

    # Turn on all three lights at once:
    # - ENTITY_LIGHT_1 is in switch1
    # - ENTITY_LIGHT_2 is in switch2
    # - ENTITY_LIGHT_3 is not in any switch (will be skipped)
    events = await _turn_on_and_track_event_contexts(
        hass,
        "test_skipped_context",
        lights,
        return_full_events=True,
    )

    # Find the skipped event (contains ":skpp:" in context)
    skipped_events = [e for e in events if ":skpp:" in e.context.id]
    assert (
        len(skipped_events) == 1
    ), f"Expected 1 skipped event, got {len(skipped_events)}"

    skipped_event = skipped_events[0]
    skipped_context_id = skipped_event.context.id

    # Extract the name_hash from the context
    # Context format: {timestamp}:{al}:{name_hash}:{which_short}:{index}
    context_parts = skipped_context_id.split(":")
    assert len(context_parts) >= 4, f"Unexpected context format: {skipped_context_id}"

    # The context should still be recognized as ours
    assert is_our_context_id(skipped_context_id), "Skipped context should be recognized"
    assert is_our_context_id(
        skipped_context_id,
        "skipped",
    ), "Skipped context should have 'skipped' marker"

    # Verify the skipped lights are the ones not in any switch
    assert skipped_event.data["service_data"][ATTR_ENTITY_ID] == [ENTITY_LIGHT_3]

    # After the fix, the context should use "manager" as the name, not a switch name.
    # The name_hash is the 3rd segment (index 2) in the context ID.
    name_hash_in_context = context_parts[2]
    expected_manager_hash = short_hash("manager")
    assert name_hash_in_context == expected_manager_hash, (
        f"Skipped context should use 'manager' hash ({expected_manager_hash}), "
        f"but got {name_hash_in_context}. This indicates the context is still "
        f"being created from an arbitrary switch instead of the manager."
    )


async def test_automation_turn_on_from_off_not_marked_as_manual_control(hass):
    """Test that turning on a light from OFF via automation is not marked as manual control.

    Regression test for https://github.com/basnijholt/adaptive-lighting/issues/1378

    When an automation turns on a light from OFF state with brightness/color attributes,
    the light should NOT be marked as manually controlled. Adaptive Lighting should
    adapt the light normally.

    The bug in v1.30.0 was that `update_manually_controlled_from_event` was called for
    ALL `light.turn_on` events, not just when the light was already ON. This caused
    lights turned on by automations to be incorrectly marked as "manually controlled".
    """
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_TAKE_OVER_CONTROL: True,
            CONF_DETECT_NON_HA_CHANGES: False,
        },
    )

    # Ensure light is OFF
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_OFF

    # Verify light is not manually controlled
    assert not switch.manager.manual_control.get(
        ENTITY_LIGHT_1,
    ), "Light should not be manually controlled before test"

    # Simulate an automation turning on the light with brightness
    # This is an external call (not from AL) with brightness attribute
    external_context = Context(id="automation_context_12345")
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: ENTITY_LIGHT_1,
            ATTR_BRIGHTNESS: 255,
        },
        blocking=True,
        context=external_context,
    )
    await hass.async_block_till_done()

    # The light should be ON
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON

    # CRITICAL: The light should NOT be marked as manually controlled!
    # The bug in v1.30.0 would incorrectly mark this as manual control because
    # the turn_on had a brightness attribute.
    manual_control_attrs = switch.manager.manual_control.get(ENTITY_LIGHT_1)
    assert not manual_control_attrs, (
        f"Bug confirmed: Light was incorrectly marked as manually controlled "
        f"(attributes: {manual_control_attrs}) when turned on from OFF state. "
        f"Lights turned on from OFF by automations should NOT be marked as "
        f"manually controlled - only lights that were already ON and then had "
        f"their brightness/color changed externally should be marked as such."
    )


@pytest.mark.parametrize("intercept", [True, False])
async def test_manual_control_on_external_turn_on_allows_tracked_service_call(
    hass,
    intercept,
):
    """Test a real HA turn-on remains eligible for initial adaptation."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: intercept,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_BRIGHTNESS: 200},
        blocking=True,
        context=Context(id=f"ha_turn_on_{intercept}"),
    )
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_LIGHT_1)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 128
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.NONE
    )


@pytest.mark.parametrize("intercept", [True, False])
@pytest.mark.parametrize(
    (
        "manual_control_on_external_turn_on",
        "detect_non_ha_changes",
        "enabled",
        "expected_manual_control",
        "expected_adaptation",
    ),
    [
        (True, True, LightControlAttributes.ALL, LightControlAttributes.ALL, False),
        (True, False, LightControlAttributes.ALL, LightControlAttributes.ALL, False),
        (True, True, LightControlAttributes.COLOR, LightControlAttributes.COLOR, False),
        (True, True, LightControlAttributes.NONE, LightControlAttributes.NONE, False),
        (False, True, LightControlAttributes.ALL, LightControlAttributes.NONE, True),
        (False, False, LightControlAttributes.ALL, LightControlAttributes.ALL, False),
    ],
)
async def test_manual_control_on_external_turn_on_external_state_change(
    hass,
    freezer,
    intercept,
    manual_control_on_external_turn_on,
    detect_non_ha_changes,
    enabled,
    expected_manual_control,
    expected_adaptation,
):
    """Test an unmatched off-to-on state event follows the opt-in policy."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            "manual_control_on_external_turn_on": manual_control_on_external_turn_on,
            CONF_DETECT_NON_HA_CHANGES: detect_non_ha_changes,
            CONF_INTERCEPT: intercept,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    if LightControlAttributes.BRIGHTNESS not in enabled:
        await switch.adapt_brightness_switch.async_turn_off()
    if LightControlAttributes.COLOR not in enabled:
        await switch.adapt_color_switch.async_turn_off()
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    external_attributes = dict(hass.states.get(ENTITY_LIGHT_1).attributes)
    external_attributes[ATTR_BRIGHTNESS] = 200
    hass.states.async_set(
        ENTITY_LIGHT_1,
        STATE_OFF,
        external_attributes,
        context=Context(id=f"unmatched_turn_off_{intercept}"),
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_OFF
    freezer.tick(6)

    hass.states.async_set(
        ENTITY_LIGHT_1,
        STATE_ON,
        external_attributes,
        context=Context(id=f"unmatched_turn_on_{intercept}"),
    )
    await hass.async_block_till_done()

    assert not events
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == expected_manual_control
    )
    last_service_data = switch.manager.last_service_data.get(ENTITY_LIGHT_1)
    if expected_adaptation:
        assert last_service_data[ATTR_BRIGHTNESS] == 128
    else:
        assert last_service_data is None
        assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 200


@pytest.mark.parametrize("intercept", [True, False])
async def test_manual_control_on_external_turn_on_keeps_non_ha_change_detection(
    hass,
    intercept,
):
    """Test the option does not disable manual tracking for an on light."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_INTERCEPT: intercept,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
        transition=0,
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128

    set_light_brightness(light, 200)
    light.async_write_ha_state()
    await switch._update_attrs_and_maybe_adapt_lights(
        context=switch.create_context("test"),
        transition=0,
    )
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 200
    assert (
        switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.BRIGHTNESS
    )


@pytest.mark.parametrize("intercept", [True, False])
async def test_adapt_only_on_bare_turn_on_respects_pause_changed_mode(hass, intercept):
    """Test that adapt_only_on_bare_turn_on respects take_over_control_mode=PAUSE_CHANGED.

    When adapt_only_on_bare_turn_on=True and take_over_control_mode=PAUSE_CHANGED,
    turning on a light from OFF with only brightness should:
    1. Mark ONLY brightness as manually controlled (not all attributes)
    2. Continue adapting color (since only brightness was specified)

    This test verifies the integration of #1356 (individual attribute tracking)
    with adapt_only_on_bare_turn_on. Prior to the fix, the code would return early
    after marking attributes as manually controlled, skipping all adaptation
    including unspecified attributes like color.

    The test is parameterized with intercept=True/False to verify consistency
    between the intercept path and the reactive (event-based) path.
    """
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_TAKE_OVER_CONTROL: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED.value,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True,
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_INTERCEPT: intercept,
        },
    )

    # Verify settings
    assert switch._take_over_control
    assert switch._take_over_control_mode == TakeOverControlMode.PAUSE_CHANGED
    assert switch._adapt_only_on_bare_turn_on

    # Ensure light is OFF
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_OFF

    # Clear any prior service data
    switch.manager.last_service_data.pop(ENTITY_LIGHT_1, None)

    # Turn on light from OFF with only brightness (simulating a scene or automation)
    external_context = Context(id="scene_turn_on_with_brightness")
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: ENTITY_LIGHT_1,
            ATTR_BRIGHTNESS: 200,  # Only brightness specified
        },
        blocking=True,
        context=external_context,
    )
    await hass.async_block_till_done()

    # Light should be ON
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON

    # 1. Verify that ONLY brightness is marked as manually controlled
    manual_control_attrs = switch.manager.manual_control.get(ENTITY_LIGHT_1)
    assert manual_control_attrs == LightControlAttributes.BRIGHTNESS, (
        f"Expected only BRIGHTNESS to be marked as manually controlled, "
        f"but got: {manual_control_attrs}. With adapt_only_on_bare_turn_on=True, "
        f"only the attributes specified in the turn_on call should be marked."
    )

    # 2. Verify that color WAS adapted (last_service_data should have color_temp)
    last_service_data = switch.manager.last_service_data.get(ENTITY_LIGHT_1)
    assert last_service_data is not None, (
        "Bug: last_service_data is None, meaning adaptation was skipped entirely. "
        "With PAUSE_CHANGED mode, color should still be adapted since only brightness "
        "was marked as manually controlled."
    )
    assert ATTR_COLOR_TEMP_KELVIN in last_service_data, (
        f"Bug: Color was not adapted. last_service_data={last_service_data}. "
        f"With take_over_control_mode=PAUSE_CHANGED and only brightness marked "
        f"as manually controlled, color_temp should still be adapted."
    )


@pytest.mark.parametrize("intercept", [False, True])
@pytest.mark.parametrize("bare_only", [False, True])
async def test_turn_on_preserves_ignored_brightness(hass, intercept, bare_only):
    """Brightness alone does not make a turn-on non-bare for a color-only profile."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: intercept,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: bare_only,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
        all_lights=True,
    )
    await switch.adapt_brightness_switch.async_turn_off()
    eid = light.entity_id
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)

    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()

    assert light.brightness == 77
    assert light.color_temp_kelvin == pytest.approx(4000, abs=25)
    assert not switch.manager.get_manual_control_attributes(eid)
    assert not events
    assert (
        switch.manager.is_proactively_adapting(
            switch.manager.turn_on_event[eid].context.id,
            eid,
        )
        == intercept
    )


async def test_bare_only_turn_on_preserves_profile_with_brightness_step(hass):
    """HA defers profile expansion when the caller supplies a brightness step."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: True,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
        all_lights=True,
    )
    await switch.adapt_brightness_switch.async_turn_off()
    eid = light.entity_id
    await _call_light(hass, SERVICE_TURN_ON, eid, profile="relax", brightness_step=77)
    await hass.async_block_till_done()

    assert (
        switch.manager.get_manual_control_attributes(eid)
        == LightControlAttributes.COLOR
    )
    assert light.brightness == 77
    assert light.hs_color == pytest.approx(color_xy_to_hs(0.5119, 0.4147))


@pytest.mark.parametrize("with_step", [False, True])
async def test_brightness_only_light_profile_does_not_pause_color(
    hass,
    tmp_path,
    with_step,
):
    """A named HA profile only controls the attributes it actually supplies."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "light_profiles.csv").write_text(
        "id,x,y,brightness\ndim,,,77\n",
        encoding="utf-8",
    )
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_MIN_BRIGHTNESS: 50, CONF_MAX_BRIGHTNESS: 50},
    )
    await switch.adapt_brightness_switch.async_turn_off()
    eid = light.entity_id
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    params = {"brightness_step": -20} if with_step else {}
    expected_brightness = 108 if with_step else 77

    await _call_light(hass, SERVICE_TURN_ON, eid, profile="dim", **params)
    await hass.async_block_till_done()

    assert light.is_on
    assert light.brightness == expected_brightness
    assert not switch.manager.get_manual_control_attributes(eid)
    assert not events


@pytest.mark.parametrize(
    ("params", "expected_manual"),
    [
        ({"white": True}, LightControlAttributes.NONE),
        ({"white": 200}, LightControlAttributes.BRIGHTNESS),
        ({"white": True, ATTR_BRIGHTNESS: 77}, LightControlAttributes.BRIGHTNESS),
    ],
    ids=["mode-only", "numeric-white", "mode-and-brightness"],
)
async def test_white_turn_on_only_pauses_explicit_brightness(
    hass,
    params,
    expected_manual,
):
    """Selecting white mode alone does not override brightness adaptation."""
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {CONF_MIN_BRIGHTNESS: 50, CONF_MAX_BRIGHTNESS: 50},
    )
    await switch.adapt_color_switch.async_turn_off()
    assert light.is_on
    assert light.brightness == 128
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)

    await _call_light(hass, SERVICE_TURN_ON, light.entity_id, **params)
    await hass.async_block_till_done()

    manual = switch.manager.get_manual_control_attributes(light.entity_id)
    assert manual == expected_manual
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == (
        [expected_manual] if expected_manual else []
    )


async def test_non_bare_turn_on_preserves_scene_with_unmatched_context(hass):
    """Protect explicit scene brightness even when the device loses the call context."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: True,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
        all_lights=True,
    )
    device_context = Context()
    turn_on = light.async_turn_on

    async def report_with_new_context(**params):
        if params.get(ATTR_BRIGHTNESS) == 77:
            light.async_set_context(device_context)
        await turn_on(**params)

    with patch.object(light, "async_turn_on", side_effect=report_with_new_context):
        await _call_light(hass, SERVICE_TURN_ON, light.entity_id, brightness=77)
        await hass.async_block_till_done()

    manager = switch.manager
    assert manager.off_to_on_event[light.entity_id].context == device_context
    assert (
        manager.get_manual_control_attributes(light.entity_id)
        == LightControlAttributes.BRIGHTNESS
    )
    assert light.brightness == 77
    assert light.color_temp_kelvin == pytest.approx(4000, abs=25)


@pytest.mark.parametrize(
    ("brightness_args", "expected_brightness", "brightness_enabled"),
    [
        ({"brightness": 77}, 77, False),
        ({"brightness_step": 77}, 77, False),
        ({"brightness_step_pct": 20}, 51, True),
    ],
)
async def test_intercepted_color_target_tracks_first_physical_change(
    hass,
    brightness_args,
    expected_brightness,
    brightness_enabled,
):
    """Only the injected, non-conflicting color target seeds the baseline."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_INTERCEPT: True,
            CONF_ADAPT_ONLY_ON_BARE_TURN_ON: not brightness_enabled,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
        all_lights=True,
    )
    if not brightness_enabled:
        await switch.adapt_brightness_switch.async_turn_off()
    eid = light.entity_id
    await _call_light(hass, SERVICE_TURN_ON, eid, **brightness_args)
    await hass.async_block_till_done()
    assert light.brightness == expected_brightness
    manager = switch.manager
    baseline = manager.last_service_data[eid]
    assert baseline[ATTR_COLOR_TEMP_KELVIN] == 4000
    assert ATTR_BRIGHTNESS not in baseline

    await light.async_turn_on(color_temp_kelvin=3000)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert manager.get_manual_control_attributes(eid) == LightControlAttributes.COLOR


@pytest.mark.parametrize("second_profile_adapts_brightness", [False, True])
async def test_multi_profile_non_bare_turn_on(hass, second_profile_adapts_brightness):
    """Keep caller brightness on both profiles, including when forwarding the call."""
    await setup_lights(hass)
    color_only, scene = ENTITY_LIGHT_1, ENTITY_LIGHT_2
    profiles = []
    for name, eid in (("color", color_only), ("scene", scene)):
        _, switch = await setup_switch(
            hass,
            {
                CONF_NAME: name,
                CONF_LIGHTS: [eid],
                CONF_INTERCEPT: True,
                CONF_MULTI_LIGHT_INTERCEPT: True,
                CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True,
                CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
                CONF_MIN_COLOR_TEMP: 4000,
                CONF_MAX_COLOR_TEMP: 4000,
            },
        )
        profiles.append(switch)
        await _call_light(hass, SERVICE_TURN_OFF, eid)
    await hass.async_block_till_done()
    color_profile, scene_profile = profiles
    await color_profile.adapt_brightness_switch.async_turn_off()
    manager = scene_profile.manager
    if second_profile_adapts_brightness:
        manager.set_manual_control_attributes(scene, LightControlAttributes.COLOR)
    else:
        await scene_profile.adapt_brightness_switch.async_turn_off()

    await _call_light(hass, SERVICE_TURN_ON, [color_only, scene], brightness=77)
    await hass.async_block_till_done()
    assert not manager.get_manual_control_attributes(color_only)
    for eid in (color_only, scene):
        attrs = hass.states.get(eid).attributes
        assert attrs[ATTR_BRIGHTNESS] == 77
        if eid == color_only or not second_profile_adapts_brightness:
            assert attrs[ATTR_COLOR_TEMP_KELVIN] == pytest.approx(4000, abs=25)
    if second_profile_adapts_brightness:
        assert (
            manager.get_manual_control_attributes(scene) == LightControlAttributes.ALL
        )
        states = manager.last_manual_control_state[scene]
        assert set(states) == {LightControlAttributes.BRIGHTNESS}
        assert states[LightControlAttributes.BRIGHTNESS][ATTR_BRIGHTNESS] == 77
    else:
        assert not manager.get_manual_control_attributes(scene)
        replay = manager.off_to_on_event[scene].context
        assert is_our_context(replay, "skipped")
        assert replay.parent_id == manager.off_to_on_event[color_only].context.id


async def test_shared_light_turn_on_keeps_scene_brightness(hass):
    """Both profiles see the original call even after the first adapts color."""
    light = (await setup_lights(hass))[2]
    eid = light.entity_id
    for name, disabled_axis in (("color", "brightness"), ("brightness", "color")):
        _, switch = await setup_switch(
            hass,
            {
                CONF_NAME: name,
                CONF_LIGHTS: [eid],
                CONF_INTERCEPT: True,
                CONF_DETECT_NON_HA_CHANGES: True,
                CONF_ADAPT_ONLY_ON_BARE_TURN_ON: True,
                CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
                CONF_INITIAL_TRANSITION: 0,
                CONF_MIN_BRIGHTNESS: 50,
                CONF_MAX_BRIGHTNESS: 50,
                CONF_MIN_COLOR_TEMP: 4000,
                CONF_MAX_COLOR_TEMP: 4000,
            },
        )
        await getattr(switch, f"adapt_{disabled_axis}_switch").async_turn_off()

    await _call_light(hass, SERVICE_TURN_ON, eid, brightness=77)
    await hass.async_block_till_done()

    assert light.brightness == 77
    assert light.color_temp_kelvin == pytest.approx(4000, abs=25)
    assert (
        switch.manager.get_manual_control_attributes(eid)
        == LightControlAttributes.BRIGHTNESS
    )


@pytest.mark.parametrize(
    ("disabled_axis", "params", "brightness", "kelvin"),
    [
        (None, {ATTR_BRIGHTNESS: 1}, 128, 4000),
        ("brightness", {ATTR_BRIGHTNESS: 77}, 77, 4000),
        ("brightness", {"brightness_step_pct": 20}, 51, 4000),
        ("color", {ATTR_COLOR_TEMP_KELVIN: 3125}, 128, 3125),
    ],
)
async def test_multi_profile_turn_on_preserves_transition(
    hass,
    cleanup,
    disabled_axis,
    params,
    brightness,
    kelvin,
):
    """Use the caller's fade and preserve values on disabled axes for each light."""
    first, second = (await setup_lights(hass, with_group=True))[3:5]
    for light in (first, second):
        light._attr_supported_features |= LightEntityFeature.TRANSITION
        light.async_write_ha_state()
        _, switch = await setup_switch(
            hass,
            {
                CONF_NAME: light.entity_id,
                CONF_LIGHTS: [light.entity_id],
                CONF_INTERCEPT: True,
                CONF_MULTI_LIGHT_INTERCEPT: True,
                CONF_INITIAL_TRANSITION: 1,
                CONF_MIN_BRIGHTNESS: 50,
                CONF_MAX_BRIGHTNESS: 50,
                CONF_MIN_COLOR_TEMP: 4000,
                CONF_MAX_COLOR_TEMP: 4000,
            },
        )
        if disabled_axis is not None:
            await getattr(switch, f"adapt_{disabled_axis}_switch").async_turn_off()

    with (
        patch.object(first, "async_turn_on", wraps=first.async_turn_on) as first_call,
        patch.object(
            second,
            "async_turn_on",
            wraps=second.async_turn_on,
        ) as second_call,
    ):
        await _call_light(
            hass,
            SERVICE_TURN_ON,
            [first.entity_id, second.entity_id],
            transition=30,
            **params,
        )
        await hass.async_block_till_done()

    for light, call in ((first, first_call), (second, second_call)):
        call.assert_awaited_once()
        assert call.await_args.kwargs[ATTR_TRANSITION] == 30
        assert light.brightness == brightness
        assert light.color_temp_kelvin == pytest.approx(kelvin, abs=25)


@pytest.mark.parametrize("split", [False, True], ids=["combined", "split"])
async def test_detect_non_ha_changes_after_intercepted_turn_on(hass, split, cleanup):
    """Detect a physical dimmer change on the first poll after a bare turn-on."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_INTERVAL: 3600,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: 3125,  # Exactly 320 mireds on older HA.
            "force_rgb_color": False,
        },
    )

    await _call_light(hass, SERVICE_TURN_ON, light.entity_id)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    assert light.brightness == 128
    assert light.color_temp_kelvin == 3125
    assert not switch.manager.get_manual_control_attributes(light.entity_id)

    # Only polling reveals the new brightness; no HA light service was called.
    set_light_brightness(light, 200)

    async def report_brightness(_hass, _entity_id):
        light.async_write_ha_state()

    with patch(UPDATE_ENTITY, side_effect=report_brightness) as update_entity:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

    update_entity.assert_awaited_once_with(hass, light.entity_id)
    assert (
        switch.manager.get_manual_control_attributes(light.entity_id)
        == LightControlAttributes.BRIGHTNESS
    )
    assert light.brightness == 200


@pytest.mark.parametrize("split", [False, True], ids=["combined", "split"])
async def test_detect_color_change_after_intercepted_rgb_turn_on(hass, split, cleanup):
    """Compare with the HS light's effective target, not the requested RGB values."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
            CONF_SLEEP_RGB_COLOR: [80, 0, 0],
            CONF_INTERVAL: 3600,
        },
    )
    set_light_color_mode(light, ColorMode.HS)
    await switch.sleep_mode_switch.async_turn_on()
    await hass.async_block_till_done()
    await _call_light(hass, SERVICE_TURN_ON, light.entity_id)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    assert hass.states.get(light.entity_id).attributes[ATTR_RGB_COLOR] == (255, 0, 0)

    async def report_color(_hass, _entity_id):
        light.async_write_ha_state()

    with patch(UPDATE_ENTITY, side_effect=report_color) as update_entity:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        update_entity.assert_awaited_once_with(hass, light.entity_id)
        assert not switch.manager.get_manual_control_attributes(light.entity_id)

        # Change hue without calling a Home Assistant light service.
        light._attr_hs_color = (240, 100)
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

    assert (
        switch.manager.get_manual_control_attributes(light.entity_id)
        == LightControlAttributes.COLOR
    )
    assert hass.states.get(light.entity_id).attributes[ATTR_RGB_COLOR] == (0, 0, 255)


@pytest.mark.parametrize(
    ("repeat_bare_turn_on", "mode", "intercept"),
    [
        (False, TakeOverControlMode.PAUSE_ALL, False),
        (False, TakeOverControlMode.PAUSE_CHANGED, False),
        (True, TakeOverControlMode.PAUSE_ALL, True),
        (True, TakeOverControlMode.PAUSE_CHANGED, True),
    ],
    ids=[
        "direct-pause-all-reactive",
        "direct-pause-changed-reactive",
        "bare-turn-on-pause-all-intercept",
        "bare-turn-on-pause-changed-intercept",
    ],
)
async def test_detect_non_ha_changes_with_separate_turn_on_commands(
    hass,
    repeat_bare_turn_on,
    mode,
    intercept,
):
    """Regression test for detect_non_ha_changes with separate_turn_on_commands.

    With separate_turn_on_commands=True, each adaptation cycle makes two sequential
    light.turn_on calls (brightness, then color). If the second call overwrites
    last_service_data instead of merging, brightness is dropped — and
    _attributes_have_changed silently skips the brightness comparison, so a direct
    Zigbee brightness change is never detected as manual control.

    A repeated bare light.turn_on from an automation must not hide the physical
    change before the periodic adaptation path runs.
    """
    switch, (light, *_) = await setup_lights_and_switch(
        hass,
        {
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_TAKE_OVER_CONTROL_MODE: mode,
            CONF_INTERCEPT: intercept,
        },
    )

    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: 3000,
            "force_rgb_color": False,
        },
    )

    context = switch.create_context("interval")

    async def update(force: bool = False):
        await switch._update_attrs_and_maybe_adapt_lights(
            context=context,
            force=force,
            transition=0,
        )
        await hass.async_block_till_done()

    await update(force=True)

    al_brightness = light.brightness
    assert al_brightness is not None
    al_color_temp = light.color_temp_kelvin
    assert al_color_temp is not None
    switch.manager.manual_control[ENTITY_LIGHT_1] = LightControlAttributes.NONE

    manual_brightness = (
        al_brightness - 120 if al_brightness >= 120 else al_brightness + 120
    )
    set_light_brightness(light, manual_brightness)

    if repeat_bare_turn_on:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light.entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()

    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: 4000,
            "force_rgb_color": False,
        },
    )

    async def _flush_attr_state(hass, entity_id):
        """Mimic a ZHA attribute report: write current hardware state to HA."""
        light.async_write_ha_state()

    with patch(
        "homeassistant.components.adaptive_lighting.switch.async_update_entity",
        new=AsyncMock(side_effect=_flush_attr_state),
    ):
        await update(force=False)
        await update(force=False)

    assert (
        light.brightness == manual_brightness
    ), f"AL overrode manual brightness {manual_brightness} with {light.brightness}"
    expected_color_temp = (
        4000 if mode == TakeOverControlMode.PAUSE_CHANGED else al_color_temp
    )
    assert light.color_temp_kelvin == expected_color_temp


async def test_fresh_install_entity_ids(hass):
    """Test the entity ids a new install gets with device-relative naming."""
    _, switch = await setup_switch(hass, {})

    assert switch.entity_id == ENTITY_SWITCH
    assert switch.sleep_mode_switch.entity_id == ENTITY_SLEEP_MODE_SWITCH
    assert switch.adapt_brightness_switch.entity_id == ENTITY_ADAPT_BRIGHTNESS_SWITCH
    assert switch.adapt_color_switch.entity_id == ENTITY_ADAPT_COLOR_SWITCH


async def test_existing_entity_ids_are_preserved(hass):
    """Test an install predating this change keeps its entity ids.

    The unique ids are unchanged, so the entity registry must keep the
    classic `..._sleep_mode_<name>` id instead of renaming the entity.
    """
    classic_entity_id = f"{_SWITCH_FMT}_sleep_mode_{DEFAULT_NAME}"
    assert classic_entity_id != ENTITY_SLEEP_MODE_SWITCH

    registry = entity_registry.async_get(hass)
    registry.async_get_or_create(
        SWITCH_DOMAIN,
        DOMAIN,
        f"{DEFAULT_NAME}_sleep_mode",
        suggested_object_id=classic_entity_id.split(".", 1)[1],
    )

    _, switch = await setup_switch(hass, {})

    assert switch.sleep_mode_switch.entity_id == classic_entity_id


def test_validate_ui_options_win_over_stale_data():
    """A UI-configured entry's `options` (from the options flow) must win.

    `data` for a `SOURCE_USER` entry either only holds the entry name, or -
    for entries created before `data`/`options` were split - a stale
    snapshot from initial setup. Either way, a later change made through
    the options flow (stored in `options`) must not be silently discarded
    by that stale/legacy `data`.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        source=SOURCE_USER,
        data={CONF_NAME: DEFAULT_NAME, CONF_LIGHTS: ["light.a"]},
        options={CONF_LIGHTS: ["light.a", "light.b"]},
    )

    result = validate(entry)

    assert result[CONF_LIGHTS] == ["light.a", "light.b"]


def test_validate_yaml_data_wins_over_stray_options():
    """A YAML-imported entry's `data` must keep winning over `options`.

    YAML configuration is the source of truth for a `SOURCE_IMPORT` entry,
    so any leftover `options` (e.g. from a UI setup that predates the YAML
    import) must not override it.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        source=SOURCE_IMPORT,
        data={CONF_NAME: DEFAULT_NAME, CONF_LIGHTS: ["light.a"]},
        options={CONF_LIGHTS: ["light.b"]},
    )

    result = validate(entry)

    assert result[CONF_LIGHTS] == ["light.a"]


@pytest.mark.parametrize("service", [SERVICE_TURN_ON, SERVICE_TOGGLE])
@pytest.mark.parametrize("explicit", [False, True], ids=["area", "direct"])
@pytest.mark.parametrize("managed", [False, True], ids=["unmanaged", "managed"])
@pytest.mark.parametrize(
    "registry_settings",
    [
        {},
        {"entity_category": EntityCategory.CONFIG},
        {"entity_category": EntityCategory.DIAGNOSTIC},
        {"hidden_by": entity_registry.RegistryEntryHider.USER},
    ],
    ids=["normal", "config", "diagnostic", "hidden"],
)
async def test_intercept_preserves_area_target_exclusions(
    hass: HomeAssistant,
    test_area: ar.AreaEntry,
    service: str,
    explicit: bool,
    managed: bool,
    registry_settings: dict[str, Any],
):
    """Area calls exclude hidden/categorized lights; direct calls honor them."""
    await setup_lights(hass)
    registry = entity_registry.async_get(hass)
    lights = [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3]
    for light in lights:
        registry.async_update_entity(light, area_id=test_area.id)
    registry.async_update_entity(ENTITY_LIGHT_3, **registry_settings)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: lights},
        blocking=True,
    )
    await hass.async_block_till_done()
    await setup_switch(
        hass,
        {
            CONF_LIGHTS: (
                [ENTITY_LIGHT_1, ENTITY_LIGHT_3] if managed else [ENTITY_LIGHT_1]
            ),
            CONF_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    assert all(hass.states.get(light).state == STATE_OFF for light in lights)

    target = {ATTR_ENTITY_ID: lights} if explicit else {ATTR_AREA_ID: test_area.id}
    await hass.services.async_call(LIGHT_DOMAIN, service, target, blocking=True)
    await hass.async_block_till_done()

    # Both normal lights turn on; only the managed one gets adaptive brightness.
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.get(ENTITY_LIGHT_2).state == STATE_ON
    assert hass.states.get(ENTITY_LIGHT_2).attributes.get(ATTR_BRIGHTNESS) != 128
    target_state = hass.states.get(ENTITY_LIGHT_3)
    if registry_settings and not explicit:
        assert target_state.state == STATE_OFF
    else:
        assert target_state.state == STATE_ON
        if managed:
            assert target_state.attributes[ATTR_BRIGHTNESS] == 128
        else:
            assert target_state.attributes.get(ATTR_BRIGHTNESS) != 128


@pytest.mark.skipif(not TARGET_EXCLUDE, reason="Target `exclude` needs HA 2026.11+")
@pytest.mark.parametrize("service", [SERVICE_TURN_ON, SERVICE_TOGGLE])
@pytest.mark.parametrize("explicit", [False, True], ids=["area", "direct"])
@pytest.mark.parametrize("managed", [False, True], ids=["unmanaged", "managed"])
@pytest.mark.parametrize("multi_light_intercept", [False, True])
async def test_intercept_honors_target_exclude(
    hass: HomeAssistant,
    test_area: ar.AreaEntry,
    service: str,
    explicit: bool,
    managed: bool,
    multi_light_intercept: bool,
):
    """Lights in a target's `exclude` block stay off when the call is intercepted."""
    await setup_lights(hass)
    registry = entity_registry.async_get(hass)
    lights = [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3]
    for light in lights:
        registry.async_update_entity(light, area_id=test_area.id)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: lights},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Registered before the switch, so the interceptor wraps this recorder and
    # it sees every call as Adaptive Lighting forwards it: the rewritten
    # original call and the follow-up `light.turn_on` for skipped lights.
    forwarded: list[tuple[Context, list[str]]] = []

    def record_forwarded(call: ServiceCall, data: dict[str, Any]) -> None:
        forwarded.append((call.context, cv.ensure_list(data.get(ATTR_ENTITY_ID))))

    for intercepted_service in (SERVICE_TURN_ON, SERVICE_TOGGLE):
        setup_service_call_interceptor(
            hass,
            LIGHT_DOMAIN,
            intercepted_service,
            record_forwarded,
        )

    await setup_switch(
        hass,
        {
            CONF_LIGHTS: (
                [ENTITY_LIGHT_1, ENTITY_LIGHT_3] if managed else [ENTITY_LIGHT_1]
            ),
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: multi_light_intercept,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    assert all(hass.states.get(light).state == STATE_OFF for light in lights)

    target = {ATTR_ENTITY_ID: lights} if explicit else {ATTR_AREA_ID: test_area.id}
    target["exclude"] = {ATTR_ENTITY_ID: [ENTITY_LIGHT_3]}
    context = Context()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        service,
        target,
        blocking=True,
        context=context,
    )
    await hass.async_block_till_done()

    # The original call reached the light service rewritten to the lights
    # Adaptive Lighting resolved, so the interceptor handled it.
    original = [eids for ctx, eids in forwarded if ctx.id == context.id]
    assert len(original) == 1
    # Every light Adaptive Lighting forwarded, in the rewritten call or its
    # own follow-up calls, is a targeted light that isn't excluded.
    from_call = [
        eids for ctx, eids in forwarded if context.id in (ctx.id, ctx.parent_id)
    ]
    assert {eid for eids in from_call for eid in eids} == {
        ENTITY_LIGHT_1,
        ENTITY_LIGHT_2,
    }

    # Managed light: adapted. Unmanaged targeted light: on, not adapted.
    # Excluded light: untouched.
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.get(ENTITY_LIGHT_2).state == STATE_ON
    assert hass.states.get(ENTITY_LIGHT_2).attributes.get(ATTR_BRIGHTNESS) != 128
    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_OFF


@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("target_group", [False, True])
@pytest.mark.parametrize("skip_redundant", [False, True])
async def test_multi_light_intercept_adapts_every_member(
    hass,
    split,
    target_group,
    skip_redundant,
    cleanup,
):
    """Each member receives brightness and color, including split follow-up calls."""
    lights = await setup_lights(hass, with_group=True)
    # The second member already has target brightness; its color still needs work.
    set_light_brightness(lights[4], 171)
    lights[4].async_write_ha_state()
    members = ["light.light_4", "light.light_5"]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: members,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_SKIP_REDUNDANT_COMMANDS: skip_redundant,
            CONF_INITIAL_TRANSITION: 0,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    events = await _turn_on_and_track_event_contexts(
        hass,
        "multi_light_split",
        "light.light_group" if target_group else members,
        return_full_events=True,
    )
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()

    if split:
        color_targets = {
            event.data["service_data"][ATTR_ENTITY_ID]
            for event in events
            if ATTR_COLOR_TEMP_KELVIN in event.data["service_data"]
        }
        assert color_targets == set(members)
    for entity_id in members:
        state = hass.states.get(entity_id)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_BRIGHTNESS] == 171
        assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 3448


class _InterceptColorLight(LightEntity):
    """Report the mode and values received from the real HA light service."""

    _attr_is_on = False
    _attr_should_poll = False
    _attr_min_color_temp_kelvin = 2000
    _attr_max_color_temp_kelvin = 6500

    def __init__(self, name, mode):
        self._attr_name = name
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}
        if mode is ColorMode.RGB:
            self._attr_supported_color_modes.add(ColorMode.COLOR_TEMP)
            self._attr_color_mode = ColorMode.COLOR_TEMP

    async def async_turn_on(self, **kwargs):
        self._attr_is_on = True
        if ATTR_BRIGHTNESS in kwargs:
            self._attr_brightness = kwargs[ATTR_BRIGHTNESS]
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = kwargs[ATTR_COLOR_TEMP_KELVIN]
        if ATTR_RGB_COLOR in kwargs:
            self._attr_color_mode = ColorMode.RGB
            self._attr_rgb_color = tuple(kwargs[ATTR_RGB_COLOR])
        if ATTR_RGBW_COLOR in kwargs:
            self._attr_color_mode = ColorMode.RGBW
            self._attr_rgbw_color = tuple(kwargs[ATTR_RGBW_COLOR])
        self.async_write_ha_state()


@pytest.mark.parametrize(
    ("mode", "sleep_color_source", "prefer_rgb"),
    [
        pytest.param(ColorMode.RGBW, "color_temp", False, id="rgbw-kelvin"),
        pytest.param(ColorMode.RGBW, ATTR_RGB_COLOR, False, id="rgbw-rgb"),
        pytest.param(ColorMode.RGB, "color_temp", True, id="ct-and-rgb-prefer-rgb"),
    ],
)
async def test_sleep_mode_sends_rgb_from_configured_source(
    hass,
    mode,
    sleep_color_source,
    prefer_rgb,
):
    """Send the selected sleep color as RGB when native Kelvin is not used."""
    light = _InterceptColorLight("Sleep Light", mode)
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities([light])
    await _call_light(hass, SERVICE_TURN_ON, light.entity_id)

    sleep_rgb = [255, 56, 0]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [light.entity_id],
            CONF_INITIAL_TRANSITION: 0,
            CONF_SLEEP_TRANSITION: 0,
            CONF_PREFER_RGB_COLOR: prefer_rgb,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: sleep_color_source,
            CONF_SLEEP_COLOR_TEMP: 3000,
            CONF_SLEEP_RGB_COLOR: sleep_rgb,
        },
    )
    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    expected_rgb = (
        tuple(sleep_rgb)
        if sleep_color_source == ATTR_RGB_COLOR
        else tuple(round(c) for c in color_temperature_to_rgb(3000))
    )
    assert len(calls) == 1
    assert calls[0][ATTR_ENTITY_ID] == light.entity_id
    assert tuple(calls[0][ATTR_RGB_COLOR]) == expected_rgb
    assert ATTR_COLOR_TEMP_KELVIN not in calls[0]
    assert ATTR_RGBW_COLOR not in calls[0]


async def _set_manual_control(hass, switch, value):
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_MANUAL_CONTROL: value},
        blocking=True,
    )
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    "change_brightness",
    [True, False],
    ids=["skip-color", "skip-all"],
)
async def test_detect_non_ha_color_change_after_manual_reset(hass, change_brightness):
    """Detect a device color change when readapting did not dispatch color."""
    light = _InterceptColorLight("Bulb", ColorMode.RGB)
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities([light])
    entity_id = light.entity_id
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [entity_id],
            CONF_INTERCEPT: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_INTERVAL: 3600,
        },
    )
    await _call_light(hass, SERVICE_TURN_ON, entity_id)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    assert (light.brightness, light.color_temp_kelvin) == (128, 4000)

    expected_calls = []
    manual = switch.manager.get_manual_control_attributes
    if change_brightness:
        await _call_light(hass, SERVICE_TURN_ON, entity_id, brightness=200)
        await hass.async_block_till_done()
        assert manual(entity_id) == LightControlAttributes.BRIGHTNESS
        expected_calls = [{ATTR_ENTITY_ID: entity_id, ATTR_BRIGHTNESS: 128}]
    else:
        await _set_manual_control(hass, switch, True)
        assert manual(entity_id) == LightControlAttributes.ALL

    calls = _track_adaptive_light_calls(hass)
    await _set_manual_control(hass, switch, False)
    assert calls == expected_calls
    assert (light.brightness, light.color_temp_kelvin) == (128, 4000)
    assert not manual(entity_id)
    calls.clear()

    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    # Report green from the device without issuing an HA service call.
    await light.async_turn_on(rgb_color=(0, 255, 0))
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.COLOR,
    ]
    assert not calls
    assert hass.states.get(entity_id).attributes[ATTR_RGB_COLOR] == (0, 255, 0)
    assert manual(entity_id) == LightControlAttributes.COLOR


@pytest.mark.parametrize(
    ("mode", "next_mode", "detect_mode"),
    [
        pytest.param(ColorMode.HS, ColorMode.HS, True, id="color-change"),
        pytest.param(ColorMode.XY, ColorMode.HS, True, id="xy-to-hs"),
        pytest.param(ColorMode.HS, ColorMode.XY, True, id="hs-to-xy"),
        pytest.param(ColorMode.HS, ColorMode.XY, False, id="mode-detection-disabled"),
    ],
)
async def test_matching_xy_after_manual_reset_uses_reported_mode(
    hass,
    mode,
    next_mode,
    detect_mode,
):
    """Distinguish an unchanged report from a color or mode-only scene change."""
    light = _InterceptColorLight("Bulb", mode)
    light._attr_supported_color_modes = {ColorMode.HS, ColorMode.XY}
    white_xy = color_temperature_to_planckian_xy(3500)
    white_hs = color_xy_to_hs(*white_xy)
    if mode == ColorMode.HS:
        light._attr_hs_color = white_hs
    else:
        light._attr_xy_color = white_xy
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities([light])
    entity_id = light.entity_id
    await light.async_turn_on(brightness=128)
    report = hass.states.get(entity_id).attributes
    assert report[ATTR_COLOR_MODE] == mode
    assert report[ATTR_XY_COLOR] == pytest.approx(white_xy, abs=0.002)

    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [entity_id],
            CONF_USE_XY_FOR_COLOR_TEMP: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            **({} if detect_mode else {CONF_DETECT_COLOR_MODE_CHANGES: False}),
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 3500,
            CONF_MAX_COLOR_TEMP: 3500,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_INTERVAL: 3600,
        },
    )
    await _set_manual_control(hass, switch, True)
    calls = _track_adaptive_light_calls(hass)
    await _set_manual_control(hass, switch, False)
    assert not calls

    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    manual = switch.manager.get_manual_control_attributes
    assert not calls
    assert not manual(entity_id)
    assert not events

    # Simulate a scene changing the HS color or switching modes at the same white.
    light._attr_color_mode = next_mode
    if next_mode == ColorMode.HS:
        light._attr_hs_color = (120, 100) if mode == next_mode else white_hs
    else:
        light._attr_xy_color = white_xy
    light.async_write_ha_state()
    report = hass.states.get(entity_id).attributes
    assert report[ATTR_COLOR_MODE] == next_mode
    if mode != next_mode:
        assert report[ATTR_XY_COLOR] == pytest.approx(white_xy, abs=0.002)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    changed = (
        LightControlAttributes.COLOR if detect_mode else LightControlAttributes.NONE
    )
    assert manual(entity_id) == changed
    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == (
        [changed] if changed else []
    )
    assert not calls


@pytest.mark.parametrize("caller_color", [False, True], ids=["bare", "caller-color"])
async def test_detect_retained_color_change_after_intercepted_split_turn_on(
    hass,
    caller_color,
):
    """Compare the first physical color change even if the split color was skipped."""
    light = _InterceptColorLight("Bulb", ColorMode.RGB)
    # A brightness-only turn-on restores the bulb's previous color.
    light._attr_color_temp_kelvin = 4000
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities([light])
    entity_id = light.entity_id
    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert state.attributes.get(ATTR_COLOR_TEMP_KELVIN) is None
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [entity_id],
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 50,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_INTERVAL: 3600,
        },
    )
    params = {ATTR_COLOR_TEMP_KELVIN: 4000} if caller_color else {}
    with patch.object(light, "async_turn_on", wraps=light.async_turn_on) as driver:
        await _call_light(hass, SERVICE_TURN_ON, entity_id, **params)
        await asyncio.gather(*switch.manager.adaptation_tasks)
        await hass.async_block_till_done()
        expected = {ATTR_BRIGHTNESS: 128, **params}
        if caller_color and (call := driver.await_args) and "color_temp" in call.kwargs:
            expected["color_temp"] = color_temperature_kelvin_to_mired(
                params[ATTR_COLOR_TEMP_KELVIN],
            )
        driver.assert_awaited_once_with(**expected)
    assert (light.brightness, light.color_temp_kelvin) == (128, 4000)
    assert not switch.manager.get_manual_control_attributes(entity_id)
    if caller_color:
        assert ATTR_COLOR_TEMP_KELVIN not in switch.manager.last_service_data[entity_id]
        return

    calls = _track_adaptive_light_calls(hass)
    await light.async_turn_on(rgb_color=(0, 255, 0))
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    observed = (
        calls,
        hass.states.get(entity_id).attributes[ATTR_RGB_COLOR],
        switch.manager.get_manual_control_attributes(entity_id),
    )
    assert observed == ([], (0, 255, 0), LightControlAttributes.COLOR), repr(observed)


@pytest.mark.parametrize(
    ("modes", "case"),
    [
        pytest.param(("color_temp", "rgb"), "direct", id="ct-first"),
        pytest.param(("rgb", "color_temp"), "direct", id="rgb-first"),
        pytest.param(("color_temp", "rgb"), "group", id="group-ct-first"),
        pytest.param(("rgb", "color_temp"), "group", id="group-rgb-first"),
        pytest.param(("color_temp", "rgb", "rgb"), "direct", id="batch-rgb"),
        pytest.param(("color_temp", "rgb"), "sleep", id="sleep-rgb"),
        pytest.param(("rgb", "rgb"), "sleep", id="homogeneous-sleep-rgb"),
        pytest.param(("color_temp", "rgb"), "blend", id="sunset-blend"),
        pytest.param(("color_temp", "rgb"), "split", id="split-brightness-and-color"),
        pytest.param(("color_temp", "rgb"), "color-only", id="split-color-only"),
        pytest.param(("rgb", "brightness", "onoff"), "direct", id="non-color-peers"),
        pytest.param(("color_temp", "rgb"), "caller", id="caller-kelvin"),
    ],
)
async def test_multi_light_intercept_prefers_rgb(hass, monkeypatch, modes, case):
    """Turn on using each member's color mode before periodic adaptation."""
    lights = [
        _InterceptColorLight(f"Bulb {i}", ColorMode(mode))
        for i, mode in enumerate(modes, start=1)
    ]
    members = [f"light.bulb_{i}" for i in range(1, len(lights) + 1)]
    group = "light.bulbs"
    config = (
        {LIGHT_DOMAIN: [{"platform": "group", "name": "Bulbs", "entities": members}]}
        if case == "group"
        else {}
    )
    assert await async_setup_component(hass, LIGHT_DOMAIN, config)
    await hass.data[LIGHT_COMPONENT].async_add_entities(lights)
    await hass.async_block_till_done()

    if case == "blend":
        local_time = dt_util.now(ZoneInfo(hass.config.time_zone))
        clock = Mock(return_value=local_time.replace(hour=17, minute=59))
        monkeypatch.setattr(
            "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
            clock,
        )
    sleep_rgb = [33, 58, 250]
    split = case in {"split", "color-only"}
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [group] if case == "group" else members,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_PREFER_RGB_COLOR: case not in {"sleep", "blend"},
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
            CONF_SLEEP_COLOR_TEMP: 3125,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: ATTR_RGB_COLOR,
            CONF_SLEEP_RGB_COLOR: sleep_rgb,
            CONF_ADAPT_UNTIL_SLEEP: case == "blend",
            CONF_SUNRISE_TIME: datetime.time(6),
            CONF_SUNSET_TIME: datetime.time(18),
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_SLEEP_BRIGHTNESS: 50,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
        },
    )
    if case == "sleep":
        await switch.sleep_mode_switch.async_turn_on()
    if modes == ("rgb", "rgb"):

        def normalize_rgb(hass, params):
            preprocess_turn_on_alternatives(hass, params)
            if ATTR_RGB_COLOR in params:
                params[ATTR_RGB_COLOR] = tuple(params[ATTR_RGB_COLOR])

        # The preprocessed shared RGB tuple must match a configured list.
        monkeypatch.setattr(
            "homeassistant.components.adaptive_lighting.switch.preprocess_turn_on_alternatives",
            normalize_rgb,
        )
    if case == "blend":
        assert not switch._settings["force_rgb_color"]
        clock.return_value += datetime.timedelta(minutes=2)  # No intervening poll.
    if case == "color-only":
        await switch.adapt_brightness_switch.async_turn_off()
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    target = group if case == "group" else members
    params = {ATTR_COLOR_TEMP_KELVIN: 3125} if case == "caller" else {}
    await _call_light(hass, SERVICE_TURN_ON, target, **params)
    if case == "split":
        await asyncio.gather(*switch.manager.adaptation_tasks)

    kelvin = 3125 if case == "caller" else switch._settings[ATTR_COLOR_TEMP_KELVIN]
    for mode, entity_id in zip(modes, members, strict=True):
        state = hass.states.get(entity_id)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_COLOR_MODE] == (
            ColorMode.COLOR_TEMP if case == "caller" else mode
        )
        if state.attributes[ATTR_COLOR_MODE] == ColorMode.COLOR_TEMP:
            assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == kelvin
        if mode == ColorMode.RGB and case == "sleep":
            assert state.attributes[ATTR_RGB_COLOR] == tuple(sleep_rgb)
        if mode != ColorMode.ONOFF and case not in {"color-only", "blend"}:
            assert state.attributes[ATTR_BRIGHTNESS] == 128
    if case != "split":
        expected = [group, members] if case == "group" else [members]
        partition = [
            eid
            for mode, eid in zip(modes, members, strict=True)
            if {mode, modes[0]} == {"color_temp", "rgb"}
        ]
        if partition and case != "caller":
            expected.append(partition)
        assert [call[ATTR_ENTITY_ID] for call in calls] == expected

    with patch(UPDATE_ENTITY) as update_entity:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
    assert update_entity.await_count == sum(mode != ColorMode.ONOFF for mode in modes)
    assert not events


async def test_multi_profile_caller_color_replays_in_parallel(hass):
    """Keep the caller's color without delaying the first profile's lights."""
    first = _InterceptColorLight("First", ColorMode.RGB)
    later = _InterceptColorLight("Later", ColorMode.RGB)
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    await hass.data[LIGHT_COMPONENT].async_add_entities([first, later])
    await hass.async_block_till_done()
    for light in (first, later):
        await setup_switch(
            hass,
            {
                CONF_NAME: light.name,
                CONF_LIGHTS: [light.entity_id],
                CONF_INTERCEPT: True,
                CONF_MULTI_LIGHT_INTERCEPT: True,
                CONF_PREFER_RGB_COLOR: True,
                CONF_INITIAL_TRANSITION: 0,
            },
        )

    first_on = asyncio.Event()
    later_started = asyncio.Event()
    release_later = asyncio.Event()
    turn_on_first, turn_on_later = first.async_turn_on, later.async_turn_on

    async def mark_first_on(**kwargs):
        await turn_on_first(**kwargs)
        first_on.set()

    async def block_later(**kwargs):
        later_started.set()
        await release_later.wait()
        await turn_on_later(**kwargs)

    kelvin = 3125
    with (
        patch.object(first, "async_turn_on", side_effect=mark_first_on),
        patch.object(later, "async_turn_on", side_effect=block_later),
    ):
        turning_on = asyncio.create_task(
            _call_light(
                hass,
                SERVICE_TURN_ON,
                [first.entity_id, later.entity_id],
                color_temp_kelvin=kelvin,
            ),
        )
        try:
            async with asyncio.timeout(2):
                await later_started.wait()
                await first_on.wait()
            assert first.color_mode == ColorMode.COLOR_TEMP
            assert first.color_temp_kelvin == kelvin
            assert not later.is_on
        finally:
            release_later.set()
            await turning_on
            await hass.async_block_till_done()

    assert later.color_mode == ColorMode.COLOR_TEMP
    assert later.color_temp_kelvin == kelvin


async def test_multi_light_turn_on_preserves_partial_pause(hass):
    """Do not send a shared full payload to a light whose brightness is paused."""
    first, paused = (await setup_lights(hass))[:2]
    targets = [first.entity_id, paused.entity_id]
    await _call_light(hass, SERVICE_TURN_OFF, targets)
    set_light_brightness(paused, 77)
    paused.async_write_ha_state()
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: targets,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
        },
    )
    switch.manager.set_manual_control_attributes(
        paused.entity_id,
        LightControlAttributes.BRIGHTNESS,
    )

    await _call_light(hass, SERVICE_TURN_ON, targets)
    await hass.async_block_till_done()
    assert first.brightness == 128
    assert paused.brightness == 77
    assert first.color_temp_kelvin == pytest.approx(4000, abs=25)
    assert paused.color_temp_kelvin == pytest.approx(4000, abs=25)


@pytest.mark.parametrize("manual_change", [False, True], ids=["untouched", "blue"])
async def test_multi_light_intercept_detects_converted_color_changes(
    hass,
    manual_change,
):
    """Compare an HS member against the color HA actually applied at turn-on."""
    _, _, kelvin, hs, _ = await setup_lights(hass, with_group=True)
    set_light_color_mode(kelvin, ColorMode.COLOR_TEMP)
    set_light_color_mode(hs, ColorMode.HS)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [kelvin.entity_id, hs.entity_id],
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: 5000,
            ATTR_RGB_COLOR: (255, 228, 206),
            "force_rgb_color": False,
        },
    )
    await _call_light(hass, SERVICE_TURN_ON, switch.lights)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    assert kelvin.color_temp_kelvin == 5000
    assert hs.hs_color == pytest.approx(color_temperature_to_hs(5000))

    if manual_change:
        # The fixture reports a local hue change without a HA service call.
        await hs.async_turn_on(**{ATTR_HS_COLOR: (240, 100)})
    with patch(UPDATE_ENTITY):
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

    assert switch.manager.get_manual_control_attributes(hs.entity_id) == (
        LightControlAttributes.COLOR if manual_change else LightControlAttributes.NONE
    )
    if manual_change:
        assert hass.states.get(hs.entity_id).attributes[ATTR_RGB_COLOR] == (0, 0, 255)


@pytest.mark.parametrize("driver_clamps", [False, True], ids=["optimistic", "clamping"])
@pytest.mark.parametrize(
    "step_axis",
    [None, "disabled", "enabled"],
    ids=["bare", "step-ignored", "step-enabled"],
)
@pytest.mark.parametrize(
    ("service", "requested", "limit"),
    [(SERVICE_TURN_ON, 2500, 3125), (SERVICE_TOGGLE, 5000, 4000)],
)
async def test_multi_light_intercept_detects_kelvin_changes(
    hass,
    service,
    requested,
    limit,
    driver_clamps,
    step_axis,
):
    """Both drivers start at the same limit without claiming manual control."""
    lights = await setup_lights(hass, with_group=True)
    wide, narrow = lights[3:]
    wide._attr_min_color_temp_kelvin = 2000
    wide._attr_max_color_temp_kelvin = 6500
    narrow._attr_min_color_temp_kelvin = 3125
    narrow._attr_max_color_temp_kelvin = 4000
    for light in (wide, narrow):
        light.async_write_ha_state()

    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [wide.entity_id, narrow.entity_id],
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL: True,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: requested,
            "force_rgb_color": False,
        },
    )
    if step_axis == "disabled":
        await switch.adapt_brightness_switch.async_turn_off()
    turn_on = narrow.async_turn_on

    async def turn_on_with_clamp(**kwargs):
        # Simulate a driver that clamps Kelvin to the bulb's range.
        kwargs[ATTR_COLOR_TEMP_KELVIN] = max(
            narrow.min_color_temp_kelvin,
            min(kwargs[ATTR_COLOR_TEMP_KELVIN], narrow.max_color_temp_kelvin),
        )
        await turn_on(**kwargs)

    driver = (
        patch.object(narrow, "async_turn_on", side_effect=turn_on_with_clamp)
        if driver_clamps
        else contextlib.nullcontext()
    )
    with driver:
        caller_params = {"brightness_step": 77} if step_axis else {}
        await _call_light(hass, service, switch.lights, **caller_params)
        await asyncio.gather(*switch.manager.adaptation_tasks)
        await hass.async_block_till_done()

    assert wide.color_temp_kelvin == requested
    initial_narrow_temp = narrow.color_temp_kelvin
    expected_brightness = 77 if step_axis else 128
    assert wide.brightness == narrow.brightness == expected_brightness

    manager = switch.manager
    with patch(UPDATE_ENTITY) as update_entity:
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
        assert update_entity.await_count == 2
        assert not manager.get_manual_control_attributes(wide.entity_id)
        assert not manager.get_manual_control_attributes(narrow.entity_id)
        assert initial_narrow_temp == narrow.color_temp_kelvin == limit

        # Adjust the bulb without issuing a Home Assistant service call.
        changed = 4000 if limit == 3125 else 3125
        await turn_on(**{ATTR_COLOR_TEMP_KELVIN: changed})
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

    assert manager.get_manual_control_attributes(narrow.entity_id) == (
        LightControlAttributes.COLOR
    )
    assert narrow.color_temp_kelvin == changed


@pytest.mark.parametrize(
    "prefer_rgb_color",
    [False, True],
    ids=["default-color", "prefer-rgb"],
)
async def test_multi_light_intercept_does_not_wait_for_clamped_light(
    hass,
    prefer_rgb_color,
):
    """Kelvin clamping alone must not hold up the caller or other lights."""
    _, _, shared, slow, fast = await setup_lights(hass, with_group=True)
    targets = [shared.entity_id, slow.entity_id, fast.entity_id]
    # The first entity supplies the shared target; the next two clamp it differently.
    # Use temperatures that round-trip through mireds on older HA releases.
    for light, minimum in ((shared, 2000), (slow, 3125), (fast, 4000)):
        light._attr_min_color_temp_kelvin = minimum
        set_light_color_mode(light, ColorMode.COLOR_TEMP)

    await setup_switch(
        hass,
        {
            CONF_LIGHTS: targets,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_PREFER_RGB_COLOR: prefer_rgb_color,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_COLOR_TEMP: 2500,
            CONF_MAX_COLOR_TEMP: 2500,
        },
    )
    slow_started = asyncio.Event()
    release_slow = asyncio.Event()
    peers_on = asyncio.Event()
    turn_on_slow = slow.async_turn_on

    async def blocked_turn_on(**kwargs):
        slow_started.set()
        await release_slow.wait()
        await turn_on_slow(**kwargs)

    @callback
    def track_peers(_event):
        if all(
            hass.states.get(light.entity_id).state == STATE_ON
            for light in (fast, shared)
        ):
            peers_on.set()

    unsubscribe = async_track_state_change_event(
        hass,
        [fast.entity_id, shared.entity_id],
        track_peers,
    )
    with patch.object(slow, "async_turn_on", side_effect=blocked_turn_on):
        turning_on = asyncio.create_task(_call_light(hass, SERVICE_TURN_ON, targets))
        try:
            async with asyncio.timeout(2):
                await slow_started.wait()
                await peers_on.wait()
                await asyncio.shield(turning_on)
            assert hass.states.get(slow.entity_id).state == STATE_OFF
            assert fast.color_temp_kelvin == 4000
            assert shared.color_temp_kelvin == 2500
        finally:
            unsubscribe()
            release_slow.set()
            await turning_on
            await hass.async_block_till_done()


async def test_multi_light_intercept_records_supported_targets(hass):
    """The shared command only supplies a baseline for supported light controls."""
    lights = await setup_lights(hass, with_group=True)
    color, dimmer, on_off = lights[2:]
    set_light_color_mode(dimmer, ColorMode.BRIGHTNESS)
    set_light_color_mode(on_off, ColorMode.ONOFF)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [color.entity_id, dimmer.entity_id, on_off.entity_id],
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_INITIAL_TRANSITION: 1,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 50,
            ATTR_COLOR_TEMP_KELVIN: 3000,
            "force_rgb_color": False,
        },
    )
    manager = switch.manager
    async with _control_transition_clock() as clock:
        await _call_light(hass, SERVICE_TURN_ON, switch.lights)
        await hass.async_block_till_done()
        # The baseline should not be compared while the intercepted fade runs.
        assert clock.delays == [2, 1]
        assert manager.is_transition_timer_running(color.entity_id)
        assert not manager.is_transition_timer_running(dimmer.entity_id)

    assert manager.last_service_data == {
        color.entity_id: {
            ATTR_ENTITY_ID: color.entity_id,
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_TEMP_KELVIN: 3000,
            ATTR_TRANSITION: 1,
        },
        dimmer.entity_id: {ATTR_ENTITY_ID: dimmer.entity_id, ATTR_BRIGHTNESS: 128},
    }


@pytest.mark.parametrize("physical_off", [False, True])
async def test_split_command_stays_off_after_turn_off(hass, physical_off):
    """An actual OFF between brightness and color cancels the pending command."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_SEPARATE_TURN_ON_COMMANDS: True},
        all_lights=True,
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    events = await _turn_on_and_track_event_contexts(
        hass,
        "split_then_off",
        ENTITY_LIGHT_3,
        return_full_events=True,
    )
    assert len(events) == 1
    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_ON
    if physical_off:
        # Device reports may retain the context of the preceding turn-on.
        state = hass.states.get(ENTITY_LIGHT_3)
        hass.states.async_set(
            ENTITY_LIGHT_3,
            STATE_OFF,
            state.attributes,
            context=Context(id="split_then_off"),
        )
    else:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: ENTITY_LIGHT_3},
            blocking=True,
        )
    await hass.async_block_till_done()
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()

    turn_on_events = [
        event for event in events if event.data["service"] == SERVICE_TURN_ON
    ]
    assert len(turn_on_events) == 1
    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_OFF
    assert ENTITY_LIGHT_3 not in switch.manager.last_service_data


@pytest.mark.parametrize(
    ("brightness_only_member", "initial_transition", "shared_transition"),
    [(0, 0, 0), (1, 0, 0), (0, 0.4, 0.4), (1, 0.4, 0.2)],
)
async def test_multi_light_split_with_brightness_only_member(
    hass,
    brightness_only_member,
    initial_transition,
    shared_transition,
    cleanup,
):
    """Each member gets its color command after the shared brightness transition."""
    lights = await setup_lights(hass, with_group=True)
    members = ["light.light_4", "light.light_5"]
    set_light_color_mode(lights[3 + brightness_only_member], ColorMode.BRIGHTNESS)
    for member in lights[3:5]:
        member._attr_supported_features |= LightEntityFeature.TRANSITION
        member.async_write_ha_state()
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: members,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_INITIAL_TRANSITION: initial_transition,
            CONF_SEND_SPLIT_DELAY: 50,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    call_times = []
    loop = asyncio.get_running_loop()

    async def record_call(event):
        if event.data["domain"] == LIGHT_DOMAIN:
            call_times.append(loop.time())

    hass.bus.async_listen(EVENT_CALL_SERVICE, record_call)
    events = await _turn_on_and_track_event_contexts(
        hass,
        "mixed_split",
        members,
        return_full_events=True,
    )
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    color_targets = [
        event.data["service_data"][ATTR_ENTITY_ID]
        for event in events
        if ATTR_COLOR_TEMP_KELVIN in event.data["service_data"]
    ]
    assert color_targets == [members[1 - brightness_only_member]]
    assert len(call_times) == 2
    # Leave room for event dispatch without accepting overlapping transitions.
    assert call_times[1] - call_times[0] >= shared_transition + 0.05 - 0.02
    for entity_id in members:
        state = hass.states.get(entity_id)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_BRIGHTNESS] == 171
    assert (
        hass.states.get(members[1 - brightness_only_member]).attributes[
            ATTR_COLOR_TEMP_KELVIN
        ]
        == 3448
    )


@pytest.mark.parametrize("off_member", [0, 1])
@pytest.mark.parametrize("physical_off", [False, True])
async def test_multi_light_split_cancels_only_member_turned_off(
    hass,
    off_member,
    physical_off,
    cleanup,
):
    """An OFF member stays off while the other finishes its color adaptation."""
    await setup_lights(hass, with_group=True)
    members = ["light.light_4", "light.light_5"]
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: members,
            CONF_INTERCEPT: True,
            CONF_MULTI_LIGHT_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_INITIAL_TRANSITION: 0,
        },
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    resume = asyncio.Event()
    original_execute = switch._execute_adaptation_calls

    async def wait_before_followup(data):
        await resume.wait()
        await original_execute(data)

    with patch.object(switch, "_execute_adaptation_calls", new=wait_before_followup):
        events = await _turn_on_and_track_event_contexts(
            hass,
            "member_off",
            members,
            return_full_events=True,
        )
        off_entity = members[off_member]
        state = hass.states.get(off_entity)
        assert state.state == STATE_ON
        if physical_off:
            hass.states.async_set(
                off_entity,
                STATE_OFF,
                state.attributes,
                context=Context(id="member_off"),
            )
        else:
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_OFF,
                {ATTR_ENTITY_ID: off_entity},
                blocking=True,
            )
        await hass.async_block_till_done()
        resume.set()
        await asyncio.gather(*switch.manager.adaptation_tasks)
        await hass.async_block_till_done()

    color_targets = [
        event.data["service_data"][ATTR_ENTITY_ID]
        for event in events
        if ATTR_COLOR_TEMP_KELVIN in event.data["service_data"]
    ]
    assert color_targets == [members[1 - off_member]]
    assert hass.states.get(off_entity).state == STATE_OFF
    other_state = hass.states.get(members[1 - off_member])
    assert other_state.state == STATE_ON
    assert other_state.attributes[ATTR_BRIGHTNESS] == 171
    assert other_state.attributes[ATTR_COLOR_TEMP_KELVIN] == 3448


@pytest.mark.parametrize(
    ("split", "transition"),
    [(False, 2), (True, 2), (True, 0)],
    ids=["combined", "split", "split-zero"],
)
async def test_apply_preserves_requested_transition(
    hass,
    caplog,
    cleanup,
    split,
    transition,
):
    """An apply's own OFF → ON report must not replace its transition."""
    light = ENTITY_LIGHT_3
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_EXPAND_LIGHT_GROUPS: False,
            CONF_LIGHTS: [light],
            CONF_INITIAL_TRANSITION: 1,
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_SEND_SPLIT_DELAY: 0,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
        },
    )
    assert switch.is_on
    assert hass.states.get(light).state == STATE_OFF
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {
            ATTR_ENTITY_ID: switch.entity_id,
            CONF_LIGHTS: [light],
            CONF_TURN_ON_LIGHTS: True,
            CONF_TRANSITION: transition,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    target = {ATTR_ENTITY_ID: light}
    if transition:
        target[ATTR_TRANSITION] = transition / 2 if split else transition
    brightness = {**target, ATTR_BRIGHTNESS: 171}
    color = {**target, ATTR_COLOR_TEMP_KELVIN: 3448}
    assert calls == ([brightness, color] if split else [brightness | color])
    assert switch.manager.last_service_data[light] == brightness | color
    assert hass.states.get(light).state == STATE_ON
    assert "triggered by the adaptive_lighting integration itself" not in caplog.text


@contextlib.asynccontextmanager
async def _pause_shutdown_jobs(hass):
    """Hold HA in its shutdown jobs, before it reports that it is stopping."""
    entered, release = asyncio.Event(), asyncio.Event()

    async def shutdown_job():
        entered.set()
        await release.wait()

    remove_job = hass.async_add_shutdown_job(core.HassJob(shutdown_job))
    stopping = asyncio.create_task(hass.async_stop())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        assert not hass.is_stopping
        yield stopping
    finally:
        release.set()
        await stopping
        remove_job()


@pytest.mark.parametrize(
    "turn_on_data",
    # 5000 K round-trips exactly as 200 mired on older template lights.
    [{ATTR_COLOR_TEMP_KELVIN: 5000}, {ATTR_BRIGHTNESS: 220}, {}, None],
    ids=["color", "brightness", "bare", "shutdown"],
)
async def test_split_apply_yields_to_turn_on_or_shutdown(hass, cleanup, turn_on_data):
    """Do not send a pending apply step after a newer turn-on or shutdown."""
    light = ENTITY_LIGHT_3
    brightness = {ATTR_ENTITY_ID: light, ATTR_BRIGHTNESS: 171}
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [light],
            CONF_INTERCEPT: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 0,
        },
    )
    assert hass.states.is_state(light, STATE_OFF)
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    waiting_for_color, resume = asyncio.Event(), asyncio.Event()
    original_next = AdaptationData.next_service_call_data

    async def next_with_color_barrier(data):
        payload = await original_next(data)
        if (
            payload
            and ATTR_COLOR_TEMP_KELVIN in payload
            and is_our_context(data.context, SERVICE_APPLY)
        ):
            waiting_for_color.set()
            await resume.wait()
        return payload

    with patch.object(
        AdaptationData,
        "next_service_call_data",
        new=next_with_color_barrier,
    ):
        applying = asyncio.create_task(
            hass.services.async_call(
                DOMAIN,
                SERVICE_APPLY,
                {
                    ATTR_ENTITY_ID: switch.entity_id,
                    CONF_LIGHTS: [light],
                    CONF_TURN_ON_LIGHTS: True,
                    CONF_TRANSITION: 0,
                },
                blocking=True,
            ),
        )
        try:
            await asyncio.wait_for(waiting_for_color.wait(), timeout=1)
            await hass.async_block_till_done()
            assert hass.states.is_state(light, STATE_ON)
            if turn_on_data is None:
                manager = switch.manager
                assert calls == [brightness]
                assert manager.last_service_data[light] == brightness
                assert not manager._stopping
                async with _pause_shutdown_jobs(hass) as stopping:
                    resume.set()
                    assert manager._stopping
                    await applying
                    assert not stopping.done()
                    assert not hass.is_stopping
                    assert (calls, manager.last_service_data[light]) == (
                        [brightness],
                        brightness,
                    )
                return
            await _call_light(hass, SERVICE_TURN_ON, light, **turn_on_data)
            await hass.async_block_till_done()
        finally:
            resume.set()
            await applying
    await hass.async_block_till_done()

    assert calls == [brightness, {ATTR_ENTITY_ID: light, **turn_on_data}]
    assert switch.manager.last_service_data[light] == brightness
    if (kelvin := turn_on_data.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
        assert hass.states.get(light).attributes[ATTR_COLOR_TEMP_KELVIN] == kelvin


@pytest.mark.parametrize(
    "off_action",
    [SERVICE_TURN_OFF, SERVICE_TOGGLE, "physical", "transition"],
)
@pytest.mark.parametrize(
    "apply_options",
    [{}, {CONF_TRANSITION: 0}],
    ids=["default", "explicit-zero"],
)
async def test_forced_split_apply_stays_off(hass, off_action, apply_options, cleanup):
    """Even forced apply must cancel its remaining color command after OFF."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_INTERCEPT: True, CONF_SEPARATE_TURN_ON_COMMANDS: True},
        all_lights=True,
    )
    _mock_sun_light_settings(
        switch,
        {
            ATTR_BRIGHTNESS_PCT: 67,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            "force_rgb_color": False,
        },
    )
    events = []
    light_on = asyncio.Event()
    waiting_for_color = asyncio.Event()
    resume = asyncio.Event()
    calls_read = 0
    original_next = AdaptationData.next_service_call_data

    async def next_with_color_barrier(data):
        nonlocal calls_read
        calls_read += 1
        if calls_read == 2:
            waiting_for_color.set()
            await resume.wait()
        return await original_next(data)

    async def track_service(event):
        if event.data["domain"] == LIGHT_DOMAIN:
            events.append(event)

    async def track_state(event):
        if (
            event.data[ATTR_ENTITY_ID] == ENTITY_LIGHT_3
            and event.data["new_state"] is not None
            and event.data["new_state"].state == STATE_ON
        ):
            light_on.set()

    hass.bus.async_listen(EVENT_CALL_SERVICE, track_service)
    hass.bus.async_listen(EVENT_STATE_CHANGED, track_state)
    with patch.object(
        AdaptationData,
        "next_service_call_data",
        new=next_with_color_barrier,
    ):
        applying = asyncio.create_task(
            hass.services.async_call(
                DOMAIN,
                SERVICE_APPLY,
                {
                    ATTR_ENTITY_ID: switch.entity_id,
                    CONF_LIGHTS: [ENTITY_LIGHT_3],
                    CONF_TURN_ON_LIGHTS: True,
                    **apply_options,
                },
                blocking=True,
            ),
        )
        await asyncio.wait_for(waiting_for_color.wait(), timeout=1)
        await asyncio.wait_for(light_on.wait(), timeout=1)
        if apply_options:
            # Let the ON acknowledgement settle before issuing the newer OFF.
            await hass.async_block_till_done()
            assert not applying.done()
            assert ENTITY_LIGHT_3 in switch.manager.last_service_data
        if off_action == "physical":
            state = hass.states.get(ENTITY_LIGHT_3)
            hass.states.async_set(
                ENTITY_LIGHT_3,
                STATE_OFF,
                state.attributes,
                context=state.context,
            )
        else:
            service_data = {ATTR_ENTITY_ID: ENTITY_LIGHT_3}
            if off_action == "transition":
                service_data[ATTR_TRANSITION] = 1
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_OFF if off_action == "transition" else off_action,
                service_data,
                blocking=True,
            )
        await hass.async_block_till_done()
        resume.set()
        await applying
        await hass.async_block_till_done()

    turn_on_events = [
        event for event in events if event.data["service"] == SERVICE_TURN_ON
    ]
    assert len(turn_on_events) == 1
    assert ATTR_BRIGHTNESS in turn_on_events[0].data["service_data"]
    assert ATTR_COLOR_TEMP_KELVIN not in turn_on_events[0].data["service_data"]
    assert hass.states.get(ENTITY_LIGHT_3).state == STATE_OFF


@pytest.mark.parametrize("intercept", [False, True])
async def test_shared_profiles_keep_independent_sun_schedules(
    hass,
    intercept,
    reset_time_zone,
):
    """A later color sunrise keeps running after manual brightness takeover."""
    await hass.config.async_set_time_zone("UTC")
    await setup_lights(hass)
    profiles = []
    for name, sunrise, sunset in (("brightness", 6, 18), ("color", 10, 22)):
        _, switch = await setup_switch(
            hass,
            {
                CONF_NAME: name,
                CONF_LIGHTS: [ENTITY_LIGHT_1],
                CONF_INTERCEPT: intercept,
                CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
                CONF_DETECT_NON_HA_CHANGES: False,
                CONF_INITIAL_TRANSITION: 0,
                CONF_TRANSITION: 0,
                CONF_SUNRISE_TIME: datetime.time(sunrise),
                CONF_SUNSET_TIME: datetime.time(sunset),
                CONF_MIN_BRIGHTNESS: 10,
                CONF_MAX_BRIGHTNESS: 90,
                CONF_MIN_COLOR_TEMP: 2000,
                CONF_MAX_COLOR_TEMP: 6000,
            },
        )
        other_axis = (
            switch.adapt_color_switch
            if name == "brightness"
            else switch.adapt_brightness_switch
        )
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: other_axis.entity_id},
            blocking=True,
        )
        profiles.append(switch)
    with patch(
        "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
        return_value=datetime.datetime.fromisoformat("2026-09-05T08:00:00+00:00"),
    ):
        for switch in profiles:
            await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
    morning = hass.states.get(ENTITY_LIGHT_1)
    assert morning.attributes[ATTR_BRIGHTNESS] > 26
    assert morning.attributes[ATTR_COLOR_TEMP_KELVIN] == 2000

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_LIGHT_1, ATTR_BRIGHTNESS: 77},
        blocking=True,
    )
    await hass.async_block_till_done()
    with patch(
        "homeassistant.components.adaptive_lighting.color_and_brightness.utcnow",
        return_value=datetime.datetime.fromisoformat("2026-09-05T12:00:00+00:00"),
    ):
        for switch in profiles:
            await switch._async_update_at_interval_action()
        await hass.async_block_till_done()
    noon = hass.states.get(ENTITY_LIGHT_1)
    assert noon.attributes[ATTR_BRIGHTNESS] == 77
    assert noon.attributes[ATTR_COLOR_TEMP_KELVIN] > 2000


@pytest.mark.parametrize("via_unavailable", [False, True])
async def test_split_adaptation_cancelled_after_physical_off(
    hass,
    monkeypatch,
    via_unavailable,
):
    """Pending split commands must not resurrect a physically switched-off light."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_ONLY_ONCE: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 1234,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    state = hass.states.get(ENTITY_LIGHT_1)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, state.attributes)
    await hass.async_block_till_done()
    # Isolate the split-command lifetime from the separate turn-off debounce.
    monkeypatch.setattr(
        switch.manager,
        "just_turned_off",
        AsyncMock(return_value=False),
    )
    entered, release = asyncio.Event(), asyncio.Event()
    original_sleep = asyncio.sleep

    async def controlled_sleep(delay, *args, **kwargs):
        if delay == 1.234:
            entered.set()
            await release.wait()
        else:
            await original_sleep(delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", controlled_sleep)
    calls = _track_adaptive_light_calls(hass)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, state.attributes)
    await asyncio.wait_for(entered.wait(), 2)
    assert len(calls) == 1
    if via_unavailable:
        hass.states.async_set(ENTITY_LIGHT_1, STATE_UNAVAILABLE, state.attributes)
        await original_sleep(0)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, state.attributes)
    await original_sleep(0)
    release.set()
    await hass.async_block_till_done()
    assert len(calls) == 1, f"Physical OFF resurrected by split command: {calls}"
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_OFF


@pytest.mark.parametrize("remaining_profile", [False, True])
async def test_profile_unloaded_during_adapt_delay(
    hass,
    monkeypatch,
    remaining_profile,
):
    """A removed profile must not send commands after its adaptation delay."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_ONLY_ONCE: True,
            CONF_ADAPT_DELAY: 0.1234,
        },
    )
    if remaining_profile:
        _, other = await setup_switch(
            hass,
            {
                CONF_NAME: "remaining",
                CONF_LIGHTS: [ENTITY_LIGHT_1],
                CONF_ONLY_ONCE: True,
                CONF_INITIAL_TRANSITION: 0,
            },
        )
        await other.async_turn_off()
    state = hass.states.get(ENTITY_LIGHT_1)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, state.attributes)
    await hass.async_block_till_done()
    monkeypatch.setattr(
        switch.manager,
        "just_turned_off",
        AsyncMock(return_value=False),
    )
    entered, release = asyncio.Event(), asyncio.Event()
    original_sleep = asyncio.sleep

    async def controlled_sleep(delay, *args, **kwargs):
        if delay == 0.1234:
            entered.set()
            await release.wait()
        else:
            await original_sleep(delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", controlled_sleep)
    calls = _track_adaptive_light_calls(hass)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, state.attributes)
    await asyncio.wait_for(entered.wait(), 2)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await hass.config_entries.async_unload(entry.entry_id)
    calls.clear()
    release.set()
    await hass.async_block_till_done()
    assert calls == []
    if remaining_profile:
        await other.async_turn_on()
        await other._update_attrs_and_maybe_adapt_lights(
            context=other.create_context("test"),
            lights=[ENTITY_LIGHT_1],
            force=True,
        )
        await hass.async_block_till_done()
        assert calls
        assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON


async def test_profile_unloaded_during_split_delay(hass, monkeypatch):
    """Removed profiles must not send remaining split commands."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_ONLY_ONCE: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 1234,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
        },
    )
    state = hass.states.get(ENTITY_LIGHT_1)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, state.attributes)
    await hass.async_block_till_done()
    # Isolate the split-command lifetime from the separate turn-off debounce.
    monkeypatch.setattr(
        switch.manager,
        "just_turned_off",
        AsyncMock(return_value=False),
    )
    entered, release = asyncio.Event(), asyncio.Event()
    original_sleep = asyncio.sleep

    async def controlled_sleep(delay, *args, **kwargs):
        if delay == 1.234:
            entered.set()
            await release.wait()
        else:
            await original_sleep(delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", controlled_sleep)
    calls = _track_adaptive_light_calls(hass)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, state.attributes)
    await asyncio.wait_for(entered.wait(), 2)
    assert len(calls) == 1
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    release.set()
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON


@pytest.mark.parametrize("unload_before_split", [False, True])
@pytest.mark.parametrize("recovery", [False, True])
async def test_unloaded_polling_profile_preserves_other_split_adaptation(
    hass,
    monkeypatch,
    unload_before_split,
    recovery,
):
    """A removed profile resuming a poll must not cancel another profile's work."""
    switch, _ = await setup_lights_and_switch(hass, {CONF_ONLY_ONCE: not recovery})
    _, other = await setup_switch(
        hass,
        {
            CONF_NAME: "remaining",
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_ONLY_ONCE: True,
            CONF_SEPARATE_TURN_ON_COMMANDS: True,
            CONF_SEND_SPLIT_DELAY: 1234,
            CONF_INITIAL_TRANSITION: 0,
        },
    )
    poll_entered, poll_release = asyncio.Event(), asyncio.Event()
    split_entered, split_release = asyncio.Event(), asyncio.Event()
    original_update = switch.manager.update_manually_controlled_from_untracked_change
    original_sleep = asyncio.sleep

    async def delayed_update(profile, *args, **kwargs):
        if profile is switch:
            poll_entered.set()
            await poll_release.wait()
        await original_update(profile, *args, **kwargs)

    async def controlled_sleep(delay, *args, **kwargs):
        if delay == 1.234:
            split_entered.set()
            await split_release.wait()
        else:
            await original_sleep(delay, *args, **kwargs)

    monkeypatch.setattr(
        switch.manager,
        "update_manually_controlled_from_untracked_change",
        delayed_update,
    )
    monkeypatch.setattr(asyncio, "sleep", controlled_sleep)
    calls = _track_adaptive_light_calls(hass)
    polling = None
    if recovery:
        brightness = hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS]
        _report_light_available(hass, brightness)
    else:
        polling = hass.async_create_task(
            switch._update_attrs_and_maybe_adapt_lights(
                context=switch.create_context("test"),
                lights=[ENTITY_LIGHT_1],
                force=True,
            ),
        )
    await asyncio.wait_for(poll_entered.wait(), 2)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    if unload_before_split:
        assert await hass.config_entries.async_unload(entry.entry_id)
    adapting = hass.async_create_task(
        other._adapt_light(
            ENTITY_LIGHT_1,
            other.create_context("test"),
            0,
            force=True,
        ),
    )
    await asyncio.wait_for(split_entered.wait(), 2)
    assert len(calls) == 1
    if not unload_before_split:
        assert await hass.config_entries.async_unload(entry.entry_id)
    poll_release.set()
    if polling is not None:
        await polling
    split_release.set()
    await adapting
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 2
    assert ATTR_COLOR_TEMP_KELVIN in calls[-1]


@pytest.mark.parametrize("brightness_mode", ["linear", "tanh"])
@pytest.mark.parametrize(("dark", "light"), [(0, 0), (-60, 60), (-61, 60)])
async def test_nonpositive_brightness_ramp_switches_instantly(
    hass,
    brightness_mode,
    dark,
    light,
):
    """Step at the sun event even with inverted brightness bounds."""
    _, switch = await setup_switch(
        hass,
        {
            CONF_SUNRISE_TIME: datetime.time(SUNRISE.hour),
            CONF_SUNSET_TIME: datetime.time(SUNSET.hour),
            CONF_BRIGHTNESS_MODE: brightness_mode,
            CONF_BRIGHTNESS_MODE_TIME_DARK: datetime.timedelta(seconds=dark),
            CONF_BRIGHTNESS_MODE_TIME_LIGHT: datetime.timedelta(seconds=light),
            CONF_MIN_BRIGHTNESS: 80,
            CONF_MAX_BRIGHTNESS: 20,
        },
    )
    settings = switch._sun_light_settings
    second = datetime.timedelta(seconds=1)
    sunset = SUNSET.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    sunrise = SUNRISE.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE).astimezone(dt_util.UTC)
    noon, midnight = settings.sun.noon_and_midnight(sunrise)
    assert settings.brightness_pct(sunset - second, False) == 20
    assert settings.brightness_pct(sunset, False) == 80
    assert settings.brightness_pct(sunrise - second, False) == 80
    assert settings.brightness_pct(sunrise, False) == 20
    assert settings.brightness_pct(noon, False) == 20
    assert settings.brightness_pct(midnight, False) == 80


@pytest.mark.parametrize(("sleep", "halfway"), [(1000, 1500), (3000, 2500)])
async def test_adapt_until_sleep_color_temp(hass, sleep, halfway):
    """Interpolate toward warmer or cooler sleep temperatures below the horizon."""
    _, switch = await setup_switch(
        hass,
        {
            CONF_MIN_COLOR_TEMP: 2000,
            CONF_SLEEP_COLOR_TEMP: sleep,
            CONF_ADAPT_UNTIL_SLEEP: True,
        },
    )
    settings = switch._sun_light_settings
    assert settings.color_temp_kelvin(0) == 2000
    assert settings.color_temp_kelvin(-0.0001) == 2000
    assert settings.color_temp_kelvin(-0.5) == halfway
    assert settings.color_temp_kelvin(-1) == sleep


async def test_autoreset_control_seconds_zero_disables_existing_reset(hass, cleanup):
    """Setting a zero delay cancels the timer and publishes the change on siblings."""
    switch, _ = await setup_lights_and_switch(hass, {CONF_AUTORESET_CONTROL: 3600})
    await switch.async_turn_off()
    _, sibling = await setup_switch(
        hass,
        {CONF_NAME: "observer", CONF_LIGHTS: [ENTITY_LIGHT_1]},
    )
    manager = switch.manager
    assert manager.auto_reset_manual_control_times[ENTITY_LIGHT_1] == 3600
    manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    task = manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1].task
    await hass.async_block_till_done()
    state = hass.states.get(sibling.entity_id)
    assert state.attributes["autoreset_time_remaining"][ENTITY_LIGHT_1] > 0

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_AUTORESET_CONTROL: 0},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert ENTITY_LIGHT_1 not in manager.auto_reset_manual_control_times
    assert ENTITY_LIGHT_1 not in manager.auto_reset_manual_control_timers
    assert task.cancelled()
    state = hass.states.get(sibling.entity_id)
    assert state.attributes["manual_control"] == [ENTITY_LIGHT_1]
    assert state.attributes["autoreset_time_remaining"] == {}
    manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    assert ENTITY_LIGHT_1 not in manager.auto_reset_manual_control_timers


@pytest.mark.parametrize(
    ("old_delay", "new_delay"),
    [(3600, 600), (0, 3600)],
)
async def test_autoreset_positive_delay_applies_on_next_manual_change(
    hass,
    cleanup,
    old_delay,
    new_delay,
):
    """A positive delay change takes effect on the next manual change."""
    switch, _ = await setup_lights_and_switch(hass, {CONF_AUTORESET_CONTROL: old_delay})
    manager = switch.manager
    manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    timer = manager.auto_reset_manual_control_timers.get(ENTITY_LIGHT_1)
    old_task = timer.task if timer is not None else None
    assert (timer.delay if timer is not None else 0) == old_delay

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_AUTORESET_CONTROL: new_delay},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert manager.auto_reset_manual_control_times[ENTITY_LIGHT_1] == new_delay
    assert manager.auto_reset_manual_control_timers.get(ENTITY_LIGHT_1) is timer
    if timer is not None:
        assert timer.task is old_task
        assert timer.delay == old_delay
    assert manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    timer = manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    assert timer.is_running()
    assert timer.delay == new_delay


@pytest.mark.parametrize("sibling_state", ["on", "off", "disabled", "removed"])
async def test_autoreset_zero_preserves_loaded_sibling_timer(
    hass,
    cleanup,
    sibling_state,
):
    """Protect timers for loaded profiles, but ignore disabled or removed entities."""
    switch, _ = await setup_lights_and_switch(hass, {CONF_AUTORESET_CONTROL: 3600})
    if sibling_state == "disabled":
        entity_registry.async_get(hass).async_get_or_create(
            SWITCH_DOMAIN,
            DOMAIN,
            "other",
            disabled_by=entity_registry.RegistryEntryDisabler.USER,
        )
    _, other = await setup_switch(
        hass,
        {
            CONF_NAME: "other",
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_AUTORESET_CONTROL: 600,
        },
    )
    if sibling_state == "off":
        await other.async_turn_off()
    elif sibling_state == "removed":
        await other.async_remove()
    manager = switch.manager
    manager.set_manual_control_attributes(ENTITY_LIGHT_1)
    timer = manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    assert timer.is_running()
    task = timer.task

    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_AUTORESET_CONTROL: 0},
        blocking=True,
    )
    await hass.async_block_till_done()

    if sibling_state in {"disabled", "removed"}:
        assert ENTITY_LIGHT_1 not in manager.auto_reset_manual_control_times
        assert ENTITY_LIGHT_1 not in manager.auto_reset_manual_control_timers
        assert task.cancelled()
    else:
        assert manager.auto_reset_manual_control_times[ENTITY_LIGHT_1] == 600
        assert manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1] is timer
        assert timer.task is task
        assert timer.delay == 600
        assert timer.is_running()


async def test_proactive_adapting_is_scoped_per_light(hass):
    """A proactive turn-on of one light must not hide manual changes to another."""
    switch, _ = await setup_lights_and_switch(hass)
    manager = switch.manager
    manager.set_proactively_adapting("ctx", ENTITY_LIGHT_1)
    assert manager.is_proactively_adapting("ctx", ENTITY_LIGHT_1)
    assert not manager.is_proactively_adapting("ctx", ENTITY_LIGHT_2)

    # Several lights may share one context, e.g. one intercepted multi-light call
    manager.set_proactively_adapting("ctx", ENTITY_LIGHT_2)
    assert manager.is_proactively_adapting("ctx", ENTITY_LIGHT_1)
    assert manager.is_proactively_adapting("ctx", ENTITY_LIGHT_2)

    manager.clear_proactively_adapting_for_light(ENTITY_LIGHT_1)
    assert not manager.is_proactively_adapting("ctx", ENTITY_LIGHT_1)
    assert manager.is_proactively_adapting("ctx", ENTITY_LIGHT_2)
    manager.clear_proactively_adapting_for_light(ENTITY_LIGHT_2)
    assert not manager._proactively_adapting_contexts


async def test_switch_turned_off_during_adapt_delay(hass, recovery_delays, caplog):
    """Turning the switch off while a reactive turn-on waits must skip quietly."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {CONF_DETECT_NON_HA_CHANGES: True, CONF_ADAPT_DELAY: RECOVERY_DELAY},
    )
    state = hass.states.get(ENTITY_LIGHT_1)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_OFF, state.attributes)
    await hass.async_block_till_done()
    calls = _track_adaptive_light_calls(hass)
    with patch.object(switch.manager, "just_turned_off", return_value=False):
        hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, state.attributes)
        gate = await asyncio.wait_for(recovery_delays.get(), 2)
        try:
            await switch.async_turn_off()
            calls.clear()
            caplog.clear()
        finally:
            gate.set_result(None)
            await hass.async_block_till_done()
    assert calls == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


RECOVERY_DELAY = 0.1234
UPDATE_ENTITY = "homeassistant.components.adaptive_lighting.switch.async_update_entity"


async def _setup_recovery(hass, **settings):
    return await setup_lights_and_switch(
        hass,
        {
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_INTERVAL: 3600,
            **settings,
        },
    )


async def _call_light(hass, service, entity_id, **params):
    await hass.services.async_call(
        LIGHT_DOMAIN,
        service,
        {ATTR_ENTITY_ID: entity_id, **params},
        blocking=True,
    )


def _report_light_available(
    hass,
    brightness=200,
    *,
    previous=STATE_UNAVAILABLE,
    context=None,
):
    """Publish a new on period without waiting for its recovery job."""
    attributes = {
        **hass.states.get(ENTITY_LIGHT_1).attributes,
        ATTR_BRIGHTNESS: brightness,
    }
    hass.states.async_set(ENTITY_LIGHT_1, previous, attributes)
    hass.states.async_set(ENTITY_LIGHT_1, STATE_ON, attributes, context=context)


@pytest.fixture
def recovery_delays(monkeypatch):
    """Let tests resume or inspect pending adaptation delays deterministically."""
    delays = asyncio.Queue()
    sleep = asyncio.sleep

    async def gated_sleep(delay, *args, **kwargs):
        if delay != RECOVERY_DELAY:
            await sleep(delay, *args, **kwargs)
            return
        gate = asyncio.get_running_loop().create_future()
        delays.put_nowait(gate)
        await gate

    monkeypatch.setattr(asyncio, "sleep", gated_sleep)
    return delays


@pytest.mark.parametrize("state", [CoreState.not_running, CoreState.starting])
async def test_recovery_waits_until_core_running(hass, state):
    """Startup reconnects do not queue jobs, but later reconnects adapt."""
    switch, _ = await _setup_recovery(hass, detect_non_ha_changes=False)
    calls = _track_adaptive_light_calls(hass)
    hass.set_state(state)
    try:
        with patch.object(
            switch,
            "_recover_light",
            wraps=switch._recover_light,
        ) as recover:
            _report_light_available(hass)
            await hass.async_block_till_done(wait_background_tasks=True)
            recover.assert_not_called()
        assert not calls
    finally:
        hass.set_state(CoreState.running)

    _report_light_available(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize("proactive_light", [ENTITY_LIGHT_1, ENTITY_LIGHT_2])
async def test_recovery_skips_only_proactively_adapted_light(hass, proactive_light):
    """A context shared with another light must not suppress recovery."""
    switch, _ = await _setup_recovery(hass, detect_non_ha_changes=False)
    context = Context()
    switch.manager.set_proactively_adapting(context.id, proactive_light)
    _report_light_available(hass, context=context)
    await hass.async_block_till_done(wait_background_tasks=True)
    expected = 200 if proactive_light == ENTITY_LIGHT_1 else 128
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == expected


async def test_recovery_adapts_light_skipped_by_interception(hass):
    """A mixed turn-on adapts the available target and leaves recovery to the other."""
    _, (_, unavailable, _) = await _setup_recovery(
        hass,
        intercept=True,
        multi_light_intercept=False,
        detect_non_ha_changes=False,
    )
    await _call_light(hass, SERVICE_TURN_OFF, ENTITY_LIGHT_1)
    unavailable._attr_available = False
    unavailable.async_write_ha_state()
    await hass.async_block_till_done()

    calls = _track_adaptive_light_calls(hass)
    await _call_light(hass, SERVICE_TURN_ON, [ENTITY_LIGHT_1, ENTITY_LIGHT_2])
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128
    assert hass.states.is_state(ENTITY_LIGHT_2, STATE_UNAVAILABLE)
    assert _calls_for(calls, ENTITY_LIGHT_2) == [{ATTR_ENTITY_ID: [ENTITY_LIGHT_2]}]

    set_light_brightness(unavailable, 200)
    unavailable._attr_available = True
    unavailable.async_write_ha_state()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ENTITY_LIGHT_2).attributes[ATTR_BRIGHTNESS] == 128


async def test_forced_adaptation_and_recovery_respect_turn_off(hass, freezer):
    """Neither path reverses an active fade without newer turn-on intent."""
    switch, (light, _, _) = await _setup_recovery(hass, detect_non_ha_changes=False)
    freezer.tick(1)
    await _turn_off_but_still_report_on(hass, light, transition=10)

    calls = _track_adaptive_light_calls(hass)
    await _force_adapt(hass, switch, "change_switch_settings")
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    freezer.tick(1)
    _report_light_available(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not _calls_for(calls, ENTITY_LIGHT_1)

    freezer.tick(1)
    await _call_light(hass, SERVICE_TURN_ON, ENTITY_LIGHT_1)
    await hass.async_block_till_done()
    _report_light_available(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 128


@pytest.mark.parametrize(
    ("policy", "brightness", "adapts"),
    [
        ("default", 128, True),
        ("default", 200, True),
        ("external_is_manual", 128, True),
        ("external_is_manual", 200, True),
        ("only_once", 200, False),
        ("disabled", 200, False),
        ("unknown", 200, False),
    ],
)
async def test_unavailable_recovery_policy(hass, policy, brightness, adapts):
    """Reconnect is neither a new on cycle nor an external manual turn-on."""
    switch, _ = await _setup_recovery(
        hass,
        detect_non_ha_changes=policy in ("only_once", "disabled"),
        only_once=policy == "only_once",
        manual_control_on_external_turn_on=policy == "external_is_manual",
    )
    if policy == "disabled":
        await switch.async_turn_off()
    with patch(UPDATE_ENTITY) as refresh:
        calls = _track_adaptive_light_calls(hass)
        _report_light_available(
            hass,
            brightness,
            previous=STATE_UNKNOWN if policy == "unknown" else STATE_UNAVAILABLE,
        )
        await hass.async_block_till_done(wait_background_tasks=True)
    refresh.assert_not_awaited()
    assert bool(calls) is adapts
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == (
        128 if adapts else brightness
    )
    assert not switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    if adapts:
        calls.clear()
        await switch._async_update_at_interval_action()
        assert any(call[ATTR_ENTITY_ID] == ENTITY_LIGHT_1 for call in calls)


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize(
    "mode",
    [TakeOverControlMode.PAUSE_ALL, TakeOverControlMode.PAUSE_CHANGED],
)
async def test_recovery_retains_non_ha_detection(hass, changed, mode):
    """Physical reconnect changes use normal detection and takeover mode."""
    switch, lights = await _setup_recovery(hass, take_over_control_mode=mode.value)
    brightness = 200 if changed else 128
    set_light_brightness(lights[0], brightness)
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass, brightness)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert switch.manager.get_manual_control_attributes(ENTITY_LIGHT_1) == (
        LightControlAttributes.BRIGHTNESS if changed else LightControlAttributes.NONE
    )
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == brightness
    assert bool(calls) is (not changed or mode == TakeOverControlMode.PAUSE_CHANGED)
    if changed:
        assert all(ATTR_BRIGHTNESS not in call for call in calls)


@pytest.mark.parametrize(
    "mask",
    [LightControlAttributes.ALL, LightControlAttributes.BRIGHTNESS],
)
async def test_recovery_preserves_manual_control(hass, freezer, cleanup, mask):
    """Existing overrides and reset deadlines survive; other axes still adapt."""
    switch, lights = await _setup_recovery(
        hass,
        take_over_control_mode=TakeOverControlMode.PAUSE_CHANGED.value,
        autoreset_control_seconds=7200,
    )
    light, manager = lights[0], switch.manager
    set_light_brightness(light, 20)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert (
        manager.get_manual_control_attributes(ENTITY_LIGHT_1)
        == LightControlAttributes.BRIGHTNESS
    )
    if mask == LightControlAttributes.ALL:
        manager.set_manual_control_attributes(ENTITY_LIGHT_1, mask)
    timer = manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1]
    start = timer.start_time
    baseline = dict(manager.last_service_data[ENTITY_LIGHT_1])
    calls = _track_adaptive_light_calls(hass)
    freezer.tick(1)
    _report_light_available(hass, 20)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert manager.get_manual_control_attributes(ENTITY_LIGHT_1) == mask
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == 20
    assert timer.start_time == start
    assert manager.auto_reset_manual_control_timers[ENTITY_LIGHT_1] is timer
    if mask == LightControlAttributes.ALL:
        assert not calls
        assert manager.last_service_data[ENTITY_LIGHT_1] == baseline
    else:
        assert ATTR_COLOR_TEMP_KELVIN in calls[-1]
        assert ATTR_BRIGHTNESS not in calls[-1]
    set_light_brightness(light, 200)
    light.async_write_ha_state()
    await switch._async_update_at_interval_action()
    assert timer.start_time > start


@pytest.mark.parametrize(
    ("transition", "elapsed", "adapts"),
    [(None, 0, False), ("10", 0, False), ("10", 11, True)],
)
async def test_recovery_respects_turn_off_window(
    hass,
    freezer,
    transition,
    elapsed,
    adapts,
):
    """An unrelated reconnect cannot reverse a fade, but adapts after it expires."""
    switch, _ = await _setup_recovery(hass, detect_non_ha_changes=False)
    switch.manager.turn_on_event.pop(ENTITY_LIGHT_1, None)
    data = {} if transition is None else {ATTR_TRANSITION: transition}
    await _call_light(hass, SERVICE_TURN_OFF, ENTITY_LIGHT_1, **data)
    await hass.async_block_till_done()
    freezer.tick(elapsed)
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert bool(calls) is adapts


async def test_redundant_recovery_resumes_interval_adaptation(hass, freezer):
    """A reconnect already at target still resumes periodic adaptation."""
    await setup_lights(hass)
    light = ENTITY_LIGHT_3
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [light],
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_INITIAL_TRANSITION: 0,
            CONF_TRANSITION: 0,
            CONF_INTERVAL: 3600,
        },
    )
    settings = {
        ATTR_BRIGHTNESS_PCT: 50,
        ATTR_COLOR_TEMP_KELVIN: 3448,
        "force_rgb_color": False,
    }
    _mock_sun_light_settings(switch, settings)
    await _call_light(hass, SERVICE_TURN_ON, light)
    await hass.async_block_till_done()
    attrs = hass.states.get(light).attributes
    assert attrs[ATTR_BRIGHTNESS] == 128
    assert attrs[ATTR_COLOR_TEMP_KELVIN] == 3448

    freezer.tick(1)
    await _call_light(hass, SERVICE_TURN_OFF, light, transition=10)
    await hass.async_block_till_done()
    assert hass.states.is_state(light, STATE_OFF)
    freezer.tick(11)
    calls = _track_adaptive_light_calls(hass)
    hass.states.async_set(light, STATE_UNAVAILABLE, attrs)
    hass.states.async_set(light, STATE_ON, attrs)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not calls

    settings[ATTR_BRIGHTNESS_PCT] = 80
    await switch._async_update_at_interval_action()
    assert calls == [{ATTR_ENTITY_ID: light, ATTR_BRIGHTNESS: 204}]


async def test_recovery_preserves_active_transition(hass, cleanup):
    """Availability does not reset a transition that still suppresses adaptation."""
    switch, _ = await setup_lights_and_switch(hass, {CONF_DETECT_NON_HA_CHANGES: False})
    switch.manager.last_service_data[ENTITY_LIGHT_1][ATTR_TRANSITION] = 60
    switch.manager.start_transition_timer(ENTITY_LIGHT_1)
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not calls
    assert switch.manager.transition_timers[ENTITY_LIGHT_1].is_running()


def _report_service_intent(hass, service, **data):
    """Record intent without changing the state reported by a fading device."""
    hass.bus.async_fire(
        EVENT_CALL_SERVICE,
        {
            "domain": LIGHT_DOMAIN,
            "service": service,
            "service_data": {ATTR_ENTITY_ID: ENTITY_LIGHT_1, **data},
        },
    )


@pytest.mark.parametrize(
    ("change", "detect", "adapts"),
    [
        ("off", False, False),
        ("off", True, False),
        ("newer_on", True, True),
        ("disabled", False, False),
        ("removed", False, False),
        ("attributes", False, True),
        ("manual", False, False),
    ],
)
async def test_recovery_checks_latest_intent(
    hass,
    freezer,
    recovery_delays,
    change,
    detect,
    adapts,
):
    """Revalidate intent, ownership and manual attributes after the delay."""
    switch, lights = await _setup_recovery(
        hass,
        adapt_delay=RECOVERY_DELAY,
        detect_non_ha_changes=detect,
    )
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass)
    gate = await asyncio.wait_for(recovery_delays.get(), 1)
    try:
        if change in ("off", "newer_on"):
            freezer.tick(1)
            _report_service_intent(hass, SERVICE_TURN_OFF, transition=10)
            if change == "newer_on":
                freezer.tick(1)
                _report_service_intent(hass, SERVICE_TURN_ON)
        elif change == "disabled":
            await switch.async_turn_off()
        elif change == "removed":
            switch.lights.remove(ENTITY_LIGHT_1)
        elif change == "attributes":
            set_light_brightness(lights[0], 199)
            lights[0].async_write_ha_state()
        else:
            await _call_light(hass, SERVICE_TURN_ON, ENTITY_LIGHT_1, brightness=77)
    finally:
        gate.set_result(None)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert bool(calls) is adapts
    assert hass.states.get(ENTITY_LIGHT_1).attributes[ATTR_BRIGHTNESS] == (
        128 if adapts else 77 if change == "manual" else 200
    )


async def test_recovery_rejects_superseded_on_period(hass, freezer, recovery_delays):
    """Only the latest recovery can act after availability churn."""
    await _setup_recovery(hass, adapt_delay=RECOVERY_DELAY, detect_non_ha_changes=False)
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass)
    first = await asyncio.wait_for(recovery_delays.get(), 1)
    freezer.tick(1)
    _report_light_available(hass)
    second = await asyncio.wait_for(recovery_delays.get(), 1)
    try:
        first.set_result(None)
        await asyncio.sleep(0)
        assert not calls
    finally:
        second.set_result(None)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 1
    assert calls[0][ATTR_BRIGHTNESS] == 128


async def test_pending_recovery_does_not_block_foreground_work(hass, recovery_delays):
    """Home Assistant can finish startup without waiting for the recovery delay."""
    await _setup_recovery(hass, adapt_delay=RECOVERY_DELAY, detect_non_ha_changes=False)
    calls = _track_adaptive_light_calls(hass)
    _report_light_available(hass)
    gate = await asyncio.wait_for(recovery_delays.get(), 1)
    try:
        await asyncio.wait_for(hass.async_block_till_done(), 1)
        assert not gate.done()
        assert not calls
    finally:
        gate.set_result(None)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 1


async def test_unload_cancels_pending_recovery(hass, recovery_delays):
    """An unloaded profile cancels its wait without polling or adapting."""
    await _setup_recovery(hass, adapt_delay=RECOVERY_DELAY)
    calls = _track_adaptive_light_calls(hass)
    with patch(UPDATE_ENTITY) as refresh:
        _report_light_available(hass)
        gate = await asyncio.wait_for(recovery_delays.get(), 1)
        (entry,) = hass.config_entries.async_entries(DOMAIN)
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert gate.cancelled()
        await hass.async_block_till_done(wait_background_tasks=True)
        refresh.assert_not_awaited()
    assert not calls


async def test_shutdown_cancels_pending_recovery(hass, recovery_delays):
    """Cancel recovery before HA finishes running its shutdown jobs."""
    await _setup_recovery(hass, adapt_delay=RECOVERY_DELAY)
    calls = _track_adaptive_light_calls(hass, ours_only=False)
    with patch(UPDATE_ENTITY) as refresh:
        _report_light_available(hass)
        gate = await asyncio.wait_for(recovery_delays.get(), 1)
        async with _pause_shutdown_jobs(hass):
            assert gate.cancelled()
        refresh.assert_not_awaited()
    assert not calls


@pytest.fixture
async def dimmer(hass, cleanup):
    """A user turns on a tracked light with a fixed adaptive brightness."""
    switch, (_, _, light) = await setup_lights_and_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_3],
            CONF_INTERCEPT: True,
            CONF_MIN_BRIGHTNESS: 50,
            CONF_MAX_BRIGHTNESS: 50,
            CONF_AUTORESET_CONTROL: 600,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
        },
    )
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light.entity_id},
        context=await _admin_context(hass, "dimmer_readback"),
        blocking=True,
    )
    await hass.async_block_till_done()
    assert light.is_on
    assert light.brightness == 128
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)
    return switch, light, events, _track_adaptive_light_calls(hass)


async def test_zero_brightness_is_compared_while_light_is_on(hass, freezer, dimmer):
    """Keep zero as the manual baseline until the change exceeds 25."""
    switch, light, events, calls = dimmer
    entity_id = light.entity_id

    for brightness, remaining in ((0, 600), (0, 590), (25, 580), (26, 600)):
        freezer.tick(10)
        set_light_brightness(light, brightness)
        light.async_set_context(Context())
        light.async_write_ha_state()
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

        state = hass.states.get(entity_id)
        assert state.state == STATE_ON
        assert state.attributes[ATTR_BRIGHTNESS] == brightness
        assert switch.extra_state_attributes["autoreset_time_remaining"] == {
            entity_id: remaining,
        }

    assert [event.data[CONF_MANUAL_CONTROL] for event in events] == [
        LightControlAttributes.BRIGHTNESS,
        LightControlAttributes.BRIGHTNESS,
    ]
    assert calls
    assert all(ATTR_BRIGHTNESS not in call for call in calls)


@pytest.mark.parametrize("report", [STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN, None])
async def test_interval_refresh_skips_non_on_or_removed_light(hass, dimmer, report):
    """Ignore stale brightness when the light is lost during polling."""
    switch, light, events, calls = dimmer

    async def refresh(hass, entity_id):
        if report is None:
            hass.states.async_remove(entity_id)
        else:
            hass.states.async_set(entity_id, report, {ATTR_BRIGHTNESS: 200})

    with patch(UPDATE_ENTITY, side_effect=refresh):
        await switch._async_update_at_interval_action()
        await hass.async_block_till_done()

    state = hass.states.get(light.entity_id)
    assert (state.state if state else None) == report
    assert not switch.extra_state_attributes["manual_control"]
    assert not switch.extra_state_attributes["autoreset_time_remaining"]
    assert not events
    assert not calls


@pytest.mark.parametrize("interrupt", ["off", "unload"])
async def test_recovery_invalidated_during_refresh(hass, caplog, interrupt):
    """A stale refresh cannot set manual control or start a reset timer."""
    switch, _ = await _setup_recovery(hass, autoreset_control_seconds=7200)
    manager = switch.manager
    entered, release = asyncio.Event(), asyncio.Event()
    calls = _track_adaptive_light_calls(hass)
    events = []
    hass.bus.async_listen(f"{DOMAIN}.manual_control", events.append)

    async def refresh(hass, entity_id):
        entered.set()
        # A refresh can finish even when cancellation races with its result.
        with contextlib.suppress(asyncio.CancelledError):
            await release.wait()

    with patch(UPDATE_ENTITY, new=refresh):
        _report_light_available(hass, 200)
        try:
            await asyncio.wait_for(entered.wait(), 1)
            if interrupt == "unload":
                (entry,) = hass.config_entries.async_entries(DOMAIN)
                assert await hass.config_entries.async_unload(entry.entry_id)
                assert DOMAIN not in hass.data
            else:
                _report_service_intent(hass, SERVICE_TURN_OFF, transition=10)
                await asyncio.sleep(0)
                assert hass.states.get(ENTITY_LIGHT_1).state == STATE_ON
        finally:
            release.set()
            await hass.async_block_till_done(wait_background_tasks=True)
    assert "KeyError" not in caplog.text
    assert not manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    assert ENTITY_LIGHT_1 not in manager.last_manual_control_state
    assert not manager.auto_reset_manual_control_timers
    assert not calls
    assert not events


@pytest.mark.parametrize(
    ("expand", "turn_on_target", "adapts"),
    [
        (False, "light.light_4", False),
        (True, "light.light_4", False),
        (True, "light.light_5", True),
        (True, "light.light_group", True),
    ],
)
async def test_group_fade_limits_recovery_to_requested_lights(
    hass,
    freezer,
    expand,
    turn_on_target,
    adapts,
):
    """A group command must not undo the fade for an unrequested sibling."""
    await setup_lights(hass, with_group=True)
    group, member, sibling = "light.light_group", "light.light_4", "light.light_5"
    await _call_light(hass, SERVICE_TURN_ON, group)
    _, switch = await _setup_group_switch(
        hass,
        lights=[group] if expand else [group, member],
        expand_light_groups=expand,
        detect_non_ha_changes=False,
        take_over_control=False,
        interval=3600,
    )
    target = sibling if expand else group
    attrs = {**hass.states.get(target).attributes, ATTR_BRIGHTNESS: 200}
    await _call_light(hass, SERVICE_TURN_OFF, group, transition=30)
    await hass.async_block_till_done()
    assert target in switch.manager.turn_off_event
    assert hass.states.get(sibling).state == STATE_OFF
    freezer.tick(1)
    if not expand:
        # The real group reports on again as soon as its first member does.
        hass.states.async_set(group, STATE_UNAVAILABLE, attrs)
    calls = _track_adaptive_light_calls(hass)
    await _call_light(hass, SERVICE_TURN_ON, turn_on_target)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(group).state == STATE_ON
    assert hass.states.get(sibling).state == (STATE_ON if adapts else STATE_OFF)
    if expand:
        calls.clear()
        hass.states.async_set(sibling, STATE_UNAVAILABLE, attrs)
        hass.states.async_set(sibling, STATE_ON, attrs)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(sibling).attributes[ATTR_BRIGHTNESS] == (
            128 if adapts else 200
        )
    else:
        assert (
            switch.manager.turn_on_event[member].time_fired
            > switch.manager.turn_off_event[group].time_fired
        )
    assert any(call[ATTR_ENTITY_ID] == target for call in calls) is adapts


async def test_skip_redundant_commands_sleep_rgb_color(hass):
    """A sleep RGB color the light already shows is not re-sent every interval."""
    switch, _ = await setup_lights_and_switch(
        hass,
        {
            CONF_SKIP_REDUNDANT_COMMANDS: True,
            CONF_DETECT_NON_HA_CHANGES: False,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
            # The config entry stores the color as a list; the state holds tuples.
            CONF_SLEEP_RGB_COLOR: [255, 38, 0],
        },
    )
    await switch.sleep_mode_switch.async_turn_on()

    async def adapt_and_track_calls() -> list[Event]:
        calls: list[Event] = []
        remove_listener = hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
        await switch._update_attrs_and_maybe_adapt_lights(
            context=switch.create_context("interval"),
        )
        await asyncio.gather(*switch.manager.adaptation_tasks)
        await hass.async_block_till_done()
        remove_listener()
        return [event for event in calls if event.data["domain"] == LIGHT_DOMAIN]

    assert await adapt_and_track_calls()

    # What an xy light (e.g., IKEA TRADFRI via ZHA) reports after receiving the
    # sleep color: its native xy matches, the derived RGB is a few units off.
    for light in switch.lights:
        state = hass.states.get(light)
        hass.states.async_set(
            light,
            STATE_ON,
            {
                **state.attributes,
                ATTR_COLOR_MODE: ColorMode.XY,
                ATTR_BRIGHTNESS: 3,
                ATTR_RGB_COLOR: (255, 42, 3),
                ATTR_XY_COLOR: (0.691, 0.307),
            },
        )
    await hass.async_block_till_done()

    assert not await adapt_and_track_calls()


async def test_intensity_is_disabled_by_default(hass, caplog):
    """A disabled, registered dial does not restore or alter startup adaptation."""
    await setup_lights(hass)
    mock_restore_cache(hass, [State(ENTITY_INTENSITY_NUMBER, "40")])
    calls = _track_adaptive_light_calls(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            CONF_MULTI_LIGHT_INTERCEPT: False,
        },
    )
    registry = entity_registry.async_get(hass)
    number = registry.async_get(ENTITY_INTENSITY_NUMBER)
    assert number.disabled_by == entity_registry.RegistryEntryDisabler.INTEGRATION
    assert number.device_id == registry.async_get(switch.entity_id).device_id
    assert hass.states.get(ENTITY_INTENSITY_NUMBER) is None
    assert INTENSITY_NUMBER not in hass.data[DOMAIN][entry.entry_id]
    assert hass.states.get(switch.entity_id).attributes["intensity"] == 100.0
    assert [call[ATTR_BRIGHTNESS] for call in calls] == [255]
    assert not [
        record
        for record in caplog.records
        if DOMAIN in record.name and record.levelno >= logging.WARNING
    ]


async def test_intensity_can_be_enabled_and_restores_on_setup(hass):
    """An enabled dial accepts commands and restores before a new startup."""
    await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            CONF_INITIAL_TRANSITION: 0,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
            "sleep_brightness": 4,
        },
    )
    enable_intensity_entity(hass, entry)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_INTENSITY_NUMBER).state == "100.0"

    calls = _track_adaptive_light_calls(hass)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: ENTITY_INTENSITY_NUMBER, "value": 40},
        blocking=True,
    )
    assert hass.states.get(ENTITY_INTENSITY_NUMBER).state == "40.0"
    assert hass.states.get(switch.entity_id).attributes["intensity"] == 40
    assert [call[ATTR_BRIGHTNESS] for call in calls] == [108]

    # Use the state from the prior session as HA's restore data at startup.
    stored = hass.states.get(ENTITY_INTENSITY_NUMBER)
    assert await hass.config_entries.async_unload(entry.entry_id)
    mock_restore_cache(hass, [stored])
    calls.clear()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_INTENSITY_NUMBER).state == "40.0"
    assert hass.states.get(switch.entity_id).attributes["intensity"] == 40
    assert [call[ATTR_BRIGHTNESS] for call in calls] == [108]


async def test_disabling_intensity_returns_to_the_unmodified_curve(hass):
    """Disabling the entity must clear the live value and ignore saved intensity."""
    await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            CONF_MIN_COLOR_TEMP: 4000,
            CONF_MAX_COLOR_TEMP: 4000,
            CONF_INITIAL_TRANSITION: 0,
            "sleep_brightness": 4,
        },
        intensity_enabled=True,
    )
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: ENTITY_INTENSITY_NUMBER, "value": 40},
        blocking=True,
    )
    before_disable = hass.states.get(switch.entity_id).attributes
    assert before_disable["intensity"] == 40
    assert before_disable["brightness_pct"] == pytest.approx(42.4)
    assert before_disable[ATTR_COLOR_TEMP_KELVIN] == 2200
    calls = _track_adaptive_light_calls(hass)
    registry = entity_registry.async_get(hass)
    registry.async_update_entity(
        ENTITY_INTENSITY_NUMBER,
        disabled_by=entity_registry.RegistryEntryDisabler.USER,
    )
    await hass.async_block_till_done()
    after_disable = hass.states.get(switch.entity_id).attributes
    assert after_disable["intensity"] == 100.0
    assert after_disable["brightness_pct"] == 100.0
    assert after_disable[ATTR_COLOR_TEMP_KELVIN] == 4000
    assert hass.states.get(ENTITY_INTENSITY_NUMBER) is None
    assert INTENSITY_NUMBER not in hass.data[DOMAIN][entry.entry_id]
    assert not calls

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(switch.entity_id).attributes["intensity"] == 100.0
    assert hass.states.get(ENTITY_INTENSITY_NUMBER) is None
    assert INTENSITY_NUMBER not in hass.data[DOMAIN][entry.entry_id]
    assert [call[ATTR_BRIGHTNESS] for call in calls] == [255]


@pytest.mark.parametrize("only_once", [False, True])
async def test_intensity_restore_before_adaptation(hass, only_once):
    """Restoration never emits a full-intensity command or overrides only_once."""
    await setup_lights(hass)
    mock_restore_cache(
        hass,
        [State(ENTITY_INTENSITY_NUMBER, "25")],
    )
    calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    _, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            "sleep_brightness": 4,
            CONF_ONLY_ONCE: only_once,
        },
        intensity_enabled=True,
    )
    assert switch.extra_state_attributes["intensity"] == 25
    assert [call.data[ATTR_BRIGHTNESS] for call in calls] == ([] if only_once else [71])


async def test_intensity_with_disabled_main_switch(hass):
    """A disabled parent must not prevent its intensity entity from loading."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: DEFAULT_NAME, CONF_INTERCEPT: False},
    )
    entry.add_to_hass(hass)
    registry = entity_registry.async_get(hass)
    registry.async_get_or_create(
        SWITCH_DOMAIN,
        DOMAIN,
        DEFAULT_NAME,
        config_entry=entry,
        disabled_by=entity_registry.RegistryEntryDisabler.USER,
    )
    mock_restore_cache(
        hass,
        [State(ENTITY_INTENSITY_NUMBER, "25")],
    )
    enable_intensity_entity(hass, entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    number_id = ENTITY_INTENSITY_NUMBER
    assert hass.states.get(number_id).state == "25.0"
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number_id, "value": 50},
        blocking=True,
    )
    assert hass.states.get(number_id).state == "50.0"


@pytest.mark.parametrize(
    ("color_modes", "floor", "intensity", "expected_attribute"),
    [
        ([ColorMode.COLOR_TEMP, ColorMode.RGB], "sleep", 0, ATTR_RGB_COLOR),
        ([ColorMode.COLOR_TEMP, ColorMode.RGB], "sleep", 50, ATTR_RGB_COLOR),
        ([ColorMode.COLOR_TEMP, ColorMode.RGB], "sleep", 100, ATTR_COLOR_TEMP_KELVIN),
        ([ColorMode.COLOR_TEMP, ColorMode.RGB], "minimum", 0, ATTR_COLOR_TEMP_KELVIN),
        ([ColorMode.COLOR_TEMP], "sleep", 0, ATTR_COLOR_TEMP_KELVIN),
        ([ColorMode.RGB], "sleep", 0, ATTR_RGB_COLOR),
    ],
)
async def test_intensity_uses_sleep_rgb_in_light_command(
    hass,
    color_modes,
    floor,
    intensity,
    expected_attribute,
):
    """Select the blended RGB target on lights that also support Kelvin."""
    entry, switch = await setup_switch(
        hass,
        {
            "sleep_rgb_color": [255, 0, 0],
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
            "sleep_color_temp": 2000,
            "intensity_floor": floor,
            CONF_ADAPT_UNTIL_SLEEP: False,
        },
        intensity_enabled=True,
    )
    hass.states.async_set(
        ENTITY_LIGHT_1,
        STATE_ON,
        {
            "supported_color_modes": color_modes,
            "min_color_temp_kelvin": 2000,
            "max_color_temp_kelvin": 6500,
        },
    )
    await hass.data[DOMAIN][entry.entry_id][INTENSITY_NUMBER].async_set_native_value(
        intensity,
    )
    data = await switch.prepare_adaptation_data(ENTITY_LIGHT_1, transition=0)
    assert data is not None
    command = await data.next_service_call_data()
    assert expected_attribute in command
    other_attribute = (
        ATTR_RGB_COLOR
        if expected_attribute == ATTR_COLOR_TEMP_KELVIN
        else ATTR_COLOR_TEMP_KELVIN
    )
    assert other_attribute not in command
    if expected_attribute == ATTR_RGB_COLOR and intensity == 0:
        assert command[ATTR_RGB_COLOR] == (255, 0, 0)


@pytest.mark.parametrize("split", [False, True])
async def test_intensity_color_mode_round_trip_keeps_adapting(hass, split):
    """Reporting the commanded RGB color must not trigger manual control."""
    assert await async_setup_component(hass, LIGHT_DOMAIN, {})
    light_attrs = {
        ATTR_SUPPORTED_COLOR_MODES: [ColorMode.COLOR_TEMP, ColorMode.RGB],
        "min_color_temp_kelvin": 2000,
        "max_color_temp_kelvin": 6500,
    }
    hass.states.async_set(
        ENTITY_LIGHT_1,
        STATE_ON,
        {
            **light_attrs,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: 2700,
            ATTR_BRIGHTNESS: 100,
        },
    )
    calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1],
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_ALL,
            CONF_INITIAL_TRANSITION: 0,
            CONF_MIN_BRIGHTNESS: 100,
            CONF_SLEEP_RGB_OR_COLOR_TEMP: "rgb_color",
            CONF_SEPARATE_TURN_ON_COMMANDS: split,
            CONF_SEND_SPLIT_DELAY: 0,
            CONF_SKIP_REDUNDANT_COMMANDS: False,
        },
        intensity_enabled=True,
    )

    number = hass.data[DOMAIN][entry.entry_id][INTENSITY_NUMBER]
    for value, color_attr, mode in (
        (50, ATTR_COLOR_TEMP_KELVIN, ColorMode.COLOR_TEMP),
        (100, ATTR_RGB_COLOR, ColorMode.RGB),
    ):
        sent = {key: val for call in calls for key, val in call.data.items()}
        hass.states.async_set(
            ENTITY_LIGHT_1,
            STATE_ON,
            {
                **light_attrs,
                ATTR_COLOR_MODE: mode,
                ATTR_BRIGHTNESS: sent[ATTR_BRIGHTNESS],
                color_attr: sent[color_attr],
            },
            context=calls[-1].context,
        )
        await hass.async_block_till_done()
        calls.clear()
        await hass.services.async_call(
            NUMBER_DOMAIN,
            "set_value",
            {ATTR_ENTITY_ID: number.entity_id, "value": value},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert switch.extra_state_attributes["manual_control"] == []
    assert any(ATTR_COLOR_TEMP_KELVIN in call.data for call in calls)
    assert any(ATTR_BRIGHTNESS in call.data for call in calls)


async def test_intensity_set_preserves_control_and_runtime_settings(hass):
    """Dial changes affect on, adaptive lights and survive settings changes/reload."""
    await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2, ENTITY_LIGHT_3],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            "sleep_brightness": 4,
            CONF_ONLY_ONCE: True,
        },
        intensity_enabled=True,
    )
    switch.manager.set_manual_control_attributes(ENTITY_LIGHT_2)
    calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    number_id = ENTITY_INTENSITY_NUMBER
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number_id, "value": 25},
        blocking=True,
    )
    assert [
        (call.data[ATTR_ENTITY_ID], call.data[ATTR_BRIGHTNESS]) for call in calls
    ] == [
        (ENTITY_LIGHT_1, 71),
    ]
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CHANGE_SWITCH_SETTINGS,
        {ATTR_ENTITY_ID: switch.entity_id, CONF_MIN_BRIGHTNESS: 80},
        blocking=True,
    )
    assert switch.extra_state_attributes["intensity"] == 25
    assert switch._sun_light_settings.intensity == 25
    assert switch.manager.get_manual_control_attributes(ENTITY_LIGHT_2).has_all()
    await switch.async_turn_off()
    calls.clear()
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number_id, "value": 50},
        blocking=True,
    )
    assert not calls
    assert switch.extra_state_attributes["intensity"] == 50
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    restored = hass.data[DOMAIN][entry.entry_id][SWITCH_DOMAIN]
    assert restored.extra_state_attributes["intensity"] == 50
    assert not restored.is_on
    assert not calls


async def test_intensity_honors_untracked_manual_changes_per_light(hass):
    """A dial change detects a physical override without pausing other axes/lights."""
    lights = await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {
            CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2],
            CONF_MIN_BRIGHTNESS: 100,
            CONF_MAX_BRIGHTNESS: 100,
            CONF_INITIAL_TRANSITION: 0,
            CONF_DETECT_NON_HA_CHANGES: True,
            CONF_TAKE_OVER_CONTROL_MODE: TakeOverControlMode.PAUSE_CHANGED,
        },
        intensity_enabled=True,
    )
    set_light_brightness(lights[0], 180)
    lights[0].async_write_ha_state()
    await hass.async_block_till_done()

    calls = _track_adaptive_light_calls(hass)
    number = hass.data[DOMAIN][entry.entry_id][INTENSITY_NUMBER]
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number.entity_id, "value": 25},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert set(switch.extra_state_attributes["manual_control_brightness"]) == {
        ENTITY_LIGHT_1,
    }
    assert switch.extra_state_attributes["manual_control_color"] == []
    assert {call[ATTR_ENTITY_ID] for call in calls} == {ENTITY_LIGHT_1, ENTITY_LIGHT_2}
    assert all(ATTR_COLOR_TEMP_KELVIN in call for call in calls)
    assert [call[ATTR_ENTITY_ID] for call in calls if ATTR_BRIGHTNESS in call] == [
        ENTITY_LIGHT_2,
    ]


async def test_intensity_change_in_sleep_mode_only_stores_value(hass):
    """Moving an ignored dial must not restart a light's sleep transition."""
    await setup_lights(hass)
    entry, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1]},
        intensity_enabled=True,
    )
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    calls = _track_adaptive_light_calls(hass)
    number = hass.data[DOMAIN][entry.entry_id][INTENSITY_NUMBER]
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number.entity_id, "value": 35},
        blocking=True,
    )
    assert not calls
    assert hass.states.get(switch.entity_id).attributes["intensity"] == 35


@pytest.mark.parametrize(
    ("stored", "expected"),
    [("-15", 0), ("130", 100), ("nan", 100)],
)
async def test_intensity_restores_a_bounded_finite_value(hass, stored, expected):
    """Bad restore data must never expose an invalid state or break adaptation."""
    number_id = ENTITY_INTENSITY_NUMBER
    mock_restore_cache(hass, [State(number_id, stored)])
    _, switch = await setup_switch(hass, {}, intensity_enabled=True)
    assert float(hass.states.get(number_id).state) == expected
    assert switch.extra_state_attributes["intensity"] == expected


async def test_intensity_follows_its_entry_across_switch_platform_reload(hass):
    """Recreating and renaming the switch must not lose or cross-wire its live dial."""
    first, switch = await setup_switch(
        hass,
        {CONF_ONLY_ONCE: True},
        intensity_enabled=True,
    )
    second, other = await setup_switch(hass, {CONF_NAME: "other"})
    number = hass.data[DOMAIN][first.entry_id][INTENSITY_NUMBER]
    registry = entity_registry.async_get(hass)
    new_id = "switch.renamed_profile"
    registry.async_update_entity(switch.entity_id, new_entity_id=new_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        NUMBER_DOMAIN,
        "set_value",
        {ATTR_ENTITY_ID: number.entity_id, "value": 35},
        blocking=True,
    )
    assert hass.states.get(new_id).attributes["intensity"] == 35
    assert hass.states.get(other.entity_id).attributes["intensity"] == 100

    assert await hass.config_entries.async_forward_entry_unload(first, SWITCH_DOMAIN)
    await hass.config_entries.async_forward_entry_setups(first, [SWITCH_DOMAIN])
    await hass.async_block_till_done()
    assert hass.data[DOMAIN][second.entry_id][SWITCH_DOMAIN] is other
    assert hass.states.get(new_id).attributes["intensity"] == 35

    hass.config_entries.async_update_entry(
        first,
        options={"intensity_floor": "minimum"},
    )
    await hass.async_block_till_done()
    attributes = hass.states.get(new_id).attributes
    assert attributes["intensity"] == 35
    assert attributes["intensity_floor"] == "minimum"


async def test_unloading_one_profile_retires_only_its_exclusive_lights(hass):
    """A shared manager keeps state only for lights still owned by a profile."""
    first, switch = await setup_switch(
        hass,
        {CONF_LIGHTS: [ENTITY_LIGHT_1, ENTITY_LIGHT_2]},
    )
    _, other = await setup_switch(
        hass,
        {CONF_NAME: "other", CONF_LIGHTS: [ENTITY_LIGHT_2]},
    )
    manager = switch.manager
    context = Context()
    for light in (ENTITY_LIGHT_1, ENTITY_LIGHT_2):
        manager.set_proactively_adapting(context.id, light)
        manager.set_manual_control_attributes(light)
    assert await hass.config_entries.async_unload(first.entry_id)
    await hass.async_block_till_done()
    assert ENTITY_LIGHT_1 not in manager.lights
    assert not manager.is_proactively_adapting(context.id, ENTITY_LIGHT_1)
    assert not manager.get_manual_control_attributes(ENTITY_LIGHT_1)
    assert ENTITY_LIGHT_2 in manager.lights
    assert manager.is_proactively_adapting(context.id, ENTITY_LIGHT_2)
    assert other.extra_state_attributes["manual_control"] == [ENTITY_LIGHT_2]
