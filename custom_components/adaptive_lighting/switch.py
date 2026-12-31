"""Switch for the Adaptive Lighting integration."""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import inspect
import logging
import zoneinfo
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any

import homeassistant.util.dt as dt_util
import ulid_transform
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_BRIGHTNESS_STEP,
    ATTR_BRIGHTNESS_STEP_PCT,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_PROFILE,
    ATTR_RGB_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    ATTR_WHITE,
    ATTR_XY_COLOR,
    VALID_TRANSITION,
    ColorMode,
    LightEntityFeature,
    is_on,
    preprocess_turn_on_alternatives,
)
from homeassistant.components.light import DATA_COMPONENT as LIGHT_COMPONENT
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntryState
from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    ATTR_SUPPORTED_FEATURES,
    CONF_NAME,
    CONF_PARAMS,
    ENTITY_MATCH_ALL,
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STOP,
    EVENT_STATE_CHANGED,
    SERVICE_TOGGLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    CoreState,
    Event,
    HassJob,
    HomeAssistant,
    ServiceCall,
    State,
    callback,
)
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import entity_platform, entity_registry, service
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_component import async_update_entity
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity
from homeassistant.helpers.start import async_at_start, async_at_started
from homeassistant.util import slugify
from homeassistant.util.color import (
    color_hs_to_RGB,
    color_RGB_to_xy,
    color_rgbww_to_rgb,
    color_temperature_to_hs,
    color_temperature_to_rgb,
    color_temperature_to_rgbww,
    color_xy_to_RGB,
    color_xy_to_temperature,
)

