"""Switch for the Adaptive Lighting integration."""

from __future__ import annotations

import bisect
import colorsys
import datetime
import logging
import math
from dataclasses import dataclass
from datetime import UTC, timedelta
from enum import Enum
from functools import cached_property, lru_cache, partial
from typing import Any, Literal, cast

import astral.sun
from homeassistant.util.color import (
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_hs,
    color_xy_to_RGB,
)


class SunEvent(str, Enum):
    """A set of sun events that happen during a day."""

    # Same as homeassistant.const.SUN_EVENT_SUNRISE and homeassistant.const.SUN_EVENT_SUNSET
    # We re-define them here to not depend on homeassistant in this file.
    SUNRISE = "sunrise"
    SUNSET = "sunset"
    NOON = "solar_noon"
    MIDNIGHT = "solar_midnight"


_ORDER = (SunEvent.SUNRISE, SunEvent.NOON, SunEvent.SUNSET, SunEvent.MIDNIGHT)
_ALLOWED_ORDERS = {_ORDER[i:] + _ORDER[:i] for i in range(len(_ORDER))}

# On polar days without a sunrise/sunset, synthetic sun events are placed this
# far from solar noon (polar night) or solar midnight (midnight sun), giving a
# 1-hour synthetic "day" or "night" so the adaptation cycle keeps working.
_POLAR_SUN_EVENT_OFFSET = timedelta(minutes=30)
_POLAR_SUN_EVENT_EPSILON = timedelta(seconds=1)

