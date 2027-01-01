"""Read-only, local-day simulations of AL settings under fixed weather scenarios."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

import astral.sun
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from . import const
from .ambient import AmbientWeights, ambient_adjustment
from .daylight import sky_transmission
from .switch import (
    _current_weather,
    ambient_target,
    async_check_read,
    async_profile_for_read,
    validate,
)
from .virtual_daylight import VirtualDaylight, estimate_daylight
from .window_daylight import (
    WeatherWeights,
    WindowDaylight,
    parse_facades,
    weighted_facades,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

    from .color_and_brightness import SunLightSettings
    from .switch import AdaptiveSwitch


@dataclass(frozen=True)
class _Weather:
    condition: str
    cloud: object
    uv: object = None


_SKIES = {
    "clear": _Weather("sunny", 0),
    "overcast": _Weather("cloudy", 100),
    "rain": _Weather("rainy", 100),
    "fog": _Weather("fog", 100),
}
_SEASONS = ("spring", "summer", "autumn", "winter")
_SEASON_DATES = ((3, 20), (6, 21), (9, 22), (12, 21))
_STEPS = (15, 30, 60, 120)
_CALIBRATION = (const.CONF_AMBIENT_LUX_REFERENCE, const.CONF_DAYLIGHT_FACADES)
_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_domain("switch"),
        vol.Exclusive("date", "calendar"): cv.date,
        vol.Exclusive("season", "calendar"): vol.In(_SEASONS),
        vol.Optional("weather", default="clear"): vol.In((*_SKIES, "current")),
        vol.Optional("step_minutes", default=60): vol.In(
            (*_STEPS, *map(str, _STEPS)),
        ),
        vol.Optional("sleep"): cv.boolean,
        vol.Exclusive("compare_entity_id", "comparison"): cv.entity_domain("switch"),
        vol.Exclusive("compare_preset", "comparison"): vol.In(
            [
                name
                for name in const.PRESET_OPTIONS
                if name != const.DEFAULT_AMBIENT_PRESET
            ],
        ),
        **{vol.Optional(key): const.EXTRA_VALIDATION[key][0] for key in _CALIBRATION},
    },
)


def _day(call: ServiceCall, settings: SunLightSettings) -> date:
    """Resolve seasonal shortcuts in the site's hemisphere and local year."""
    today = dt_util.now(settings.timezone).date()
    if "season" in call.data:
        index = _SEASONS.index(call.data["season"])
        if settings.astral_observer.latitude < 0:
            index = (index + 2) % 4
        return date(today.year, *_SEASON_DATES[index])
    day = call.data.get("date", today)
    if isinstance(day, datetime) or day.year in (1, 9999):
        msg = "Choose a calendar date with room for surrounding solar events"
        raise ServiceValidationError(msg)
    return day


async def _weather(
    hass: HomeAssistant,
    call: ServiceCall,
    entity_id: str | None,
) -> _Weather:
    """Snapshot current conditions only when requested and permitted."""
    if call.data["weather"] != "current":
        return _SKIES[call.data["weather"]]
    if not entity_id:
        msg = "Current weather requires a configured weather entity"
        raise ServiceValidationError(msg)
    await async_check_read(hass, call, entity_id)
    state = _current_weather(hass, entity_id)
    if state is None:
        msg = "Current weather is missing, stale or unavailable. Choose a fixed weather scenario"
        raise ServiceValidationError(msg)
    return _Weather(
        state.state,
        state.attributes.get("cloud_coverage"),
        state.attributes.get("uv_index"),
    )


@dataclass(frozen=True)
class _Observation:
    moment: datetime
    elevation: float
    azimuth: float
    rising: bool


