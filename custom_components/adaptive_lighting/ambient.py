"""Combine signed solar, weather and time adjustments to brightness and white point."""

import math
from dataclasses import dataclass

from .window_daylight import (
    PRECIPITATION,
    Facades,
    cloud_opacity,
    finite_number,
    window_exposure,
)

# Infer cloud cover only where the condition itself describes cloudiness.
_CLOUD_FALLBACK = {"partlycloudy": 50.0, "cloudy": 100.0, "windy-variant": 100.0}


def cloud_percentage(condition: str, cloud: object) -> float:
    """Use the reported coverage, falling back to the sky condition."""
    coverage = finite_number(cloud)
    if coverage is None or not 0 <= coverage <= 100:
        return _CLOUD_FALLBACK.get(condition.lower(), 0.0)
    return coverage


@dataclass(frozen=True)
class VirtualSettings:
    """Settings that affect the estimated light factor and its history."""

    facades: Facades
    reference: int
    smoothing: int
    hysteresis: int


@dataclass(frozen=True)
class AmbientWeights:
    """Signed fractions of the adjustment span. Zero disables a signal."""

    sun: float = 0.0
    cloud: float = 0.0
    fog: float = 0.0
    precipitation: float = 0.0
    north: float = 0.0
    east: float = 0.0
    south: float = 0.0
    west: float = 0.0
    twilight: float = 0.0
    morning: float = 0.0
    midday: float = 0.0
    evening: float = 0.0
    lux: float = 0.0
    uv: float = 0.0
    elevation: float = 0.0
    sunrise: float = 0.0
    sunset: float = 0.0


@dataclass(frozen=True)
class AmbientProfile:
    """Independent channel weights sharing a single set of event listeners."""

    brightness: AmbientWeights
    color_temp: AmbientWeights
    virtual: VirtualSettings | None = None

    @property
    def uses_clock(self) -> bool:
        """Listen for local time changes when either channel uses time of day."""
        return any(
            w.morning or w.midday or w.evening
            for w in (self.brightness, self.color_temp)
        )


def _time_weight(
    hour: float,
    weights: AmbientWeights,
    details: dict[str, float] | None,
) -> float:
    """Interpolate local clock weights, returning to zero at both midnights."""
    morning = midday = evening = 0.0
    if hour < 8:
        morning = weights.morning * hour
        hours = 8
    elif hour < 13:
        morning = weights.morning * (13 - hour)
        midday = weights.midday * (hour - 8)
        hours = 5
    elif hour < 18:
        midday = weights.midday * (18 - hour)
        evening = weights.evening * (hour - 13)
        hours = 5
    else:
        evening = weights.evening * (24 - hour)
        hours = 6
    if details is not None:
        details.update(
            morning=morning / hours,
            midday=midday / hours,
            evening=evening / hours,
        )
    # Keep the single division after interpolation for consistent endpoint rounding.
    return (morning + midday + evening) / hours


def _window_weight(
    azimuth: float,
    direct: float,
    weights: AmbientWeights,
    details: dict[str, float] | None,
) -> float:
    """Apply direct sunlight to each facade without changing summation order."""
    north = weights.north * window_exposure(azimuth, 0)
    east = weights.east * window_exposure(azimuth, 90)
    south = weights.south * window_exposure(azimuth, 180)
    west = weights.west * window_exposure(azimuth, 270)
    if details is not None:
        details.update(
            north=direct * north,
            east=direct * east,
            south=direct * south,
            west=direct * west,
        )
    return direct * (north + east + south + west)


def ambient_adjustment(
    elevation: float | None,
    azimuth: float | None,
    rising: bool | None,
    condition: str,
    cloud: object,
    hour: float,
    *,
    weights: AmbientWeights,
    span: int,
    curve: str,
    light_factor: float | None = None,
    uv_index: object = None,
    details: dict[str, float] | None = None,
) -> float:
    """Return an adjustment in the span's units (percentage points or kelvin).

    When supplied, replace ``details`` with the nonzero contributions in those
    units before clipping their combined effect to the span.

    For missing or invalid cloud readings, use 50% for partly cloudy, 100% for
    cloudy or windy-variant, and 0% otherwise. A sun or window adjustment also
    requires a sunny or partly cloudy condition.
    """
    condition = condition.lower()
    opacity = cloud_opacity(cloud_percentage(condition, cloud), curve)

    if details is not None:
        details.clear()
    clock = _time_weight(hour, weights, details)
    clouds = opacity * weights.cloud
    fog = weights.fog if condition == "fog" else 0.0
    precipitation = weights.precipitation if condition in PRECIPITATION else 0.0
    lux = light_factor * weights.lux if light_factor is not None else 0.0
    uv = finite_number(uv_index)
    ultraviolet = min(1.0, uv / 8) * weights.uv if uv is not None and uv > 0 else 0.0
    adjustment = clock + clouds + fog + precipitation + lux + ultraviolet

    height = sunrise = sunset = sun = twilight = 0.0
    if elevation is not None:
        height = math.sin(math.radians(max(0.0, elevation))) * weights.elevation
        horizon = max(0.0, 1.0 - abs(elevation) / (6 if elevation < 0 else 15))
        if rising is True:
            sunrise = horizon * weights.sunrise
        elif rising is False:
            sunset = horizon * weights.sunset
        adjustment += height
        adjustment += sunrise + sunset
        if elevation > 0 and condition in ("sunny", "partlycloudy"):
            direct = min(1.0, elevation / 15) * (1.0 - opacity)
            sun = direct * weights.sun
            adjustment += sun
            if azimuth is not None:
                adjustment += _window_weight(azimuth, direct, weights, details)
        elif elevation < 0 and rising is False:
            twilight = min(1.0, -elevation / 6) * weights.twilight
            adjustment += twilight

    if details is not None:
        details.update(
            cloud=clouds,
            fog=fog,
            precipitation=precipitation,
            lux=lux,
            uv=ultraviolet,
            elevation=height,
            sunrise=sunrise,
            sunset=sunset,
            sun=sun,
            twilight=twilight,
        )
        for name, fraction in tuple(details.items()):
            contribution = span * fraction
            if contribution:
                details[name] = contribution
            else:
                del details[name]

    return span * max(-1.0, min(1.0, adjustment))