utcnow: partial[datetime.datetime] = partial(datetime.datetime.now, UTC)
utcnow.__doc__ = "Get now in UTC time."

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SunEvents:
    """Track the state of the sun and associated light settings."""

    name: str
    astral_observer: astral.Observer
    sunrise_time: datetime.time | None
    min_sunrise_time: datetime.time | None
    max_sunrise_time: datetime.time | None
    sunset_time: datetime.time | None
    min_sunset_time: datetime.time | None
    max_sunset_time: datetime.time | None
    sunrise_offset: datetime.timedelta = datetime.timedelta()
    sunset_offset: datetime.timedelta = datetime.timedelta()
    timezone: datetime.tzinfo = UTC

    def _astral_sunrise_or_sunset(
        self,
        dt: datetime.date,
        event: Literal[SunEvent.SUNRISE, SunEvent.SUNSET],
        offset: datetime.timedelta,
    ) -> datetime.datetime:
        """Return the astral sunrise/sunset, with a fallback for polar regions.

        Above the polar circle the sun never crosses the horizon during polar
        night and midnight sun, and `astral` raises a `ValueError` (see #1485).
        On such days, synthesize a 1-hour "day" around solar noon (polar night)
        or a 1-hour "night" around solar midnight (midnight sun), so the
        adaptation cycle keeps working. The `(min/max)_(sunrise/sunset)_time`
        options are applied on top of these synthetic times and can be used to
        shape the resulting schedule. Configured offsets are limited to the
        surrounding solar midnight/noon interval so they cannot invert the
        required event order.
        """
        astral_event = (
            astral.sun.sunrise if event == SunEvent.SUNRISE else astral.sun.sunset
        )
        try:
            return astral_event(self.astral_observer, dt) + offset
        except ValueError:
            noon = astral.sun.noon(self.astral_observer, dt)
            midnight = astral.sun.midnight(self.astral_observer, dt)
            next_midnight = astral.sun.midnight(
                self.astral_observer,
                dt + timedelta(days=1),
            )
            noon_elevation = astral.sun.elevation(self.astral_observer, noon)
            midnight_elevation = astral.sun.elevation(self.astral_observer, midnight)
            # The sum of the sun's highest and lowest elevation of the day is
            # ≈2x the solar declination, so its sign robustly distinguishes
            # midnight sun from polar night, even on the boundary days where
            # one elevation hovers around the horizon.
            if noon_elevation + midnight_elevation > 0:
                # Midnight sun: the sun stays above the horizon all day.
                synthetic = (
                    midnight + _POLAR_SUN_EVENT_OFFSET
                    if event == SunEvent.SUNRISE
                    else next_midnight - _POLAR_SUN_EVENT_OFFSET
                )
            else:
                # Polar night: the sun stays below the horizon all day.
                sign = -1 if event == SunEvent.SUNRISE else 1
                synthetic = noon + sign * _POLAR_SUN_EVENT_OFFSET

            lower, upper = (
                (midnight, noon) if event == SunEvent.SUNRISE else (noon, next_midnight)
            )
            return min(
                max(synthetic + offset, lower + _POLAR_SUN_EVENT_EPSILON),
                upper - _POLAR_SUN_EVENT_EPSILON,
            )

    def sunrise(self, dt: datetime.date) -> datetime.datetime:
        """Return the (adjusted) sunrise time for the given datetime."""
        sunrise = (
            self._astral_sunrise_or_sunset(
                dt,
                SunEvent.SUNRISE,
                self.sunrise_offset,
            )
            if self.sunrise_time is None
            else self._replace_time(dt, self.sunrise_time) + self.sunrise_offset
        )
        if self.min_sunrise_time is not None:
            min_sunrise = self._replace_time(dt, self.min_sunrise_time)
            sunrise = max(min_sunrise, sunrise)
        if self.max_sunrise_time is not None:
            max_sunrise = self._replace_time(dt, self.max_sunrise_time)
            sunrise = min(max_sunrise, sunrise)
        return sunrise

    def sunset(self, dt: datetime.date) -> datetime.datetime:
        """Return the (adjusted) sunset time for the given datetime."""
        sunset = (
            self._astral_sunrise_or_sunset(
                dt,
                SunEvent.SUNSET,
                self.sunset_offset,
            )
            if self.sunset_time is None
            else self._replace_time(dt, self.sunset_time) + self.sunset_offset
        )
        if self.min_sunset_time is not None:
            min_sunset = self._replace_time(dt, self.min_sunset_time)
            sunset = max(min_sunset, sunset)
        if self.max_sunset_time is not None:
            max_sunset = self._replace_time(dt, self.max_sunset_time)
            sunset = min(max_sunset, sunset)
        return sunset

    def _replace_time(
        self,
        dt: datetime.date,
        time: datetime.time,
    ) -> datetime.datetime:
        date_time = datetime.datetime.combine(dt, time)
        dt_with_tz = date_time.replace(tzinfo=self.timezone)
        return dt_with_tz.astimezone(UTC)

    def noon_and_midnight(
        self,
        dt: datetime.date,
        sunset: datetime.datetime | None = None,
        sunrise: datetime.datetime | None = None,
    ) -> tuple[datetime.datetime, datetime.datetime]:
        """Return the (adjusted) noon and midnight times for the given datetime."""
        if (
            self.sunrise_time is None
            and self.sunset_time is None
            and self.min_sunrise_time is None
            and self.max_sunrise_time is None
            and self.min_sunset_time is None
            and self.max_sunset_time is None
        ):
            solar_noon = astral.sun.noon(self.astral_observer, dt)
            solar_midnight = astral.sun.midnight(self.astral_observer, dt)
            return solar_noon, solar_midnight

        if sunset is None:
            sunset = self.sunset(dt)
        if sunrise is None:
            sunrise = self.sunrise(dt)

        middle = abs(sunset - sunrise) / 2
        if sunset > sunrise:
            noon = sunrise + middle
            next_sunrise = self.sunrise(dt + timedelta(days=1))
            midnight = sunset + (next_sunrise - sunset) / 2
        else:
            midnight = sunset + middle
            next_sunset = self.sunset(dt + timedelta(days=1))
            noon = sunrise + (next_sunset - sunrise) / 2
        return noon, midnight

    def sun_events(self, dt: datetime.datetime) -> list[tuple[SunEvent, float]]:
        """Get the four sun event's timestamps at 'dt'."""
        sunrise = self.sunrise(dt)
        sunset = self.sunset(dt)
        solar_noon, solar_midnight = self.noon_and_midnight(dt, sunset, sunrise)
        events: list[tuple[SunEvent, float]] = [
            (SunEvent.SUNRISE, sunrise.timestamp()),
            (SunEvent.SUNSET, sunset.timestamp()),
            (SunEvent.NOON, solar_noon.timestamp()),
            (SunEvent.MIDNIGHT, solar_midnight.timestamp()),
        ]
        self._validate_sun_event_order(events)
        return events

    def _validate_sun_event_order(self, events: list[tuple[SunEvent, float]]) -> None:
        """Check if the sun events are in the expected order."""
        events = sorted(events, key=lambda x: x[1])
        events_names, _ = zip(*events, strict=True)
        if events_names not in _ALLOWED_ORDERS:
            msg = (
                f"{self.name}: The sun events {events_names} are not in the expected"
                " order. The Adaptive Lighting integration will not work!"
                " This might happen if your sunrise/sunset offset is too large or"
                " your manually set sunrise/sunset time is past/before noon/midnight."
            )
            _LOGGER.error(msg)
            raise ValueError(msg)

    def _events_and_index(
        self,
        dt: datetime.datetime,
    ) -> tuple[list[tuple[SunEvent, float]], int]:
        events = [
            event
            for days in [-1, 0, 1]
            for event in self.sun_events(dt + timedelta(days=days))
        ]
        events = sorted(events, key=lambda x: x[1])
        i_now = bisect.bisect([ts for _, ts in events], dt.timestamp())
        return events, i_now

    def prev_and_next_events(
        self,
        dt: datetime.datetime,
    ) -> list[tuple[SunEvent, float]]:
        """Get the previous and next sun event."""
        events, i_now = self._events_and_index(dt)
        return events[i_now - 1 : i_now + 1]

    def horizon_events(
        self,
        dt: datetime.datetime,
    ) -> tuple[tuple[SunEvent, float], tuple[SunEvent, float], float | None] | None:
        """Return the ramp endpoints and any midnight within the surrounding night."""
        # Fixed times use local dates, while Astral's event dates can be a day off
        # from the local date. Include an extra day on both ends.
        local_date = dt.astimezone(self.timezone).date()
        dates = [local_date + timedelta(days=offset) for offset in range(-2, 3)]
        now = dt.timestamp()
        last_sunset = None
        for sunrise, sunset in self._daylight_intervals(dates):
            if now < sunrise:
                if last_sunset is None:
                    break
                midnights = (
                    self.noon_and_midnight(day)[1].timestamp() for day in dates
                )
                midnight = next(
                    (ts for ts in midnights if last_sunset < ts < sunrise),
                    None,
                )
                return (
                    (SunEvent.SUNSET, last_sunset),
                    (SunEvent.SUNRISE, sunrise),
                    midnight,
                )
            if now < sunset:
                return (SunEvent.SUNRISE, sunrise), (SunEvent.SUNSET, sunset), None
            last_sunset = sunset
        return None

    def _daylight_intervals(
        self,
        dates: list[datetime.date],
    ) -> list[tuple[float, float]]:
        """Merge overlapping adjusted days so internal crossings do not start a ramp."""
        intervals = []
        for day in dates:
            sunrise, sunset = self.sunrise(day), self.sunset(day)
            if sunset < sunrise:
                sunset = self.sunset(day + timedelta(days=1))
            if sunrise < sunset:
                intervals.append((sunrise.timestamp(), sunset.timestamp()))

        merged: list[tuple[float, float]] = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                first, last = merged[-1]
                merged[-1] = first, max(last, end)
            else:
                merged.append((start, end))
        return merged

    def sun_position(self, dt: datetime.datetime) -> float:
        """Calculate the position of the sun, between [-1, 1]."""
        target_ts = dt.timestamp()
        (_, prev_ts), (next_event, next_ts) = self.prev_and_next_events(dt)
        h, x = (
            (prev_ts, next_ts)
            if next_event in (SunEvent.SUNSET, SunEvent.SUNRISE)
            else (next_ts, prev_ts)
        )
        # k = -1 between sunset and sunrise (sun below horizon)
        # k = 1 between sunrise and sunset (sun above horizon)
        k = 1 if next_event in (SunEvent.SUNSET, SunEvent.NOON) else -1
        return k * (1 - ((target_ts - h) / (h - x)) ** 2)

    def closest_event(
        self,
        dt: datetime.datetime,
    ) -> tuple[Literal[SunEvent.SUNRISE, SunEvent.SUNSET], float]:
        """Get the closest sunset or sunrise event."""
        (prev_event, prev_ts), (next_event, next_ts) = self.prev_and_next_events(dt)
        if SunEvent.SUNRISE in (prev_event, next_event):
            ts_event = prev_ts if prev_event == SunEvent.SUNRISE else next_ts
            return SunEvent.SUNRISE, ts_event
        if SunEvent.SUNSET in (prev_event, next_event):
            ts_event = prev_ts if prev_event == SunEvent.SUNSET else next_ts
            return SunEvent.SUNSET, ts_event
        msg = "No sunrise or sunset event found."
        raise ValueError(msg)