class _Profile:
    """A private snapshot with its own filters, independent of live objects."""

    def __init__(
        self,
        settings: SunLightSettings,
        data: dict[str, Any],
        weather: _Weather,
        sleep: bool,
    ) -> None:
        self.settings = settings
        self.data = data
        self.mode = data[const.CONF_DAYLIGHT_MODE]
        self.apply = data[const.CONF_DAYLIGHT_APPLY_TO_PROFILE]
        self.weather = weather
        self.sleep = sleep
        self.facades = parse_facades(data[const.CONF_DAYLIGHT_FACADES])
        self.lux: int | None = None
        self.factor: float | None = None
        self.virtual = VirtualDaylight() if self.mode == "virtual" else None
        self.windows = None
        if self.mode == "windows" and data[const.CONF_WEATHER_ENTITY]:
            self.windows = WindowDaylight()
            self.facades = weighted_facades(
                self.facades,
                {
                    angle: data[key]
                    for key, angle in const.DAYLIGHT_WINDOW_BEARINGS.items()
                    if data[key] is not None
                },
            )
            self.window_weights = WeatherWeights(
                sun=data[const.CONF_DAYLIGHT_SUN_WEIGHT],
                cloud=data[const.CONF_DAYLIGHT_CLOUD_WEIGHT],
                fog=data[const.CONF_DAYLIGHT_FOG_WEIGHT],
                precipitation=data[const.CONF_DAYLIGHT_PRECIPITATION_WEIGHT],
                curve=data[const.CONF_DAYLIGHT_WEATHER_CURVE],
            )
        self.brightness, self.color = (
            AmbientWeights(
                **{
                    name: data[key]
                    for name, key in keys.items()
                    if name != "lux" or self.virtual is not None
                },
            )
            for keys in (const.AMBIENT_WEIGHT_KEYS, const.AMBIENT_COLOR_WEIGHT_KEYS)
        )

    @property
    def needs_history(self) -> bool:
        """Only stateful filters require intermediate samples."""
        return self.windows is not None or (
            self.virtual is not None
            and bool(
                self.data[const.CONF_AMBIENT_LUX_SMOOTHING]
                or self.data[const.CONF_AMBIENT_LUX_HYSTERESIS],
            )
        )

    def advance(self, observation: _Observation) -> None:
        """Integrate window and virtual filters on a fixed one-minute grid."""
        d = self.data
        if self.virtual:
            self.lux, raw = estimate_daylight(
                observation.elevation,
                observation.azimuth,
                self.weather.condition,
                self.weather.cloud,
                facades=self.facades,
                reference=d[const.CONF_AMBIENT_LUX_REFERENCE],
            )
            filtered = self.virtual.update(
                raw,
                observation.moment.timestamp(),
                smoothing=d[const.CONF_AMBIENT_LUX_SMOOTHING],
                hysteresis=d[const.CONF_AMBIENT_LUX_HYSTERESIS],
            )
            assert filtered is not None
            self.factor = round(filtered, 4)
        elif self.windows:
            self.factor = self.windows.update(
                observation.elevation,
                observation.azimuth,
                self.weather.condition,
                self.weather.cloud,
                facades=self.facades,
                weights=self.window_weights,
                calibration=d[const.CONF_DAYLIGHT_CALIBRATION],
                rise=d[const.CONF_DAYLIGHT_RESPONSE_UP] / 100,
                fall=d[const.CONF_DAYLIGHT_RESPONSE_DOWN] / 100,
                minimum=d[const.CONF_DAYLIGHT_MIN_FACTOR],
                maximum=d[const.CONF_DAYLIGHT_MAX_FACTOR],
            )

    def _adjust(
        self,
        observation: _Observation,
        weights: AmbientWeights,
        span: int,
    ) -> float:
        local = observation.moment.astimezone(self.settings.timezone)
        return ambient_adjustment(
            observation.elevation,
            observation.azimuth,
            observation.rising,
            self.weather.condition,
            self.weather.cloud,
            local.hour + local.minute / 60,
            weights=weights,
            span=span,
            curve=self.data[const.CONF_DAYLIGHT_WEATHER_CURVE],
            light_factor=self.factor,
            uv_index=self.weather.uv,
        )

    def sample(self, observation: _Observation) -> dict[str, Any]:
        """Compute the daytime endpoints and the AL output at this instant."""
        d = self.data
        curve = self.settings
        brightness = curve.max_brightness
        kelvin = curve.max_color_temp
        if self.mode in ("ambient", "virtual"):
            brightness = ambient_target(
                self._adjust(observation, self.brightness, d[const.CONF_AMBIENT_RANGE]),
                d[const.CONF_AMBIENT_BASE_BRIGHTNESS] or brightness,
                curve.min_brightness if self.apply else 1,
                brightness if self.apply else 100,
            )
            span = d[const.CONF_AMBIENT_COLOR_RANGE]
            base = d[const.CONF_AMBIENT_BASE_COLOR_TEMP]
            kelvin = ambient_target(
                self._adjust(observation, self.color, span),
                base or kelvin,
                curve.min_color_temp if self.apply else 1000,
                kelvin if self.apply else 10000,
            )
            if self.apply:
                adjust_kelvin = base is not None or (
                    span > 0 and self.color != AmbientWeights()
                )
                curve = replace(
                    curve,
                    ambient_brightness=lambda: brightness,
                    ambient_color_temp=(lambda: kelvin) if adjust_kelvin else None,
                )
        elif self.windows and self.factor is not None:
            factor = self.factor
            brightness = max(
                min(curve.min_brightness, brightness),
                round(brightness * factor),
            )
            if self.apply:
                curve = replace(curve, daylight_endpoint_factor=lambda: factor)
        elif self.mode == "simple" and d[const.CONF_WEATHER_ENTITY]:
            sky = sky_transmission(self.weather.condition, self.weather.cloud) or 0.0
            curve = replace(curve, daylight_factor=lambda: sky)
        actual = curve.brightness_and_color(observation.moment, self.sleep)
        result = {
            "estimated_lux": self.lux,
            "light_factor": self.factor,
            "day_brightness_pct": brightness,
            "day_color_temp_kelvin": kelvin,
            "brightness_pct": actual["brightness_pct"],
            "color_temp_kelvin": actual["color_temp_kelvin"],
        }
        if actual["force_rgb_color"] or (
            self.sleep and curve.sleep_rgb_or_color_temp == "rgb_color"
        ):
            result["rgb_color"] = list(actual["rgb_color"])
        return result


