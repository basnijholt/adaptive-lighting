"""Utility functions for adaptation commands."""

import logging
import math
from collections.abc import AsyncGenerator, Callable, Mapping
from dataclasses import dataclass
from enum import IntFlag, auto
from typing import Any

from homeassistant.components.light import ColorMode
from homeassistant.const import ATTR_ENTITY_ID, STATE_ON
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.util.color import (
    color_hs_to_RGB,
    color_RGB_to_hs,
    color_rgb_to_rgbw,
    color_rgb_to_rgbww,
    color_RGB_to_xy,
    color_xy_to_RGB,
)

from .const import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_BRIGHTNESS_STEP,
    ATTR_BRIGHTNESS_STEP_PCT,
    ATTR_COLOR_MODE,
    ATTR_COLOR_NAME,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_FLASH,
    ATTR_HS_COLOR,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
)

_LOGGER = logging.getLogger(__name__)

COLOR_ATTRS = {  # Should ATTR_PROFILE be in here?
    ATTR_COLOR_NAME,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_XY_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
}


BRIGHTNESS_ATTRS = {
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_BRIGHTNESS_STEP,
    ATTR_BRIGHTNESS_STEP_PCT,
}

# Worst-case rounding error when Home Assistant's 0-255 brightness scale
# round-trips through a device with coarser resolution (e.g., the 0-99 Z-Wave
# Multilevel Switch scale). A light cannot report back a value more precise than
# its own scale, so exact equality would never hold for such targets and
# 'skip_redundant_commands' would keep sending them forever. The tolerance sits
# far below the manual-control-detection threshold (BRIGHTNESS_CHANGE = 25), so
# it cannot mask a genuine user change.
BRIGHTNESS_TOLERANCE = 2

# Comparison metadata distinguishing a report from an issued command.
OBSERVED_FULL_BRIGHTNESS = "_observed_full_brightness"

# Home Assistant converts RGB targets to native XY with color_RGB_to_xy, rounded
# to 3 decimals. The RGB derived from XY can drift by a few units per channel (e.g.,
# (255, 38, 0) -> xy (0.691, 0.307) -> (255, 42, 3)). This tolerance per xy
# coordinate absorbs rounding and device quantization (e.g., 1/65535 for Zigbee
# xy), well below the manual-control-detection threshold (RGB_REDMEAN_CHANGE = 80).
# Allow one ULP at the top of the [0, 1] range for float rounding at the
# inclusive boundary (e.g. 0.693 - 0.691 is slightly greater than 0.002).
XY_COLOR_TOLERANCE = 0.002 + math.ulp(1.0)

# Home Assistant's precedence for sending an rgb_color request.
_RGB_TARGET_MODE_PRECEDENCE = (
    ColorMode.RGB,
    ColorMode.RGBW,
    ColorMode.RGBWW,
    ColorMode.HS,
    ColorMode.XY,
)

ServiceData = dict[str, Any]


def build_adaptation_service_data(
    entity_id: str,
    *,
    transition: float,
    supports_transition: bool,
    brightness_pct: float | None,
    color_target: ServiceData,
) -> ServiceData:
    """Build an unsplit light command; None means no brightness target."""
    service_data: ServiceData = {ATTR_ENTITY_ID: entity_id}
    # Do not send a zero transition (#378).
    if supports_transition and transition > 0:
        service_data[ATTR_TRANSITION] = transition
    if brightness_pct is not None:
        service_data[ATTR_BRIGHTNESS] = round(255 * brightness_pct / 100)
    service_data.update(color_target)
    return service_data


class LightControlAttributes(IntFlag):
    """Attributes of lights that the adaptation engine can control."""

    NONE = 0
    BRIGHTNESS = auto()
    COLOR = auto()

    ALL = BRIGHTNESS | COLOR

    def __str__(self) -> str:
        """Return a string representation of the attributes."""
        if self == LightControlAttributes.NONE:
            return "NONE"

        return "|".join(
            member.name
            for member in type(self)
            if member is not LightControlAttributes.NONE
            and member in self
            and member.name is not None
        )

    def has_any(self) -> bool:
        """Determine whether any attribute is selected."""
        return self != LightControlAttributes.NONE

    def has_none(self) -> bool:
        """Determine whether no attribute is selected."""
        return self == LightControlAttributes.NONE

    def has_all(self) -> bool:
        """Determine whether all attributes are selected."""
        return (self & LightControlAttributes.ALL) == LightControlAttributes.ALL