@dataclass(frozen=True)
class SunLightSettings:
    """Track the state of the sun and associated light settings."""

    name: str
    astral_observer: astral.Observer
    adapt_until_sleep: bool
    max_brightness: int
    max_color_temp: int
    min_brightness: int
    min_color_temp: int
    sleep_brightness: int
    sleep_rgb_or_color_temp: Literal["color_temp", "rgb_color"]
    sleep_color_temp: int
    sleep_rgb_color: tuple[int, int, int]
    sunrise_time: datetime.time | None
    min_sunrise_time: datetime.time | None
    max_sunrise_time: datetime.time | None
    sunset_time: datetime.time | None
    min_sunset_time: datetime.time | None
    max_sunset_time: datetime.time | None
    brightness_mode_time_dark: datetime.timedelta
    brightness_mode_time_light: datetime.timedelta
    brightness_mode: Literal["default", "linear", "tanh"] = "default"
    color_temp_mode: Literal["default", "linear", "tanh"] = "default"
    color_temp_mode_time_dark: datetime.timedelta = datetime.timedelta(seconds=900)
    color_temp_mode_time_light: datetime.timedelta = datetime.timedelta(seconds=3600)
    sunrise_offset: datetime.timedelta = datetime.timedelta()
    sunset_offset: datetime.timedelta = datetime.timedelta()
    timezone: datetime.tzinfo = UTC
    # 0-100. 100 is the normal adaptive behaviour; 0 is the intensity floor.
    intensity: float = 100.0
    # What the dial's 0% end is. See `intensity_floor_is_sleep`.
    intensity_floor: Literal["sleep", "minimum"] = "sleep"
    use_xy_for_color_temp: bool = False

    @cached_property
    def sun(self) -> SunEvents:
        """Return the SunEvents object."""
        return SunEvents(
            name=self.name,
            astral_observer=self.astral_observer,
            sunrise_time=self.sunrise_time,
            sunrise_offset=self.sunrise_offset,
            min_sunrise_time=self.min_sunrise_time,
            max_sunrise_time=self.max_sunrise_time,
            sunset_time=self.sunset_time,
            sunset_offset=self.sunset_offset,
            min_sunset_time=self.min_sunset_time,
            max_sunset_time=self.max_sunset_time,
            timezone=self.timezone,
        )

    def _brightness_pct_default(self, dt: datetime.datetime) -> float:
        """Calculate the brightness percentage using the default method."""
        sun_position = self.sun.sun_position(dt)
        if sun_position > 0:
            return self.max_brightness
        delta_brightness = self.max_brightness - self.min_brightness
        return (delta_brightness * (1 + sun_position)) + self.min_brightness

    @staticmethod
    def _sun_event_ramp(
        event: SunEvent,
        x: float,
        mode: Literal["linear", "tanh"],
        dark: float,
        light: float,
        y_min: float,
        y_max: float,
    ) -> float:
        """Evaluate a sunrise or mirrored sunset ramp at `x` seconds from the event."""
        if event == SunEvent.SUNRISE:
            x1, x2, at_x1, at_x2 = -dark, +light, y_min, y_max
        elif event == SunEvent.SUNSET:
            x1, x2, at_x1, at_x2 = -light, +dark, y_max, y_min
        else:
            msg = "Unsupported sun event"
            raise ValueError(msg)
        if x2 <= x1:
            # A nonpositive ramp length means an instant switch at the event.
            return at_x2 if x >= 0 else at_x1
        if mode == "linear":
            value = lerp(x, x1=x1, x2=x2, y1=at_x1, y2=at_x2)
        else:
            rising = event == SunEvent.SUNRISE
            value = scaled_tanh(
                x,
                x1=x1,
                x2=x2,
                y1=0.05 if rising else 0.95,  # fraction of the range at x1
                y2=0.95 if rising else 0.05,  # fraction of the range at x2
                y_min=y_min,
                y_max=y_max,
            )
        return clamp(value, y_min, y_max)

    def _color_ramp_and_night_fraction(
        self,
        dt: datetime.datetime,
    ) -> tuple[float, float | None] | None:
        """Return the ramp color and its weight in the sleep blend, if found."""
        assert self.color_temp_mode in ("linear", "tanh")
        endpoints = self.sun.horizon_events(dt)
        if endpoints is None:
            return None
        dark = self.color_temp_mode_time_dark.total_seconds()
        light = self.color_temp_mode_time_light.total_seconds()
        (prev, start), (next_, end), midnight = endpoints
        now = dt.timestamp()
        since_prev, until_next = now - start, end - now

        # At the midpoint the two ramps meet, even if solar noon or midnight
        # is off-center and the day or night is too short for a plateau.
        event, x = (
            (prev, since_prev) if since_prev <= until_next else (next_, -until_next)
        )
        fraction = None
        if (
            self.adapt_until_sleep
            and midnight is not None
            and min(midnight - start, end - midnight, since_prev, until_next) > dark
        ):
            span = (midnight - start if now < midnight else end - midnight) - dark
            fraction = (abs(now - midnight) / span) ** 2
            # Blend from a fixed ramp endpoint; do not keep following the tanh tail.
            event, x = SunEvent.SUNSET, dark

        base_ct = self._sun_event_ramp(
            event,
            x,
            self.color_temp_mode,
            dark,
            light,
            self.min_color_temp,
            self.max_color_temp,
        )
        return base_ct, fraction

    def brightness_pct(self, dt: datetime.datetime, is_sleep: bool) -> float | None:
        """Calculate the brightness in %."""
        if is_sleep:
            return self.sleep_brightness
        assert self.brightness_mode in ("default", "linear", "tanh")
        if self.brightness_mode == "default":
            return self._brightness_pct_default(dt)
        if self.brightness_mode in ("linear", "tanh"):
            event, ts_event = self.sun.closest_event(dt)
            return self._sun_event_ramp(
                event,
                dt.timestamp() - ts_event,
                self.brightness_mode,
                self.brightness_mode_time_dark.total_seconds(),
                self.brightness_mode_time_light.total_seconds(),
                self.min_brightness,
                self.max_brightness,
            )
        return None

    def color_temp_kelvin(self, sun_position: float) -> int:
        """Calculate the default color temperature from the sun's position."""
        if sun_position > 0:
            delta = self.max_color_temp - self.min_color_temp
            ct = (delta * sun_position) + self.min_color_temp
            return 5 * round(ct / 5)  # round to nearest 5
        if sun_position == 0 or not self.adapt_until_sleep:
            return self.min_color_temp
        if self.adapt_until_sleep and sun_position < 0:
            delta = self.min_color_temp - self.sleep_color_temp
            ct = (delta * (1 + sun_position)) + self.sleep_color_temp
            return 5 * round(ct / 5)  # round to nearest 5
        msg = "Should not happen"
        raise ValueError(msg)

    @property
    def intensity_floor_is_sleep(self) -> bool:
        """Whether the dial's 0% end is the sleep settings.

        `adapt_until_sleep` forces it, whatever `intensity_floor` says. When
        sleep is warmer than the minimum, the adaptive colour after sunset
        goes below `min_color_temp`. Using the minimum endpoint could then
        make dial-down cool the light during that period.
        """
        return self.intensity_floor == "sleep" or self.adapt_until_sleep

    def _apply_intensity(
        self,
        brightness_pct: float | None,
        color_temp_kelvin: int,
        rgb_color: tuple[int, int, int],
        *,
        is_sleep: bool,
    ) -> tuple[float | None, int, tuple[int, int, int]]:
        """Scale the adaptive result towards this switch's floor settings.

        ``intensity`` is an interpolation factor, not a multiplier:

            out = floor_value + (adaptive_value - floor_value) * intensity / 100

        so 100 returns the adaptive value untouched and 0 returns the floor value.
        Unlike multiplication towards zero, this retains the configured endpoint.

        The floor is the sleep settings by default. ``intensity_floor:
        minimum`` anchors it to ``min_brightness``/``min_color_temp`` instead --
        a shallower dial that never goes below what the adaptive curve itself
        reaches after dark, at the cost of doing nothing at those hours.

        Skipped while sleep mode is on -- the value already IS the sleep value
        there, so this would be a no-op, and short-circuiting keeps sleep mode
        unchanged for anyone not using the dial.
        """
        if is_sleep or self.intensity >= 100 or brightness_pct is None:
            return brightness_pct, color_temp_kelvin, rgb_color

        factor = clamp(self.intensity, 0.0, 100.0) / 100.0

        if self.intensity_floor_is_sleep:
            floor_brightness = self.sleep_brightness
            floor_color_temp = self.sleep_color_temp
        else:
            floor_brightness = self.min_brightness
            floor_color_temp = self.min_color_temp

        brightness_pct = floor_brightness + (brightness_pct - floor_brightness) * factor

        color_temp_kelvin = round(
            floor_color_temp + (color_temp_kelvin - floor_color_temp) * factor,
        )

        if (
            self.intensity_floor_is_sleep
            and self.sleep_rgb_or_color_temp == "rgb_color"
        ):
            # This switch expresses its sleep colour as RGB, so walk the RGB value
            # towards `sleep_rgb_color` rather than re-deriving it from the
            # interpolated colour temperature. Deriving it would land 0% on
            # `color_temperature_to_rgb(sleep_color_temp)`, which is not the
            # colour sleep mode actually uses.
            rgb_color = lerp_color_hsv(self.sleep_rgb_color, rgb_color, factor)
        else:
            r, g, b = color_temperature_to_rgb(color_temp_kelvin)
            rgb_color = (round(r), round(g), round(b))

        return brightness_pct, color_temp_kelvin, rgb_color

    def brightness_and_color(
        self,
        dt: datetime.datetime,
        is_sleep: bool,
    ) -> dict[str, Any]:
        """Calculate the brightness and color."""
        sun_position = self.sun.sun_position(dt)
        rgb_color: tuple[int, int, int]
        # Select RGB for blends toward the sleep color even on lights supporting CT.
        force_rgb_color = (
            not is_sleep
            and self.intensity < 100
            and self.intensity_floor_is_sleep
            and self.sleep_rgb_or_color_temp == "rgb_color"
        )
        brightness_pct = self.brightness_pct(dt, is_sleep)
        if is_sleep:
            color_temp_kelvin = self.sleep_color_temp
            if self.sleep_rgb_or_color_temp == "rgb_color":
                rgb_color = self.sleep_rgb_color
            else:
                r, g, b = color_temperature_to_rgb(color_temp_kelvin)
                rgb_color = (round(r), round(g), round(b))
        else:
            night_rgb = None
            ramp = None
            if self.color_temp_mode != "default":
                ramp = self._color_ramp_and_night_fraction(dt)
            if ramp is None:
                # Use the default curve if no surrounding ramp endpoints were found.
                color_temp_kelvin = self.color_temp_kelvin(sun_position)
                if (
                    self.adapt_until_sleep
                    and self.sleep_rgb_or_color_temp == "rgb_color"
                    and sun_position < 0
                ):
                    night_rgb = self.min_color_temp, -sun_position
            else:
                base_ct, fraction = ramp
                ramp_kelvin = _round_kelvin(
                    base_ct,
                    self.min_color_temp,
                    self.max_color_temp,
                )
                color_temp_kelvin = ramp_kelvin
                if fraction is not None:
                    ct = (
                        self.sleep_color_temp
                        + (ramp_kelvin - self.sleep_color_temp) * fraction
                    )
                    color_temp_kelvin = _round_kelvin(
                        ct,
                        ramp_kelvin,
                        self.sleep_color_temp,
                    )
                    if self.sleep_rgb_or_color_temp == "rgb_color":
                        night_rgb = ramp_kelvin, 1 - fraction
            if night_rgb is not None:
                base_ct, progress = night_rgb
                rgb_color = lerp_color_hsv(
                    self._sleep_blend_white_rgb(base_ct),
                    self.sleep_rgb_color,
                    progress,
                )
                color_temp_kelvin = self._color_temp_kelvin_matching_rgb(
                    base_ct,
                    rgb_color,
                    color_temp_kelvin,
                )
                force_rgb_color = True
            else:
                r, g, b = (
                    self._sleep_blend_white_rgb(color_temp_kelvin)
                    if force_rgb_color
                    else color_temperature_to_rgb(color_temp_kelvin)
                )
                rgb_color = (round(r), round(g), round(b))
        brightness_pct, color_temp_kelvin, rgb_color = self._apply_intensity(
            brightness_pct,
            color_temp_kelvin,
            rgb_color,
            is_sleep=is_sleep,
        )
        # backwards compatibility for versions < 1.3.1 - see #403
        color_temp_mired: float = math.floor(1000000 / color_temp_kelvin)
        xy_color: tuple[float, float] = color_RGB_to_xy(*rgb_color)
        hs_color: tuple[float, float] = color_xy_to_hs(*xy_color)
        return {
            "brightness_pct": brightness_pct,
            "color_temp_kelvin": color_temp_kelvin,
            "color_temp_mired": color_temp_mired,
            "rgb_color": rgb_color,
            "xy_color": xy_color,
            "hs_color": hs_color,
            "sun_position": sun_position,
            "force_rgb_color": force_rgb_color,
        }

    def _sleep_blend_white_rgb(self, kelvin: int) -> tuple[float, float, float]:
        """Start an HSV blend at the same white point as the XY target."""
        if self.use_xy_for_color_temp:
            return color_xy_to_RGB(*color_temperature_to_planckian_xy(kelvin))
        return color_temperature_to_rgb(kelvin)

    def _color_temp_kelvin_matching_rgb(
        self,
        base_ct: int,
        rgb_color: tuple[int, int, int],
        linear_color_temp_kelvin: int,
    ) -> int:
        """Derive a color temperature matching the nighttime RGB sleep blend.

        Keeps color-temp-only lights visually aligned with RGB lights during
        `transition_until_sleep` when `sleep_rgb_or_color_temp == "rgb_color"`,
        instead of interpolating linearly in Kelvin space, which stays
        noticeably cooler than the HSV RGB blend (see #1755).
        """
        if (
            base_ct == self.sleep_color_temp
            or not any(self.sleep_rgb_color)
            or not any(rgb_color)
        ):
            return linear_color_temp_kelvin
        r, g, b = self._sleep_blend_white_rgb(base_ct)
        cct_start = _rgb_to_cct(round(r), round(g), round(b))
        cct_sleep = _rgb_to_cct(*self.sleep_rgb_color)
        if (cct_sleep - cct_start) * (self.sleep_color_temp - base_ct) <= 0:
            # The RGB sleep color moves opposite to (or does not shift relative
            # to) the configured CT transition (e.g. a cool/blue or neutral
            # gray sleep RGB with a warm `sleep_color_temp`). Fall back to the
            # linear CT transition so CT-only lights still reach
            # `sleep_color_temp`.
            return linear_color_temp_kelvin
        mired_base = 1e6 / base_ct
        mired_sleep = 1e6 / self.sleep_color_temp
        mired_start = 1e6 / cct_start
        mired_now = 1e6 / _rgb_to_cct(*rgb_color)
        # Anchor the trajectory at `base_ct` for the rounded white RGB shown at
        # sunset / ramp handover so CT-only lights do not step when the RGB
        # blend starts.
        if (mired_sleep - mired_start) * (mired_sleep - mired_base) > 0:
            t = clamp(
                (mired_now - mired_start) / (mired_sleep - mired_start),
                0.0,
                1.0,
            )
            if t == 0.0:
                return base_ct
            if t == 1.0:
                return self.sleep_color_temp
            mired_out = mired_base + t * (mired_sleep - mired_base)
        else:
            mired_out = max(mired_now + (mired_base - mired_start), 1.0)
        return _round_kelvin(1e6 / mired_out, base_ct, self.sleep_color_temp)

    def get_settings(
        self,
        is_sleep: bool,
        transition: float | None,
    ) -> dict[str, float | int | tuple[float, float] | tuple[float, float, float]]:
        """Get all light settings.

        Calculating all values takes <0.5ms.
        """
        dt = utcnow() + timedelta(seconds=transition or 0)
        return self.brightness_and_color(dt, is_sleep)