def _simulate(
    day: date,
    step: int,
    profiles: dict[str, _Profile],
) -> list[dict[str, Any]]:
    """Step through UTC so local times skipped or repeated by DST remain correct."""
    settings = profiles["profile"].settings
    observer = settings.astral_observer
    start, end = (
        datetime.combine(d, time.min, tzinfo=settings.timezone).astimezone(UTC)
        for d in (day, day + timedelta(days=1))
    )
    # HA sun.sun is rising when the next solar noon precedes solar midnight.
    turns = sorted(
        (event(observer, day + timedelta(days=offset)), event is astral.sun.noon)
        for offset in range(-2, 4)
        for event in (astral.sun.noon, astral.sun.midnight)
    )
    interval = 1 if any(p.needs_history for p in profiles.values()) else step
    samples = []
    for index in range(0, int((end - start).total_seconds() // 60), interval):
        moment = start + timedelta(minutes=index)
        observation = _Observation(
            moment,
            round(astral.sun.elevation(observer, moment), 2),
            round(astral.sun.azimuth(observer, moment), 2),
            next(rising for boundary, rising in turns if boundary > moment),
        )
        for profile in profiles.values():
            profile.advance(observation)
        if index % step == 0:
            samples.append(
                {
                    "time": moment.astimezone(settings.timezone).isoformat(),
                    "elevation": observation.elevation,
                    "azimuth": observation.azimuth,
                    "rising": observation.rising,
                    **{key: p.sample(observation) for key, p in profiles.items()},
                },
            )
    return samples


async def _snapshot(
    hass: HomeAssistant,
    call: ServiceCall,
    switch: AdaptiveSwitch,
    overrides: dict[str, Any],
) -> _Profile:
    data = validate(None, overrides, defaults=switch._current_settings)
    if (
        const.CONF_AMBIENT_LUX_REFERENCE in overrides
        and data[const.CONF_DAYLIGHT_MODE] != "virtual"
    ):
        msg = "A comparison lux reference requires Virtual mode"
        raise ServiceValidationError(msg)
    if const.CONF_DAYLIGHT_FACADES in overrides and data[
        const.CONF_DAYLIGHT_MODE
    ] not in ("virtual", "windows"):
        msg = "Window directions require a Virtual or Windows comparison"
        raise ServiceValidationError(msg)
    # Discard every live callback before handing the snapshot to the worker.
    settings = replace(
        switch._sun_light_settings,
        daylight_factor=None,
        daylight_endpoint_factor=None,
        ambient_brightness=None,
        ambient_color_temp=None,
    )
    sleep = call.data.get("sleep", bool(switch.sleep_mode_switch.is_on))
    weather = await _weather(hass, call, data[const.CONF_WEATHER_ENTITY])
    return _Profile(settings, data, weather, sleep)


async def _handle_simulate(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    primary = await async_profile_for_read(hass, call, call.data[ATTR_ENTITY_ID])
    profiles = {"profile": await _snapshot(hass, call, primary, {})}
    day = _day(call, profiles["profile"].settings)
    step = int(call.data["step_minutes"])
    overrides = {k: call.data[k] for k in _CALIBRATION if k in call.data}
    if "compare_preset" in call.data:
        overrides[const.CONF_AMBIENT_PRESET] = call.data["compare_preset"]
    if "compare_entity_id" in call.data or overrides:
        comparison = primary
        if "compare_entity_id" in call.data:
            comparison = await async_profile_for_read(
                hass,
                call,
                call.data["compare_entity_id"],
            )
        profiles["comparison"] = await _snapshot(hass, call, comparison, overrides)
    try:
        samples = await hass.async_add_executor_job(_simulate, day, step, profiles)
    except (ValueError, ArithmeticError) as exc:
        msg = "Could not calculate the day. Check the profile's sunrise and sunset settings"
        raise ServiceValidationError(msg) from exc
    if not samples:
        msg = "This calendar day is skipped in the configured time zone"
        raise ServiceValidationError(msg)
    return {
        "date": day.isoformat(),
        "weather": call.data["weather"],
        "step_minutes": step,
        "samples": samples,
    }


@callback
def async_register_simulator(hass: HomeAssistant) -> None:
    """Register a response-only service that never adapts lights."""
    hass.services.async_register(
        const.DOMAIN,
        "simulate",
        partial(_handle_simulate, hass),
        schema=_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
