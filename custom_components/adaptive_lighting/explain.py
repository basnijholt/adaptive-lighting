"""Explain the calculation on demand without writing entities or calling lights."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import SupportsResponse, callback
from homeassistant.util import dt as dt_util

from . import const
from .switch import ambient_target, async_check_read, async_profile_for_read
from .weather_freshness import weather_status

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

    from .switch import AdaptiveSwitch


def _channel(switch: AdaptiveSwitch, *, color: bool) -> dict[str, Any]:
    """Return signed changes in percentage points or kelvin before AL's ramps."""
    settings = switch._current_settings
    weights = switch._ambient_weights
    assert weights is not None
    apply = settings[const.CONF_DAYLIGHT_APPLY_TO_PROFILE]
    if color:
        channel = weights.color_temp
        span = settings[const.CONF_AMBIENT_COLOR_RANGE]
        base = (
            settings[const.CONF_AMBIENT_BASE_COLOR_TEMP]
            or settings[const.CONF_MAX_COLOR_TEMP]
        )
        low, high = (
            (settings[const.CONF_MIN_COLOR_TEMP], settings[const.CONF_MAX_COLOR_TEMP])
            if apply
            else (1000, 10000)
        )
        linked = switch._sun_light_settings.ambient_color_temp is not None
    else:
        channel = weights.brightness
        span = settings[const.CONF_AMBIENT_RANGE]
        base = (
            settings[const.CONF_AMBIENT_BASE_BRIGHTNESS]
            or settings[const.CONF_MAX_BRIGHTNESS]
        )
        low, high = (
            (settings[const.CONF_MIN_BRIGHTNESS], settings[const.CONF_MAX_BRIGHTNESS])
            if apply
            else (1, 100)
        )
        linked = switch._sun_light_settings.ambient_brightness is not None
    parts: dict[str, float] = {}
    adjustment = switch._ambient_adjustment(channel, span, details=parts)
    result = ambient_target(adjustment, base, low, high)
    return {
        "base": base,
        "contributions": {k: round(v, 6) for k, v in parts.items()},
        "sum": round(sum(parts.values()), 6),
        "range": span,
        "adjustment": round(adjustment, 6),
        "rounded": round(base + adjustment),
        "minimum": min(low, high),
        "maximum": high,
        "day_target": result,
        "applied_to_curve": linked,
    }


async def _explain(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Calculate the current target without advancing any observation filter."""
    switch = await async_profile_for_read(hass, call, call.data[ATTR_ENTITY_ID])
    if switch._weather_entity:
        await async_check_read(hass, call, switch._weather_entity)
    await async_check_read(hass, call, "sun.sun")
    settings = switch._current_settings
    sleep = switch.sleep_mode_switch.is_on
    current = switch._sun_light_settings.get_settings(sleep, 0)
    elevation, azimuth, rising, weather = switch._ambient_inputs()
    result: dict[str, Any] = {
        "mode": settings[const.CONF_DAYLIGHT_MODE],
        "preset": settings[const.CONF_AMBIENT_PRESET],
        "enabled": switch.is_on,
        "sleep": sleep,
        "adapt_brightness": switch.adapt_brightness_switch.is_on,
        "adapt_color": switch.adapt_color_switch.is_on,
        "sun": {"elevation": elevation, "azimuth": azimuth, "rising": rising},
        "weather": weather.state if weather is not None else None,
        "weather_status": (
            weather_status(hass.states.get(switch._weather_entity), dt_util.utcnow())
            if switch._weather_entity
            else "not_configured"
        ),
        "current_target": {
            key: current[key]
            for key in (
                "brightness_pct",
                "color_temp_kelvin",
                "force_rgb_color",
                "rgb_color",
            )
        },
    }
    if switch._ambient_weights is not None:
        result.update(
            preview=not settings[const.CONF_DAYLIGHT_APPLY_TO_PROFILE],
            brightness_pct=_channel(switch, color=False),
            color_temp_kelvin=_channel(switch, color=True),
        )
        if switch._virtual is not None:
            result.update(
                estimated_lux=switch._estimated_lux,
                light_factor=switch._light_factor,
            )
    elif switch._window is not None:
        result.update(
            preview=not settings[const.CONF_DAYLIGHT_APPLY_TO_PROFILE],
            daylight_factor=switch._window_factor(),
            daylight_raw_factor=switch._window.raw,
        )
    elif switch._sun_light_settings.daylight_factor is not None:
        result.update(daylight_factor=switch._daylight_factor())
    return result


@callback
def async_register_explain(hass: HomeAssistant) -> None:
    """Register a response-only action for one loaded profile."""
    hass.services.async_register(
        const.DOMAIN,
        "explain",
        partial(_explain, hass),
        schema=vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_domain("switch")}),
        supports_response=SupportsResponse.ONLY,
    )