def color_temperature_to_planckian_xy(color_temp_kelvin: float) -> tuple[float, float]:
    """Approximate the Planckian locus in CIE 1931 xy using Krystek (1985)."""
    t = clamp(color_temp_kelvin, 1000.0, 15000.0)
    u = (0.860117757 + 1.54118254e-4 * t + 1.28641212e-7 * t * t) / (
        1.0 + 8.42420235e-4 * t + 7.08145163e-7 * t * t
    )
    v = (0.317398726 + 4.22806245e-5 * t + 4.20481691e-8 * t * t) / (
        1.0 - 2.89741816e-5 * t + 1.61456053e-7 * t * t
    )
    # Convert from CIE 1960 UCS to CIE 1931 xy.
    d = 2.0 * u - 8.0 * v + 4.0
    return round(3.0 * u / d, 4), round(2.0 * v / d, 4)


_GOLDEN_RATIO_CONJUGATE = (math.sqrt(5.0) - 1.0) / 2.0
_CCT_SEARCH_MIN_MIRED = 70  # ~14286 K, above max configurable 10000 K
_CCT_SEARCH_MAX_MIRED = 1000  # 1000 K, min configurable color temp
_CCT_SEARCH_STEP_MIRED = 10
# Exact piecewise breakpoints of Home Assistant's Tanner Helland
# `color_temperature_to_rgb`: formula switch at 6600 K, red clamping to 255
# above 6600 K (~6696.8 K), green clamping to 255 below 6600 K (~6558.8 K),
# and blue clamping to 0 at 1900 K.
_CCT_BREAK_6600_MIRED = 1e6 / 6600.0
_CCT_BREAK_6600_EPS = 1e-6
_CCT_RED_CLAMP_MIRED = 1e6 / (
    100.0 * (60.0 + (255.0 / 329.698727446) ** (-1.0 / 0.1332047592))
)
_CCT_GREEN_CLAMP_MIRED = 1e6 / (
    100.0 * math.exp((255.0 + 161.1195681661) / 99.4708025861)
)
_CCT_BLUE_CLAMP_MIRED = 1e6 / 1900.0


