"""Estimate outdoor illuminance and a relative daylight signal for a room."""

import math
from itertools import pairwise

from .ambient import cloud_percentage
from .window_daylight import PRECIPITATION, Facades, window_exposure

# Selected solar elevations (degrees) and outdoor illuminance (lux) from
# IALA G1038, edition 3.1, table 3. Interpolation and weather/window effects
# below are heuristics for light control, not calibrated indoor measurements.
# https://www.iala.int/product/g1038/?download=true#page=7
_CLEAR_SKY = (
    (-12.0, 0.00831),
    (-6.0, 3.4),
    (-5.0, 10.8),
    (-0.8, 453.0),
    (0.0, 732.0),
    (5.0, 4760.0),
    (10.0, 10900.0),
    (15.0, 18600.0),
    (30.0, 47000.0),
    (50.0, 85000.0),
    (70.0, 113000.0),
    (90.0, 124000.0),
)


def _clear_lux(elevation: float) -> float:
    """Interpolate in log lux through twilight and linearly above the horizon."""
    if elevation < _CLEAR_SKY[0][0] or not math.isfinite(elevation):
        return 0.0
    for (low, start), (high, end) in pairwise(_CLEAR_SKY):
        if elevation <= high:
            fraction = (elevation - low) / (high - low)
            if high <= 0:
                return start * (end / start) ** fraction
            return start + (end - start) * fraction
    return _CLEAR_SKY[-1][1]


def _transmission(condition: str, cloud: object) -> float:
    """Cap cloud transmission for disruptive weather to avoid counting loss twice."""
    condition = condition.lower()
    if condition in ("", "unknown", "unavailable"):
        return 1.0
    transmission = 1.0 - 0.75 * (cloud_percentage(condition, cloud) / 100.0) ** 3
    if condition in PRECIPITATION:
        return min(transmission, 0.20)
    if condition == "fog":
        return min(transmission, 0.15)
    if condition == "lightning":
        return min(transmission, 0.25)
    return transmission


def _window_factor(azimuth: float | None, facades: Facades) -> float:
    """Use relative weights scaled by the largest to avoid overflow."""
    if azimuth is None or not math.isfinite(azimuth):
        return 1.0
    largest = max((weight for _, weight, _ in facades), default=0.0)
    if not largest:
        return 1.0
    total = exposed = 0.0
    for bearing, weight, width in facades:
        share = weight / largest
        total += share
        exposed += share * window_exposure(azimuth, bearing, width)
    return exposed / total


def estimate_daylight(
    elevation: float,
    azimuth: float | None,
    condition: str,
    cloud: object,
    *,
    facades: Facades,
    reference: int,
) -> tuple[int, float]:
    """Return whole outdoor lux and the fraction of the room's lux reference.

    Treat twilight and overcast as diffuse. In clear weather the directional
    share grows from zero at the horizon to 80% at five degrees elevation.
    """
    transmission = _transmission(condition, cloud)
    lux = round(_clear_lux(elevation) * transmission)
    direct = (
        0.8
        * max(0.0, min(1.0, elevation / 5.0))
        * max(0.0, (transmission - 0.25) / 0.75)
    )
    exposure = 1.0 - direct * (1.0 - _window_factor(azimuth, facades))
    return lux, min(1.0, lux * exposure / reference)


class VirtualDaylight:
    """Smooth a room's relative daylight and publish changes past the deadband."""

    def __init__(self) -> None:
        """Start with no solar observation."""
        self.value: float | None = None
        self._raw: float | None = None
        self._smoothed = 0.0
        self._at = 0.0

    def update(
        self,
        raw: float | None,
        now: float,
        *,
        smoothing: int,
        hysteresis: int,
    ) -> float | None:
        """Advance by elapsed seconds, with hysteresis in percentage points."""
        if raw is None:
            self.value = self._raw = None
            self._smoothed = self._at = 0.0
            return None

        if self._raw is None or not smoothing:
            self._smoothed = raw
        elif now > self._at:
            # The preceding target applied throughout the interval just ended.
            alpha = -math.expm1(-(now - self._at) / smoothing)
            self._smoothed += alpha * (self._raw - self._smoothed)
            # A moving average only approaches its endpoints asymptotically.
            if self._raw in (0.0, 1.0) and abs(self._smoothed - self._raw) < 0.0005:
                self._smoothed = self._raw
        else:
            now = self._at
        self._at, self._raw = now, raw

        if (
            self.value is None
            or self._smoothed in (0.0, 1.0)
            or abs(self._smoothed - self.value) + 1e-12 >= hysteresis / 100.0
        ):
            self.value = self._smoothed
        return self.value