from .adaptation_utils import (
    BRIGHTNESS_ATTRS,
    COLOR_ATTRS,
    AdaptationData,
    LightControlAttributes,
    ServiceData,
    _is_xy_color_satisfied,
    _remove_redundant_attributes,
    build_adaptation_service_data,
    get_light_control_attributes,
    has_effect_attribute,
    manual_control_event_attribute_to_flags,
    prepare_adaptation_data,
    rgb_comparison_target,
)
from .ambient import AmbientProfile, AmbientWeights, VirtualSettings, ambient_adjustment
from .color_and_brightness import SunLightSettings, color_temperature_to_planckian_xy
from .const import (
    ADAPT_BRIGHTNESS_SWITCH,
    ADAPT_COLOR_SWITCH,
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    ATTR_ADAPT_BRIGHTNESS,
    ATTR_ADAPT_COLOR,
    ATTR_ADAPTIVE_LIGHTING_MANAGER,
    CHANGEABLE_SETTINGS_VALIDATORS,
    CONF_ADAPT_DELAY,
    CONF_ADAPT_ONLY_ON_BARE_TURN_ON,
    CONF_ADAPT_UNTIL_SLEEP,
    CONF_AMBIENT_BASE_BRIGHTNESS,
    CONF_AMBIENT_BASE_COLOR_TEMP,
    CONF_AMBIENT_COLOR_RANGE,
    CONF_AMBIENT_LUX_HYSTERESIS,
    CONF_AMBIENT_LUX_REFERENCE,
    CONF_AMBIENT_LUX_SMOOTHING,
    CONF_AMBIENT_PRESET,
    CONF_AMBIENT_RANGE,
    CONF_AUTORESET_CONTROL,
    CONF_BRIGHTNESS_MODE,
    CONF_BRIGHTNESS_MODE_TIME_DARK,
    CONF_BRIGHTNESS_MODE_TIME_LIGHT,
    CONF_COLOR_TEMP_MODE,
    CONF_COLOR_TEMP_MODE_TIME_DARK,
    CONF_COLOR_TEMP_MODE_TIME_LIGHT,
    CONF_DAYLIGHT_APPLY_TO_PROFILE,
    CONF_DAYLIGHT_CALIBRATION,
    CONF_DAYLIGHT_CLOUD_WEIGHT,
    CONF_DAYLIGHT_FACADES,
    CONF_DAYLIGHT_FALLBACK_FACTOR,
    CONF_DAYLIGHT_FOG_WEIGHT,
    CONF_DAYLIGHT_MAX_FACTOR,
    CONF_DAYLIGHT_MIN_FACTOR,
    CONF_DAYLIGHT_MODE,
    CONF_DAYLIGHT_PRECIPITATION_WEIGHT,
    CONF_DAYLIGHT_REDUCTION,
    CONF_DAYLIGHT_RESPONSE_DOWN,
    CONF_DAYLIGHT_RESPONSE_UP,
    CONF_DAYLIGHT_SUN_WEIGHT,
    CONF_DAYLIGHT_WEATHER_CURVE,
    CONF_DETECT_COLOR_MODE_CHANGES,
    CONF_DETECT_NON_HA_CHANGES,
    CONF_EXPAND_LIGHT_GROUPS,
    CONF_INCLUDE_CONFIG_IN_ATTRIBUTES,
    CONF_INITIAL_TRANSITION,
    CONF_INTENSITY_FLOOR,
    CONF_INTERCEPT,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_MANUAL_CONTROL,
    CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MAX_SUNRISE_TIME,
    CONF_MAX_SUNSET_TIME,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MIN_SUNRISE_TIME,
    CONF_MIN_SUNSET_TIME,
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
    CONF_SUNSET_OFFSET,
    CONF_SUNSET_TIME,
    CONF_TAKE_OVER_CONTROL,
    CONF_TAKE_OVER_CONTROL_MODE,
    CONF_TRANSITION,
    CONF_TURN_ON_LIGHTS,
    CONF_USE_DEFAULTS,
    CONF_USE_XY_FOR_COLOR_TEMP,
    CONF_WEATHER_ENTITY,
    DAYLIGHT_WEIGHT_DEFAULTS,
    DAYLIGHT_WINDOW_BEARINGS,
    DEFAULT_DETECT_COLOR_MODE_CHANGES,
    DEFAULT_INTENSITY,
    DOMAIN,
    EXTRA_VALIDATION,
    ICON_BRIGHTNESS,
    ICON_COLOR_TEMP,
    ICON_MAIN,
    ICON_SLEEP,
    INTENSITY_NUMBER,
    SERVICE_APPLY,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SLEEP_MODE_SWITCH,
    TURNING_OFF_DELAY,
    VALIDATION_TUPLES,
    TakeOverControlMode,
    change_switch_settings_schema,
    replace_none_str,
    validate_daylight_bounds,
    validate_interval,
)
from .daylight import WeatherDaylight, sky_transmission
from .hass_utils import (
    async_check_target_permissions,
    setup_service_call_interceptor,
    target_entities,
)
from .helpers import (
    clamp,
    color_difference_redmean,
    int_to_base36,
    remove_vowels,
    short_hash,
)
from .presets import expand_preset
from .virtual_daylight import VirtualDaylight, estimate_daylight
from .weather_freshness import async_track_weather, weather_status
from .window_daylight import (
    WeatherWeights,
    WindowDaylight,
    finite_number,
    parse_facades,
    weighted_facades,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable, Mapping
    from typing import TypedDict

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeassistant.helpers.typing import NoEventData

    from .hass_utils import ServiceCallDispatch

    class EventCallServiceData(TypedDict):
        """Payload of Home Assistant's service call event."""

        domain: str
        service: str
        service_data: ServiceData


try:
    from homeassistant.helpers.sun import get_astral_observer
except ImportError:  # `get_astral_observer` was added in HA 2026.7
    from astral import Observer

    def get_astral_observer(hass: HomeAssistant) -> Observer:
        """Get an astral observer for the current HA configuration."""
        return Observer(
            hass.config.latitude,
            hass.config.longitude,
            hass.config.elevation,
        )


_LOGGER = logging.getLogger(__name__)

# Older restore records predate these optional inputs. Omitting defaults keeps
# their saved filter compatible, while an explicit zero window weight is distinct.
_WINDOW_TUNING_DEFAULTS = {
    **dict.fromkeys(DAYLIGHT_WINDOW_BEARINGS),
    **DAYLIGHT_WEIGHT_DEFAULTS,
    CONF_DAYLIGHT_WEATHER_CURVE: "linear",
}

_AMBIENT_MODES = ("ambient", "virtual")
_PREVIEW_MODES = (*_AMBIENT_MODES, "windows")
_PREVIEW_OPTIONS = {
    CONF_WEATHER_ENTITY,
    CONF_DAYLIGHT_MODE,
    *_WINDOW_TUNING_DEFAULTS,
    CONF_DAYLIGHT_CALIBRATION,
    CONF_DAYLIGHT_FALLBACK_FACTOR,
    CONF_DAYLIGHT_MAX_FACTOR,
    CONF_DAYLIGHT_MIN_FACTOR,
    CONF_DAYLIGHT_REDUCTION,
    CONF_DAYLIGHT_RESPONSE_DOWN,
    CONF_DAYLIGHT_RESPONSE_UP,
    CONF_DAYLIGHT_APPLY_TO_PROFILE,
    CONF_DAYLIGHT_FACADES,
    CONF_AMBIENT_BASE_BRIGHTNESS,
    CONF_AMBIENT_BASE_COLOR_TEMP,
    CONF_AMBIENT_COLOR_RANGE,
    CONF_AMBIENT_LUX_HYSTERESIS,
    CONF_AMBIENT_LUX_REFERENCE,
    CONF_AMBIENT_LUX_SMOOTHING,
    CONF_AMBIENT_PRESET,
    CONF_AMBIENT_RANGE,
    *AMBIENT_WEIGHT_KEYS.values(),
    *AMBIENT_COLOR_WEIGHT_KEYS.values(),
}
_NEUTRAL_WEIGHTS = AmbientWeights()

SCAN_INTERVAL = timedelta(seconds=10)

# Consider it a significant change when attribute changes more than
BRIGHTNESS_CHANGE = 25  # ≈10% of total range
COLOR_TEMP_CHANGE = 100  # ≈3% of total range (2000-6500)
RGB_REDMEAN_CHANGE = 80  # ≈10% of total range

# Only skipped-color baselines carry this metadata, not commands or manual state.
_SKIPPED_COLOR_MODE = "_skipped_color_mode"

# Extra seconds the transition timer lasts when an adaptation is sent, because
# lights can report the new state later than the transition itself takes, see
# #1655 (a Hue light took up to ~1.4 s to report a 1 s transition).
SEND_TRANSITION_GRACE = 1


# Keep a short domain version for the context instances (which can only be 36 chars)
_DOMAIN_SHORT = "al"


def create_context(
    name: str,
    which: str,
    index: int,
    parent: Context | None = None,
    *,
    user_id: str | None = None,
) -> Context:
    """Create a context that can identify this integration."""
    # Use a hash for the name because otherwise the context might become
    # too long (max len == 26) to fit in the database.
    # Pack index with base85 to maximize the number of contexts we can create
    # before we exceed the 26-character limit and are forced to wrap.
    time_stamp = ulid_transform.ulid_now()[:10]  # time part of a ULID
    name_hash = short_hash(name)
    which_short = remove_vowels(which)
    context_id_start = f"{time_stamp}:{_DOMAIN_SHORT}:{name_hash}:{which_short}:"
    chars_left = 26 - len(context_id_start)
    index_packed = int_to_base36(index).zfill(chars_left)[-chars_left:]
    context_id = context_id_start + index_packed
    parent_id = parent.id if parent else None
    return Context(id=context_id, parent_id=parent_id, user_id=user_id)


def is_our_context_id(context_id: str | None, which: str | None = None) -> bool:
    """Check whether this integration created 'context_id'."""
    if context_id is None:
        return False

    is_al = f":{_DOMAIN_SHORT}:" in context_id
    if not is_al:
        return False
    if which is None:
        return True
    return f":{remove_vowels(which)}:" in context_id


def is_our_context(context: Context | None, which: str | None = None) -> bool:
    """Check whether this integration created 'context'."""
    if context is None:
        return False
    return is_our_context_id(context.id, which)


def _ready_switch_id(switch: AdaptiveSwitch) -> str | None:
    if (
        switch.entity_id is not None
        and switch.hass is not None
        and switch.enabled
        and not switch._removed
    ):
        return switch.entity_id
    return None


def _loaded_switches(hass: HomeAssistant) -> Iterable[AdaptiveSwitch]:
    data = hass.data.get(DOMAIN, {})
    for config in hass.config_entries.async_entries(DOMAIN):
        entry = data.get(config.entry_id)
        if (
            isinstance(entry, dict)
            and (switch := entry.get(SWITCH_DOMAIN)) is not None
            and _ready_switch_id(switch) is not None
        ):
            yield switch


async def async_check_read(
    hass: HomeAssistant,
    call: ServiceCall,
    entity_id: str,
) -> None:
    """Respect entity access when returning data through read-only actions."""
    if not call.context.user_id:
        return
    user = await hass.auth.async_get_user(call.context.user_id)
    if user is None:
        raise UnknownUser(context=call.context)
    if not user.is_admin and not user.permissions.check_entity(entity_id, POLICY_READ):
        raise Unauthorized(
            context=call.context,
            entity_id=entity_id,
            permission=POLICY_READ,
        )


async def async_profile_for_read(
    hass: HomeAssistant,
    call: ServiceCall,
    entity_id: str,
) -> AdaptiveSwitch:
    """Resolve one loaded main profile without changing its light membership."""
    await async_check_read(hass, call, entity_id)
    for switch in _loaded_switches(hass):
        if switch.entity_id == entity_id:
            return switch
    msg = "Choose a loaded Adaptive Lighting main switch"
    raise ServiceValidationError(msg)


def ambient_target(adjustment: float, base: int, minimum: int, maximum: int) -> int:
    """Round once and keep the day endpoint of fixed or inverted profiles."""
    return int(clamp(round(base + adjustment), min(minimum, maximum), maximum))


def _switches_with_lights(
    hass: HomeAssistant,
    lights: list[str],
    expand_light_groups: bool = True,
) -> AdaptiveSwitches:
    """Get all switches that control at least one of the lights passed."""
    switches: AdaptiveSwitches = []
    for switch in _loaded_switches(hass):
        switch._expand_light_groups()
        check_lights = switch._resolve_lights(lights) if expand_light_groups else lights
        if set(switch.lights) & set(check_lights):
            switches.append(switch)
    return switches


class NoSwitchFoundError(ValueError):
    """No switches found for lights."""


def _switch_with_lights(
    hass: HomeAssistant,
    lights: list[str],
    expand_light_groups: bool = True,
) -> AdaptiveSwitch:
    """Find the switch that controls the lights in 'lights'."""
    switches = _switches_with_lights(hass, lights, expand_light_groups)
    if len(switches) == 1:
        return switches[0]
    if len(switches) > 1:
        on_switches = [s for s in switches if s.is_on]
        if len(on_switches) == 1:
            # Of the multiple switches, only one is on
            return on_switches[0]
        msg = (
            f"_switch_with_lights: Light(s) {lights} found in multiple switch configs"
            f" ({[s.entity_id for s in switches]}). You must pass a switch under"
            " 'entity_id'."
        )
        raise NoSwitchFoundError(msg)
    msg = (
        f"_switch_with_lights: Light(s) {lights} not found in any switch's"
        " configuration. You must either include the light(s) that is/are"
        " in the integration config, or pass a switch under 'entity_id'."
    )
    raise NoSwitchFoundError(msg)


# For documentation on this function, see integration_entities() from HomeAssistant Core:
# https://github.com/home-assistant/core/blob/dev/homeassistant/helpers/template.py#L1109
def _switches_from_service_call(
    hass: HomeAssistant,
    service_call: ServiceCall,
) -> AdaptiveSwitches:
    data = service_call.data
    lights = data.get(CONF_LIGHTS)
    switch_entity_ids: list[str] | None = data.get("entity_id")

    if not lights and not switch_entity_ids:
        msg = (
            "adaptive-lighting: Neither a switch nor a light was provided in the service call."
            " If you intend to adapt all lights on all switches, please inform the"
            " developers at https://github.com/basnijholt/adaptive-lighting about your"
            " use case. Currently, you must pass either an adaptive-lighting switch or"
            " the lights to an `adaptive_lighting` service call."
        )
        raise ServiceValidationError(msg)

    domain_data = hass.data.get(DOMAIN)
    if not domain_data:
        msg = "adaptive-lighting: No Adaptive Lighting config entries are loaded."
        raise ServiceValidationError(msg)

    if switch_entity_ids is not None:
        if len(switch_entity_ids) > 1 and lights:
            msg = (
                "adaptive-lighting: Cannot pass multiple switches with lights argument."
                f" Invalid service data received: {service_call.data}"
            )
            raise ServiceValidationError(msg)
        switches: AdaptiveSwitches = []
        config_ids: set[str] = set()
        ent_reg = entity_registry.async_get(hass)
        for entity_id in switch_entity_ids:
            ent_entry = ent_reg.async_get(entity_id)
            if ent_entry is None:
                msg = f"adaptive-lighting: Entity '{entity_id}' not found in registry."
                raise ServiceValidationError(msg)
            if ent_entry.platform != DOMAIN:
                msg = (
                    f"adaptive-lighting: Entity '{entity_id}' is not registered by"
                    " Adaptive Lighting."
                )
                raise ServiceValidationError(msg)
            config_id = ent_entry.config_entry_id
            config_data = domain_data.get(config_id) if config_id else None
            if (
                config_id is None
                or not isinstance(config_data, dict)
                or SWITCH_DOMAIN not in config_data
            ):
                msg = (
                    f"adaptive-lighting: Adaptive Lighting entry for entity '{entity_id}'"
                    " is not loaded."
                )
                raise ServiceValidationError(msg)
            if config_id not in config_ids:
                switches.append(config_data[SWITCH_DOMAIN])
                config_ids.add(config_id)
        return switches

    if lights:
        try:
            switch = _switch_with_lights(hass, lights)
        except NoSwitchFoundError as err:
            raise ServiceValidationError(str(err)) from err
        return [switch]

    msg = (
        "adaptive-lighting: Incorrect data provided in service call."
        f" Entities not found in the integration. Service data: {service_call.data}"
    )
    raise ServiceValidationError(msg)


async def handle_change_switch_settings(
    switch: AdaptiveSwitch | SimpleSwitch,
    service_call: ServiceCall,
) -> None:
    """Allows HASS to change config values via a service call."""
    if not isinstance(switch, AdaptiveSwitch):
        return
    data = service_call.data
    which = data.get(CONF_USE_DEFAULTS, "current")
    if which == "current":  # use whatever we're already using.
        defaults = switch._current_settings  # pylint: disable=protected-access
    elif which == "factory":  # use actual defaults listed in the documentation
        defaults = None
    elif which == "configuration":
        # use whatever's in the config flow or configuration.yaml
        defaults = switch._config_backup
    else:
        defaults = None

    previous = switch._current_settings
    # Copy the defaults before updating settings.
    switch._set_changeable_settings(data=data, defaults=deepcopy(defaults))
    current = switch._current_settings
    changed = {
        key
        for key in previous.keys() | current.keys()
        if previous.get(key) != current.get(key)
    }

    def preview(settings: dict[str, Any]) -> bool:
        return (
            settings[CONF_DAYLIGHT_MODE] in _PREVIEW_MODES
            and not settings[CONF_DAYLIGHT_APPLY_TO_PROFILE]
        )

    def ordinary(settings: dict[str, Any]) -> bool:
        return (
            settings[CONF_DAYLIGHT_MODE] == "simple"
            and not settings[CONF_WEATHER_ENTITY]
        )

    if (
        changed <= _PREVIEW_OPTIONS
        and (_PREVIEW_OPTIONS.intersection(data) or changed)
        and (
            (preview(current) and (preview(previous) or ordinary(previous)))
            or (preview(previous) and ordinary(current))
        )
    ):
        # An observation-only change must not cancel an ongoing transition.
        # Switching an applied model on or off still uses normal AL adaptation.
        switch.async_write_ha_state()
        return
    switch._expand_light_groups()
    if switch.is_on:
        switch._update_time_interval_listener()

    _LOGGER.debug(
        "Called 'adaptive_lighting.change_switch_settings' service with '%s'",
        data,
    )

    switch.manager.reset(*switch.lights, reset_manual_control=False)
    if switch.is_on:
        await switch._update_attrs_and_maybe_adapt_lights(  # pylint: disable=protected-access
            context=switch.create_context("service", parent=service_call.context),
            lights=switch.lights,
            transition=switch.initial_transition,
            force=True,
        )
    elif (
        current[CONF_DAYLIGHT_MODE] in _PREVIEW_MODES
        or previous[CONF_DAYLIGHT_MODE] in _PREVIEW_MODES
    ):
        switch.async_write_ha_state()


async def handle_get_configuration_service(
    hass: HomeAssistant,
    service_call: ServiceCall,
) -> dict[str, Any]:
    """Return the saved runtime-adjustable settings for one loaded profile."""
    (entity_id,) = service_call.data[ATTR_ENTITY_ID]
    if not entity_id.startswith(f"{SWITCH_DOMAIN}."):
        msg = "adaptive-lighting: get_configuration requires an Adaptive Lighting switch entity_id."
        raise ServiceValidationError(msg)

    context = service_call.context
    user = None
    if context.user_id is not None:
        user = await hass.auth.async_get_user(context.user_id)
        if user is None:
            raise UnknownUser(context=context)

    # Resolve after the awaited user lookup so we cannot read a departing profile.
    (switch,) = _switches_from_service_call(hass, service_call)
    if (
        switch._config_entry.state is not ConfigEntryState.LOADED
        or (main_entity_id := _ready_switch_id(switch)) is None
    ):
        msg = f"adaptive-lighting: Adaptive Lighting switch for entity '{entity_id}' is not loaded."
        raise ServiceValidationError(msg)
    if user is not None:
        for target in {entity_id, main_entity_id}:
            if not user.permissions.check_entity(target, POLICY_READ):
                raise Unauthorized(
                    context=context,
                    entity_id=target,
                    permission=POLICY_READ,
                )
    return {"entity_id": main_entity_id, "settings": switch.saved_settings()}


async def handle_apply_service(hass: HomeAssistant, service_call: ServiceCall) -> None:
    """Handle the entity service apply."""
    data = service_call.data
    _LOGGER.debug(
        "Called 'adaptive_lighting.apply' service with '%s'",
        data,
    )
    switches = _switches_from_service_call(hass, service_call)
    lights = data[CONF_LIGHTS]
    for switch in switches:
        all_lights = switch._resolve_lights(lights or None)
        switch.manager.lights.update(all_lights)
        for light in all_lights:
            if data[CONF_TURN_ON_LIGHTS] or is_on(hass, light):
                transition = data.get(CONF_TRANSITION)
                context_type = "service"
                # Keeping a split waits, so there must be no queued targets
                # or group members that can turn off independently.
                if (
                    transition is not None
                    and len(switches) == len(all_lights) == 1
                    and (state := hass.states.get(light)) is not None
                    and state.state == STATE_OFF
                    and ATTR_ENTITY_ID not in state.attributes
                    and not state.attributes.get("is_hue_group")
                ):
                    context_type = SERVICE_APPLY
                context = switch.create_context(
                    context_type,
                    parent=service_call.context,
                )
                if transition is None:
                    transition = switch.initial_transition
                await switch._adapt_light(  # pylint: disable=protected-access
                    light,
                    context=context,
                    transition=transition,
                    adapt_brightness=data[ATTR_ADAPT_BRIGHTNESS],
                    adapt_color=data[ATTR_ADAPT_COLOR],
                    prefer_rgb_color=data[CONF_PREFER_RGB_COLOR],
                    force=True,
                )


async def handle_set_manual_control_service(
    hass: HomeAssistant,
    service_call: ServiceCall,
) -> None:
    """Set or unset lights as manually controlled."""
    data = service_call.data
    _LOGGER.debug(
        "Called 'adaptive_lighting.set_manual_control' service with '%s'",
        data,
    )
    switches = _switches_from_service_call(hass, service_call)
    lights = data[CONF_LIGHTS]
    for switch in switches:
        all_lights = switch._resolve_lights(lights or None)
        manual_attributes = manual_control_event_attribute_to_flags(
            data[CONF_MANUAL_CONTROL],
        )

        if manual_attributes:
            for light in all_lights:
                switch.manager.set_manual_control_attributes(
                    light,
                    manual_attributes,
                )
                switch.fire_manual_control_event(light, service_call.context)
        else:
            switch.manager.reset(*all_lights)
            if switch.is_on:
                context = switch.create_context(
                    "service",
                    parent=service_call.context,
                )
                await switch._update_attrs_and_maybe_adapt_lights(  # pylint: disable=protected-access
                    context=context,
                    lights=all_lights,
                    transition=switch.initial_transition,
                    force=True,
                )


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the AdaptiveLighting switch."""
    assert hass is not None
    data = hass.data[DOMAIN]
    assert config_entry.entry_id in data
    _LOGGER.debug(
        "Setting up AdaptiveLighting with data: %s and config_entry %s",
        data,
        config_entry,
    )
    if (manager := data.get(ATTR_ADAPTIVE_LIGHTING_MANAGER)) is None:
        manager = AdaptiveLightingManager(hass)
        data[ATTR_ADAPTIVE_LIGHTING_MANAGER] = manager

    sleep_mode_switch = SimpleSwitch(
        which="Sleep Mode",
        initial_state=False,
        hass=hass,
        config_entry=config_entry,
        icon=ICON_SLEEP,
    )
    adapt_color_switch = SimpleSwitch(
        which="Adapt Color",
        initial_state=True,
        hass=hass,
        config_entry=config_entry,
        icon=ICON_COLOR_TEMP,
    )
    adapt_brightness_switch = SimpleSwitch(
        which="Adapt Brightness",
        initial_state=True,
        hass=hass,
        config_entry=config_entry,
        icon=ICON_BRIGHTNESS,
    )
    switch = AdaptiveSwitch(
        hass,
        config_entry,
        manager,
        sleep_mode_switch,
        adapt_color_switch,
        adapt_brightness_switch,
    )

    data[config_entry.entry_id][SLEEP_MODE_SWITCH] = sleep_mode_switch
    data[config_entry.entry_id][ADAPT_COLOR_SWITCH] = adapt_color_switch
    data[config_entry.entry_id][ADAPT_BRIGHTNESS_SWITCH] = adapt_brightness_switch
    data[config_entry.entry_id][SWITCH_DOMAIN] = switch

    async_add_entities(
        [sleep_mode_switch, adapt_color_switch, adapt_brightness_switch, switch],
        update_before_add=True,
    )

    if not hasattr(service, "async_register_platform_entity_service"):
        platform = entity_platform.current_platform.get()
        assert platform is not None
        platform.async_register_entity_service(
            SERVICE_CHANGE_SWITCH_SETTINGS,
            change_switch_settings_schema(),
            handle_change_switch_settings,
        )


def validate(
    config_entry: ConfigEntry | None,
    service_data: dict[str, Any] | None = None,
    defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Get the options and data from the config_entry and add defaults."""
    if defaults is None:
        data = {key: default for key, default, _ in VALIDATION_TUPLES}
    else:
        data = deepcopy(defaults)

    if config_entry is not None:
        assert service_data is None
        assert defaults is None
        if config_entry.source == SOURCE_IMPORT:
            # YAML-configured entries: `data` is the authoritative YAML config
            # and must win over any stray `options` from a prior UI setup.
            data.update(config_entry.options)
            data.update(config_entry.data)
        else:
            # UI-configured entries: settings are meant to live in `options`
            # (see OptionsFlowHandler in config_flow.py). `data` here is
            # either just the entry name, or - for entries created before
            # data/options were split - a stale snapshot from initial setup.
            # Applying it last would silently discard newer changes made
            # through the options flow, so `options` must win instead.
            data.update(config_entry.data)
            data.update(config_entry.options)
    else:
        assert service_data is not None
        changed_settings = {
            key: value
            for key, value in service_data.items()
            if key not in (CONF_USE_DEFAULTS, ATTR_ENTITY_ID)
        }
        # Only an explicit selection loads a preset. Later partial actions keep
        # every tuned value, even an explicit zero that disables a signal.
        data.update(expand_preset(changed_settings))
    data = {key: replace_none_str(value) for key, value in data.items()}
    for key, (validate_value, _) in EXTRA_VALIDATION.items():
        value = data.get(key)
        if value is None:
            continue
        if key == CONF_INTERVAL and config_entry is not None:
            data[key] = validate_interval(value, fallback_to_default=True)
        else:
            data[key] = validate_value(value)  # Fix the types of the inputs
    validate_daylight_bounds(data)
    return data


def _is_state_event(
    event: Event[EventStateChangedData],
    from_or_to_state: Iterable[str],
) -> bool:
    """Match state event when either 'from_state' or 'to_state' matches."""
    return (
        (old_state := event.data.get("old_state")) is not None
        and old_state.state in from_or_to_state
    ) or (
        (new_state := event.data.get("new_state")) is not None
        and new_state.state in from_or_to_state
    )


def _turn_off_transition(turn_off_event: Event[EventCallServiceData]) -> float | None:
    """Normalize the raw event transition using the light service's validator.

    Service-call events retain raw data after validation, so repeat the
    service's coercion and clamping before calculating transition windows.
    """
    transition = turn_off_event.data[ATTR_SERVICE_DATA].get(ATTR_TRANSITION)
    if transition is None:
        return None
    return VALID_TRANSITION(transition)


def _expand_light_groups(
    hass: HomeAssistant,
    lights: list[str],
) -> list[str]:
    """Resolve nested groups without changing another profile's tracked targets."""
    all_lights: set[str] = set()
    pending = list(lights)
    visited: set[str] = set()
    while pending:
        light = pending.pop()
        if light in visited:
            continue
        visited.add(light)
        state = hass.states.get(light)
        if state is None:
            _LOGGER.debug("State of %s is None", light)
            all_lights.add(light)
        elif _is_light_group(state):
            group = state.attributes["entity_id"]
            pending.extend(group)
            _LOGGER.debug("Expanded %s to %s", light, group)
        else:
            all_lights.add(light)
    return sorted(all_lights)


def _is_light_group(state: State) -> bool:
    return "entity_id" in state.attributes and not state.attributes.get(
        "is_hue_group",
        False,
    )


def _current_weather(hass: HomeAssistant, entity_id: str | None) -> State | None:
    """Use the same weather eligibility rules in live profiles and previews."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    return state if weather_status(state, dt_util.utcnow()) == "current" else None


def _supported_features(state: State) -> set[str]:
    supported_features = int(
        state.attributes.get(ATTR_SUPPORTED_FEATURES, 0),
    )  # type: ignore[arg-type]
    assert isinstance(supported_features, int)

    supported: set[str] = set()

    if supported_features & LightEntityFeature.TRANSITION:
        supported.add("transition")

    supported_color_modes = state.attributes.get(
        ATTR_SUPPORTED_COLOR_MODES,
        set(),
    )  # type: ignore[arg-type]
    color_modes = {
        ColorMode.RGB,
        ColorMode.RGBW,
        ColorMode.RGBWW,
        ColorMode.XY,
        ColorMode.HS,
    }

    # Adding brightness when color mode is supported, see
    # comment https://github.com/basnijholt/adaptive-lighting/issues/112#issuecomment-836944011

    for mode in color_modes:
        if mode in supported_color_modes:
            supported.update({"color", "brightness"})
            break

    if ColorMode.COLOR_TEMP in supported_color_modes:
        supported.update({"color_temp", "brightness"})

    if ColorMode.XY in supported_color_modes:
        supported.add("xy")

    if ColorMode.BRIGHTNESS in supported_color_modes:
        supported.add("brightness")

    return supported


def _requested_control_attributes(
    hass: HomeAssistant,
    service_data: Mapping[str, Any],
) -> LightControlAttributes:
    """Identify caller axes even when HA defers expanding turn-on parameters."""
    requested = get_light_control_attributes(dict(service_data))
    if service_data.keys() & {"color_temp", "kelvin"}:
        requested |= LightControlAttributes.COLOR
    if (white := service_data.get(ATTR_WHITE)) is not None:
        if isinstance(white, bool):
            if white:
                requested |= LightControlAttributes.COLOR
        else:
            requested |= LightControlAttributes.ALL
    if (profile := service_data.get(ATTR_PROFILE)) is not None:
        # Expand separately because a brightness step defers HA's preprocessing.
        expanded: dict[str, Any] = {ATTR_PROFILE: profile}
        try:
            preprocess_turn_on_alternatives(hass, expanded)
        except KeyError:  # Profile data is unavailable before light platform setup.
            requested |= LightControlAttributes.ALL
        else:
            requested |= get_light_control_attributes(expanded)
    return requested


def _clamp_color_temp_kelvin(kelvin: float, state: State) -> float:
    """Limit the temperature to the light's advertised Kelvin range."""
    return clamp(
        kelvin,
        state.attributes[ATTR_MIN_COLOR_TEMP_KELVIN],
        state.attributes[ATTR_MAX_COLOR_TEMP_KELVIN],
    )


# All comparisons should be done with RGB since
# converting anything to color temp is inaccurate.
def _convert_attributes(attributes: Mapping[str, Any]) -> Mapping[str, Any]:
    if attributes.get(ATTR_RGB_COLOR) is not None:
        return attributes

    rgb = None
    if (color := attributes.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
        rgb = color_temperature_to_rgb(color)
    elif (color := attributes.get(ATTR_XY_COLOR)) is not None:
        rgb = color_xy_to_RGB(*color)

    if rgb is not None:
        _LOGGER.debug("Converted attributes %s to rgb %s", attributes, rgb)
        # State.attributes is read-only; don't alter the original color representation.
        return {**attributes, ATTR_RGB_COLOR: rgb}

    _LOGGER.debug("No suitable color conversion found for %s", attributes)
    return attributes


def _add_missing_attributes(
    old_attributes: Mapping[str, Any],
    new_attributes: Mapping[str, Any],
) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    # Inactive color attributes may be present in HA state with a value of None.
    if not any(
        old_attributes.get(attr) is not None and new_attributes.get(attr) is not None
        for attr in [ATTR_COLOR_TEMP_KELVIN, ATTR_RGB_COLOR]
    ):
        old_attributes = _convert_attributes(old_attributes)
        new_attributes = _convert_attributes(new_attributes)

    return old_attributes, new_attributes


def _has_color_mode_changed(
    light: str,
    old_attributes: Mapping[str, Any],
    new_attributes: Mapping[str, Any],
    context: Context,
) -> bool:
    """Check if the light's color mode changed (e.g., color_temp to RGB or vice versa).

    This must be called BEFORE _add_missing_attributes() to detect mode changes
    using the original attributes. See issue #1275.
    """
    reported_mode = old_attributes.get(_SKIPPED_COLOR_MODE)
    current_mode = new_attributes.get(ATTR_COLOR_MODE)
    if reported_mode is not None and current_mode not in (None, ColorMode.UNKNOWN):
        return reported_mode != current_mode

    old_has_color_temp = old_attributes.get(ATTR_COLOR_TEMP_KELVIN) is not None
    old_has_rgb = old_attributes.get(ATTR_RGB_COLOR) is not None
    old_has_xy = old_attributes.get(ATTR_XY_COLOR) is not None

    new_has_color_temp = new_attributes.get(ATTR_COLOR_TEMP_KELVIN) is not None
    new_has_rgb = new_attributes.get(ATTR_RGB_COLOR) is not None
    new_has_xy = new_attributes.get(ATTR_XY_COLOR) is not None

    # Determine old and new color modes
    # Priority: color_temp > rgb > xy (matching typical light behavior)
    if old_has_color_temp:
        old_mode = "color_temp"
    elif old_has_rgb:
        old_mode = "rgb"
    elif old_has_xy:
        old_mode = "xy"
    else:
        old_mode = None

    if new_has_color_temp:
        new_mode = "color_temp"
    elif old_mode == "xy" and new_has_xy:
        # HA synthesizes RGB for XY reports, and XY for other color modes.
        new_mode = current_mode or "xy"
    elif new_has_rgb:
        new_mode = "rgb"
    elif new_has_xy:
        new_mode = "xy"
    else:
        new_mode = None

    # Check if mode changed
    if old_mode is not None and new_mode is not None and old_mode != new_mode:
        _LOGGER.debug(
            "Light mode of %s changed from %s to %s with context.id='%s'",
            light,
            old_mode,
            new_mode,
            context.id,
        )
        return True
    return False


def _same_reported_color(before: State, after: State) -> bool:
    """Compare two reports from the same light, ignoring brightness and metadata."""
    return all(
        before.attributes.get(key) == after.attributes.get(key)
        for key in (
            ATTR_COLOR_MODE,
            ATTR_COLOR_TEMP_KELVIN,
            ATTR_RGB_COLOR,
            ATTR_XY_COLOR,
        )
    )


def _attributes_have_changed(
    light: str,
    old_attributes: Mapping[str, Any],
    new_attributes: Mapping[str, Any],
    context: Context,
    *,
    attributes: LightControlAttributes = LightControlAttributes.ALL,
    detect_color_mode_changes: bool = DEFAULT_DETECT_COLOR_MODE_CHANGES,
) -> LightControlAttributes:
    # 2023-11-19: HA core no longer removes light domain attributes when off
    # so we must protect for `None` here
    # see https://github.com/home-assistant/core/pull/101946

    changed_attributes = LightControlAttributes.NONE

    if (
        LightControlAttributes.BRIGHTNESS in attributes
        and (last_brightness := old_attributes.get(ATTR_BRIGHTNESS)) is not None
        and (current_brightness := new_attributes.get(ATTR_BRIGHTNESS)) is not None
        and abs(current_brightness - last_brightness) > BRIGHTNESS_CHANGE
    ):
        _LOGGER.debug(
            "Brightness of '%s' significantly changed from %s to %s with"
            " context.id='%s'",
            light,
            last_brightness,
            current_brightness,
            context.id,
        )
        changed_attributes |= LightControlAttributes.BRIGHTNESS

    if LightControlAttributes.COLOR not in attributes:
        return changed_attributes

    # Check for color mode changes BEFORE attribute conversion
    # This detects external changes like Hue scenes switching from color_temp to RGB
    # See: https://github.com/basnijholt/adaptive-lighting/issues/1275
    if detect_color_mode_changes and _has_color_mode_changed(
        light,
        old_attributes,
        new_attributes,
        context,
    ):
        return changed_attributes | LightControlAttributes.COLOR

    if (
        (xy := old_attributes.get(ATTR_XY_COLOR)) is not None
        and old_attributes.get(ATTR_COLOR_TEMP_KELVIN) is None
        and old_attributes.get(ATTR_RGB_COLOR) is None
        and new_attributes.get(ATTR_XY_COLOR) is not None
        and new_attributes.get(ATTR_COLOR_TEMP_KELVIN) is None
    ):
        if _is_xy_color_satisfied(xy, new_attributes):
            return changed_attributes
        # Compare both XY values in the same RGB space for larger differences.
        new_attributes = {**new_attributes, ATTR_RGB_COLOR: None}

    old_attributes, new_attributes = _add_missing_attributes(
        old_attributes,
        new_attributes,
    )

    if old_attributes.get(ATTR_COLOR_TEMP_KELVIN) and new_attributes.get(
        ATTR_COLOR_TEMP_KELVIN,
    ):
        last_color_temp = old_attributes[ATTR_COLOR_TEMP_KELVIN]
        current_color_temp = new_attributes[ATTR_COLOR_TEMP_KELVIN]
        if abs(current_color_temp - last_color_temp) > COLOR_TEMP_CHANGE:
            _LOGGER.debug(
                "Color temperature of '%s' significantly changed from %s to %s with"
                " context.id='%s'",
                light,
                last_color_temp,
                current_color_temp,
                context.id,
            )
            changed_attributes |= LightControlAttributes.COLOR

    if (
        LightControlAttributes.COLOR not in changed_attributes
        and old_attributes.get(ATTR_RGB_COLOR)
        and new_attributes.get(ATTR_RGB_COLOR)
    ):
        last_rgb_color = old_attributes[ATTR_RGB_COLOR]
        current_rgb_color = new_attributes[ATTR_RGB_COLOR]
        redmean_change = color_difference_redmean(last_rgb_color, current_rgb_color)
        if redmean_change > RGB_REDMEAN_CHANGE:
            _LOGGER.debug(
                "color RGB of '%s' significantly changed from %s to %s with"
                " context.id='%s'",
                light,
                last_rgb_color,
                current_rgb_color,
                context.id,
            )
            changed_attributes |= LightControlAttributes.COLOR

    return changed_attributes


class WindowRestoreData(RestoredExtraData):
    """HA retains this type on a live reload and returns RestoredExtraData on boot."""


class AdaptiveSwitch(SwitchEntity, RestoreEntity):
    """Representation of a Adaptive Lighting switch."""

    _unrecorded_attributes = frozenset({"configuration", "sun_position"})

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        manager: AdaptiveLightingManager,
        sleep_mode_switch: SimpleSwitch,
        adapt_color_switch: SimpleSwitch,
        adapt_brightness_switch: SimpleSwitch,
    ) -> None:
        """Initialize the Adaptive Lighting switch."""
        # Set attributes that can't be modified during runtime
        assert hass is not None
        self.hass = hass
        self.manager = manager
        self._config_entry = config_entry
        self._removed = False
        self.sleep_mode_switch = sleep_mode_switch
        self.adapt_color_switch = adapt_color_switch
        self.adapt_brightness_switch = adapt_brightness_switch
        adapt_color_switch.before_turn_on = partial(
            manager.rebase_adaptation_baseline,
            self,
            LightControlAttributes.COLOR,
        )
        adapt_brightness_switch.before_turn_on = partial(
            manager.rebase_adaptation_baseline,
            self,
            LightControlAttributes.BRIGHTNESS,
        )

        data = validate(config_entry)

        self._name = data[CONF_NAME]
        self._interval: timedelta = data[CONF_INTERVAL]
        self._configured_lights: list[str] = list(data[CONF_LIGHTS])
        self.lights: list[str] = []

        # Keep the live value when change_switch_settings rebuilds SunLightSettings.
        self._intensity: float = DEFAULT_INTENSITY
        self._weather_entity: str | None = None
        self._weather = WeatherDaylight()
        self._ambient_weights: AmbientProfile | None = None
        self._ambient_cache: dict[
            LightControlAttributes,
            tuple[tuple[object, ...], float],
        ] = {}
        self._virtual: VirtualDaylight | None = None
        self._estimated_lux: int | None = None
        self._light_factor: float | None = None
        self._window: WindowDaylight | None = None
        self._window_start_pending = False
        self._window_options: dict[str, Any] | None = None
        self._weather_attached = False
        self._remove_weather_listener: CALLBACK_TYPE | None = None

        # backup data for use in change_switch_settings "configuration" CONF_USE_DEFAULTS
        self._config_backup = deepcopy(data)
        self._set_changeable_settings(data=data, defaults=None)

        # Set other attributes
        self._icon = ICON_MAIN
        self._state: bool | None = None

        # To count the number of `Context` instances
        self._context_cnt: int = 0

        # Set in self._update_attrs_and_maybe_adapt_lights
        self._settings: dict[str, Any] = {}

        # Set and unset tracker in async_turn_on and async_turn_off
        self.remove_listeners: list[CALLBACK_TYPE] = []
        self.remove_interval: CALLBACK_TYPE = lambda: None
        _LOGGER.debug(
            "%s: Setting up with '%s',"
            " config_entry.data: '%s',"
            " config_entry.options: '%s', converted to '%s'.",
            self._name,
            self.lights,
            config_entry.data,
            config_entry.options,
            data,
        )

    def saved_settings(self) -> dict[str, Any]:
        """Export the saved settings that change_switch_settings can override."""
        settings = deepcopy(
            {key: self._config_backup[key] for key in CHANGEABLE_SETTINGS_VALIDATORS},
        )
        for key, value in settings.items():
            if isinstance(value, timedelta) and not value.microseconds:
                # The setter accepts whole seconds as ints, not floats.
                settings[key] = value // timedelta(seconds=1)
            elif value is not None and key in EXTRA_VALIDATION:
                if (coerce := EXTRA_VALIDATION[key][1]) is not None:
                    settings[key] = coerce(value)
            elif isinstance(value, tuple):
                settings[key] = list(value)
        return settings

    def _set_changeable_settings(
        self,
        data: dict[str, Any],
        defaults: dict[str, Any] | None = None,
    ) -> None:
        # Only pass settings users can change during runtime
        data = validate(
            config_entry=None,
            service_data=data,
            defaults=defaults,
        )

        # backup data for use in change_switch_settings "current" CONF_USE_DEFAULTS
        self._current_settings = data

        self._detect_non_ha_changes = data[CONF_DETECT_NON_HA_CHANGES]
        self._include_config_in_attributes = data[CONF_INCLUDE_CONFIG_IN_ATTRIBUTES]
        self._config: dict[str, Any] = {}
        if self._include_config_in_attributes:
            attrdata = deepcopy(data)
            for k, v in attrdata.items():
                if isinstance(v, datetime.date | datetime.datetime):
                    attrdata[k] = v.isoformat()
                elif isinstance(v, datetime.timedelta):
                    attrdata[k] = v.total_seconds()
            self._config.update(attrdata)

        self.initial_transition = data[CONF_INITIAL_TRANSITION]
        self._sleep_transition = data[CONF_SLEEP_TRANSITION]
        self._only_once = data[CONF_ONLY_ONCE]
        self._prefer_rgb_color = data[CONF_PREFER_RGB_COLOR]
        self._use_xy_for_color_temp = data[CONF_USE_XY_FOR_COLOR_TEMP]
        self._separate_turn_on_commands = data[CONF_SEPARATE_TURN_ON_COMMANDS]
        self._transition: int = data[CONF_TRANSITION]
        self._adapt_delay = data[CONF_ADAPT_DELAY]
        self._send_split_delay = data[CONF_SEND_SPLIT_DELAY]
        self._take_over_control = data[CONF_TAKE_OVER_CONTROL]
        if not data[CONF_TAKE_OVER_CONTROL] and (
            data[CONF_DETECT_NON_HA_CHANGES]
            or data[CONF_ADAPT_ONLY_ON_BARE_TURN_ON]
            or data[CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON]
        ):
            _LOGGER.warning(
                "%s: Config mismatch: `detect_non_ha_changes`, `adapt_only_on_bare_turn_on`, "
                "or `manual_control_on_external_turn_on` set to `true` requires `take_over_control` to be "
                "enabled. Adjusting config and continuing setup with `take_over_control: true`.",
                self._name,
            )
            self._take_over_control = True
        self._take_over_control_mode = TakeOverControlMode(
            data[CONF_TAKE_OVER_CONTROL_MODE],
        )
        self._detect_non_ha_changes = data[CONF_DETECT_NON_HA_CHANGES]
        self._detect_color_mode_changes = data[CONF_DETECT_COLOR_MODE_CHANGES]
        self._adapt_only_on_bare_turn_on = data[CONF_ADAPT_ONLY_ON_BARE_TURN_ON]
        self._manual_control_on_external_turn_on = data[
            CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON
        ]
        self._auto_reset_manual_control_time = data[CONF_AUTORESET_CONTROL]
        self._reset_manual_control_on_sleep_mode_change = data[
            CONF_RESET_MANUAL_CONTROL_ON_SLEEP_MODE_CHANGE
        ]
        self._skip_redundant_commands = data[CONF_SKIP_REDUNDANT_COMMANDS]
        self._intercept = data[CONF_INTERCEPT]
        self._multi_light_intercept = data[CONF_MULTI_LIGHT_INTERCEPT]
        if not data[CONF_INTERCEPT] and data[CONF_MULTI_LIGHT_INTERCEPT]:
            _LOGGER.warning(
                "%s: Config mismatch: `multi_light_intercept` set to `true` requires `intercept`"
                " to be enabled. Adjusting config and continuing setup with"
                " `multi_light_intercept: false`.",
                self._name,
            )
            self._multi_light_intercept = False
        self._expand_light_groups_flag = data[CONF_EXPAND_LIGHT_GROUPS]
        observer = get_astral_observer(self.hass)

        self._configure_weather(data)
        ambient = (
            self._ambient_weights if data[CONF_DAYLIGHT_APPLY_TO_PROFILE] else None
        )
        # Keep the original color path (including rounding) for brightness-only profiles.
        apply_ambient_color = ambient is not None and (
            data[CONF_AMBIENT_BASE_COLOR_TEMP] is not None
            or (
                data[CONF_AMBIENT_COLOR_RANGE] > 0
                and ambient.color_temp != _NEUTRAL_WEIGHTS
            )
        )

        self._sun_light_settings = SunLightSettings(
            name=self._name,
            astral_observer=observer,
            adapt_until_sleep=data[CONF_ADAPT_UNTIL_SLEEP],
            max_brightness=data[CONF_MAX_BRIGHTNESS],
            max_color_temp=data[CONF_MAX_COLOR_TEMP],
            min_brightness=data[CONF_MIN_BRIGHTNESS],
            min_color_temp=data[CONF_MIN_COLOR_TEMP],
            sleep_brightness=data[CONF_SLEEP_BRIGHTNESS],
            sleep_color_temp=data[CONF_SLEEP_COLOR_TEMP],
            sleep_rgb_color=data[CONF_SLEEP_RGB_COLOR],
            sleep_rgb_or_color_temp=data[CONF_SLEEP_RGB_OR_COLOR_TEMP],
            sunrise_offset=data[CONF_SUNRISE_OFFSET],
            sunrise_time=data[CONF_SUNRISE_TIME],
            min_sunrise_time=data[CONF_MIN_SUNRISE_TIME],
            max_sunrise_time=data[CONF_MAX_SUNRISE_TIME],
            sunset_offset=data[CONF_SUNSET_OFFSET],
            sunset_time=data[CONF_SUNSET_TIME],
            min_sunset_time=data[CONF_MIN_SUNSET_TIME],
            max_sunset_time=data[CONF_MAX_SUNSET_TIME],
            brightness_mode=data[CONF_BRIGHTNESS_MODE],
            brightness_mode_time_dark=data[CONF_BRIGHTNESS_MODE_TIME_DARK],
            brightness_mode_time_light=data[CONF_BRIGHTNESS_MODE_TIME_LIGHT],
            color_temp_mode=data[CONF_COLOR_TEMP_MODE],
            color_temp_mode_time_dark=data[CONF_COLOR_TEMP_MODE_TIME_DARK],
            color_temp_mode_time_light=data[CONF_COLOR_TEMP_MODE_TIME_LIGHT],
            timezone=zoneinfo.ZoneInfo(self.hass.config.time_zone),
            daylight_factor=(
                self._daylight_factor
                if self._weather_entity and data[CONF_DAYLIGHT_MODE] == "simple"
                else None
            ),
            daylight_endpoint_factor=(
                self._window_factor
                if self._window is not None and data[CONF_DAYLIGHT_APPLY_TO_PROFILE]
                else None
            ),
            ambient_brightness=(
                self._ambient_brightness if ambient is not None else None
            ),
            ambient_color_temp=(
                self._ambient_color_temp if apply_ambient_color else None
            ),
            daylight_reduction=data[CONF_DAYLIGHT_REDUCTION],
            intensity=self._intensity,
            intensity_floor=data[CONF_INTENSITY_FLOOR],
        )
        _LOGGER.debug(
            "%s: Set switch settings for lights '%s'. now using data: '%s'",
            self._name,
            self.lights,
            data,
        )

    @property
    def name(self) -> str | None:
        """Return the name of the device if any."""
        # The main switch takes the device name "Adaptive Lighting: <name>"
        return None

    @property
    def unique_id(self) -> str:
        """Return the unique ID of entity."""
        return self._name

    @property
    def is_on(self) -> bool | None:
        """Return true if adaptive lighting is on."""
        return self._state

    @property
    def enabled_adaptation_attributes(self) -> LightControlAttributes:
        """Return the axes enabled by this profile's adaptation switches."""
        return (
            LightControlAttributes.BRIGHTNESS
            if self.adapt_brightness_switch.is_on
            else LightControlAttributes.NONE
        ) | (
            LightControlAttributes.COLOR
            if self.adapt_color_switch.is_on
            else LightControlAttributes.NONE
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info, used to group this and adjacent entities in the UI."""
        return DeviceInfo(
            identifiers={
                (DOMAIN, self._name),
            },
            name=f"Adaptive Lighting: {self._name}",
            entry_type=DeviceEntryType.SERVICE,
        )

    def _configure_weather(self, data: dict[str, Any]) -> None:
        """Rebind only for source or model changes, keeping a live filter when tuning."""
        source = data[CONF_WEATHER_ENTITY]
        ambient = None
        virtual = None
        if data[CONF_DAYLIGHT_MODE] == "virtual":
            virtual = VirtualSettings(
                facades=parse_facades(data[CONF_DAYLIGHT_FACADES]),
                reference=data[CONF_AMBIENT_LUX_REFERENCE],
                smoothing=data[CONF_AMBIENT_LUX_SMOOTHING],
                hysteresis=data[CONF_AMBIENT_LUX_HYSTERESIS],
            )
        if data[CONF_DAYLIGHT_MODE] in _AMBIENT_MODES:

            def channel_weights(keys: dict[str, str]) -> AmbientWeights:
                # Keep stored lux settings dormant outside Virtual, including the
                # choice between the legacy and compensated Kelvin rounding paths.
                return AmbientWeights(
                    **{
                        name: data[key]
                        for name, key in keys.items()
                        if name != "lux" or virtual is not None
                    },
                )

            ambient = AmbientProfile(
                virtual=virtual,
                brightness=channel_weights(AMBIENT_WEIGHT_KEYS),
                color_temp=channel_weights(AMBIENT_COLOR_WEIGHT_KEYS),
            )
        options = None
        if source and data[CONF_DAYLIGHT_MODE] == "windows":
            options = {
                key: data[key]
                for key in (
                    CONF_WEATHER_ENTITY,
                    CONF_DAYLIGHT_FACADES,
                    CONF_DAYLIGHT_CALIBRATION,
                    CONF_DAYLIGHT_RESPONSE_UP,
                    CONF_DAYLIGHT_RESPONSE_DOWN,
                    CONF_DAYLIGHT_MIN_FACTOR,
                    CONF_DAYLIGHT_MAX_FACTOR,
                )
            }
            options.update(
                (key, data[key])
                for key, default in _WINDOW_TUNING_DEFAULTS.items()
                if data[key] != default
            )
        if (
            self._weather_entity == source
            and self._window_options == options
            and self._ambient_weights == ambient
        ):
            return
        previous_virtual = (
            self._ambient_weights.virtual if self._ambient_weights else None
        )
        if previous_virtual != virtual or self._weather_entity != source:
            # Changing a channel weight must not discard the room's daylight history.
            self._virtual = VirtualDaylight() if virtual else None
            self._estimated_lux = self._light_factor = None
        self._ambient_weights = ambient
        self._window_options = options
        if options is not None:
            self._window_facades = weighted_facades(
                parse_facades(data[CONF_DAYLIGHT_FACADES]),
                {
                    bearing: data[key]
                    for key, bearing in DAYLIGHT_WINDOW_BEARINGS.items()
                    if data[key] is not None
                },
            )
            self._window_weights = WeatherWeights(
                sun=data[CONF_DAYLIGHT_SUN_WEIGHT],
                cloud=data[CONF_DAYLIGHT_CLOUD_WEIGHT],
                fog=data[CONF_DAYLIGHT_FOG_WEIGHT],
                precipitation=data[CONF_DAYLIGHT_PRECIPITATION_WEIGHT],
                curve=data[CONF_DAYLIGHT_WEATHER_CURVE],
            )
        if (
            self._weather_entity == source
            and self._window is not None
            and options is not None
        ):
            self._sample_window()
            if self._window.filtered is not None:
                # Bounds still apply if the current weather or solar input is unavailable.
                self._window.filtered = self._window_factor()
            return
        self._window = WindowDaylight() if options is not None else None
        self._window_start_pending = False
        self._weather_entity = source
        self._bind_weather()

    def _daylight_factor(self) -> float:
        return self._weather.value(dt_util.utcnow())

    def _ambient_inputs(
        self,
    ) -> tuple[float | None, float | None, bool | None, State | None]:
        """Discard unavailable states and invalid solar coordinates independently."""
        sun = self.hass.states.get("sun.sun")
        solar = (
            sun.attributes
            if sun is not None and sun.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
            else {}
        )
        elevation = finite_number(solar.get("elevation"))
        azimuth = finite_number(solar.get("azimuth"))
        weather = _current_weather(self.hass, self._weather_entity)
        rising = solar.get("rising")
        return (
            elevation if elevation is not None and -90 <= elevation <= 90 else None,
            azimuth if azimuth is not None and 0 <= azimuth <= 360 else None,
            rising if isinstance(rising, bool) else None,
            weather,
        )

    def _sample_virtual(self, settings: VirtualSettings) -> None:
        """Update once per observation or timer tick, never once per light."""
        assert self._virtual is not None
        elevation, azimuth, _, weather = self._ambient_inputs()
        if elevation is None:
            self._estimated_lux = None
            raw = None
        else:
            self._estimated_lux, raw = estimate_daylight(
                elevation,
                azimuth,
                weather.state if weather is not None else "",
                (
                    weather.attributes.get("cloud_coverage")
                    if weather is not None
                    else None
                ),
                facades=settings.facades,
                reference=settings.reference,
            )
        factor = self._virtual.update(
            raw,
            dt_util.utcnow().timestamp(),
            smoothing=settings.smoothing,
            hysteresis=settings.hysteresis,
        )
        self._light_factor = round(factor, 4) if factor is not None else None

    def _ambient_adjustment(
        self,
        weights: AmbientWeights,
        span: int,
        *,
        details: dict[str, float] | None = None,
    ) -> float:
        """Apply one channel's weights to current observations."""
        if not span or weights == _NEUTRAL_WEIGHTS:
            if details is not None:
                details.clear()
            return 0.0
        # Check source availability on every read, even between state changes.
        elevation, azimuth, rising, weather = self._ambient_inputs()
        attributes = weather.attributes if weather is not None else {}
        hour = 0.0
        if weights.morning or weights.midday or weights.evening:
            now = dt_util.now()
            hour = now.hour + now.minute / 60 + now.second / 3600
        observations = (
            elevation,
            azimuth,
            rising,
            weather.state if weather is not None else "",
            finite_number(attributes.get("cloud_coverage")),
            hour,
        )
        uv_index = finite_number(attributes.get("uv_index"))
        curve = self._current_settings[CONF_DAYLIGHT_WEATHER_CURVE]
        if details is None:
            channel = (
                LightControlAttributes.COLOR
                if self._ambient_weights and weights is self._ambient_weights.color_temp
                else LightControlAttributes.BRIGHTNESS
            )
            key = (weights, span, curve, observations, self._light_factor, uv_index)
            cached = self._ambient_cache.get(channel)
            if cached is not None and cached[0] == key:
                return cached[1]

        adjustment = ambient_adjustment(
            *observations,
            weights=weights,
            span=span,
            curve=curve,
            light_factor=self._light_factor,
            details=details,
            uv_index=uv_index,
        )
        if details is None:
            self._ambient_cache[channel] = key, adjustment
        return adjustment

    def _ambient_brightness(self) -> int:
        """Compute the daytime brightness in percent, even during preview."""
        assert self._ambient_weights is not None
        data = self._current_settings
        maximum = data[CONF_MAX_BRIGHTNESS]
        base = data[CONF_AMBIENT_BASE_BRIGHTNESS] or maximum
        adjustment = self._ambient_adjustment(
            self._ambient_weights.brightness,
            data[CONF_AMBIENT_RANGE],
        )
        if not data[CONF_DAYLIGHT_APPLY_TO_PROFILE]:
            return ambient_target(adjustment, base, 1, 100)
        return ambient_target(adjustment, base, data[CONF_MIN_BRIGHTNESS], maximum)

    def _ambient_color_temp(self) -> int:
        """Compute the daytime white point before AL ramps, sleep and intensity."""
        assert self._ambient_weights is not None
        data = self._current_settings
        maximum = data[CONF_MAX_COLOR_TEMP]
        base = data[CONF_AMBIENT_BASE_COLOR_TEMP] or maximum
        adjustment = self._ambient_adjustment(
            self._ambient_weights.color_temp,
            data[CONF_AMBIENT_COLOR_RANGE],
        )
        if not data[CONF_DAYLIGHT_APPLY_TO_PROFILE]:
            return ambient_target(adjustment, base, 1000, 10000)
        return ambient_target(adjustment, base, data[CONF_MIN_COLOR_TEMP], maximum)

    def _window_factor(self) -> float:
        data = self._current_settings
        estimate = self._window.filtered if self._window is not None else None
        return clamp(
            estimate if estimate is not None else data[CONF_DAYLIGHT_FALLBACK_FACTOR],
            data[CONF_DAYLIGHT_MIN_FACTOR],
            data[CONF_DAYLIGHT_MAX_FACTOR],
        )

    @property
    def extra_restore_state_data(self) -> RestoredExtraData | None:
        """Persist the last valid window estimate even while the profile is off."""
        if self._window is None or self._window.filtered is None:
            return None
        return WindowRestoreData(
            {
                "window_settings": self._window_options,
                "raw": self._window.raw,
                "filtered": self._window.filtered,
            },
        )

    def _sample_window(self) -> bool:
        """Advance the filter once per distinct valid observation."""
        model = self._window
        if model is None or self._weather_entity is None:
            return False
        sun = self.hass.states.get("sun.sun")
        weather = _current_weather(self.hass, self._weather_entity)
        if (
            sun is None
            or sun.state in (STATE_UNKNOWN, STATE_UNAVAILABLE)
            or weather is None
        ):
            return False
        try:
            elevation = float(sun.attributes["elevation"])
            azimuth = float(sun.attributes["azimuth"])
        except (KeyError, TypeError, ValueError):
            return False
        if not (-90 <= elevation <= 90 and 0 <= azimuth <= 360):
            return False
        previous = model.raw, model.filtered
        data = self._current_settings
        model.update(
            elevation,
            azimuth,
            weather.state,
            weather.attributes.get("cloud_coverage"),
            facades=self._window_facades,
            weights=self._window_weights,
            calibration=data[CONF_DAYLIGHT_CALIBRATION],
            rise=data[CONF_DAYLIGHT_RESPONSE_UP] / 100,
            fall=data[CONF_DAYLIGHT_RESPONSE_DOWN] / 100,
            minimum=data[CONF_DAYLIGHT_MIN_FACTOR],
            maximum=data[CONF_DAYLIGHT_MAX_FACTOR],
            force=self._window_start_pending,
        )
        self._window_start_pending = False
        return previous != (model.raw, model.filtered)

    @callback
    def _window_start(self, _: HomeAssistant) -> None:
        self._window_start_pending = True
        if self._sample_window():
            self.async_write_ha_state()

    def _bind_weather(self) -> None:
        if self._remove_weather_listener is not None:
            self._remove_weather_listener()
            self._remove_weather_listener = None
        self._weather = WeatherDaylight()
        if not self._weather_attached:
            return
        if self._ambient_weights is not None:
            self._bind_ambient(self._ambient_weights)
            return
        if not self._weather_entity:
            return

        if self._window is not None:
            model = self._window

            @callback
            def window_input_changed(
                _: Event[EventStateChangedData] | None = None,
            ) -> None:
                if (
                    self._window is model
                    and self._weather_attached
                    and self._sample_window()
                ):
                    # Publish the two factors, without triggering a light adaptation.
                    self.async_write_ha_state()

            remove_sun = async_track_state_change_event(
                self.hass,
                "sun.sun",
                window_input_changed,
            )
            remove_weather = async_track_weather(
                self.hass,
                self._weather_entity,
                window_input_changed,
            )

            @callback
            def unbind() -> None:
                remove_sun()
                remove_weather()

            self._remove_weather_listener = unbind
            self._sample_window()
            return

        weather = self._weather

        @callback
        def weather_changed() -> None:
            # Record weather only. Normal AL updates own all light commands.
            state = _current_weather(self.hass, self._weather_entity)
            transmission = (
                sky_transmission(state.state, state.attributes.get("cloud_coverage"))
                if state is not None
                else None
            )
            weather.update(transmission, dt_util.utcnow())

        weather_changed()
        self._remove_weather_listener = async_track_weather(
            self.hass,
            self._weather_entity,
            weather_changed,
        )

    def _ambient_attributes(self) -> dict[str, int | float | None]:
        """Return the profile's daytime targets and optional virtual diagnostics."""
        values: dict[str, int | float | None] = {
            "ambient_brightness_pct": self._ambient_brightness(),
            "ambient_color_temp_kelvin": self._ambient_color_temp(),
        }
        if self._virtual is not None:
            values["ambient_estimated_lux"] = self._estimated_lux
            values["ambient_light_factor"] = self._light_factor
        return values

    def _bind_ambient(self, weights: AmbientProfile) -> None:
        """Publish changes without adapting lights outside the normal AL cycle."""

        @callback
        def refresh(
            _: Event[EventStateChangedData] | datetime.datetime | None = None,
        ) -> None:
            if self._ambient_weights is not weights or not self._weather_attached:
                return
            if weights.virtual is not None:
                self._sample_virtual(weights.virtual)
            current = self.hass.states.get(self.entity_id)
            if current is None or any(
                current.attributes.get(key) != value
                for key, value in self._ambient_attributes().items()
            ):
                self.async_write_ha_state()

        remove = [async_track_state_change_event(self.hass, "sun.sun", refresh)]
        if self._weather_entity:
            remove.append(async_track_weather(self.hass, self._weather_entity, refresh))
        smoothing = 0
        if weights.virtual is not None:
            self._sample_virtual(weights.virtual)
            smoothing = weights.virtual.smoothing
        if weights.uses_clock or smoothing:
            # One shared timer lets a smoothed step settle between observations.
            seconds = min(60, max(1, smoothing // 3)) if smoothing else 60
            remove.append(
                async_track_time_interval(
                    self.hass,
                    refresh,
                    timedelta(seconds=seconds),
                ),
            )

        @callback
        def unbind() -> None:
            for unsubscribe in remove:
                unsubscribe()

        self._remove_weather_listener = unbind

    async def async_added_to_hass(self) -> None:
        """Call when entity about to be added to hass."""
        self._removed = False
        if (
            self._window is not None
            and (stored := await self.async_get_last_extra_data()) is not None
        ):
            previous = stored.as_dict()
            options = previous.get("window_settings")
            live_reload = (
                isinstance(stored, WindowRestoreData)
                and isinstance(options, dict)
                and options.get(CONF_WEATHER_ENTITY) == self._weather_entity
            )
            if live_reload or options == self._window_options:
                self._window.restore(previous.get("raw"), previous.get("filtered"))
                # A late-loaded profile consumes its startup tick on the first good sample.
                self._window_start_pending = self.hass.is_running and not live_reload
                if self._window.filtered is not None:
                    self._window.filtered = self._window_factor()
        if self._window is not None and not self.hass.is_running:
            self.async_on_remove(async_at_start(self.hass, self._window_start))
        self._weather_attached = True
        self._bind_weather()
        self._expand_light_groups()
        entry_id = self._config_entry.entry_id
        if (
            (previous := self.manager.departing_switches.get(entry_id)) is not None
            and previous._take_over_control
            and not self._take_over_control
        ):
            # Keep the pause only where another active profile enables takeover.
            retained = set(self.lights).intersection(previous.lights)
            self.manager.reset(
                *self.manager.unowned_lights(
                    retained,
                    exclude_entry_id=entry_id,
                    owner_filter=lambda owner: owner.is_on is True
                    and owner._take_over_control,
                ),
            )
        if self.hass.is_running:
            await self._setup_listeners()
        else:
            self.async_on_remove(
                async_at_started(self.hass, self._setup_listeners),
            )
        last_state: State | None = await self.async_get_last_state()
        # Read the live dial directly, also when just the switch is recreated.
        entry = self.hass.data[DOMAIN][entry_id]
        if (number := entry.get(INTENSITY_NUMBER)) is not None:
            self._set_intensity(number.native_value)
        is_new_entry = last_state is None  # newly added to HA
        if is_new_entry or last_state.state == STATE_ON:  # type: ignore[union-attr]
            await self.async_turn_on(
                adapt_lights=not self._only_once,
                reset_manual_control=is_new_entry,
            )
        else:
            self._state = False
            assert not self.remove_listeners

    async def async_will_remove_from_hass(self) -> None:
        """Remove the listeners upon removing the component."""
        self._removed = True
        self._weather_attached = False
        self._bind_weather()
        self._remove_listeners()

    def _resolve_lights(self, lights: list[str] | None = None) -> list[str]:
        """Apply this profile's group policy, preserving explicit member targets."""
        if lights is None:
            lights = self._configured_lights
        if self._expand_light_groups_flag:
            return _expand_light_groups(self.hass, lights)
        return sorted(set(lights))

    def _expand_light_groups(self) -> None:
        all_lights = self._resolve_lights()
        removed = set(self.lights) - set(all_lights)
        self.lights = all_lights
        if removed:
            self.manager.remove_unowned_lights(removed)
        self.manager.lights.update(all_lights)
        self.manager.set_auto_reset_manual_control_times(
            all_lights,
            self._auto_reset_manual_control_time,
        )
        if not self._auto_reset_manual_control_time:
            self.manager.cancel_unowned_auto_resets(
                all_lights,
                exclude_entry_id=self._config_entry.entry_id,
            )

    async def _setup_listeners(self, _: HomeAssistant | None = None) -> None:
        _LOGGER.debug("%s: Called '_setup_listeners'", self._name)
        if self._removed or not self.is_on or not self.hass.is_running:
            _LOGGER.debug("%s: Cancelled '_setup_listeners'", self._name)
            return

        assert not self.remove_listeners

        self._update_time_interval_listener()

        remove_sleep = async_track_state_change_event(
            self.hass,
            entity_ids=self.sleep_mode_switch.entity_id,
            action=self._sleep_mode_switch_state_event_action,
        )

        self.remove_listeners.append(remove_sleep)
        self._expand_light_groups()

    def _stagger_offset(self, adaptation_interval: timedelta) -> timedelta:
        """Return a stable relative delay to spread periodic updates.

        Hashing the switch ID gives a best-effort spread without configuration.
        It does not delay the immediate turn-on adaptation or guarantee a minimum
        gap between switches.
        """
        digest = hashlib.sha256(self.unique_id.encode()).digest()
        fraction = int.from_bytes(digest[:8], byteorder="big") / 2**64
        return adaptation_interval * fraction

    def _update_time_interval_listener(self) -> None:
        """Create or recreate the adaptation interval listener.

        Recreation is necessary when the configuration has changed (e.g., `send_split_delay`).
        """
        self._remove_interval_listener()

        # An adaptation takes a little longer than its nominal duration due processing overhead,
        # so we factor this in to avoid overlapping adaptations. Since this is a constant value,
        # it might not cover all cases, but if large enough, it covers most.
        # Ideally, the interval and adaptation are a coupled process where a finished adaptation
        # triggers the next, but that requires a larger architectural change.
        processing_overhead_time = 0.5

        adaptation_interval = (
            self._interval
            + timedelta(milliseconds=self._send_split_delay)
            + timedelta(seconds=processing_overhead_time)
        )

        @callback
        def _start_periodic_listener(_now: datetime.datetime | None = None) -> None:
            self.remove_interval = async_track_time_interval(
                self.hass,
                action=self._async_update_at_interval_action,
                interval=adaptation_interval,
            )

        # Register after the offset. The first periodic tick is at offset +
        # interval, then subsequent ticks keep the configured interval.
        offset = self._stagger_offset(adaptation_interval)
        if offset > timedelta(0):
            self.remove_interval = async_call_later(
                self.hass,
                offset.total_seconds(),
                _start_periodic_listener,
            )
        else:
            _start_periodic_listener()

    def _call_on_remove_callbacks(self) -> None:
        """Call callbacks registered by async_on_remove."""
        # This is called when the integration is removed from HA
        # and in `Entity.add_to_platform_abort`.
        # For some unknown reason (to me) `async_will_remove_from_hass`
        # is not called in `add_to_platform_abort`.
        # See https://github.com/basnijholt/adaptive-lighting/issues/658
        self._remove_listeners()
        try:
            # HACK: this is a private method in `Entity` which can change
            super()._call_on_remove_callbacks()
        except AttributeError:
            _LOGGER.exception(
                "%s: Caught AttributeError in `_call_on_remove_callbacks`",
                self._name,
            )

    def _remove_interval_listener(self) -> None:
        self.remove_interval()
        self.remove_interval = lambda: None

    def _remove_listeners(self) -> None:
        self._remove_interval_listener()

        while self.remove_listeners:
            remove_listener = self.remove_listeners.pop()
            remove_listener()

    @property
    def icon(self) -> str:
        """Icon to use in the frontend, if any."""
        return self._icon

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the attributes of the switch."""
        extra_state_attributes: dict[str, Any] = {"configuration": self._config}
        if self._ambient_weights is not None:
            extra_state_attributes.update(self._ambient_attributes())
        if self._window is not None:
            extra_state_attributes["daylight_factor"] = self._window_factor()
            extra_state_attributes["daylight_raw_factor"] = self._window.raw
        extra_state_attributes["intensity"] = self._intensity
        # The floor actually in use, which `transition_until_sleep` can
        # force to "sleep" regardless of the configured `intensity_floor`.
        extra_state_attributes["intensity_floor"] = (
            "sleep" if self._sun_light_settings.intensity_floor_is_sleep else "minimum"
        )
        if not self.is_on:
            for key in self._settings:
                extra_state_attributes[key] = None
            return extra_state_attributes
        extra_state_attributes["manual_control"] = [
            light for light in self.lights if self.manager.manual_control.get(light)
        ]
        extra_state_attributes["manual_control_brightness"] = [
            light
            for light in self.lights
            if self.manager.manual_control.get(light, LightControlAttributes.NONE)
            & LightControlAttributes.BRIGHTNESS
        ]
        extra_state_attributes["manual_control_color"] = [
            light
            for light in self.lights
            if self.manager.manual_control.get(light, LightControlAttributes.NONE)
            & LightControlAttributes.COLOR
        ]
        extra_state_attributes.update(self._settings)
        timers = self.manager.auto_reset_manual_control_timers
        extra_state_attributes["autoreset_time_remaining"] = {
            light: time
            for light in self.lights
            if (timer := timers.get(light)) and (time := timer.remaining_time()) > 0
        }
        return extra_state_attributes

    def create_context(
        self,
        which: str = "default",
        parent: Context | None = None,
    ) -> Context:
        """Create a context that identifies this Adaptive Lighting instance."""
        context = create_context(self._name, which, self._context_cnt, parent=parent)
        self._context_cnt += 1
        return context

    async def async_turn_on(  # type: ignore[override]
        self,
        adapt_lights: bool = True,
        *,
        reset_manual_control: bool = True,
    ) -> None:
        """Turn on adaptive lighting."""
        _LOGGER.debug(
            "%s: Called 'async_turn_on', current state is '%s'",
            self._name,
            self._state,
        )
        if self.is_on:
            return
        self._state = True
        self.manager.reset(
            *self.lights,
            reset_manual_control=reset_manual_control,
            preserve_manual_baseline=not reset_manual_control,
        )
        await self._setup_listeners()
        if adapt_lights:
            await self._update_attrs_and_maybe_adapt_lights(
                context=self.create_context("turn_on"),
                transition=self.initial_transition,
                force=True,
            )

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Turn off adaptive lighting."""
        if not self.is_on:
            return
        self._state = False
        self._remove_listeners()
        self.manager.reset(*self.lights)

    async def _async_update_at_interval_action(
        self,
        now: Any = None,  # noqa: ARG002
    ) -> None:
        """Update the attributes and maybe adapt the lights."""
        await self._update_attrs_and_maybe_adapt_lights(
            context=self.create_context("interval"),
            transition=self._transition,
            force=False,
        )

    async def prepare_adaptation_data(
        self,
        light: str,
        transition: int | None = None,
        adapt_brightness: bool | None = None,
        adapt_color: bool | None = None,
        prefer_rgb_color: bool | None = None,
        force: bool = False,
        context: Context | None = None,
        already_applied: LightControlAttributes = LightControlAttributes.NONE,
        *,
        caller_axes: LightControlAttributes | None = None,
    ) -> AdaptationData | None:
        """Prepare `AdaptationData` for adapting a light."""
        # Explicit apply overrides are not ordinary adaptation plans.
        observe_skips = caller_axes is not None or (
            adapt_brightness is None and adapt_color is None
        )
        adaptation_attributes = self.manager.get_adaption_control_attributes(
            self,
            light,
        )

        if transition is None:
            transition = self._transition
        if adapt_brightness is None:
            adapt_brightness = (
                LightControlAttributes.BRIGHTNESS in adaptation_attributes
            )
        if adapt_color is None:
            adapt_color = LightControlAttributes.COLOR in adaptation_attributes
        if prefer_rgb_color is None:
            prefer_rgb_color = self._prefer_rgb_color

        if not adapt_color and not adapt_brightness:
            _LOGGER.debug(
                "%s: Skipping adaptation of %s because both adapt_brightness and"
                " adapt_color are False",
                self._name,
                light,
            )
            return None

        # Keep the profile settings independent of individual light capabilities.
        self._settings = self._sun_light_settings.get_settings(
            self.sleep_mode_switch.is_on,
            transition,
        )

        state = self.hass.states.get(light)
        if state is None:
            return None
        features = _supported_features(state)
        service_data = build_adaptation_service_data(
            light,
            transition=transition,
            supports_transition="transition" in features,
            brightness_pct=(
                self._settings["brightness_pct"]
                if "brightness" in features and adapt_brightness
                else None
            ),
            color_target=(
                self._color_adaptation_target(
                    state,
                    features,
                    prefer_rgb_color,
                    transition,
                )
                if adapt_color
                else {}
            ),
        )

        required_attrs = [
            ATTR_RGB_COLOR,
            ATTR_COLOR_TEMP_KELVIN,
            ATTR_XY_COLOR,
            ATTR_BRIGHTNESS,
        ]
        if not any(attr in service_data for attr in required_attrs):
            _LOGGER.debug(
                "%s: Skipping adaptation of %s because no relevant attributes"
                " are set in service_data: %s",
                self._name,
                light,
                service_data,
            )
            return None

        context = context or self.create_context("adapt_lights")

        return prepare_adaptation_data(
            self.hass,
            light,
            context,
            service_data.get(ATTR_TRANSITION, 0),
            self._send_split_delay / 1000.0,
            service_data,
            split=self._separate_turn_on_commands,
            filter_by_state=self._skip_redundant_commands,
            force=force,
            already_applied=already_applied,
            on_satisfied=(
                partial(self.manager.seed_skipped_baseline, self, context, caller_axes)
                if self._skip_redundant_commands and observe_skips
                else None
            ),
        )

    @property
    def _sleep_rgb_active(self) -> bool:
        return (
            self.sleep_mode_switch.is_on
            and self._sun_light_settings.sleep_rgb_or_color_temp == ATTR_RGB_COLOR
        )

    def _prefers_rgb_color(
        self,
        prefer_rgb_color: bool,
        *,
        transition: int | None = None,
    ) -> bool:
        """Check RGB preference using prepared settings or a fresh prediction."""
        if prefer_rgb_color or self._sleep_rgb_active:
            return True
        settings = self._settings
        if transition is not None:
            settings = self._sun_light_settings.get_settings(
                self.sleep_mode_switch.is_on,
                transition,
            )
        return bool(settings["force_rgb_color"])

    def _uses_planckian_xy(self, features: set[str], prefer_rgb_color: bool) -> bool:
        return (
            self._use_xy_for_color_temp
            and "xy" in features
            and "color_temp" not in features
            and not prefer_rgb_color
            and not self._sleep_rgb_active
        )

    def _color_adaptation_target(
        self,
        state: State,
        features: set[str],
        prefer_rgb_color: bool,
        transition: int,
    ) -> ServiceData:
        """Select a native color target from the current adaptation settings."""
        use_rgb = self._prefers_rgb_color(prefer_rgb_color)
        if "color_temp" in features and not (use_rgb and "color" in features):
            _LOGGER.debug(
                "%s: Setting color_temp of light %s",
                self._name,
                state.entity_id,
            )
            return {
                ATTR_COLOR_TEMP_KELVIN: _clamp_color_temp_kelvin(
                    self._settings["color_temp_kelvin"],
                    state,
                ),
            }
        planckian_xy = self._uses_planckian_xy(features, prefer_rgb_color)
        if planckian_xy and not use_rgb:
            _LOGGER.debug(
                "%s: Setting xy_color of light %s",
                self._name,
                state.entity_id,
            )
            return {
                ATTR_XY_COLOR: color_temperature_to_planckian_xy(
                    self._settings["color_temp_kelvin"],
                ),
            }
        if "color" in features:
            _LOGGER.debug(
                "%s: Setting rgb_color of light %s",
                self._name,
                state.entity_id,
            )
            settings = self._settings
            if planckian_xy and settings["force_rgb_color"]:
                # Blending requires RGB, but only native XY recipients use the
                # Planckian white point as the starting color.
                settings = replace(
                    self._sun_light_settings,
                    use_xy_for_color_temp=True,
                ).get_settings(self.sleep_mode_switch.is_on, transition)
            return {ATTR_RGB_COLOR: settings["rgb_color"]}
        return {}

    async def _adapt_light(
        self,
        light: str,
        context: Context,
        transition: int | None = None,
        adapt_brightness: bool | None = None,
        adapt_color: bool | None = None,
        prefer_rgb_color: bool | None = None,
        force: bool = False,
        *,
        caller_axes: LightControlAttributes | None = None,
    ) -> None:
        if (lock := self.manager.turn_off_locks.get(light)) and lock.locked():
            _LOGGER.debug("%s: '%s' is locked", self._name, light)
            return

        data = await self.prepare_adaptation_data(
            light,
            transition,
            adapt_brightness,
            adapt_color,
            prefer_rgb_color,
            force,
            context,
            caller_axes=caller_axes,
        )
        if data is None:
            return  # nothing to adapt

        await self.execute_cancellable_adaptation_calls(data)

    async def _execute_adaptation_calls(self, data: AdaptationData) -> None:
        """Executes a sequence of adaptation service calls for the given service datas."""
        is_interval = is_our_context(data.context, "interval")
        for index in range(data.max_length):
            is_first_call = index == 0

            # Sleep between multiple service calls.
            if not is_first_call or data.initial_sleep:
                await asyncio.sleep(data.sleep_time)

            # Instead of directly iterating the generator in the while-loop, we get
            # the next item here after the sleep to make sure it incorporates state
            # changes which happened during the sleep.
            service_data = await data.next_service_call_data()

            if self._removed or self.hass.is_stopping:
                return

            if not service_data:
                # All service datas processed
                break

            if (
                not data.force
                and not is_on(self.hass, data.entity_id)
                # Proactive adaptations come from `light.turn_on`.
                and not self.manager.is_proactively_adapting(
                    data.context.id,
                    data.entity_id,
                )
            ):
                # Do a last-minute check if the entity is still on.
                _LOGGER.debug(
                    "%s: Skipping adaptation of %s because it is now off",
                    self._name,
                    data.entity_id,
                )
                return

            # A turn-off can arrive during an interval refresh, before there is
            # an adaptation task for the off listener to cancel.
            if is_interval and self.manager.turn_off_in_progress(data.entity_id):
                _LOGGER.debug(
                    "%s: Skipping adaptation of %s because it is still turning off",
                    self._name,
                    data.entity_id,
                )
                return

            # Shutdown and newer turn-ons supersede a pending one-shot apply.
            if not is_first_call and is_our_context(data.context, SERVICE_APPLY):
                turn_on = self.manager.turn_on_event.get(data.entity_id)
                if (
                    self.manager._stopping
                    or turn_on is None
                    or turn_on.context.id != data.context.id
                ):
                    return

            _LOGGER.debug(
                "%s: Scheduling 'light.turn_on' with the following 'service_data': %s"
                " with context.id='%s'",
                self._name,
                service_data,
                data.context.id,
            )
            light = service_data[ATTR_ENTITY_ID]
            started_timer_task = self.manager.record_adaptation_command(
                service_data,
                data.context.id,
                transition_grace=SEND_TRANSITION_GRACE if is_first_call else 0,
            )
            try:
                await self.hass.services.async_call(
                    LIGHT_DOMAIN,
                    SERVICE_TURN_ON,
                    service_data,
                    blocking=False,
                    context=data.context,
                )
            except BaseException:
                if (
                    started_timer_task is not None
                    and (timer := self.manager.transition_timers.get(light)) is not None
                    and timer.task is started_timer_task
                ):
                    self.manager._cancel_transition_timer(light)
                raise

    async def execute_cancellable_adaptation_calls(
        self,
        data: AdaptationData,
    ) -> None:
        """Executes a cancellable sequence of adaptation service calls for the given service datas.

        Wraps the sequence of service calls in a task that can be cancelled from elsewhere, e.g.,
        to cancel an ongoing adaptation when a light is turned off.
        """
        if self._removed:
            return

        # Prevent overlap of multiple adaptation sequences
        self.manager.cancel_ongoing_adaptation_calls(data.entity_id)
        _LOGGER.debug(
            "%s: execute_cancellable_adaptation_calls with data: %s",
            self._name,
            data,
        )
        # Execute adaptation calls within a task
        try:
            task = asyncio.ensure_future(self._execute_adaptation_calls(data))
            if LightControlAttributes.BRIGHTNESS in data.attributes:
                self.manager.adaptation_tasks_brightness[data.entity_id] = task
            if LightControlAttributes.COLOR in data.attributes:
                self.manager.adaptation_tasks_color[data.entity_id] = task
            await task
        except asyncio.CancelledError:
            _LOGGER.debug(
                "%s: Ongoing adaptation of %s cancelled, with AdaptationData: %s",
                self._name,
                data.entity_id,
                data,
            )

    def _set_intensity(self, value: float) -> None:
        self._intensity = value
        self._sun_light_settings = replace(
            self._sun_light_settings,
            intensity=value,
        )

    async def async_set_intensity(self, value: float, *, adapt: bool) -> None:
        """Update the profile, adapting only when the active dial changes."""
        if value == self._intensity:
            return
        self._set_intensity(value)
        if adapt and self.is_on and not self.sleep_mode_switch.is_on:
            await self._update_attrs_and_maybe_adapt_lights(
                context=self.create_context("intensity"),
                transition=self.initial_transition,
                intensity_changed=True,
            )
        else:
            if self.is_on:
                self._settings = self._sun_light_settings.get_settings(
                    self.sleep_mode_switch.is_on,
                    transition=None,
                )
            self.async_write_ha_state()

    def _without_lights_turning_off(
        self,
        lights: list[str],
        context: Context,
    ) -> list[str]:
        """Remove lights that still report 'on' while a 'light.turn_off' is in flight.

        An adaptation must not turn such a light back on, see #1654 and #1759.
        """
        filtered_lights = []
        for light in lights:
            if self.manager.turn_off_in_progress(light):
                _LOGGER.debug(
                    "%s: Light '%s' is still turning off, skip adaptation,"
                    " context.id='%s'",
                    self._name,
                    light,
                    context.id,
                )
            else:
                filtered_lights.append(light)
        return filtered_lights

    async def _update_attrs_and_maybe_adapt_lights(  # noqa: PLR0912
        self,
        *,
        context: Context,
        lights: list[str] | None = None,
        transition: int | None = None,
        force: bool = False,
        intensity_changed: bool = False,
        recovery_is_current: Callable[[], bool] | None = None,
    ) -> None:
        assert context is not None
        _LOGGER.debug(
            "%s: '_update_attrs_and_maybe_adapt_lights' called with context.id='%s'"
            " lights: '%s', transition: '%s', force: '%s'",
            self._name,
            context.id,
            lights,
            transition,
            force,
        )
        assert self.is_on
        self._settings.update(
            self._sun_light_settings.get_settings(
                self.sleep_mode_switch.is_on,
                transition,
            ),
        )
        self.async_write_ha_state()

        if self._only_once and not (force or intensity_changed):
            return

        if lights is None:
            self._expand_light_groups()
            lights = self.lights

        on_lights = [light for light in lights if is_on(self.hass, light)]

        if force or intensity_changed:
            filtered_lights = self._without_lights_turning_off(on_lights, context)
        else:
            filtered_lights: list[str] = []
            for light in self._without_lights_turning_off(on_lights, context):
                # Don't adapt lights that haven't finished prior transitions.
                if self.manager.is_transition_timer_running(light):
                    _LOGGER.debug(
                        "%s: Light '%s' is still transitioning, context.id='%s'",
                        self._name,
                        light,
                        context.id,
                    )
                elif (
                    # This is to prevent lights immediately turning on after
                    # being turned off in 'interval' update, see #726
                    not self._detect_non_ha_changes
                    and is_our_context(context, "interval")
                    and (turn_on := self.manager.turn_on_event.get(light))
                    and (turn_off := self.manager.turn_off_event.get(light))
                    and turn_off.time_fired > turn_on.time_fired
                ):
                    _LOGGER.debug(
                        "%s: Light '%s' was turned just turned off, context.id='%s'",
                        self._name,
                        light,
                        context.id,
                    )
                else:
                    filtered_lights.append(light)

        _LOGGER.debug("%s: filtered_lights: '%s'", self._name, filtered_lights)
        if not filtered_lights:
            return

        tasks: list[asyncio.Task[None]] = []
        for light in filtered_lights:
            # A dial change can supersede our own transition, but its in-flight
            # state is not evidence of a physical override.
            await self.manager.update_manually_controlled_from_untracked_change(
                self,
                light,
                force
                or (
                    intensity_changed
                    and self.manager.is_transition_timer_running(light)
                ),
                context,
                is_current=recovery_is_current,
            )
            if intensity_changed and (
                self._removed
                or not self.is_on
                or self.sleep_mode_switch.is_on
                or self.manager.turn_off_in_progress(light)
            ):
                continue

            # Polling may yield before a cancellable adaptation task exists.
            if recovery_is_current is not None and not recovery_is_current():
                continue

            # Performance optimization: Skip adaptation task if all attributes are
            # manually controlled and the task wouldn't actually do anything.
            if self.manager.get_adaption_control_attributes(self, light).has_none():
                _LOGGER.debug(
                    "%s: '%s' is being manually controlled, skip adaptation, context.id=%s.",
                    self._name,
                    light,
                    context.id,
                )
                continue

            _LOGGER.debug(
                "%s: Calling _adapt_light from _update_attrs_and_maybe_adapt_lights:"
                " '%s' with transition %s and context.id=%s",
                self._name,
                light,
                transition,
                context.id,
            )
            coro = self._adapt_light(light, context, transition, force=force)
            if recovery_is_current is not None:
                turn_off = self.manager.turn_off_event.get(light)
                state = self.hass.states.get(light)
                if turn_off and state and turn_off.time_fired < state.last_changed:
                    self.manager.turn_off_event.pop(light, None)
                # Keep reconnect work (including split delays) in its background task.
                await coro
            else:
                tasks.append(self.hass.async_create_task(coro))
        if tasks:
            await asyncio.gather(*tasks)

    def _recovery_is_current(
        self,
        entity_id: str,
        event: Event[EventStateChangedData],
    ) -> bool:
        """Reject superseded reconnects and current off intent."""
        current = self.hass.states.get(entity_id)
        recovered = event.data["new_state"]
        return (
            not self.manager._stopping
            and self.hass.state is CoreState.running
            and not self._removed
            and self.is_on
            and not self._only_once
            and entity_id in self.lights
            and current is not None
            and current.state == STATE_ON
            and recovered is not None
            and current.last_changed == recovered.last_changed
            and not self.manager.recovery_is_during_turn_off(entity_id)
        )

    async def _recover_light(
        self,
        entity_id: str,
        event: Event[EventStateChangedData],
        lock: asyncio.Lock,
    ) -> None:
        """Resume eligible adaptation without starting a new turn-on cycle."""
        async with lock:
            if self._adapt_delay > 0:
                await asyncio.sleep(self._adapt_delay)
            is_current = partial(self._recovery_is_current, entity_id, event)
            if not is_current():
                return
            await self._update_attrs_and_maybe_adapt_lights(
                context=self.create_context("recovery", parent=event.context),
                lights=[entity_id],
                transition=self.initial_transition,
                recovery_is_current=is_current,
            )

    async def _respond_to_off_to_on_event(
        self,
        entity_id: str,
        event: Event[EventStateChangedData],
        *,
        turn_on_event: Event | None,
    ) -> None:
        assert not self.manager.is_proactively_adapting(event.context.id, entity_id)
        if (
            self._take_over_control
            and (
                not self._detect_non_ha_changes
                or self._manual_control_on_external_turn_on
            )
            and turn_on_event is None
        ):
            # This 'off' → 'on' event does not exactly match the most recently tracked
            # `light.turn_on` context for the entity. Hand control over when either:
            # - `detect_non_ha_changes` is False (we can't reliably track manual changes
            #   to already-on lights anyway), or
            # - `manual_control_on_external_turn_on` is True (the user explicitly wants external
            #   turn-ons left untouched, even while `detect_non_ha_changes` is enabled).
            _LOGGER.debug(
                "%s: Ignoring 'off' → 'on' event for '%s' with context.id='%s'"
                " because it does not match a tracked 'light.turn_on' context and"
                " ('detect_non_ha_changes' is False or 'manual_control_on_external_turn_on' is True)",
                self._name,
                entity_id,
                event.context.id,
            )
            if enabled := self.enabled_adaptation_attributes:
                self.manager.add_manual_control_attributes(entity_id, enabled)
            return

        if (
            self._take_over_control
            and self._adapt_only_on_bare_turn_on
            and turn_on_event is not None
            # adaptive_lighting.apply can turn on light, so check this is not our context
            and (
                not is_our_context(event.context)
                or is_our_context(event.context, "skipped")
            )
        ):
            service_data = turn_on_event.data[ATTR_SERVICE_DATA]
            if manual_attributes := self.manager._mark_manual_control_if_non_bare_turn_on(
                self,
                entity_id,
                service_data,
            ):
                new_state = event.data["new_state"]
                assert new_state is not None
                self.manager.update_manual_control_state(
                    entity_id,
                    new_state,
                    manual_attributes,
                )
                _LOGGER.debug(
                    "Marked attributes from service_data as manually controlled for '%s' "
                    "with context.id='%s'. Continuing to adapt remaining attributes. "
                    "service_data: '%s'",
                    entity_id,
                    event.context.id,
                    service_data,
                )

        if self._adapt_delay > 0:
            await asyncio.sleep(self._adapt_delay)

        # Runtime settings may disable the profile or retire its target while waiting.
        if self._removed or not self.is_on or entity_id not in self.lights:
            return

        await self._update_attrs_and_maybe_adapt_lights(
            context=self.create_context("light_event", parent=event.context),
            lights=[entity_id],
            transition=self.initial_transition,
            force=True,
        )

    async def _sleep_mode_switch_state_event_action(
        self,
        event: Event[EventStateChangedData],
    ) -> None:
        new_state = event.data.get("new_state")
        if new_state is None or new_state.state not in (STATE_ON, STATE_OFF):
            _LOGGER.debug("%s: Ignoring sleep event %s", self._name, event)
            return
        _LOGGER.debug(
            "%s: _sleep_mode_switch_state_event_action, event: '%s'",
            self._name,
            event,
        )
        self.manager.reset(
            *self.lights,
            reset_manual_control=self._reset_manual_control_on_sleep_mode_change,
        )
        await self._update_attrs_and_maybe_adapt_lights(
            context=self.create_context("sleep", parent=event.context),
            transition=self._sleep_transition,
            force=True,
        )

    def fire_manual_control_event(
        self,
        light: str,
        context: Context,
        attributes: LightControlAttributes | None = None,
    ) -> None:
        """Fire an event that 'light' is marked as manual_control."""
        _LOGGER.debug(
            "'adaptive_lighting.manual_control' event fired for %s for light %s",
            self.entity_id,
            light,
        )
        if attributes is None:
            attributes = self.manager.get_manual_control_attributes(light)
        self.hass.bus.async_fire(
            f"{DOMAIN}.manual_control",
            {
                ATTR_ENTITY_ID: light,
                SWITCH_DOMAIN: self.entity_id,
                CONF_MANUAL_CONTROL: attributes,
            },
            context=context,
        )


class SimpleSwitch(SwitchEntity, RestoreEntity):
    """Representation of a Adaptive Lighting switch."""

    _attr_has_entity_name = True

    def __init__(
        self,
        which: str,
        initial_state: bool,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        icon: str,
    ) -> None:
        """Initialize the Adaptive Lighting switch."""
        self.hass = hass
        data = validate(config_entry)
        self._icon = icon
        self._state: bool = initial_state
        self._which = which
        self._config_name = data[CONF_NAME]
        self._unique_id = f"{self._config_name}_{slugify(self._which)}"
        self._attr_translation_key = slugify(which)
        self._name = f"Adaptive Lighting {which}: {self._config_name}"
        self._initial_state = initial_state
        self.before_turn_on: CALLBACK_TYPE | None = None

    @property
    def unique_id(self) -> str:
        """Return the unique ID of entity."""
        return self._unique_id

    @property
    def icon(self) -> str:
        """Icon to use in the frontend, if any."""
        return self._icon

    @property
    def is_on(self) -> bool | None:
        """Return true if adaptive lighting is on."""
        return self._state

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info, used to group this and adjacent entities in the UI."""
        return DeviceInfo(
            identifiers={
                (DOMAIN, self._config_name),
            },
            name=f"Adaptive Lighting: {self._config_name}",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Call when entity about to be added to hass."""
        last_state = await self.async_get_last_state()
        _LOGGER.debug("%s: last state is %s", self._name, last_state)
        if (last_state is None and self._initial_state) or (
            last_state is not None and last_state.state == STATE_ON
        ):
            await self.async_turn_on()
        else:
            await self.async_turn_off()

    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Turn the switch on."""
        _LOGGER.debug("%s: Turning on", self._name)
        if not self._state and self.before_turn_on is not None:
            self.before_turn_on()
        self._state = True

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Turn the switch off."""
        _LOGGER.debug("%s: Turning off", self._name)
        self._state = False


type AdaptiveSwitches = list[AdaptiveSwitch]
type AdaptiveSwitchMap = dict[AdaptiveSwitch, list[str]]


class AdaptiveLightingManager:
    """Track 'light.turn_off' and 'light.turn_on' service calls."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the AdaptiveLightingManager that is shared among all switches."""
        assert hass is not None
        self.hass = hass
        self.lights: set[str] = set()
        self.departing_switches: dict[str, AdaptiveSwitch] = {}

        # Tracks 'light.turn_off' service calls
        self.turn_off_event: dict[str, Event[EventCallServiceData]] = {}
        # Tracks 'light.turn_on' service calls
        self.turn_on_event: dict[str, Event] = {}
        # Tracks 'light.toggle' service calls
        self.toggle_event: dict[str, Event] = {}
        # Tracks 'on' → 'off' state changes
        self.on_to_off_event: dict[str, Event[EventStateChangedData]] = {}
        # Tracks 'off' → 'on' state changes
        self.off_to_on_event: dict[str, Event[EventStateChangedData]] = {}
        # Keep 'asyncio.sleep' tasks that can be cancelled by 'light.turn_on' events
        self.sleep_tasks: dict[str, asyncio.Task[None]] = {}
        # Locks that prevent light adjusting when waiting for a light to 'turn_off'
        self.turn_off_locks: dict[str, asyncio.Lock] = {}
        # Tracks which lights are manually controlled
        self.manual_control: dict[str, LightControlAttributes] = {}
        # Track 'state_changed' events of self.lights resulting from this integration
        self.our_last_state_on_change: dict[str, list[State]] = {}
        # Track last 'service_data' to 'light.turn_on' resulting from this integration
        self.last_service_data: dict[str, dict[str, Any]] = {}
        # Kept only until the light reports a different color or goes offline.
        self.state_before_color_command: dict[str, State] = {}
        # Track reported states that established manual control of each axis
        self.last_manual_control_state: dict[
            str,
            dict[LightControlAttributes, dict[str, Any]],
        ] = {}
        self.pending_manual_control_state: dict[
            str,
            dict[LightControlAttributes, str],
        ] = {}
        # Track ongoing split adaptations to be able to cancel them
        self.adaptation_tasks_brightness: dict[str, asyncio.Task[None]] = {}
        self.adaptation_tasks_color: dict[str, asyncio.Task[None]] = {}

        # Track auto reset of manual_control
        self.auto_reset_manual_control_timers: dict[str, _AsyncSingleShotTimer] = {}
        self.auto_reset_manual_control_times: dict[str, float] = {}

        # Track light transitions
        self.transition_timers: dict[str, _AsyncSingleShotTimer] = {}
        self.pending_transition_context_ids: dict[str, str] = {}

        # Track _execute_cancellable_adaptation_calls tasks
        self.adaptation_tasks: set[asyncio.Task[None]] = set()

        self._recovery_tasks: set[asyncio.Task[None]] = set()
        self._stopping = False

        # Setup listeners and its callbacks to remove them later
        self.listener_removers = [
            self.hass.bus.async_listen(
                EVENT_CALL_SERVICE,
                self.turn_on_off_event_listener,
            ),
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED,
                self.state_changed_event_listener,
            ),
            # HA runs shutdown jobs before firing the stop event.
            self.hass.async_add_shutdown_job(HassJob(self._stop_recovery)),
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._stop_recovery),
        ]

        self._proactively_adapting_contexts: dict[str, set[str]] = {}
        self._context_cnt: int = 0

        try:
            self.listener_removers.append(
                setup_service_call_interceptor(
                    hass,
                    LIGHT_DOMAIN,
                    SERVICE_TURN_ON,
                    self._service_interceptor_turn_on_handler,
                ),
            )

            self.listener_removers.append(
                setup_service_call_interceptor(
                    hass,
                    LIGHT_DOMAIN,
                    SERVICE_TOGGLE,
                    self._service_interceptor_turn_on_handler,
                ),
            )
        except RuntimeError:
            _LOGGER.warning(
                "Failed to set up service call interceptors, "
                "falling back to event-reactive mode",
                exc_info=True,
            )

    def disable(self) -> None:
        """Disable listeners and cancel pending recovery and timers."""
        self._stop_recovery()
        for remove in self.listener_removers:
            remove()
        self.remove_lights(*self.lights, preserve_fades=False)
        for timer in self.auto_reset_manual_control_timers.values():
            timer.cancel()
        self.auto_reset_manual_control_timers.clear()
        for light in tuple(self.transition_timers):
            self._cancel_transition_timer(light)

    @callback
    def _stop_recovery(self, _event: Event[NoEventData] | None = None) -> None:
        if self._stopping:
            return
        self._stopping = True
        for task in self._recovery_tasks:
            task.cancel()

    def set_proactively_adapting(self, context_id: str, entity_id: str) -> None:
        """Track a proactive adaptation for a light and context."""
        self._proactively_adapting_contexts.setdefault(entity_id, set()).add(context_id)

    def is_proactively_adapting(self, context_id: str, entity_id: str) -> bool:
        """Check whether this light is proactively adapting under this context.

        Scoped per entity: one automation run shares a context across calls, and
        a proactive turn-on of one light must not hide manual changes to another.
        """
        is_proactively_adapting_context = context_id in (
            self._proactively_adapting_contexts.get(entity_id, ())
        )

        _LOGGER.debug(
            "is_proactively_adapting_context='%s', context_id='%s', entity_id='%s'",
            is_proactively_adapting_context,
            context_id,
            entity_id,
        )

        return is_proactively_adapting_context

    def clear_proactively_adapting_for_light(self, entity_id: str) -> None:
        """Clear all stale proactive contexts for one light."""
        self._proactively_adapting_contexts.pop(entity_id, None)

    def create_context(
        self,
        which: str = "default",
        parent: Context | None = None,
        *,
        user_id: str | None = None,
    ) -> Context:
        """Create a context that identifies this integration."""
        context = create_context(
            "manager",
            which,
            self._context_cnt,
            parent=parent,
            user_id=user_id,
        )
        self._context_cnt += 1
        return context

    def _separate_entity_ids(
        self,
        entity_ids: list[str],
        data: ServiceData,
    ) -> tuple[AdaptiveSwitchMap, list[str]]:
        # Create a mapping from switch to entity IDs
        # AdaptiveSwitch → entity_ids mapping
        switch_to_eids: AdaptiveSwitchMap = {}
        skipped: list[str] = []
        for entity_id in entity_ids:
            try:
                switch = _switch_with_lights(
                    self.hass,
                    [entity_id],
                    # Do not expand light groups, because HA will make a separate light.turn_on
                    # call where the lights are expanded, and that call will be intercepted.
                    expand_light_groups=False,
                )
            except NoSwitchFoundError:
                # Needs to make the original call but without adaptation
                skipped.append(entity_id)
                _LOGGER.debug(
                    "No switch found for entity_id='%s', skipped='%s'",
                    entity_id,
                    skipped,
                )
            else:
                state = self.hass.states.get(entity_id)
                if (
                    not switch.is_on
                    or not switch._intercept
                    # Unknown lights can still turn on. Skip missing, unavailable,
                    # or already-on lights (including when toggling off).
                    or state is None
                    or state.state in (STATE_ON, STATE_UNAVAILABLE)
                    # Never adapt on light groups when expanding, because HA will make a separate light.turn_on
                    or (switch._expand_light_groups_flag and _is_light_group(state))
                    or (
                        switch._take_over_control
                        and switch._adapt_only_on_bare_turn_on
                        # A device may report the turn-on under a different context.
                        and self._mark_manual_control_if_non_bare_turn_on(
                            switch,
                            entity_id,
                            data[CONF_PARAMS],
                        )
                    )
                    # The shared payload must not overwrite a partially paused axis.
                    or not (enabled := switch.enabled_adaptation_attributes)
                    or self.get_adaption_control_attributes(switch, entity_id)
                    != enabled
                ):
                    _LOGGER.debug(
                        "Skipping interception for entity_id='%s', skipped='%s'"
                        " (switch_on='%s', light_state='%s', manual_control='%s', switch._intercept='%s')",
                        entity_id,
                        skipped,
                        switch.is_on,
                        state.state if state is not None else None,
                        self.manual_control.get(entity_id, False),
                        switch._intercept,
                    )
                    skipped.append(entity_id)
                else:
                    switch_to_eids.setdefault(switch, []).append(entity_id)
        return switch_to_eids, skipped

    def _correct_for_multi_light_intercept(
        self,
        entity_ids: list[str],
        switch_to_eids: AdaptiveSwitchMap,
        skipped: list[str],
    ):
        # Check for `multi_light_intercept: true/false`
        mli = [sw._multi_light_intercept for sw in switch_to_eids]
        more_than_one_switch = len(switch_to_eids) > 1
        single_switch_with_multiple_lights = (
            len(switch_to_eids) == 1 and len(next(iter(switch_to_eids.values()))) > 1
        )
        switch_without_multi_light_intercept = not all(mli)
        if more_than_one_switch and switch_without_multi_light_intercept:
            _LOGGER.warning(
                "Multiple switches (%s) targeted, but not all have"
                " `multi_light_intercept: true`, so skipping intercept"
                " for all lights.",
                switch_to_eids,
            )
            skipped = entity_ids
            switch_to_eids = {}
        elif (
            single_switch_with_multiple_lights and switch_without_multi_light_intercept
        ):
            _LOGGER.warning(
                "Single switch with multiple lights targeted (%s), but"
                " `multi_light_intercept: true` is not set, so skipping intercept"
                " for all lights.",
                switch_to_eids,
            )
            skipped = entity_ids
            switch_to_eids = {}
        return switch_to_eids, skipped

    async def _service_interceptor_turn_on_handler(
        self,
        call: ServiceCall,
        service_data: ServiceData,
    ) -> list[ServiceCallDispatch] | None:
        """Intercept `light.turn_on` and `light.toggle` service calls and adapt them.

        It is possible that the calls are made for multiple lights at once,
        which in turn might be in different switches or no switches at all.
        We create a mapping from switch to entity IDs and keep a list of
        skipped lights. These include lights without an active switch, lights
        that are already on, and lights with unavailable or missing states.

        If there is only one switch and 0 skipped lights, we just intercept the
        call directly.

        Across multiple switches, adapt the first switch in place and call
        `_adapt_light` for the others unless they need the original caller
        parameters. Replay the original service for skipped lights, alongside
        the intercepted call when preserving caller color on another switch.

        If there are only skipped lights, we can use the intercepted call
        directly.
        """
        is_skipped_hash = is_our_context(call.context, "skipped")
        _LOGGER.debug(
            "(0) _service_interceptor_turn_on_handler: call.context.id='%s', is_skipped_hash='%s'",
            call.context.id,
            is_skipped_hash,
        )
        if is_our_context(call.context) and not is_skipped_hash:
            # Don't adapt our own service calls, but do re-adapt calls that
            # were skipped by us
            return None

        if has_effect_attribute(service_data[CONF_PARAMS]):
            return None

        if service_data.get(ATTR_ENTITY_ID) == ENTITY_MATCH_ALL:
            return None  # Let HA select only the entities the caller can control.

        # HA checks permissions in the original handler, after this interceptor.
        # Check the whole target set before adapting or dispatching any subset.
        await async_check_target_permissions(self.hass, call)

        _LOGGER.debug(
            "(1) _service_interceptor_turn_on_handler: call='%s', service_data='%s'",
            call,
            service_data,
        )

        # Because `_service_interceptor_turn_on_single_light_handler` modifies the
        # original service data, we need to make a copy of it to use in the `skipped` call
        service_data_copy = deepcopy(service_data)

        entity_ids = self._get_entity_list(service_data)
        # Note: we do not expand light groups anywhere in this method, instead
        # we skip them and rely on the followup call that HA will make
        # with the expanded entity IDs.

        switch_to_eids, skipped = self._separate_entity_ids(
            entity_ids,
            service_data,
        )

        (
            switch_to_eids,
            skipped,
        ) = self._correct_for_multi_light_intercept(
            entity_ids,
            switch_to_eids,
            skipped,
        )
        original_params = service_data_copy[CONF_PARAMS]
        requested = _requested_control_attributes(self.hass, original_params)
        _LOGGER.debug(
            "(2) _service_interceptor_turn_on_handler: switch_to_eids='%s', skipped='%s'",
            switch_to_eids,
            skipped,
        )

        def modify_service_data(
            service_data: ServiceData,
            entity_ids: list[str],
        ) -> dict[str, Any]:
            """Modify the service data to contain the entity IDs."""
            for target_key in (
                ATTR_ENTITY_ID,
                ATTR_AREA_ID,
                ATTR_DEVICE_ID,
                ATTR_FLOOR_ID,
                ATTR_LABEL_ID,
            ):
                service_data.pop(target_key, None)
            service_data[ATTR_ENTITY_ID] = entity_ids
            return service_data

        # Intercept the call for first switch and call _adapt_light for the rest
        has_intercepted = False  # Can only intercept a turn_on call once
        partitions = None
        replay_in_parallel = False
        for switch, _entity_ids in switch_to_eids.items():
            transition = original_params.get(
                ATTR_TRANSITION,
                switch.initial_transition,
            )
            planckian_xy = switch._use_xy_for_color_temp and any(
                switch._uses_planckian_xy(
                    _supported_features(state),
                    switch._prefer_rgb_color,
                )
                for eid in _entity_ids
                if (state := self.hass.states.get(eid)) is not None
            )
            # Caller color is not an adaptation phase and must not split the transition.
            preserve_color = LightControlAttributes.COLOR in requested and (
                planckian_xy
                or switch._prefers_rgb_color(
                    switch._prefer_rgb_color,
                    transition=transition,
                )
            )
            if not has_intercepted:
                _LOGGER.debug(
                    "(3) _service_interceptor_turn_on_handler: intercepting entity_ids='%s'",
                    _entity_ids,
                )
                partitions = (
                    await self._service_interceptor_turn_on_single_light_handler(
                        entity_ids=_entity_ids,
                        switch=switch,
                        transition=transition,
                        call=call,
                        data=modify_service_data(service_data, _entity_ids),
                        caller_axes=requested,
                        planckian_xy=planckian_xy,
                        preserve_color=preserve_color,
                    )
                )
                has_intercepted = True
                continue

            if preserve_color or requested & ~switch.enabled_adaptation_attributes:
                # Replay profiles that need caller values _adapt_light would drop.
                skipped.extend(_entity_ids)
                replay_in_parallel |= preserve_color
                continue

            for eid in _entity_ids:
                # Must add a new context otherwise _adapt_light will bail out
                context = switch.create_context("intercept", parent=call.context)
                self.clear_proactively_adapting_for_light(eid)
                self.set_proactively_adapting(context.id, eid)
                _LOGGER.debug(
                    "(4) _service_interceptor_turn_on_handler: calling `_adapt_light` with eid='%s', context='%s', transition='%s'",
                    eid,
                    context,
                    transition,
                )
                await switch._adapt_light(
                    light=eid,
                    context=context,
                    transition=transition,
                    caller_axes=requested,
                )

        if skipped:
            if not has_intercepted:
                assert set(skipped) == set(entity_ids)
                return None  # Keep the original call and its targets
            context = self.create_context(
                "skipped",
                parent=call.context,
                user_id=call.context.user_id,
            )
            _LOGGER.debug(
                "(5) _service_interceptor_turn_on_handler: calling `light.%s` with skipped='%s', service_data: '%s', context='%s'",
                call.service,
                skipped,
                service_data_copy,  # This is the original service data
                context.id,
            )
            service_data = {ATTR_ENTITY_ID: skipped, **original_params}
            if ATTR_COLOR_TEMP_KELVIN in service_data:
                # HA may add the old mired key during preprocessing. The schema
                # rejects both color temperature keys together on replay.
                service_data.pop("color_temp", None)
            replay = partial(
                self.hass.services.async_call,
                LIGHT_DOMAIN,
                call.service,
                service_data,
                blocking=True,
                context=context,
            )
            if replay_in_parallel:
                return [*(partitions or []), replay]
            await replay()
        return partitions

    def _intercepted_kelvin_to_rgb(
        self,
        state: State,
        params: ServiceData,
        kelvin: float,
    ) -> tuple[int, int, int]:
        """Mirror HA's Kelvin conversion for lights without native Kelvin support."""
        # HA emulates Kelvin with HS, except on lights with cold/warm LEDs.
        if ColorMode.RGBWW in state.attributes[ATTR_SUPPORTED_COLOR_MODES]:
            # The RGBWW range is not published on lights without COLOR_TEMP.
            entity = self.hass.data[LIGHT_COMPONENT].get_entity(state.entity_id)
            if entity is not None:
                limits = (entity.min_color_temp_kelvin, entity.max_color_temp_kelvin)
                brightness = params.get(ATTR_BRIGHTNESS, entity.brightness or 255)
                # HA applies brightness steps from zero when turning on.
                if (step := params.get(ATTR_BRIGHTNESS_STEP)) is not None:
                    brightness = max(0, step)
                elif (step_pct := params.get(ATTR_BRIGHTNESS_STEP_PCT)) is not None:
                    brightness = round(max(0, step_pct) / 100 * 255)
                rgbww = color_temperature_to_rgbww(kelvin, brightness, *limits)
                return color_rgbww_to_rgb(*rgbww, *limits)
        return color_hs_to_RGB(*color_temperature_to_hs(kelvin))

    def _intercepted_adaptation_target(
        self,
        state: State,
        params: ServiceData,
        axes: LightControlAttributes,
    ) -> ServiceData:
        """Get the supported targets of the shared command after HA's conversion."""
        features = _supported_features(state)
        target: ServiceData = {}
        if (
            LightControlAttributes.BRIGHTNESS in axes
            and "brightness" in features
            and ATTR_BRIGHTNESS in params
        ):
            target[ATTR_BRIGHTNESS] = params[ATTR_BRIGHTNESS]
        adapt_color = LightControlAttributes.COLOR in axes
        if adapt_color and (kelvin := params.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
            if "color_temp" in features:
                target[ATTR_COLOR_TEMP_KELVIN] = kelvin
            elif "color" in features:
                target[ATTR_RGB_COLOR] = self._intercepted_kelvin_to_rgb(
                    state,
                    params,
                    kelvin,
                )
        elif adapt_color and (rgb := params.get(ATTR_RGB_COLOR)) is not None:
            if "color" in features:
                target[ATTR_RGB_COLOR] = rgb
            elif "color_temp" in features:
                target[ATTR_COLOR_TEMP_KELVIN] = color_xy_to_temperature(
                    *color_RGB_to_xy(*rgb),
                )
        elif adapt_color and (xy := params.get(ATTR_XY_COLOR)) is not None:
            if "xy" in features:
                target[ATTR_XY_COLOR] = xy
            elif "color" in features:
                target[ATTR_RGB_COLOR] = color_xy_to_RGB(*xy)
            elif "color_temp" in features:
                target[ATTR_COLOR_TEMP_KELVIN] = color_xy_to_temperature(*xy)
        if target and "transition" in features and ATTR_TRANSITION in params:
            target[ATTR_TRANSITION] = params[ATTR_TRANSITION]
        return target

    async def _record_intercepted_adaptations(
        self,
        data: ServiceData,
        call: ServiceCall,
        axes: LightControlAttributes,
        switch: AdaptiveSwitch,
        transition: int,
        *,
        planckian_xy: bool,
    ) -> list[ServiceCallDispatch] | None:
        """Seed injected targets and prepare dispatches for differing native colors."""
        params = data[CONF_PARAMS]
        excluded = COLOR_ATTRS | {
            ATTR_ENTITY_ID,
            ATTR_PROFILE,
            ATTR_WHITE,
            "color_temp",
            "kelvin",
        }
        non_color_params = {
            key: value for key, value in params.items() if key not in excluded
        }
        # prepare_adaptation_data has refreshed the settings for the shared command.
        partition_native_colors = LightControlAttributes.COLOR in axes and (
            planckian_xy or switch._prefers_rgb_color(switch._prefer_rgb_color)
        )

        shared_targets: list[str] = []
        differing_targets: dict[tuple[str, Any], list[str]] = {}
        differing_context: Context | None = None
        for index, entity_id in enumerate(data[ATTR_ENTITY_ID]):
            state = self.hass.states.get(entity_id)
            assert state is not None
            # The first member already supplied the shared params.
            color = (
                switch._color_adaptation_target(
                    state,
                    _supported_features(state),
                    switch._prefer_rgb_color,
                    transition,
                )
                if partition_native_colors and index
                else {}
            )
            member_params = non_color_params | color if color else params
            target = self._intercepted_adaptation_target(state, member_params, axes)
            if not color and (kelvin := target.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
                clamped = _clamp_color_temp_kelvin(kelvin, state)
                if clamped != kelvin:
                    # Keep the command and baseline equal even if the driver doesn't clamp.
                    color = {ATTR_COLOR_TEMP_KELVIN: clamped}
                    target.update(color)
            context = call.context
            if color:
                attribute, value = next(iter(color.items()))
                shared = params.get(attribute)
                # Configured RGB can be a list; compare and group by tuple value.
                shared = tuple(shared) if isinstance(shared, list) else shared
                value = tuple(value) if isinstance(value, list) else value
            if color and shared != value:
                target[attribute] = value
                differing_targets.setdefault((attribute, value), []).append(entity_id)
                differing_context = differing_context or self.create_context(
                    "intercept",
                    parent=call.context,
                    user_id=call.context.user_id,
                )
                context = differing_context
                self.set_proactively_adapting(context.id, entity_id)
            else:
                shared_targets.append(entity_id)
            if target:
                self.record_adaptation_command(
                    {ATTR_ENTITY_ID: entity_id, **target},
                    context.id,
                    transition_grace=SEND_TRANSITION_GRACE,
                )

        if not differing_targets:
            return None
        data[ATTR_ENTITY_ID] = shared_targets
        if non_color_params.keys() & {ATTR_BRIGHTNESS_STEP, ATTR_BRIGHTNESS_STEP_PCT}:
            # HA resolves steps at dispatch; the replay schema rejects both forms.
            non_color_params.pop(ATTR_BRIGHTNESS, None)
            non_color_params.pop(ATTR_BRIGHTNESS_PCT, None)
        kelvin_clamps_only = ATTR_COLOR_TEMP_KELVIN in params and all(
            attribute == ATTR_COLOR_TEMP_KELVIN for attribute, _ in differing_targets
        )
        await_partitions = partition_native_colors and not kelvin_clamps_only
        partitions: list[ServiceCallDispatch] = [
            partial(
                self.hass.services.async_call,
                LIGHT_DOMAIN,
                call.service,
                {**non_color_params, ATTR_ENTITY_ID: group, attribute: value},
                blocking=await_partitions,
                context=differing_context,
            )
            for (attribute, value), group in differing_targets.items()
        ]
        if await_partitions:
            return partitions
        # Preserve the existing nonblocking replay for Kelvin clamping alone.
        for dispatch in partitions:
            await dispatch()
        return None

    async def _service_interceptor_turn_on_single_light_handler(
        self,
        entity_ids: list[str],
        switch: AdaptiveSwitch,
        transition: int,
        call: ServiceCall,
        data: ServiceData,
        *,
        caller_axes: LightControlAttributes,
        planckian_xy: bool,
        preserve_color: bool,
    ) -> list[ServiceCallDispatch] | None:
        _LOGGER.debug(
            "Intercepted TURN_ON call with data %s (%s)",
            data,
            call.context.id,
        )

        # Reset because turning on the light, this also happens in
        # `state_changed_event_listener`, however, this function is called
        # before that one.
        self.reset(*entity_ids, reset_manual_control=False)
        for eid in entity_ids:
            self.clear_proactively_adapting_for_light(eid)

        # With caller color preserved, any member with a brightness target can
        # supply the shared command. The first member may be an on/off-only light.
        first_service_data = None
        for eid in entity_ids if preserve_color else entity_ids[:1]:
            adaptation_data = await switch.prepare_adaptation_data(
                eid,
                transition,
                adapt_color=False if preserve_color else None,
                context=switch.create_context("adapt_lights", parent=call.context),
                caller_axes=caller_axes,
            )
            if adaptation_data is not None and (
                first_service_data := await adaptation_data.next_service_call_data()
            ):
                break

        # Protect caller color from reactive adaptation even without a brightness target.
        if preserve_color or first_service_data:
            for eid in entity_ids:
                self.set_proactively_adapting(call.context.id, eid)
        if not first_service_data:
            return None
        assert adaptation_data is not None

        # Update/adapt service call data
        first_service_data.pop(ATTR_ENTITY_ID, None)
        params = data[CONF_PARAMS]
        # This is called as a preprocessing step by the schema validation of the original
        # service call and needs to be repeated here to also process the added adaptation data.
        # (A more generic alternative would be re-executing the validation, but that is more
        # complicated and unstable because it requires transformation of the data object back
        # into its original service call structure which cannot be reliably done due to the
        # lack of a bijective mapping.)
        preprocess_turn_on_alternatives(self.hass, first_service_data)
        params.update(first_service_data)

        already_applied = get_light_control_attributes(first_service_data)
        partitions = None
        if track_axes := already_applied & ~caller_axes:
            partitions = await self._record_intercepted_adaptations(
                data,
                call,
                track_axes,
                switch,
                transition,
                planckian_xy=planckian_xy,
            )
        if preserve_color:
            # Brightness is now shared, and the caller supplied color. No follow-up.
            return partitions

        # Schedule additional service calls for the remaining adaptation data.
        # We cannot know here whether there is another call to follow (since the
        # state can change until the next call), so we just schedule it and let
        # it sort out by itself.
        shared_sleep_time = adaptation_data.sleep_time
        for index, entity_id in enumerate(entity_ids):
            if index:
                # Each member needs its own remaining commands and cancellation.
                # Consuming its first iterator item could discard a color command
                # when only the shared brightness command has been applied.
                adaptation_data = await switch.prepare_adaptation_data(
                    entity_id,
                    transition,
                    context=switch.create_context("adapt_lights", parent=call.context),
                    already_applied=already_applied,
                    caller_axes=caller_axes,
                )
                if adaptation_data is None or not adaptation_data.max_length:
                    continue
            self.set_proactively_adapting(adaptation_data.context.id, entity_id)
            # Every follow-up waits for the shared first command, even when a
            # member's capabilities give it a different number of split phases.
            adaptation_data.sleep_time = shared_sleep_time
            adaptation_data.initial_sleep = True

            # Don't await to avoid blocking the service call.
            # Assign to a variable only to await in tests.
            self.adaptation_tasks.add(
                asyncio.create_task(
                    switch.execute_cancellable_adaptation_calls(adaptation_data),
                ),
            )
        # Remove tasks that are done
        if done_tasks := [t for t in self.adaptation_tasks if t.done()]:
            self.adaptation_tasks.difference_update(done_tasks)
        return partitions

    def record_adaptation_command(
        self,
        service_data: ServiceData,
        context_id: str,
        *,
        transition_grace: float,
    ) -> asyncio.Task[None] | None:
        """Store comparison targets and start any transition before dispatch."""
        light = service_data[ATTR_ENTITY_ID]
        state = self.hass.states.get(light)
        attributes = get_light_control_attributes(service_data)
        self.invalidate_manual_control_state(light, attributes)
        baseline = self.last_service_data.get(light, {}).copy()
        if LightControlAttributes.COLOR in attributes:
            if state is not None and state.state == STATE_ON:
                self.state_before_color_command[light] = state
            # Replace the color target but retain brightness for split commands.
            baseline.pop(_SKIPPED_COLOR_MODE, None)
            for key in COLOR_ATTRS:
                baseline.pop(key, None)
        baseline.update(service_data)
        if state is not None and (rgb := service_data.get(ATTR_RGB_COLOR)) is not None:
            baseline[ATTR_RGB_COLOR] = rgb_comparison_target(rgb, state.attributes)
        self.last_service_data[light] = baseline

        # Don't compare the new target with the old state before the first report
        # (#1655). Don't wait for a report on redundant commands, or reuse a
        # transition from an earlier command in the merged baseline.
        if service_data.get(ATTR_TRANSITION) and (
            state is None
            or state.state == STATE_OFF
            or get_light_control_attributes(
                _remove_redundant_attributes(service_data, state),
            ).has_any()
        ):
            return self.start_transition_timer(
                light,
                transition_grace,
                pending_context_id=context_id,
            )
        return None

    def _handle_timer(
        self,
        light: str,
        timers_dict: dict[str, _AsyncSingleShotTimer],
        delay: float | None,
        reset_coroutine: Callable[[], Coroutine[Any, Any, None]],
    ) -> None:
        timer = timers_dict.get(light)
        if timer is not None:
            if delay is None:  # Timer object exists, but should not anymore
                timer.cancel()
                timers_dict.pop(light)
            else:  # Reuse the timer object with the latest delay and callback
                timer.delay = delay
                timer.callback = reset_coroutine
                timer.start()
        elif delay is not None:  # Timer object does not exist, create it
            timer = _AsyncSingleShotTimer(delay, reset_coroutine)
            timers_dict[light] = timer
            timer.start()

    def start_transition_timer(
        self,
        light: str,
        extra_delay: float = 0,
        pending_context_id: str | None = None,
    ) -> asyncio.Task[None] | None:
        """Start the transition timer for a light and return its task.

        The timer lasts the transition of the last adaptation plus `extra_delay`.
        A context ID marks a send-time timer that the light has not confirmed.
        """
        last_service_data = self.last_service_data.get(light)
        if last_service_data is None:
            _LOGGER.debug(
                "No last service data for light %s, not starting timer.",
                light,
            )
            return None

        last_transition = last_service_data.get(ATTR_TRANSITION)
        if not last_transition:
            _LOGGER.debug(
                "No transition in last adapt for light %s, not starting timer.",
                light,
            )
            return None

        _LOGGER.debug(
            "Start transition timer of %s seconds for light %s",
            last_transition + extra_delay,
            light,
        )

        async def reset() -> None:
            if (
                pending_context_id is not None
                and self.pending_transition_context_ids.get(light) == pending_context_id
            ):
                self.pending_transition_context_ids.pop(light, None)
            _LOGGER.debug(
                "Transition finished for light %s",
                light,
            )

        self._handle_timer(
            light,
            self.transition_timers,
            last_transition + extra_delay,
            reset,
        )
        if pending_context_id is not None:
            self.pending_transition_context_ids[light] = pending_context_id
        else:
            self.pending_transition_context_ids.pop(light, None)
        return self.transition_timers[light].task

    def is_transition_timer_running(self, light: str) -> bool:
        """Return whether the light has an active transition timer."""
        timer = self.transition_timers.get(light)
        return timer is not None and timer.is_running()

    def _cancel_transition_timer(self, light: str) -> None:
        self.pending_transition_context_ids.pop(light, None)
        if timer := self.transition_timers.pop(light, None):
            timer.cancel()

    def set_auto_reset_manual_control_times(
        self,
        lights: list[str],
        time: float,
    ) -> None:
        """Set the time after which the lights are automatically reset."""
        if time == 0:
            return
        for light in lights:
            old_time = self.auto_reset_manual_control_times.get(light)
            if (old_time is not None) and (old_time != time):
                _LOGGER.info(
                    "Setting auto_reset_manual_control for '%s' from %s seconds to %s seconds."
                    " This might happen because the light is in multiple switches"
                    " or because of a config change.",
                    light,
                    old_time,
                    time,
                )
            self.auto_reset_manual_control_times[light] = time

    def get_manual_control_attributes(
        self,
        light: str,
    ) -> LightControlAttributes:
        """Get the attributes for a light that are manually controlled."""
        return self.manual_control.get(light, LightControlAttributes.NONE)

    def set_manual_control_attributes(
        self,
        light: str,
        attributes: LightControlAttributes = LightControlAttributes.ALL,
    ) -> None:
        """Mark attributes of a light as manually controlled."""
        _LOGGER.debug(
            "Light %s: Setting manual control attributes to %s (from %s).",
            light,
            attributes,
            self.get_manual_control_attributes(light),
        )
        self.manual_control[light] = attributes
        delay = self.auto_reset_manual_control_times.get(light)

        async def reset() -> None:
            _LOGGER.debug(
                "Auto resetting 'manual_control' status of '%s' because"
                " it was not manually controlled for %s seconds.",
                light,
                delay,
            )
            self.reset(light)
            switches = _switches_with_lights(
                self.hass,
                [light],
                expand_light_groups=False,
            )
            for switch in switches:
                if not switch.is_on:
                    continue
                await switch._update_attrs_and_maybe_adapt_lights(
                    context=switch.create_context("autoreset"),
                    lights=[light],
                    transition=switch.initial_transition,
                    force=True,
                )

        self._handle_timer(light, self.auto_reset_manual_control_timers, delay, reset)
        self._schedule_manual_control_state_update(light)

    def _schedule_manual_control_state_update(self, *lights: str) -> None:
        """Publish shared manual-control state on every affected switch."""
        # State publication must not expand groups or change tracked lights.
        for switch in _loaded_switches(self.hass):
            if set(lights).intersection(switch.lights):
                switch.async_schedule_update_ha_state()

    def add_manual_control_attributes(
        self,
        light: str,
        attributes: LightControlAttributes,
    ) -> None:
        """Add attributes to the manual control status of a light."""
        current = self.get_manual_control_attributes(light)
        _LOGGER.debug(
            "Light %s: Adding manual control attributes %s (current: %s).",
            light,
            attributes,
            current,
        )
        new = current | attributes
        self.set_manual_control_attributes(light, new)

    def invalidate_manual_control_state(
        self,
        light: str,
        attributes: LightControlAttributes,
    ) -> None:
        """Stop comparing adapted attributes with an older physical state."""
        states = self.last_manual_control_state.get(light)
        pending = self.pending_manual_control_state.get(light)
        for attribute in LightControlAttributes:
            if attribute in attributes and states is not None:
                states.pop(attribute, None)
            if attribute in attributes and pending is not None:
                pending.pop(attribute, None)
        if states == {}:
            self.last_manual_control_state.pop(light)
        if pending == {}:
            self.pending_manual_control_state.pop(light)

    def update_manual_control_state(
        self,
        light: str,
        state: State,
        attributes: LightControlAttributes,
    ) -> None:
        """Record the reported state that established manual control of each axis."""
        states = self.last_manual_control_state.setdefault(light, {})
        for attribute in LightControlAttributes:
            if attribute in attributes:
                states[attribute] = dict(state.attributes)

    def mark_manual_control_state_pending(
        self,
        light: str,
        attributes: LightControlAttributes,
        context_id: str,
    ) -> None:
        """Wait for the reported state produced by a tracked service call."""
        pending = self.pending_manual_control_state.setdefault(light, {})
        for attribute in LightControlAttributes:
            if attribute in attributes:
                pending[attribute] = context_id

    def consume_pending_manual_control_state(
        self,
        light: str,
        state: State,
        context_id: str | None = None,
    ) -> None:
        """Record a tracked service's reported state once it is available."""
        pending = self.pending_manual_control_state.get(light)
        if pending is None:
            return
        attributes = LightControlAttributes.NONE
        for attribute, pending_context_id in tuple(pending.items()):
            if context_id is None or context_id == pending_context_id:
                attributes |= attribute
                pending.pop(attribute)
        if not pending:
            self.pending_manual_control_state.pop(light)
        if attributes:
            self.update_manual_control_state(light, state, attributes)

    def get_adaption_control_attributes(
        self,
        switch: AdaptiveSwitch,
        light: str,
    ) -> LightControlAttributes:
        """Get this profile's enabled axes that aren't paused for the light."""
        enabled = switch.enabled_adaptation_attributes
        relevant_manual = self.get_manual_control_attributes(light) & enabled
        if (
            relevant_manual
            and switch._take_over_control_mode == TakeOverControlMode.PAUSE_ALL
        ):
            return LightControlAttributes.NONE
        return enabled & ~relevant_manual

    def seed_skipped_baseline(
        self,
        switch: AdaptiveSwitch,
        context: Context,
        caller_axes: LightControlAttributes | None,
        state: State,
        satisfied: LightControlAttributes,
    ) -> None:
        """Seed missing comparison axes from a report, not an unsent target."""
        light = state.entity_id
        if (
            switch._removed
            or self.hass.is_stopping
            # Keep the proactive safeguard when caller axes are unknown.
            or (caller_axes is None and self.is_proactively_adapting(context.id, light))
            or self.turn_off_in_progress(light)
        ):
            return

        baseline = self.last_service_data.get(light, {ATTR_ENTITY_ID: light})
        missing = (
            satisfied
            & ~(caller_axes or LightControlAttributes.NONE)
            & self.get_adaption_control_attributes(switch, light)
            & ~get_light_control_attributes(baseline)
        )
        keys: set[str] = set()
        if LightControlAttributes.BRIGHTNESS in missing:
            keys.add(ATTR_BRIGHTNESS)
        if LightControlAttributes.COLOR in missing:
            # Keep native XY without synthetic RGB masking mode and XY comparisons.
            if state.attributes.get(ATTR_COLOR_MODE) == ColorMode.XY:
                keys.add(ATTR_XY_COLOR)
            else:
                keys.update(COLOR_ATTRS)
        reported = {
            key: value
            for key in keys
            if (value := state.attributes.get(key)) is not None
        }
        if reported:
            mode = state.attributes.get(ATTR_COLOR_MODE)
            if reported.keys() & COLOR_ATTRS and mode not in (None, ColorMode.UNKNOWN):
                reported[_SKIPPED_COLOR_MODE] = mode
            self.last_service_data[light] = baseline | reported

    def rebase_adaptation_baseline(
        self,
        switch: AdaptiveSwitch,
        axis: LightControlAttributes,
    ) -> None:
        """Use the report at re-enable to ignore changes made while disabled."""
        keys = (
            BRIGHTNESS_ATTRS
            if axis == LightControlAttributes.BRIGHTNESS
            else COLOR_ATTRS
        )
        for light in self.unowned_lights(
            switch.lights,
            exclude_entry_id=switch._config_entry.entry_id,
            owner_filter=lambda owner: owner.is_on is True
            and axis in owner.enabled_adaptation_attributes,
        ):
            state = self.hass.states.get(light)
            if state is not None and state.state != STATE_ON:
                state = None

            if axis in self.get_manual_control_attributes(light):
                self.invalidate_manual_control_state(light, axis)
                if state is not None:
                    self.update_manual_control_state(light, state, axis)

            if (baseline := self.last_service_data.get(light)) is not None:
                if axis == LightControlAttributes.COLOR:
                    baseline.pop(_SKIPPED_COLOR_MODE, None)
                for key in keys:
                    baseline.pop(key, None)
                    if (
                        state is not None
                        and (value := state.attributes.get(key)) is not None
                    ):
                        baseline[key] = value
            if axis == LightControlAttributes.COLOR:
                self.state_before_color_command.pop(light, None)

    def cancel_ongoing_adaptation_calls(
        self,
        light_id: str,
    ) -> None:
        """Cancel ongoing adaptation service calls for a specific light entity."""
        brightness_task = self.adaptation_tasks_brightness.get(light_id)
        color_task = self.adaptation_tasks_color.get(light_id)
        if brightness_task is not None and not brightness_task.done():
            _LOGGER.debug(
                "Cancelled ongoing brightness adaptation calls (%s) for '%s'",
                brightness_task,
                light_id,
            )
            brightness_task.cancel()
        if color_task is not None and not color_task.done():
            _LOGGER.debug(
                "Cancelled ongoing color adaptation calls (%s) for '%s'",
                color_task,
                light_id,
            )
            # color_task might be the same as brightness_task
            color_task.cancel()

    def reset(
        self,
        *lights: str,
        reset_manual_control: bool = True,
        preserve_manual_baseline: bool = False,
    ) -> None:
        """Cancel adaptation work and reset light tracking as requested."""
        for light in lights:
            if light in self.pending_transition_context_ids:
                self._cancel_transition_timer(light)
            if reset_manual_control:
                _LOGGER.debug(
                    "Light %s: Clearing manual control attributes.",
                    light,
                )
                self.manual_control[light] = LightControlAttributes.NONE
                self.last_manual_control_state.pop(light, None)
                self.pending_manual_control_state.pop(light, None)
                if timer := self.auto_reset_manual_control_timers.pop(light, None):
                    timer.cancel()
            self.our_last_state_on_change.pop(light, None)
            # Paused lights may get no new commands after reload. Keep the
            # comparison data so a later physical change can renew their timeout.
            if not (
                preserve_manual_baseline and self.get_manual_control_attributes(light)
            ):
                self.last_service_data.pop(light, None)
                self.state_before_color_command.pop(light, None)
            self.cancel_ongoing_adaptation_calls(light)
        if reset_manual_control:
            self._schedule_manual_control_state_update(*lights)

    def finish_unloading_switch(self, entry_id: str) -> None:
        """Reconcile a departing profile's lights and timers with current owners."""
        if switch := self.departing_switches.pop(entry_id, None):
            self.remove_unowned_lights(switch.lights)

    def unowned_lights(
        self,
        lights: Iterable[str],
        *,
        exclude_entry_id: str | None = None,
        owner_filter: Callable[[AdaptiveSwitch], bool] | None = None,
    ) -> set[str]:
        """Find lights without a matching owner, including owners still reloading."""
        unowned = set(lights)
        for switch in chain(
            _loaded_switches(self.hass),
            self.departing_switches.values(),
        ):
            if switch._config_entry.entry_id == exclude_entry_id or (
                owner_filter is not None and not owner_filter(switch)
            ):
                continue
            unowned.difference_update(
                switch.lights if switch._removed else switch._resolve_lights(),
            )
        return unowned

    def remove_unowned_lights(self, lights: Iterable[str]) -> None:
        """Retire unowned targets and drop timeouts no remaining owner enables."""
        targets = set(lights)
        self.remove_lights(*self.unowned_lights(targets))
        self.cancel_unowned_auto_resets(targets)

    def cancel_unowned_auto_resets(
        self,
        lights: Iterable[str],
        *,
        exclude_entry_id: str | None = None,
    ) -> None:
        """Drop unused auto-reset delays and timers without clearing manual control."""
        times = self.auto_reset_manual_control_times
        timers = self.auto_reset_manual_control_timers
        candidates = {light for light in lights if light in times or light in timers}
        if not candidates:
            return

        canceled_lights = []
        for light in self.unowned_lights(
            candidates,
            exclude_entry_id=exclude_entry_id,
            owner_filter=lambda owner: bool(owner._auto_reset_manual_control_time),
        ):
            times.pop(light, None)
            if timer := timers.pop(light, None):
                timer.cancel()
                canceled_lights.append(light)
        if canceled_lights:
            self._schedule_manual_control_state_update(*canceled_lights)

    def remove_lights(self, *lights: str, preserve_fades: bool = True) -> None:
        """Retire tracking and pending work for targets no profile owns anymore."""
        # Keep active off intent across reload alongside the history used to
        # recognize it during periodic updates and when polling reports off/on.
        unowned_fades = self.turn_off_event.keys() - self.lights.difference(lights)
        for light in unowned_fades.union(lights):
            if preserve_fades and self.recovery_is_during_turn_off(light):
                continue
            self.turn_off_event.pop(light, None)
            self.turn_on_event.pop(light, None)
            self.on_to_off_event.pop(light, None)
        self.reset(*lights)
        for light in lights:
            self.lights.discard(light)
            self.clear_proactively_adapting_for_light(light)
            self._cancel_transition_timer(light)
            if task := self.sleep_tasks.pop(light, None):
                task.cancel()
            for records in (
                self.manual_control,
                self.auto_reset_manual_control_times,
                self.toggle_event,
                self.off_to_on_event,
                self.turn_off_locks,
                self.adaptation_tasks_brightness,
                self.adaptation_tasks_color,
            ):
                records.pop(light, None)

    def _get_entity_list(self, service_data: ServiceData) -> list[str]:
        return sorted(
            entity_id
            for entity_id in target_entities(self.hass, service_data)
            if entity_id.startswith(f"{LIGHT_DOMAIN}.")
        )

    async def turn_on_off_event_listener(
        self,
        event: Event[EventCallServiceData],
    ) -> None:
        """Track 'light.turn_off' and 'light.turn_on' service calls."""
        domain = event.data.get(ATTR_DOMAIN)
        if domain != LIGHT_DOMAIN:
            return

        service = event.data[ATTR_SERVICE]
        service_data = event.data[ATTR_SERVICE_DATA]
        entity_ids = self._get_entity_list(service_data)

        if not any(eid in self.lights for eid in entity_ids):
            return

        def off(eid: str, event: Event[EventCallServiceData]) -> None:
            self.turn_off_event[eid] = event
            self.reset(eid)

        def on(eid: str, event: Event[EventCallServiceData]) -> None:
            task = self.sleep_tasks.get(eid)
            if task is not None:
                task.cancel()
            self.turn_on_event[eid] = event

            # Only check for manual control via this path if the light was already ON.
            # Turning on from OFF is handled separately in _respond_to_off_to_on_event,
            # where adapt_only_on_bare_turn_on can mark lights as manually controlled.
            # Fix for https://github.com/basnijholt/adaptive-lighting/issues/1378
            requested = _requested_control_attributes(
                self.hass,
                event.data[ATTR_SERVICE_DATA],
            )
            enabled_axes = LightControlAttributes.NONE
            if requested:
                switches = _switches_with_lights(
                    self.hass,
                    [eid],
                    expand_light_groups=False,
                )
                if is_on(self.hass, eid):
                    self.update_manually_controlled_from_event(
                        event,
                        eid,
                        switches,
                        requested,
                    )
                for switch in [
                    switch for switch in switches if switch.is_on
                ] or switches:
                    enabled_axes |= switch.enabled_adaptation_attributes

            timer = self.auto_reset_manual_control_timers.get(eid)
            if (
                timer is not None
                and (not requested or requested & enabled_axes)
                and timer.is_running()
                and not is_our_context(event.context)
                and not self.is_proactively_adapting(event.context.id, eid)
                and event.time_fired > timer.start_time  # type: ignore[operator]
            ):
                # Only external turn-ons extend manual control, not our adaptations.
                timer.start()

        if service == SERVICE_TURN_OFF:
            transition = service_data.get(ATTR_TRANSITION)
            _LOGGER.debug(
                "Detected an 'light.turn_off('%s', transition=%s)' event with context.id='%s'",
                entity_ids,
                transition,
                event.context.id,
            )
            for eid in entity_ids:
                off(eid, event)

        elif service == SERVICE_TURN_ON:
            _LOGGER.debug(
                "Detected an 'light.turn_on('%s')' event with context.id='%s'",
                entity_ids,
                event.context.id,
            )
            for eid in entity_ids:
                on(eid, event)

        elif service == SERVICE_TOGGLE:
            _LOGGER.debug(
                "Detected an 'light.toggle('%s')' event with context.id='%s'",
                entity_ids,
                event.context.id,
            )
            for eid in entity_ids:
                state = self.hass.states.get(eid)
                assert state
                self.toggle_event[eid] = event
                if state.state == STATE_ON:  # is turning off
                    off(eid, event)
                elif state.state == STATE_OFF:  # is turning on
                    on(eid, event)

    def _record_our_state_change(self, entity_id: str, new_on: State) -> None:
        # Keep repeated reports, such as intermediate fades or corrected settings.
        last_state = self.our_last_state_on_change.get(entity_id)
        pending_context_id = self.pending_transition_context_ids.get(entity_id)
        if last_state is not None and last_state[0].context.id == new_on.context.id:
            _LOGGER.debug(
                "AdaptiveLightingManager: State change event of '%s' is already"
                " in 'self.our_last_state_on_change' (%s)"
                " adding this state also",
                entity_id,
                new_on.context.id,
            )
            self.our_last_state_on_change[entity_id].append(new_on)
            # Confirm a split step without extending its deadline.
            if pending_context_id == new_on.context.id:
                self.pending_transition_context_ids.pop(entity_id, None)
        else:
            self.our_last_state_on_change[entity_id] = [new_on]
            # An older report must not replace a newer pending timer.
            if pending_context_id in (None, new_on.context.id):
                self.start_transition_timer(entity_id)

    async def state_changed_event_listener(  # noqa: PLR0912
        self,
        event: Event[EventStateChangedData],
    ) -> None:
        """Track 'state_changed' events."""
        entity_id = event.data.get(ATTR_ENTITY_ID, "")
        if entity_id not in self.lights:
            return

        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")

        new_on = (
            new_state if new_state is not None and new_state.state == STATE_ON else None
        )
        new_off = (
            new_state
            if new_state is not None and new_state.state == STATE_OFF
            else None
        )
        old_on = (
            old_state if old_state is not None and old_state.state == STATE_ON else None
        )
        old_off = (
            old_state
            if old_state is not None and old_state.state == STATE_OFF
            else None
        )
        old_unavailable = old_state is not None and old_state.state == STATE_UNAVAILABLE

        before = self.state_before_color_command.get(entity_id)
        if before is not None and (
            new_on is None
            or (
                new_on.last_updated >= before.last_updated
                and not _same_reported_color(before, new_on)
            )
        ):
            self.state_before_color_command.pop(entity_id)
        if new_on:
            _LOGGER.debug(
                "Detected a '%s' 'state_changed' event: '%s' with context.id='%s'",
                entity_id,
                new_on.attributes,
                new_on.context.id,
            )
            if is_our_context(new_on.context):
                self._record_our_state_change(entity_id, new_on)
            elif (
                self.pending_transition_context_ids.get(entity_id) == new_on.context.id
            ):
                # The intercepted command kept the caller's context. Confirm
                # its transition without changing the context history.
                self.start_transition_timer(entity_id)
            elif (states := self.our_last_state_on_change.get(entity_id)) is not None:
                states.append(new_on)
            self.consume_pending_manual_control_state(
                entity_id,
                new_on,
                new_on.context.id,
            )

        if old_on and not new_on:
            # Availability loss invalidates pending commands, not manual state.
            self.cancel_ongoing_adaptation_calls(entity_id)

        if new_off or (
            new_on is None and entity_id in self.pending_transition_context_ids
        ):
            self._cancel_transition_timer(entity_id)

        if old_on and new_off:
            # Tracks 'on' → 'off' state changes
            self.on_to_off_event[entity_id] = event
            self.reset(entity_id)
            _LOGGER.debug(
                "Detected an 'on' → 'off' event for '%s' with context.id='%s'",
                entity_id,
                event.context.id,
            )
        elif old_unavailable and new_on:
            self._schedule_recovery(entity_id, event)
        elif old_off and new_on:
            self.off_to_on_event[entity_id] = event
            _LOGGER.debug(
                "Detected an 'off' → 'on' event for '%s' with context.id='%s'",
                entity_id,
                event.context.id,
            )

            if self.is_proactively_adapting(event.context.id, entity_id):
                _LOGGER.debug(
                    "Skipping responding to 'off' → 'on' event for '%s' with context.id='%s' because"
                    " we are already proactively adapting",
                    entity_id,
                    event.context.id,
                )
                # Note: the reset below already happened in `_service_interceptor_turn_on_handler`
                return

            # An apply's own acknowledgement must not clear its baseline or
            # cancel a pending split command.
            if (
                is_our_context(event.context, SERVICE_APPLY)
                and (turn_on := self.turn_on_event.get(entity_id)) is not None
                and turn_on.context.id == event.context.id
                and old_off.last_changed <= turn_on.time_fired
                and (
                    (turn_off := self.turn_off_event.get(entity_id)) is None
                    or turn_off.time_fired < turn_on.time_fired
                )
            ):
                return

            self.reset(entity_id, reset_manual_control=False)
            lock = self.turn_off_locks.setdefault(entity_id, asyncio.Lock())
            async with lock:
                if await self.just_turned_off(entity_id):
                    # Stop if a rapid 'off' → 'on' → 'off' happens.
                    _LOGGER.debug(
                        "Cancelling adjusting lights for %s",
                        entity_id,
                    )
                    return

            switches = _switches_with_lights(
                self.hass,
                [entity_id],
                expand_light_groups=False,
            )
            active_switches = [switch for switch in switches if switch.is_on]
            if not active_switches:
                return
            # Earlier profiles can issue their own turn-on while handling this event.
            turn_on_event = (
                self.turn_on_event.get(entity_id)
                if self._off_to_on_state_event_is_from_turn_on(entity_id, event)
                else None
            )
            for switch in active_switches:
                await switch._respond_to_off_to_on_event(
                    entity_id,
                    event,
                    turn_on_event=turn_on_event,
                )

    @callback
    def _schedule_recovery(
        self,
        entity_id: str,
        event: Event[EventStateChangedData],
    ) -> None:
        if (
            self._stopping
            or self.hass.state is not CoreState.running
            or self.is_proactively_adapting(event.context.id, entity_id)
        ):
            return

        # Keep profiles sequential for this reconnect, but let each entry own its task.
        lock = asyncio.Lock()
        for switch in _switches_with_lights(
            self.hass,
            [entity_id],
            expand_light_groups=False,
        ):
            if switch._removed or not switch.is_on or switch._only_once:
                continue
            task = switch._config_entry.async_create_background_task(
                self.hass,
                switch._recover_light(entity_id, event, lock),
                f"Adaptive Lighting recovery of {entity_id}",
                eager_start=False,
            )
            self._recovery_tasks.add(task)
            task.add_done_callback(self._recovery_tasks.discard)

    def update_manually_controlled_from_event(
        self,
        event: Event,
        light: str,
        switches: AdaptiveSwitches,
        requested: LightControlAttributes,
    ) -> None:
        """Track the shared axes once, then notify each affected profile."""
        context = event.context
        if self.is_proactively_adapting(context.id, light) or is_our_context(context):
            return

        tracked = LightControlAttributes.NONE
        eligible = []
        for switch in switches:
            # Preserve tracking for a lone profile, including when off.
            if (
                switch._take_over_control
                and (switch.is_on or len(switches) == 1)
                and (relevant := requested & switch.enabled_adaptation_attributes)
            ):
                tracked |= relevant
                eligible.append(switch)
        if not eligible:
            return

        self.mark_manual_control_state_pending(light, tracked, context.id)
        self.add_manual_control_attributes(light, tracked)
        manual = self.get_manual_control_attributes(light)
        for switch in eligible:
            switch.fire_manual_control_event(
                light,
                context,
                manual & switch.enabled_adaptation_attributes,
            )

    async def update_manually_controlled_from_untracked_change(
        self,
        switch: AdaptiveSwitch,
        light: str,
        force: bool,
        context: Context,
        *,
        is_current: Callable[[], bool] | None = None,
    ) -> None:
        """Check if the light has been manually controlled from an untracked change.

        An untracked change is a change that has been made outsideof HA and is
        therefore not visible through events.
        """
        if not switch._take_over_control or not switch._detect_non_ha_changes or force:
            return

        # Note: This call updates the state of the light
        # so it might suddenly be off.
        significantly_changed_attributes = await self.significant_change(
            switch,
            light,
            context,
            is_current=is_current,
        )

        if not significantly_changed_attributes:
            return

        self.add_manual_control_attributes(
            light,
            significantly_changed_attributes,
        )
        switch.fire_manual_control_event(
            light,
            context,
            self.get_manual_control_attributes(light)
            & switch.enabled_adaptation_attributes,
        )

    async def significant_change(
        self,
        switch: AdaptiveSwitch,
        light: str,
        context: Context,  # just for logging
        *,
        is_current: Callable[[], bool] | None = None,
    ) -> LightControlAttributes:
        """Has the light made a significant change since last update.

        This method will detect changes that were made to the light without
        calling 'light.turn_on', so outside of Home Assistant.
        """
        assert switch._detect_non_ha_changes

        if (
            switch.enabled_adaptation_attributes.has_none()
            or light not in self.last_service_data
        ):
            return LightControlAttributes.NONE
        # Update state and check for a manual change not done in HA.
        # Ensure HASS is correctly updating your light's state with
        # light.turn_on calls if any problems arise. This
        # can happen e.g. using zigbee2mqtt with 'report: false' in device settings.
        await async_update_entity(self.hass, light)
        # The refresh can outlive its owner or supersede the reconnect. Check before
        # touching comparison state, manual control, or its reset timer.
        if (
            switch._removed
            or self.hass.is_stopping
            or (is_current is not None and not is_current())
        ):
            return LightControlAttributes.NONE
        enabled = switch.enabled_adaptation_attributes
        last_service_data = self.last_service_data.get(light)
        if enabled.has_none() or last_service_data is None:
            return LightControlAttributes.NONE
        refreshed_state = self.hass.states.get(light)
        if refreshed_state is None or refreshed_state.state != STATE_ON:
            return LightControlAttributes.NONE
        self.consume_pending_manual_control_state(light, refreshed_state)

        manual_control = self.get_manual_control_attributes(light)
        manual_control_states = self.last_manual_control_state.get(light, {})
        changed_attributes = LightControlAttributes.NONE
        for attribute in LightControlAttributes:
            if attribute not in enabled:
                continue
            # A command that never changed the reported color is not a manual
            # adjustment. Leave this axis eligible for the next normal adaptation.
            if (
                attribute == LightControlAttributes.COLOR
                and attribute not in manual_control
            ):
                before = self.state_before_color_command.get(light)
                if before is not None and _same_reported_color(before, refreshed_state):
                    continue
            old_attributes = (
                manual_control_states.get(attribute, last_service_data)
                if attribute in manual_control
                else last_service_data
            )
            changed_attributes |= _attributes_have_changed(
                old_attributes=old_attributes,
                new_attributes=refreshed_state.attributes,
                light=light,
                context=context,
                attributes=attribute,
                detect_color_mode_changes=switch._detect_color_mode_changes,
            )
        if changed_attributes:
            self.update_manual_control_state(
                light,
                refreshed_state,
                changed_attributes,
            )
            _LOGGER.debug(
                "%s: State attributes %s of '%s' changed (%s) wrt 'last_service_data' (%s) (context.id=%s)",
                switch._name,
                changed_attributes,
                light,
                refreshed_state.attributes,
                last_service_data,
                context.id,
            )
        else:
            _LOGGER.debug(
                "%s: State attributes of '%s' did not change (%s) wrt 'last_service_data' (%s) (context.id=%s)",
                switch._name,
                light,
                refreshed_state.attributes,
                last_service_data,
                context.id,
            )
        return changed_attributes

    def _off_to_on_state_event_is_from_turn_on(
        self,
        entity_id: str,
        off_to_on_event: Event[EventStateChangedData],
    ) -> bool:
        # Adaptive Lighting should never turn on lights itself
        if is_our_context(off_to_on_event.context) and not (
            is_our_context(off_to_on_event.context, "service")
            or is_our_context(off_to_on_event.context, SERVICE_APPLY)
            or is_our_context(off_to_on_event.context, "skipped")
        ):
            _LOGGER.warning(
                "Detected an 'off' → 'on' event for '%s' with context.id='%s',"
                " triggered by the adaptive_lighting integration itself,"
                " which *should* not happen. If you see this please submit an issue with"
                " your full logs at https://github.com/basnijholt/adaptive-lighting",
                entity_id,
                off_to_on_event.context.id,
            )
            _LOGGER.debug(
                "Full 'off' → 'on' event for '%s': %s",
                entity_id,
                off_to_on_event,
            )
        turn_on_event: Event | None = self.turn_on_event.get(entity_id)
        id_off_to_on = off_to_on_event.context.id
        return turn_on_event is not None and id_off_to_on == turn_on_event.context.id

    def _member_turn_on_explains_group_turn_on(
        self,
        entity_id: str,
        off_event: Event,
        off_to_on_event: Event[EventStateChangedData],
    ) -> bool:
        """Check if a light group's 'off' → 'on' is caused by a member's 'light.turn_on'.

        When a member of a light group is turned on while the group is off, the
        group turns on as a side effect. Home Assistant may reuse the context of
        an earlier 'light.turn_off' call for the group's state change (entities
        keep their context for a few seconds), which makes the group's turn-on
        look like a polling artifact of the turn-off.
        See https://github.com/basnijholt/adaptive-lighting/issues/1378
        """
        state = self.hass.states.get(entity_id)
        if state is None or not _is_light_group(state):
            return False
        members: list[str] = state.attributes[ATTR_ENTITY_ID]
        for member in members:
            member_turn_on = self.turn_on_event.get(member)
            if (
                member_turn_on is not None
                and off_event.time_fired
                < member_turn_on.time_fired
                <= off_to_on_event.time_fired
            ):
                _LOGGER.debug(
                    "just_turned_off: Light group '%s' turned on because its member"
                    " '%s' was turned on (context.id='%s'), so this is a legitimate"
                    " turn-on, not a polling artifact.",
                    entity_id,
                    member,
                    member_turn_on.context.id,
                )
                return True
        return False

    def _active_turn_off_event(
        self,
        entity_id: str,
    ) -> Event[EventCallServiceData] | None:
        """Return the last 'light.turn_off' if its fade window is still open."""
        turn_off_event = self.turn_off_event.get(entity_id)
        if turn_off_event is None:
            return None
        transition = _turn_off_transition(turn_off_event)
        elapsed = (dt_util.utcnow() - turn_off_event.time_fired).total_seconds()
        if 0 <= elapsed <= max(transition or 0, TURNING_OFF_DELAY):
            return turn_off_event
        return None

    def turn_off_in_progress(self, entity_id: str) -> bool:
        """Check if a 'light.turn_off' was sent but the light still reports 'on'.

        Some lights report 'off' only seconds after the command, so for that
        time the state still shows 'on' from before the 'light.turn_off'.
        """
        turn_off_event = self._active_turn_off_event(entity_id)
        if turn_off_event is None:
            return False

        turn_on_event = self.turn_on_event.get(entity_id)
        if (
            turn_on_event is not None
            and turn_on_event.time_fired >= turn_off_event.time_fired
        ):
            return False

        state = self.hass.states.get(entity_id)
        return (
            state is not None
            and state.state == STATE_ON
            and state.last_changed < turn_off_event.time_fired
        )

    def recovery_is_during_turn_off(self, entity_id: str) -> bool:
        """Respect an active fade even when the light reports a newer 'on' state."""
        turn_off = self._active_turn_off_event(entity_id)
        if turn_off is None:
            return False
        # A member's turn-on cannot authorize a command to its whole group.
        turn_on = self.turn_on_event.get(entity_id)
        return turn_on is None or turn_on.time_fired <= turn_off.time_fired

    def _off_to_on_event_is_during_turn_off(
        self,
        entity_id: str,
        off_to_on_event: Event[EventStateChangedData],
    ) -> bool:
        """Check if a reported turn-on belongs to a recent turn-off window."""
        turn_off_event = self._active_turn_off_event(entity_id)
        if (
            turn_off_event is None
            or off_to_on_event.context.id != turn_off_event.context.id
        ):
            return False

        turn_on_event = self.turn_on_event.get(entity_id)
        if (
            turn_on_event is not None
            and turn_off_event.time_fired
            < turn_on_event.time_fired
            <= off_to_on_event.time_fired
        ):
            return False
        if self._member_turn_on_explains_group_turn_on(
            entity_id,
            turn_off_event,
            off_to_on_event,
        ):
            return False

        _LOGGER.debug(
            "just_turned_off: Fresh 'light.turn_off' for '%s' shares the"
            " 'off' → 'on' context; ignoring the state during its transition window.",
            entity_id,
        )
        return True

    async def just_turned_off(  # noqa: PLR0911, PLR0912
        self,
        entity_id: str,
    ) -> bool:
        """Cancel the adjusting of a light if it has just been turned off.

        Possibly the lights just got a 'turn_off' call, however, the light
        is actually still turning off (e.g., because of a 'transition') and
        HA polls the light before the light is 100% off. This might trigger
        a rapid switch 'off' → 'on' → 'off'. To prevent this component
        from interfering on the 'on' state, we make sure to wait at least
        TURNING_OFF_DELAY (or the 'turn_off' transition time) between a
        'off' → 'on' event and then check whether the light is still 'on' or
        if the brightness is still decreasing. Only if it is the case we
        adjust the lights.
        """
        off_to_on_event = self.off_to_on_event[entity_id]
        on_to_off_event = self.on_to_off_event.get(entity_id)
        if self._off_to_on_event_is_during_turn_off(entity_id, off_to_on_event):
            return True

        if on_to_off_event is None:
            _LOGGER.debug(
                "just_turned_off: No 'on' → 'off' state change has been registered before for '%s'."
                " It's possible that the light was already on when Home Assistant was turned on.",
                entity_id,
            )
            return False

        if off_to_on_event.context.id == on_to_off_event.context.id:
            # Matching context IDs usually mean a polling artifact (HA briefly
            # reports 'on' while the light is still turning off). However, the
            # context is also reused when e.g. one automation turns the light
            # off and later back on, or when an integration writes the state
            # with the entity's cached context. Only treat the state change as
            # a legitimate turn-on if a 'light.turn_on' call for this light (or
            # for a member of this light group) fired between the two state
            # changes.
            turn_on_event = self.turn_on_event.get(entity_id)
            if (
                turn_on_event is not None
                and on_to_off_event.time_fired
                < turn_on_event.time_fired
                <= off_to_on_event.time_fired
            ):
                _LOGGER.debug(
                    "just_turned_off: 'light.turn_on' was called for '%s' between its"
                    " 'on' → 'off' and 'off' → 'on' state changes, so this is a"
                    " legitimate turn-on, not a polling artifact.",
                    entity_id,
                )
                return False
            if self._member_turn_on_explains_group_turn_on(
                entity_id,
                on_to_off_event,
                off_to_on_event,
            ):
                return False
            _LOGGER.debug(
                "just_turned_off: 'on' → 'off' state change has the same context.id as the"
                " 'off' → 'on' state change for '%s'. This is probably a false positive.",
                entity_id,
            )
            return True

        id_on_to_off = on_to_off_event.context.id

        turn_off_event = self.turn_off_event.get(entity_id)
        if turn_off_event is not None:
            transition = _turn_off_transition(turn_off_event)
        else:
            transition = None

        if self._off_to_on_state_event_is_from_turn_on(entity_id, off_to_on_event):
            is_toggle = off_to_on_event == self.toggle_event.get(entity_id)
            from_service = "light.toggle" if is_toggle else "light.turn_on"
            _LOGGER.debug(
                "just_turned_off: State change 'off' → 'on' triggered by '%s'",
                from_service,
            )
            return False

        if (
            turn_off_event is not None
            and id_on_to_off == turn_off_event.context.id
            and transition is not None  # 'turn_off' is called with transition=...
        ):
            # State change 'on' → 'off' and 'light.turn_off(..., transition=...)' come
            # from the same event, so wait at least the 'turn_off' transition time.
            delay = max(transition, TURNING_OFF_DELAY)
        else:
            # State change 'off' → 'on' happened because the light state was set.
            # Possibly because of polling.
            delay = TURNING_OFF_DELAY

        delta_time = (dt_util.utcnow() - on_to_off_event.time_fired).total_seconds()
        if delta_time > delay:
            _LOGGER.debug(
                "just_turned_off: delta_time='%s' > delay='%s'",
                delta_time,
                delay,
            )
            return False

        # Here we could just `return True` but because we want to prevent any updates
        # from happening to this light (through async_track_time_interval or
        # sleep_state) for some time, we wait below until the light
        # is 'off' or the time has passed.

        delay -= delta_time  # delta_time has passed since the 'off' → 'on' event
        _LOGGER.debug(
            "just_turned_off: Waiting with adjusting '%s' for %s",
            entity_id,
            delay,
        )
        total_sleep = 0
        for _ in range(3):
            # It can happen that the actual transition time is longer than the
            # specified time in the 'turn_off' service.
            coro = asyncio.sleep(delay)
            total_sleep += delay
            task = self.sleep_tasks[entity_id] = asyncio.ensure_future(coro)
            try:
                await task
            except asyncio.CancelledError:  # 'light.turn_on' has been called
                _LOGGER.debug(
                    "just_turned_off: Sleep task is cancelled due to 'light.turn_on('%s')' call",
                    entity_id,
                )
                return False

            if not is_on(self.hass, entity_id):
                _LOGGER.debug(
                    "just_turned_off: '%s' is off after %s seconds, cancelling adaptation",
                    entity_id,
                    total_sleep,
                )
                return True
            delay = TURNING_OFF_DELAY  # next time only wait this long

        if transition is not None:
            # Always ignore when there's a 'turn_off' transition.
            # Because it seems like HA cannot detect whether a light is
            # transitioning into 'off'. Maybe needs some discussion/input?
            return True

        # Now we assume that the lights are still on and they were intended
        # to be on.
        _LOGGER.debug(
            "just_turned_off: '%s' is still on after %s seconds, assuming it was intended to be on",
            entity_id,
            total_sleep,
        )
        return False

    def _mark_manual_control_if_non_bare_turn_on(
        self,
        switch: AdaptiveSwitch,
        entity_id: str,
        service_data: ServiceData,
    ) -> LightControlAttributes:
        """Mark requested, enabled axes as manual for a non-bare turn-on."""
        relevant = (
            _requested_control_attributes(self.hass, service_data)
            & switch.enabled_adaptation_attributes
        )
        if relevant:
            self.add_manual_control_attributes(entity_id, relevant)
        return relevant


class _AsyncSingleShotTimer:
    def __init__(self, delay: float, callback: Callable[[], Any | None]) -> None:
        """Initialize the timer."""
        self.delay = delay
        self.callback = callback
        self.task = None
        self.start_time: datetime.datetime | None = None

    async def _run(self) -> None:
        """Run the timer. Don't call this directly, use start() instead."""
        await asyncio.sleep(self.delay)
        if self.callback:
            if inspect.iscoroutinefunction(self.callback):
                await self.callback()
            else:
                self.callback()

    def is_running(self) -> bool:
        """Return whether the timer is running."""
        return self.task is not None and not self.task.done()

    def start(self) -> None:
        """Start the timer."""
        if self.task is not None and not self.task.done():
            self.task.cancel()
        # Set start_time before creating task to avoid race condition
        # where is_running() returns True but start_time is still None
        # See: https://github.com/basnijholt/adaptive-lighting/issues/1272
        self.start_time = dt_util.utcnow()
        self.task = asyncio.create_task(self._run())

    def cancel(self) -> None:
        """Cancel the timer."""
        # Never cancel the task that is currently running our own callback, e.g.
        # when the auto-reset callback calls manager.reset(), which cancels the
        # timer it is running in. That used to silently cancel the rest of the
        # callback (the re-adaptation), see issue #1233.
        try:
            current_task = asyncio.current_task()
        except RuntimeError:  # no running event loop
            current_task = None
        if self.task and self.task is not current_task:
            self.task.cancel()
        self.callback = None

    def remaining_time(self) -> float:
        """Return the remaining time before the timer expires."""
        if self.start_time is not None:
            elapsed_time = (dt_util.utcnow() - self.start_time).total_seconds()
            return max(0, self.delay - elapsed_time)
        return 0