def _xy_to_uv(x: float, y: float) -> tuple[float, float]:
    """Convert CIE 1931 xy chromaticity to CIE 1960 UCS uv."""
    denom = -2.0 * x + 12.0 * y + 3.0
    if denom == 0.0:
        return 0.0, 0.0
    return 4.0 * x / denom, 6.0 * y / denom


def _rgb_to_uv(r: float, g: float, b: float) -> tuple[float, float]:
    """Convert RGB (0-255) directly to unrounded CIE 1960 UCS uv.

    Uses the same Wide RGB D65 matrix and sRGB gamma curve as Home Assistant's
    `color_RGB_to_xy`, without 3-decimal xy quantization so locus search stays
    smooth.
    """
    rl = r / 255.0
    gl = g / 255.0
    bl = b / 255.0
    rl = ((rl + 0.055) / 1.055) ** 2.4 if rl > 0.04045 else rl / 12.92
    gl = ((gl + 0.055) / 1.055) ** 2.4 if gl > 0.04045 else gl / 12.92
    bl = ((bl + 0.055) / 1.055) ** 2.4 if bl > 0.04045 else bl / 12.92
    x = rl * 0.664511 + gl * 0.154324 + bl * 0.162028
    y = rl * 0.283881 + gl * 0.668433 + bl * 0.047685
    z = rl * 0.000088 + gl * 0.072310 + bl * 0.986039
    denom = x + 15.0 * y + 3.0 * z
    if denom == 0.0:
        return 0.0, 0.0
    return 4.0 * x / denom, 6.0 * y / denom