def _split_service_call_data(service_data: ServiceData) -> list[ServiceData]:
    """Splits the service data by the adapted attributes.

    i.e., into separate data items for brightness and color.
    """
    common_attrs = {ATTR_ENTITY_ID}
    common_data = {k: service_data[k] for k in common_attrs if k in service_data}

    attributes_split_sequence = [BRIGHTNESS_ATTRS, COLOR_ATTRS]
    service_datas: list[dict[str, Any]] = []

    for attributes in attributes_split_sequence:
        split_data = {
            attribute: service_data[attribute]
            for attribute in attributes
            if service_data.get(attribute)
        }
        if split_data:
            service_datas.append(common_data | split_data)

    # Distribute the transition duration across all service calls
    if service_datas and (transition := service_data.get(ATTR_TRANSITION)) is not None:
        transition /= len(service_datas)

        for _service_data in service_datas:
            _service_data[ATTR_TRANSITION] = transition

    return service_datas


def _is_valid_rgb_color(color: Any) -> bool:
    """Check for an RGB triplet with valid channel values."""
    return (
        isinstance(color, (list, tuple))
        and len(color) == 3
        and all(isinstance(channel, int) and 0 <= channel <= 255 for channel in color)
    )


def _rgb_target_mode(attributes: Mapping[str, Any]) -> ColorMode | None:
    supported_modes = attributes.get(ATTR_SUPPORTED_COLOR_MODES)
    if isinstance(supported_modes, (list, tuple, set, frozenset)):
        return next(
            (mode for mode in _RGB_TARGET_MODE_PRECEDENCE if mode in supported_modes),
            None,
        )
    return None


def rgb_comparison_target(
    rgb: tuple[int, int, int] | list[int],
    attributes: Mapping[str, Any],
) -> tuple[int, int, int] | list[int]:
    """Match HA's synthesized RGB when the target mode drops RGB intensity."""
    mode = _rgb_target_mode(attributes)
    if mode == ColorMode.HS:
        return color_hs_to_RGB(*color_RGB_to_hs(*rgb))
    if mode == ColorMode.XY:
        return color_xy_to_RGB(*color_RGB_to_xy(*rgb))
    return rgb


def _is_rgb_white_color_satisfied(
    value: Any,
    attributes: dict[str, Any],
    color_mode: ColorMode,
    rgb_matches: bool,
) -> bool:
    """Compare the native emitters when Home Assistant exposes the conversion data."""
    target: tuple[int, ...]
    if color_mode == ColorMode.RGBW:
        target = color_rgb_to_rgbw(*value)
        current = attributes.get(ATTR_RGBW_COLOR)
    else:
        # HA only publishes Kelvin limits when the light also supports color temperature.
        if (
            ATTR_MIN_COLOR_TEMP_KELVIN not in attributes
            and ATTR_MAX_COLOR_TEMP_KELVIN not in attributes
        ):
            return rgb_matches
        min_kelvin = attributes.get(ATTR_MIN_COLOR_TEMP_KELVIN)
        max_kelvin = attributes.get(ATTR_MAX_COLOR_TEMP_KELVIN)
        # Home Assistant floors the conversion to whole mireds; require nonzero bounds.
        if not (
            type(min_kelvin) is int
            and type(max_kelvin) is int
            and 0 < min_kelvin <= max_kelvin <= 1_000_000
        ):
            return False
        target = color_rgb_to_rgbww(*value, min_kelvin, max_kelvin)
        current = attributes.get(ATTR_RGBWW_COLOR)
    return (
        isinstance(current, (list, tuple))
        and tuple(current) == target
        and all(type(channel) is int for channel in current)
    )


