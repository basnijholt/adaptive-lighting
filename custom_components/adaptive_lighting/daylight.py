"""Estimate daylight from a Home Assistant weather report."""

import math
from datetime import datetime, timedelta

# Transmission estimates are relative daylight factors, not lux measurements.
# These are also fallbacks for providers without a cloud coverage attribute.
_SKY = {"sunny": 1.0, "partlycloudy": 0.6, "cloudy": 0.2, "windy-variant": 0.2}
_LIMITS = {
    "fog": 0.05,
    "pouring": 0.1,
    "lightning-rainy": 0.1,
    "hail": 0.15,
    "rainy": 0.35,
    "lightning": 0.35,
    "snowy-rainy": 0.25,
    "snowy": 0.4,
}
_RAMP = timedelta(minutes=10)
_HOLD = timedelta(minutes=15)


def sky_transmission(condition: str, cloud_coverage: object) -> float | None:
    """Estimate transmitted daylight; None means no usable observation."""
    if condition in ("unknown", "unavailable"):
        return None
    if condition == "clear-night":
        return 0.0
    sky = _SKY.get(condition)
    if isinstance(cloud_coverage, (int, float, str)) and not isinstance(
        cloud_coverage,
        bool,
    ):
        try:
            cloud = float(cloud_coverage)
        except ValueError:
            pass
        else:
            if math.isfinite(cloud) and 0 <= cloud <= 100:
                sky = 1.0 - 0.8 * cloud / 100
    limit = _LIMITS.get(condition)
    if limit is None:
        return sky
    return limit if sky is None else min(sky, limit)


class WeatherDaylight:
    """Interpolate changes in weather without sending commands or scheduling timers."""

    def __init__(self) -> None:
        """Start with ordinary AL until a usable observation arrives."""
        self._start = 0.0
        self._target: float | None = None
        self._since: datetime | None = None

    def value(self, when: datetime) -> float:
        """Read the current factor; an unavailable source fades to neutral."""
        if self._since is None:
            return 0.0
        fraction = min(1.0, max(0.0, (when - self._since) / _RAMP))
        return self._start + ((self._target or 0.0) - self._start) * fraction

    def update(self, target: float | None, when: datetime) -> None:
        """Retarget from the current level, holding briefly on loss of weather."""
        if target == self._target:
            return
        self._start = (
            target if self._since is None and target is not None else self.value(when)
        )
        self._target = target
        self._since = when if target is not None else when + _HOLD