def _build_cct_locus_segments() -> tuple[tuple[tuple[float, float, float], ...], ...]:
    """Precompute coarse locus samples split at the 6600 K discontinuity."""
    grid = [
        float(mired)
        for mired in range(
            _CCT_SEARCH_MIN_MIRED,
            _CCT_SEARCH_MAX_MIRED + 1,
            _CCT_SEARCH_STEP_MIRED,
        )
    ]
    cool_mireds = sorted(
        {
            *(m for m in grid if m < _CCT_BREAK_6600_MIRED - _CCT_BREAK_6600_EPS),
            _CCT_RED_CLAMP_MIRED,
            _CCT_BREAK_6600_MIRED - _CCT_BREAK_6600_EPS,
        },
    )
    warm_mireds = sorted(
        {
            _CCT_BREAK_6600_MIRED + _CCT_BREAK_6600_EPS,
            _CCT_GREEN_CLAMP_MIRED,
            _CCT_BLUE_CLAMP_MIRED,
            *(m for m in grid if m > _CCT_BREAK_6600_MIRED + _CCT_BREAK_6600_EPS),
        },
    )
    return tuple(
        tuple((m, *_rgb_to_uv(*color_temperature_to_rgb(1e6 / m))) for m in mireds)
        for mireds in (cool_mireds, (_CCT_BREAK_6600_MIRED,), warm_mireds)
    )