def _is_rgb_color_satisfied(value: Any, attributes: dict[str, Any]) -> bool:
    """Whether the light's reported color already matches an RGB target."""
    active_mode = attributes.get(ATTR_COLOR_MODE)
    # Matching synthesized RGB can hide a switch out of color temperature mode.
    if active_mode == ColorMode.COLOR_TEMP or not _is_valid_rgb_color(value):
        return False

    # Config entries may store colors as lists, while the state uses tuples.
    current = attributes.get(ATTR_RGB_COLOR)
    current_rgb = tuple(current) if _is_valid_rgb_color(current) else None
    rgb_matches = tuple(value) == current_rgb

    target_mode = _rgb_target_mode(attributes) or active_mode
    if target_mode in (ColorMode.RGBW, ColorMode.RGBWW):
        # Keep mode switches to native white channels the light isn't reporting.
        return (
            active_mode is None or target_mode == active_mode
        ) and _is_rgb_white_color_satisfied(value, attributes, target_mode, rgb_matches)

    if target_mode == ColorMode.HS:
        current_hs = attributes.get(ATTR_HS_COLOR)
        return rgb_matches or (
            isinstance(current_hs, (list, tuple))
            and tuple(current_hs) == color_RGB_to_hs(*value)
        )
    if rgb_matches or current_rgb is None or target_mode not in (ColorMode.XY, None):
        return rgb_matches

    # Prefer reported XY coordinates over ones derived from RGB.
    current_xy = attributes.get(ATTR_XY_COLOR)
    if current_xy is None:
        current_xy = color_RGB_to_xy(*current_rgb)
    elif not isinstance(current_xy, (list, tuple)) or len(current_xy) != 2:
        return False
    target_xy = color_RGB_to_xy(*value)
    return all(
        isinstance(reported, (int, float))
        and 0 <= reported <= 1
        and abs(target - reported) <= XY_COLOR_TOLERANCE
        for target, reported in zip(target_xy, current_xy, strict=True)
    )


def _is_xy_color_satisfied(value: Any, attributes: Mapping[str, Any]) -> bool:
    """Compare native XY without accepting synthesized XY in Kelvin mode."""
    if attributes.get(ATTR_COLOR_MODE) == ColorMode.COLOR_TEMP:
        return False
    current = attributes.get(ATTR_XY_COLOR)
    for xy in (value, current):
        if not (
            isinstance(xy, (list, tuple))
            and len(xy) == 2
            and all(
                isinstance(coord, (int, float))
                and not isinstance(coord, bool)
                and 0 <= coord <= 1
                for coord in xy
            )
        ):
            return False
    return all(
        abs(target - reported) <= XY_COLOR_TOLERANCE
        for target, reported in zip(value, current, strict=True)
    )


def _is_attribute_satisfied(key: str, value: Any, attributes: dict[str, Any]) -> bool:
    """Whether the light's current state already satisfies this target value."""
    if key == ATTR_RGB_COLOR:
        return _is_rgb_color_satisfied(value, attributes)
    if key == ATTR_XY_COLOR:
        return _is_xy_color_satisfied(value, attributes)
    current = attributes.get(key)
    if not isinstance(current, (int, float)) or not isinstance(value, (int, float)):
        return key in attributes and value == current
    if key == ATTR_BRIGHTNESS:
        return abs(value - current) <= BRIGHTNESS_TOLERANCE
    if key == ATTR_COLOR_TEMP_KELVIN and value > 0 and current > 0:
        # Compare in mired space: most integrations quantize color temperature
        # to whole mireds, and the kelvin error of that quantization grows
        # quadratically with kelvin (~21 K at 6500 K, ~50 K at 10000 K), so no
        # fixed kelvin tolerance fits the whole range. The tolerance of one
        # mired absorbs the difference between conversion schemes: HA core's
        # helpers floor (e.g. 5500 K -> 181 mired -> 5524 K) while some
        # integrations round (5500 K -> 182 mired -> 5495 K), and no exact
        # equality converges for both. One mired is far below the ~5.5 mired
        # just-noticeable difference for color temperature.
        return abs(round(1_000_000 / value) - round(1_000_000 / current)) <= 1
    return value == current


