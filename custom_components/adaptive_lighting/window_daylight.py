"""Estimate lighting demand from solar geometry, windows, and current weather."""

import math
from dataclasses import dataclass

Facades = tuple[tuple[float, float, float], ...]

_WEATHER_PENALTY = {
    "pouring": 0.22,
    "lightning-rainy": 0.22,
    "rainy": 0.22,
    "snowy-rainy": 0.22,
    "hail": 0.22,
    "snowy": 0.18,
    "lightning": 0.18,
    "fog": 0.18,
    "cloudy": 0.15,
    "windy-variant": 0.15,
    "partlycloudy": 0.08,
    "windy": 0.08,
    "sunny": 0.0,
    "clear-night": 0.0,
}
_CLOUD_CONDITIONS = {"cloudy", "partlycloudy", "windy-variant"}
PRECIPITATION = {"pouring", "lightning-rainy", "rainy", "snowy-rainy", "hail", "snowy"}


@dataclass(frozen=True)
class WeatherWeights:
    """Relative effects of weather inputs, with zero selecting the standard response."""

    sun: float = 0.0
    cloud: float = 0.0
    fog: float = 0.0
    precipitation: float = 0.0
    curve: str = "linear"


_DEFAULT_WEIGHTS = WeatherWeights()


def parse_facades(value: str) -> Facades:
    """Read comma-separated azimuth:weight:half-width triples in degrees."""
    if not isinstance(value, str):
        msg = "Window directions must be a string"
        raise ValueError(msg)  # noqa: TRY004 - schema validator.
    if not value.strip():
        return ()
    items = value.split(",")
    if len(items) > 16:
        msg = "Enter at most 16 window directions"
        raise ValueError(msg)
    facades = []
    for item in items:
        try:
            bearing, weight, width = (float(part) for part in item.split(":"))
        except ValueError as err:
            msg = "Each window direction needs azimuth:weight:half-width"
            raise ValueError(msg) from err
        if not (0 <= bearing <= 360 and 0 <= weight < math.inf and 0 < width <= 180):
            msg = "Use azimuth 0-360 degrees, a finite nonnegative weight, and half-width (0, 180] degrees"
            raise ValueError(msg)
        facades.append((bearing % 360, weight, width))
    return tuple(facades)


def weighted_facades(facades: Facades, overrides: dict[int, float]) -> Facades:
    """Set the combined weight of each selected bearing, keeping its sector geometry."""
    if not overrides:
        return facades
    adjusted = list(facades)
    for bearing, slider in overrides.items():
        weight = 1.0 + slider
        indices = [i for i, entry in enumerate(facades) if entry[0] == bearing]
        if not indices:
            if weight > 0:
                adjusted.append((bearing, weight, 90.0))
            continue
        # Scale by the largest first to avoid overflow on large custom weights.
        largest = max(facades[i][1] for i in indices)
        shares = [facades[i][1] / largest if largest else 1.0 for i in indices]
        total = sum(shares)
        for i, share in zip(indices, shares, strict=True):
            adjusted[i] = (bearing, weight * share / total, facades[i][2])
    return tuple(adjusted)


def finite_number(value: object) -> float | None:
    """Read a finite numeric observation, rejecting booleans and missing values."""
    if not isinstance(value, (float, int, str)) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def cloud_opacity(cloud: float | None, curve: str) -> float:
    """Shape the cloud percentage into a fraction between zero and one."""
    fraction = min(100.0, max(0.0, cloud or 0.0)) / 100.0
    if curve == "logarithmic":
        return math.log1p(9.0 * fraction) / math.log(10.0)
    if curve == "tanh":
        return 0.5 + 0.5 * math.tanh(4.0 * fraction - 2.0) / math.tanh(2.0)
    return fraction


def window_exposure(azimuth: float, bearing: float, width: float = 90.0) -> float:
    """Return triangular exposure using the shortest angle across north."""
    distance = abs((azimuth - bearing + 180.0) % 360.0 - 180.0)
    return max(0.0, 1.0 - distance / width)


def _condition_penalty(
    condition: str,
    cloud: float | None,
    weights: WeatherWeights,
) -> float:
    penalty = _WEATHER_PENALTY.get(condition, 0.12)
    if condition in _CLOUD_CONDITIONS:
        # With a measured percentage, amplify only the continuous cloud signal.
        # Reducing the slider still attenuates both parts of the legacy cloud loss.
        scale = weights.cloud if cloud is None else min(0.0, weights.cloud)
        return penalty * (1.0 + scale)
    if condition in PRECIPITATION:
        return penalty * (1.0 + weights.precipitation)
    if condition == "fog":
        return penalty * (1.0 + weights.fog)
    return penalty


def _daylight_gain(
    elevation: float,
    azimuth: float,
    condition: str | None,
    cloud: float | None,
    facades: Facades,
    weights: WeatherWeights,
) -> float:
    """Combine normalized outdoor sky and directional window contributions."""
    sun = max(0.0, math.sin(math.radians(elevation))) ** 0.85
    windows = 0.0
    for bearing, weight, width in facades:
        windows += weight * window_exposure(azimuth, bearing, width)
    window_gain = min(1.0, windows / 1.55)
    penalty = _condition_penalty((condition or "").lower(), cloud, weights)
    sky = 1.0 - cloud_opacity(cloud, weights.curve) * (1.0 + weights.cloud)
    gain = 0.14 * sun * (1.0 + weights.sun) + 0.08 * window_gain + 0.08 * sky - penalty
    if elevation < 10:
        return gain * 0.70
    if elevation < 20:
        return gain * 0.85
    return gain


@dataclass
class WindowDaylight:
    """Keep the three-decimal raw factor and the asymmetric, event-driven filter."""

    raw: float | None = None
    filtered: float | None = None

    def restore(self, raw: object, filtered: object) -> None:
        """Load numeric state and discard missing or malformed values."""
        self.raw = finite_number(raw)
        self.filtered = finite_number(filtered)

    def update(
        self,
        elevation: object,
        azimuth: object,
        condition: str | None,
        cloud: object,
        *,
        facades: Facades,
        calibration: float,
        rise: float,
        fall: float,
        minimum: float,
        maximum: float,
        force: bool = False,
        weights: WeatherWeights = _DEFAULT_WEIGHTS,
    ) -> float:
        """Advance once on a changed rounded raw factor or a forced startup tick."""
        gain = _daylight_gain(
            finite_number(elevation) or 0.0,
            finite_number(azimuth) or 0.0,
            condition,
            finite_number(cloud),
            facades,
            weights,
        )
        target = round(min(maximum, max(minimum, 1.0 - gain + calibration)), 3)
        if (
            target == self.raw
            and self.filtered is not None
            and minimum <= self.filtered <= maximum
            and not force
        ):
            return self.filtered
        self.raw = target
        previous = self.filtered if self.filtered is not None else target
        difference = target - previous
        response = rise if difference > 0 else fall
        candidate = previous + response * difference
        output = previous if abs(candidate - previous) < 0.01 else candidate
        self.filtered = round(min(maximum, max(minimum, output)), 3)
        return self.filtered