_CCT_LOCUS_SEGMENTS = _build_cct_locus_segments()


def _uv_to_cct(u0: float, v0: float) -> float:
    """Find the color temperature (K) closest to CIE 1960 UCS `(u0, v0)`.

    Searches each continuous segment of `color_temperature_to_rgb` in mired
    space, refining every local minimum with golden-section search so
    competing minima near the 6600 K breakpoint cannot hide the global optimum.
    """
    best_mired = float(_CCT_SEARCH_MIN_MIRED)
    best_dist = math.inf
    for segment in _CCT_LOCUS_SEGMENTS:
        dists = [(u0 - uk) ** 2 + (v0 - vk) ** 2 for _, uk, vk in segment]
        n = len(segment)
        for idx, dist in enumerate(dists):
            if dist < best_dist:
                best_dist = dist
                best_mired = segment[idx][0]
            if n == 1:
                continue
            if (idx == 0 or dist <= dists[idx - 1]) and (
                idx == n - 1 or dist <= dists[idx + 1]
            ):
                lo = segment[max(0, idx - 1)][0]
                hi = segment[min(n - 1, idx + 1)][0]
                m1 = hi - _GOLDEN_RATIO_CONJUGATE * (hi - lo)
                m2 = lo + _GOLDEN_RATIO_CONJUGATE * (hi - lo)
                u1, v1 = _rgb_to_uv(*color_temperature_to_rgb(1e6 / m1))
                f1 = (u0 - u1) ** 2 + (v0 - v1) ** 2
                u2, v2 = _rgb_to_uv(*color_temperature_to_rgb(1e6 / m2))
                f2 = (u0 - u2) ** 2 + (v0 - v2) ** 2
                for _ in range(18):
                    if f1 < f2:
                        hi, m2, f2 = m2, m1, f1
                        m1 = hi - _GOLDEN_RATIO_CONJUGATE * (hi - lo)
                        u1, v1 = _rgb_to_uv(*color_temperature_to_rgb(1e6 / m1))
                        f1 = (u0 - u1) ** 2 + (v0 - v1) ** 2
                    else:
                        lo, m1, f1 = m1, m2, f2
                        m2 = lo + _GOLDEN_RATIO_CONJUGATE * (hi - lo)
                        u2, v2 = _rgb_to_uv(*color_temperature_to_rgb(1e6 / m2))
                        f2 = (u0 - u2) ** 2 + (v0 - v2) ** 2
                mid = (lo + hi) / 2.0
                um, vm = _rgb_to_uv(*color_temperature_to_rgb(1e6 / mid))
                dm = (u0 - um) ** 2 + (v0 - vm) ** 2
                if dm < best_dist:
                    best_dist = dm
                    best_mired = mid
    return 1e6 / best_mired


@lru_cache(maxsize=256)
def _rgb_to_cct(r: int, g: int, b: int) -> float:
    """Return the correlated color temperature (K) of an integer RGB triplet."""
    return _uv_to_cct(*_rgb_to_uv(r, g, b))


def color_xy_to_cct(x: float, y: float) -> float:
    """Return the correlated color temperature (CCT) in Kelvin of a CIE 1931 xy.

    Finds the color temperature whose RGB representation (via
    `color_temperature_to_rgb`, matching how this component converts Kelvin to
    RGB) is closest to `(x, y)` in the CIE 1960 UCS uv plane. This stays
    accurate for saturated colors far from the Planckian locus, where
    polynomial approximations like McCamy's break down.
    """
    return _uv_to_cct(*_xy_to_uv(x, y))