def _remove_redundant_attributes(
    service_data: ServiceData,
    state: State,
    *,
    previous: ServiceData | None = None,
) -> ServiceData:
    """Filter service data by removing attributes already satisfied by the state.

    Removes all attributes from service call data whose values are already present
    in the target entity's state. Quantized attributes (brightness, color temp, XY)
    are compared with a small tolerance: a light whose resolution is coarser than Home
    Assistant's cannot report back the exact value it was given, so exact equality
    would never hold and the attribute would never be filtered. RGB targets use
    exact channel matches when RGB is supported, with native color comparisons
    where needed for other modes.
    """
    attributes: dict[str, Any] = dict(state.attributes)
    # Compare exactly at full brightness until that target has been requested.
    first_full_brightness = (
        previous is not None
        and (
            previous.get(ATTR_BRIGHTNESS) != 255 or OBSERVED_FULL_BRIGHTNESS in previous
        )
        and service_data.get(ATTR_BRIGHTNESS) == 255
        and attributes.get(ATTR_BRIGHTNESS) != 255
    )
    return {
        k: v
        for k, v in service_data.items()
        if (first_full_brightness and k == ATTR_BRIGHTNESS)
        or not _is_attribute_satisfied(k, v, attributes)
    }


def _has_relevant_service_data_attributes(service_data: ServiceData) -> bool:
    """Determines whether the service data justifies an adaptation service call.

    A service call is not justified for data which does not contain any entries that
    change relevant attributes of an adapting entity, e.g., brightness or color.
    """
    common_attrs = {ATTR_ENTITY_ID, ATTR_TRANSITION}

    return any(attr not in common_attrs for attr in service_data)


async def _create_service_call_data_iterator(
    hass: HomeAssistant,
    service_datas: list[ServiceData],
    filter_by_state: bool,
    *,
    previous: ServiceData | None = None,
    on_satisfied: Callable[[State, LightControlAttributes], None] | None = None,
) -> AsyncGenerator[ServiceData]:
    """Enumerates and filters a list of service datas on the fly.

    If filtering is enabled, every service data is filtered by the current state of
    the related entity and only returned if it contains relevant data that justifies
    a service call.
    The main advantage of this generator over a list is that it applies the filter
    at the time when the service data is read instead of up front. This gives greater
    flexibility because entity states can change while the items are iterated.
    Report satisfied ON axes separately, even if no service call remains.
    """
    for service_data in service_datas:
        if filter_by_state and (entity_id := service_data.get(ATTR_ENTITY_ID)):
            current_entity_state = hass.states.get(entity_id)

            # Filter data to remove attributes that equal the current state
            if current_entity_state is not None:
                filtered = _remove_redundant_attributes(
                    service_data,
                    current_entity_state,
                    previous=previous,
                )
                if on_satisfied is not None and current_entity_state.state == STATE_ON:
                    skipped = service_data.keys() - filtered.keys()
                    satisfied = LightControlAttributes.NONE
                    if ATTR_BRIGHTNESS in skipped:
                        satisfied |= LightControlAttributes.BRIGHTNESS
                    if skipped & COLOR_ATTRS:
                        satisfied |= LightControlAttributes.COLOR
                    if satisfied:
                        on_satisfied(current_entity_state, satisfied)
                service_data = filtered  # noqa: PLW2901

            # Emit service data if it still contains relevant attributes (else try next)
            if _has_relevant_service_data_attributes(service_data):
                yield service_data
        else:
            yield service_data


@dataclass
class AdaptationData:
    """Holds all data required to execute an adaptation."""

    entity_id: str
    context: Context
    sleep_time: float
    service_call_datas: AsyncGenerator[ServiceData]
    force: bool
    max_length: int
    attributes: LightControlAttributes
    initial_sleep: bool = False

    async def next_service_call_data(self) -> ServiceData | None:
        """Return data for the next service call, or none if no more data exists."""
        return await anext(self.service_call_datas, None)

    def __str__(self) -> str:
        """Return a string representation of the data."""
        return (
            f"{self.__class__.__name__}("
            f"entity_id={self.entity_id}, "
            f"context_id={self.context.id}, "
            f"sleep_time={self.sleep_time}, "
            f"force={self.force}, "
            f"max_length={self.max_length}, "
            f"attributes={self.attributes}, "
            f"initial_sleep={self.initial_sleep}"
            ")"
        )


class NoColorOrBrightnessInServiceDataError(Exception):
    """Exception raised when no color or brightness attributes are found in service data."""