def find_a_b(x1: float, x2: float, y1: float, y2: float) -> tuple[float, float]:
    """Compute the values of 'a' and 'b' for a scaled and shifted tanh function.

    Given two points (x1, y1) and (x2, y2), this function calculates the coefficients 'a' and 'b'
    for a tanh function of the form y = 0.5 * (tanh(a * (x - b)) + 1) that passes through these points.

    The derivation is as follows:

    1. Start with the equation of the tanh function:
       y = 0.5 * (tanh(a * (x - b)) + 1)

    2. Rearrange the equation to isolate tanh:
       tanh(a * (x - b)) = 2*y - 1

    3. Take the inverse tanh (or artanh) on both sides to solve for 'a' and 'b':
       a * (x - b) = artanh(2*y - 1)

    4. Plug in the points (x1, y1) and (x2, y2) to get two equations.
       Using these, we can solve for 'a' and 'b' as:
       a = (artanh(2*y2 - 1) - artanh(2*y1 - 1)) / (x2 - x1)
       b = x1 - (artanh(2*y1 - 1) / a)

    Parameters
    ----------
    x1
        x-coordinate of the first point.
    x2
        x-coordinate of the second point.
    y1
        y-coordinate of the first point (should be between 0 and 1).
    y2
        y-coordinate of the second point (should be between 0 and 1).

    Returns
    -------
    a
        Coefficient 'a' for the tanh function.
    b
        Coefficient 'b' for the tanh function.

    Notes
    -----
    The values of y1 and y2 should lie between 0 and 1, inclusive.

    """
    a = (math.atanh(2 * y2 - 1) - math.atanh(2 * y1 - 1)) / (x2 - x1)
    b = x1 - (math.atanh(2 * y1 - 1) / a)
    return a, b


def scaled_tanh(
    x: float,
    x1: float,
    x2: float,
    y1: float = 0.05,
    y2: float = 0.95,
    y_min: float = 0.0,
    y_max: float = 100.0,
) -> float:
    """Apply a scaled and shifted tanh function to a given input.

    This function represents a transformation of the tanh function that scales and shifts
    the output to lie between y_min and y_max. For values of 'x' close to 'x1' and 'x2'
    (used to calculate 'a' and 'b'), the output of this function will be close to 'y_min'
    and 'y_max', respectively.

    The equation of the function is as follows:
    y = y_min + (y_max - y_min) * 0.5 * (tanh(a * (x - b)) + 1)

    Parameters
    ----------
    x
        The input to the function.
    x1
        x-coordinate of the first point.
    x2
        x-coordinate of the second point.
    y1
        y-coordinate of the first point (should be between 0 and 1). Defaults to 0.05.
    y2
        y-coordinate of the second point (should be between 0 and 1). Defaults to 0.95.
    y_min
        The minimum value of the output range. Defaults to 0.
    y_max
        The maximum value of the output range. Defaults to 100.

    Returns
    -------
        float: The output of the function, which lies in the range [y_min, y_max].

    """
    a, b = find_a_b(x1, x2, y1, y2)
    return y_min + (y_max - y_min) * 0.5 * (math.tanh(a * (x - b)) + 1)


def lerp_color_hsv(
    rgb1: tuple[float, float, float],
    rgb2: tuple[float, float, float],
    t: float,
) -> tuple[int, int, int]:
    """Linearly interpolate between two RGB colors in HSV color space."""
    t = abs(t)
    assert 0 <= t <= 1

    # Convert RGB to HSV
    hsv1 = colorsys.rgb_to_hsv(*[x / 255.0 for x in rgb1])
    hsv2 = colorsys.rgb_to_hsv(*[x / 255.0 for x in rgb2])

    # Achromatic colors borrow the other endpoint's hue.
    hue1 = hsv2[0] if hsv1[1] == 0 else hsv1[0]
    hue2 = hsv1[0] if hsv2[1] == 0 else hsv2[0]
    # Keep exact half-turns reversible by retaining the sign of the difference.
    hue_delta = hue2 - hue1
    if abs(hue_delta) > 0.5:
        hue_delta -= math.copysign(1.0, hue_delta)
    hsv = (
        (hue1 + t * hue_delta) % 1.0,
        hsv1[1] + t * (hsv2[1] - hsv1[1]),
        hsv1[2] + t * (hsv2[2] - hsv1[2]),
    )

    # Convert back to RGB
    rgb = tuple(round(x * 255) for x in colorsys.hsv_to_rgb(*hsv))
    assert all(0 <= x <= 255 for x in rgb), f"Invalid RGB color: {rgb}"
    return cast("tuple[int, int, int]", rgb)


def lerp(x: float, x1: float, x2: float, y1: float, y2: float) -> float:
    """Linearly interpolate between two values."""
    return y1 + (x - x1) * (y2 - y1) / (x2 - x1)


def clamp(value: float, minimum: float, maximum: float) -> float:
    """Clamp value between minimum and maximum.

    `minimum` is not assumed to be <= `maximum`: a user may intentionally
    configure `min_brightness > max_brightness` (or the equivalent for color
    temperature) for an inverted timescale (#1421). Sort the bounds first so
    that case clamps against the real lower/upper bound instead of
    collapsing to `minimum` for every input.
    """
    low, high = (minimum, maximum) if minimum <= maximum else (maximum, minimum)
    return max(low, min(value, high))


def _round_kelvin(ct: float, start: int, end: int) -> int:
    """Round to the nearest 5 K without changing or overshooting either endpoint."""
    if ct in (start, end):
        return int(ct)
    return int(clamp(5 * round(ct / 5), start, end))