def _identify_light_control_attributes(
    service_data: ServiceData,
) -> LightControlAttributes:
    """Extract the 'which' attribute from the service data."""
    has_brightness = ATTR_BRIGHTNESS in service_data
    has_color = any(attr in service_data for attr in COLOR_ATTRS)

    parameters = LightControlAttributes.NONE

    if has_brightness:
        parameters |= LightControlAttributes.BRIGHTNESS
    if has_color:
        parameters |= LightControlAttributes.COLOR

    if parameters == LightControlAttributes.NONE:
        msg = f"Invalid service_data, no brightness or color attributes found: {service_data=}"
        raise NoColorOrBrightnessInServiceDataError(msg)

    return parameters


def prepare_adaptation_data(
    hass: HomeAssistant,
    entity_id: str,
    context: Context,
    transition: float | None,
    split_delay: float,
    service_data: ServiceData,
    split: bool,
    filter_by_state: bool,
    force: bool,
    already_applied: LightControlAttributes = LightControlAttributes.NONE,
    *,
    previous: ServiceData | None = None,
    on_satisfied: Callable[[State, LightControlAttributes], None] | None = None,
) -> AdaptationData:
    """Prepares a data object carrying all data required to execute an adaptation."""
    _LOGGER.debug(
        "Preparing adaptation data for %s with service data %s",
        entity_id,
        service_data,
    )
    service_datas = _split_service_call_data(service_data) if split else [service_data]

    service_datas_length = len(service_datas)

    if transition is not None:
        transition_duration_per_data = transition / max(1, service_datas_length)
        sleep_time = transition_duration_per_data + split_delay
    else:
        sleep_time = split_delay

    # Keep the original split timing, but omit attributes carried by an
    # intercepted turn-on shared with other lights. Do this before state
    # filtering: members can have different brightness/color already satisfied.
    applied_attrs = (
        BRIGHTNESS_ATTRS
        if LightControlAttributes.BRIGHTNESS in already_applied
        else set()
    ) | (COLOR_ATTRS if LightControlAttributes.COLOR in already_applied else set())
    if applied_attrs:
        service_datas = [
            {key: value for key, value in data.items() if key not in applied_attrs}
            for data in service_datas
        ]
        service_datas = [
            data
            for data in service_datas
            if _has_relevant_service_data_attributes(data)
        ]

    service_data_iterator = _create_service_call_data_iterator(
        hass,
        service_datas,
        filter_by_state,
        previous=previous,
        on_satisfied=on_satisfied,
    )

    attributes = _identify_light_control_attributes(service_data)

    return AdaptationData(
        entity_id=entity_id,
        context=context,
        sleep_time=sleep_time,
        service_call_datas=service_data_iterator,
        force=force,
        max_length=len(service_datas),
        attributes=attributes & ~already_applied,
    )


def manual_control_event_attribute_to_flags(
    manual_control_attribute: bool | str,
) -> LightControlAttributes:
    """Convert manual control event data to light control attributes."""
    if isinstance(manual_control_attribute, bool) and manual_control_attribute:
        return LightControlAttributes.ALL
    if manual_control_attribute == "brightness":
        return LightControlAttributes.BRIGHTNESS
    if manual_control_attribute == "color":
        return LightControlAttributes.COLOR
    return LightControlAttributes.NONE


def has_brightness_attribute(
    service_data: ServiceData,
) -> bool:
    """Determine whether the service data contains brightness attributes."""
    return any(attr in BRIGHTNESS_ATTRS for attr in service_data)


def has_color_attribute(
    service_data: ServiceData,
) -> bool:
    """Determine whether the service data contains color attributes."""
    return any(attr in COLOR_ATTRS for attr in service_data)


def has_effect_attribute(
    service_data: ServiceData,
) -> bool:
    """Determine whether the service data contains effect attributes."""
    return ATTR_FLASH in service_data or ATTR_EFFECT in service_data


def get_light_control_attributes(
    service_data: ServiceData,
) -> LightControlAttributes:
    """Get the light control attributes affected by the service call data."""
    parameters = LightControlAttributes.NONE

    if has_brightness_attribute(service_data):
        parameters |= LightControlAttributes.BRIGHTNESS

    if has_color_attribute(service_data):
        parameters |= LightControlAttributes.COLOR

    if has_effect_attribute(service_data):
        parameters |= LightControlAttributes.BRIGHTNESS
        parameters |= LightControlAttributes.COLOR

    return parameters
