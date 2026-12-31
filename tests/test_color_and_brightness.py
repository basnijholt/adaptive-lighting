import dataclasses
import datetime as dt
import zoneinfo

import astral.sun
import pytest
from astral import LocationInfo
from astral.location import Location
from homeassistant.components.adaptive_lighting.color_and_brightness import (
    _POLAR_SUN_EVENT_OFFSET,
    SunEvent,
    SunEvents,
    SunLightSettings,
    _rgb_to_uv,
    _xy_to_uv,
    clamp,
    color_temperature_to_planckian_xy,
    color_xy_to_cct,
    lerp_color_hsv,
)
from homeassistant.util.color import color_RGB_to_xy, color_temperature_to_rgb

# Create a mock astral location object (its `.observer` is passed to `SunEvents`)
location = Location(LocationInfo())

LAT_LONG_TZS = [
    (52.379189, 4.899431, "Europe/Amsterdam"),
    (32.87336, -117.22743, "US/Pacific"),
    (60, 50, "GMT"),
    (60, 50, "UTC"),
]


@pytest.fixture(params=LAT_LONG_TZS)
def tzinfo_and_location(request):
    lat, long, timezone = request.param
    tzinfo = zoneinfo.ZoneInfo(timezone)
    location = Location(
        LocationInfo(
            name="name",
            region="region",
            timezone=timezone,
            latitude=lat,
            longitude=long,
        ),
    )
    return tzinfo, location


def test_replace_time(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )

    new_time = dt.time(5, 30)
    datetime = dt.datetime(2022, 1, 1)
    replaced_time_utc = sun_events._replace_time(datetime.date(), new_time)
    assert replaced_time_utc.astimezone(tzinfo).time() == new_time


def test_sunrise_without_offset(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location

    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    date = dt.datetime(2022, 1, 1).date()
    result = sun_events.sunrise(date)
    assert result == location.sunrise(date)


def test_sun_position_no_fixed_sunset_and_sunrise(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    date = dt.datetime(2022, 1, 1).date()
    sunset = location.sunset(date)
    position = sun_events.sun_position(sunset)
    assert position == 0
    sunrise = location.sunrise(date)
    position = sun_events.sun_position(sunrise)
    assert position == 0
    noon = location.noon(date)
    position = sun_events.sun_position(noon)
    assert position == 1
    midnight = location.midnight(date)
    position = sun_events.sun_position(midnight)
    assert position == -1


def test_sun_position_fixed_sunset_and_sunrise(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=dt.time(6, 0),
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=dt.time(18, 0),
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    date = dt.datetime(2022, 1, 1).date()
    sunset = sun_events.sunset(date)
    position = sun_events.sun_position(sunset)
    assert position == 0
    sunrise = sun_events.sunrise(date)
    position = sun_events.sun_position(sunrise)
    assert position == 0
    noon, midnight = sun_events.noon_and_midnight(date)
    position = sun_events.sun_position(noon)
    assert position == 1
    position = sun_events.sun_position(midnight)
    assert position == -1


def test_noon_and_midnight(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    date = dt.datetime(2022, 1, 1)
    noon, midnight = sun_events.noon_and_midnight(date)
    assert noon == location.noon(date)
    assert midnight == location.midnight(date)


@pytest.mark.parametrize("day", [dt.date(2026, 4, 17), dt.date(2026, 8, 30)])
def test_midnight_falls_in_the_night_it_belongs_to(day):
    """Derived midnight must lie between sunset and the next sunrise (#1599)."""
    location = Location(
        LocationInfo(
            name="name",
            region="region",
            timezone="UTC",
            latitude=51.5,
            longitude=0.0,  # on the prime meridian
        ),
    )
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=dt.time(8, 0),
        sunset_time=None,
        min_sunset_time=dt.time(17, 0),
        max_sunset_time=dt.time(20, 0),
        timezone=zoneinfo.ZoneInfo("UTC"),
    )
    date = dt.datetime.combine(day, dt.time(12), tzinfo=dt.UTC)
    sunset = sun_events.sunset(date)
    next_sunrise = sun_events.sunrise(date + dt.timedelta(days=1))
    _, midnight = sun_events.noon_and_midnight(date)
    assert sunset < midnight < next_sunrise

    just_after_sunset = sunset + dt.timedelta(minutes=40)
    events = sun_events.prev_and_next_events(just_after_sunset)
    assert [event for event, _ in events] == [SunEvent.SUNSET, SunEvent.MIDNIGHT]
    assert sun_events.sun_position(just_after_sunset) > -0.5


def test_sun_events(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )

    date = dt.datetime(2022, 1, 1)
    events = sun_events.sun_events(date)
    assert len(events) == 4
    assert (SunEvent.SUNRISE, location.sunrise(date).timestamp()) in events


def test_prev_and_next_events(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    datetime = dt.datetime(2022, 1, 1, 10, 0)
    after_sunrise = sun_events.sunrise(datetime.date()) + dt.timedelta(hours=1)
    prev_event, next_event = sun_events.prev_and_next_events(after_sunrise)
    assert prev_event[0] == SunEvent.SUNRISE
    assert next_event[0] == SunEvent.NOON


def test_closest_event(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    sun_events = SunEvents(
        name="test",
        astral_observer=location.observer,
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        timezone=tzinfo,
    )
    datetime = dt.datetime(2022, 1, 1, 6, 0)
    sunrise = sun_events.sunrise(datetime.date())
    event_name, ts = sun_events.closest_event(sunrise)
    assert event_name == SunEvent.SUNRISE
    assert ts == location.sunrise(sunrise.date()).timestamp()


def _make_brightness_settings(
    tzinfo,
    location,
    *,
    min_brightness,
    max_brightness,
    brightness_mode,
):
    """Build a SunLightSettings with only the fields brightness_pct() needs."""
    return SunLightSettings(
        name="test",
        astral_observer=location.observer,
        adapt_until_sleep=False,
        max_brightness=max_brightness,
        max_color_temp=6500,
        min_brightness=min_brightness,
        min_color_temp=2000,
        sleep_brightness=1,
        sleep_rgb_or_color_temp="color_temp",
        sleep_color_temp=2000,
        sleep_rgb_color=(255, 56, 0),
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        brightness_mode_time_dark=dt.timedelta(minutes=30),
        brightness_mode_time_light=dt.timedelta(minutes=30),
        brightness_mode=brightness_mode,
        timezone=tzinfo,
    )


def test_clamp_handles_inverted_bounds():
    """A user can intentionally set min_brightness > max_brightness for an
    inverted timescale (#1421, e.g. a porch light that should be brighter at
    night than during the day). clamp() must still bound the value between
    whichever of the two is actually smaller/larger, not silently collapse
    to `minimum` for every input the way `max(minimum, min(value, maximum))`
    does when minimum > maximum.
    """
    assert clamp(50, 100, 15) == 50
    assert clamp(0, 100, 15) == 15
    assert clamp(200, 100, 15) == 100


def test_clamp_normal_bounds_unaffected():
    """The ordinary min <= max case must keep behaving exactly as before."""
    assert clamp(50, 0, 100) == 50
    assert clamp(-10, 0, 100) == 0
    assert clamp(150, 0, 100) == 100


@pytest.mark.parametrize("brightness_mode", ["linear", "tanh"])
def test_brightness_pct_varies_with_inverted_brightness_bounds(
    tzinfo_and_location,
    brightness_mode,
):
    """#1421: with min_brightness > max_brightness, linear/tanh modes got
    stuck returning min_brightness for every sample, because the final
    `clamp(brightness, self.min_brightness, self.max_brightness)` call
    collapsed to `minimum` regardless of the computed value. Sampling a few
    points around sunrise must show the brightness actually move instead of
    being pinned to one value.
    """
    tzinfo, location = tzinfo_and_location
    settings = _make_brightness_settings(
        tzinfo,
        location,
        min_brightness=100,
        max_brightness=15,
        brightness_mode=brightness_mode,
    )

    sunrise = location.sunrise(dt.datetime(2022, 6, 1).date())
    samples = [
        settings.brightness_pct(
            sunrise + dt.timedelta(minutes=offset),
            is_sleep=False,
        )
        for offset in (-20, -10, 0, 10, 20)
    ]

    assert len({round(value) for value in samples}) > 1, samples
    assert all(15 <= value <= 100 for value in samples), samples


# Tromsø, Norway (69.6°N) has polar night (Nov-Jan) and midnight sun (May-Jul).
TROMSO = Location(
    LocationInfo(
        name="Tromsø",
        region="Norway",
        timezone="Europe/Oslo",
        latitude=69.6489,
        longitude=18.9551,
    ),
)
POLAR_NIGHT_DATE = dt.date(2026, 1, 7)
MIDNIGHT_SUN_DATE = dt.date(2026, 7, 7)
MCMURDO = Location(
    LocationInfo(
        name="McMurdo Station",
        region="Antarctica",
        timezone="Antarctica/McMurdo",
        latitude=-77.8419,
        longitude=166.6863,
    ),
)


def _polar_sun_events(location=TROMSO, **kwargs):
    defaults = {
        "name": "test",
        "astral_observer": location.observer,
        "sunrise_time": None,
        "min_sunrise_time": None,
        "max_sunrise_time": None,
        "sunset_time": None,
        "min_sunset_time": None,
        "max_sunset_time": None,
        "timezone": zoneinfo.ZoneInfo(location.timezone),
    }
    return SunEvents(**{**defaults, **kwargs})


def test_polar_night_synthesizes_short_day():
    # `astral` cannot compute sunrise/sunset (the sun never rises), see #1485
    with pytest.raises(ValueError):  # noqa: PT011
        astral.sun.sunrise(TROMSO.observer, POLAR_NIGHT_DATE)
    sun_events = _polar_sun_events()
    noon = astral.sun.noon(TROMSO.observer, POLAR_NIGHT_DATE)
    assert sun_events.sunrise(POLAR_NIGHT_DATE) == noon - _POLAR_SUN_EVENT_OFFSET
    assert sun_events.sunset(POLAR_NIGHT_DATE) == noon + _POLAR_SUN_EVENT_OFFSET


def test_midnight_sun_synthesizes_short_night():
    # `astral` cannot compute sunrise/sunset (the sun never sets), see #1485
    with pytest.raises(ValueError):  # noqa: PT011
        astral.sun.sunset(TROMSO.observer, MIDNIGHT_SUN_DATE)
    sun_events = _polar_sun_events()
    midnight = astral.sun.midnight(TROMSO.observer, MIDNIGHT_SUN_DATE)
    next_midnight = astral.sun.midnight(
        TROMSO.observer,
        MIDNIGHT_SUN_DATE + dt.timedelta(days=1),
    )
    assert sun_events.sunrise(MIDNIGHT_SUN_DATE) == midnight + _POLAR_SUN_EVENT_OFFSET
    assert (
        sun_events.sunset(MIDNIGHT_SUN_DATE) == next_midnight - _POLAR_SUN_EVENT_OFFSET
    )


@pytest.mark.parametrize(
    ("date", "midnight_sun"),
    [(dt.date(2026, 1, 7), True), (dt.date(2026, 7, 7), False)],
)
def test_polar_fallback_handles_southern_hemisphere(date, midnight_sun):
    sun_events = _polar_sun_events(MCMURDO)
    noon = astral.sun.noon(MCMURDO.observer, date)
    midnight = astral.sun.midnight(MCMURDO.observer, date)
    next_midnight = astral.sun.midnight(MCMURDO.observer, date + dt.timedelta(days=1))

    if midnight_sun:
        assert sun_events.sunrise(date) == midnight + _POLAR_SUN_EVENT_OFFSET
        assert sun_events.sunset(date) == next_midnight - _POLAR_SUN_EVENT_OFFSET
    else:
        assert sun_events.sunrise(date) == noon - _POLAR_SUN_EVENT_OFFSET
        assert sun_events.sunset(date) == noon + _POLAR_SUN_EVENT_OFFSET


def test_boundary_day_with_real_sunrise_and_synthetic_sunset():
    # At the start of the midnight sun period, `astral` computes a real
    # sunrise for this date but raises for sunset (this exact date depends on
    # astral's numerics). The synthetic sunset must stay consistent with the
    # nearly 24-hour day instead of collapsing into a polar-night day.
    date = dt.date(2026, 5, 18)
    astral.sun.sunrise(TROMSO.observer, date)  # does not raise
    with pytest.raises(ValueError):  # noqa: PT011
        astral.sun.sunset(TROMSO.observer, date)
    sun_events = _polar_sun_events()
    day_length = sun_events.sunset(date) - sun_events.sunrise(date)
    assert day_length > dt.timedelta(hours=22)


@pytest.mark.parametrize("date", [POLAR_NIGHT_DATE, MIDNIGHT_SUN_DATE])
def test_sun_position_on_polar_days(date):
    sun_events = _polar_sun_events()
    datetime = dt.datetime(date.year, date.month, date.day, tzinfo=dt.timezone.utc)
    noon, midnight = sun_events.noon_and_midnight(datetime)
    assert sun_events.sun_position(noon) == 1
    assert sun_events.sun_position(midnight) == -1
    assert sun_events.sun_position(sun_events.sunrise(date)) == 0
    assert sun_events.sun_position(sun_events.sunset(date)) == 0


def test_polar_night_min_max_times_shape_the_synthetic_day():
    # The (min/max)_(sunrise/sunset)_time options apply on top of the
    # synthetic sun events, so users can still shape their schedule.
    sun_events = _polar_sun_events(
        max_sunrise_time=dt.time(9, 0),
        min_sunset_time=dt.time(17, 0),
        timezone=dt.timezone.utc,
    )
    expected_sunrise = dt.datetime(2026, 1, 7, 9, 0, tzinfo=dt.timezone.utc)
    expected_sunset = dt.datetime(2026, 1, 7, 17, 0, tzinfo=dt.timezone.utc)
    assert sun_events.sunrise(POLAR_NIGHT_DATE) == expected_sunrise
    assert sun_events.sunset(POLAR_NIGHT_DATE) == expected_sunset


@pytest.mark.parametrize("date", [POLAR_NIGHT_DATE, MIDNIGHT_SUN_DATE])
@pytest.mark.parametrize(
    ("sunrise_offset", "sunset_offset"),
    [
        (dt.timedelta(hours=-20), dt.timedelta(hours=-20)),
        (dt.timedelta(hours=-20), dt.timedelta(hours=20)),
        (dt.timedelta(hours=20), dt.timedelta(hours=-20)),
        (dt.timedelta(hours=20), dt.timedelta(hours=20)),
    ],
)
def test_polar_offsets_cannot_invert_event_order(
    date,
    sunrise_offset,
    sunset_offset,
):
    sun_events = _polar_sun_events(
        sunrise_offset=sunrise_offset,
        sunset_offset=sunset_offset,
    )

    events = dict(
        sun_events.sun_events(dt.datetime.combine(date, dt.time(), tzinfo=dt.UTC)),
    )
    midnight = dt.datetime.fromtimestamp(events[SunEvent.MIDNIGHT], tz=dt.UTC)
    next_midnight = astral.sun.midnight(TROMSO.observer, date + dt.timedelta(days=1))
    noon = dt.datetime.fromtimestamp(events[SunEvent.NOON], tz=dt.UTC)
    sunrise = dt.datetime.fromtimestamp(events[SunEvent.SUNRISE], tz=dt.UTC)
    sunset = dt.datetime.fromtimestamp(events[SunEvent.SUNSET], tz=dt.UTC)

    assert midnight < sunrise < noon < sunset < next_midnight


def test_polar_fallback_applies_offsets_within_solar_anchors():
    offset = dt.timedelta(minutes=15)
    plain = _polar_sun_events()
    shifted = _polar_sun_events(
        sunrise_offset=offset,
        sunset_offset=offset,
    )

    assert (
        shifted.sunrise(MIDNIGHT_SUN_DATE) - plain.sunrise(MIDNIGHT_SUN_DATE) == offset
    )
    assert shifted.sunset(MIDNIGHT_SUN_DATE) - plain.sunset(MIDNIGHT_SUN_DATE) == offset


def test_sun_position_all_year_in_polar_region():
    # Covers the transitions into and out of polar night and midnight sun;
    # `sun_position` internally validates the order of the sun events.
    sun_events = _polar_sun_events()
    datetime = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    end = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
    while datetime < end:
        position = sun_events.sun_position(datetime)
        assert -1 <= position <= 1
        datetime += dt.timedelta(hours=8)


@pytest.mark.parametrize("date", [POLAR_NIGHT_DATE, MIDNIGHT_SUN_DATE])
def test_brightness_and_color_on_polar_days(date):
    settings = SunLightSettings(
        name="test",
        astral_observer=TROMSO.observer,
        adapt_until_sleep=False,
        max_brightness=100,
        max_color_temp=5500,
        min_brightness=30,
        min_color_temp=2000,
        sleep_brightness=1,
        sleep_rgb_or_color_temp="color_temp",
        sleep_color_temp=1000,
        sleep_rgb_color=(255, 56, 0),
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        brightness_mode_time_dark=dt.timedelta(hours=1),
        brightness_mode_time_light=dt.timedelta(hours=1),
        timezone=zoneinfo.ZoneInfo("Europe/Oslo"),
    )
    datetime = dt.datetime(date.year, date.month, date.day, tzinfo=dt.timezone.utc)
    noon, midnight = settings.sun.noon_and_midnight(datetime)
    at_noon = settings.brightness_and_color(noon, is_sleep=False)
    assert at_noon["brightness_pct"] == 100
    assert at_noon["color_temp_kelvin"] == 5500
    at_midnight = settings.brightness_and_color(midnight, is_sleep=False)
    assert at_midnight["brightness_pct"] == 30
    assert at_midnight["color_temp_kelvin"] == 2000


def _make_color_settings(
    tzinfo,
    location,
    *,
    color_temp_mode,
    time_dark=dt.timedelta(0),
    time_light=dt.timedelta(hours=2),
    adapt_until_sleep=False,
):
    """Build a SunLightSettings for color_temp_mode tests (2700-6500 K)."""
    return SunLightSettings(
        name="test",
        astral_observer=location.observer,
        adapt_until_sleep=adapt_until_sleep,
        max_brightness=100,
        max_color_temp=6500,
        min_brightness=1,
        min_color_temp=2700,
        sleep_brightness=1,
        sleep_rgb_or_color_temp="color_temp",
        sleep_color_temp=1000,
        sleep_rgb_color=(255, 56, 0),
        sunrise_time=None,
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=None,
        min_sunset_time=None,
        max_sunset_time=None,
        brightness_mode_time_dark=dt.timedelta(minutes=30),
        brightness_mode_time_light=dt.timedelta(minutes=30),
        color_temp_mode=color_temp_mode,
        color_temp_mode_time_dark=time_dark,
        color_temp_mode_time_light=time_light,
        timezone=tzinfo,
    )


def _ct(settings, when):
    return settings.brightness_and_color(when, is_sleep=False)["color_temp_kelvin"]


def test_color_temp_mode_linear_holds_max_between_ramps(tzinfo_and_location):
    """Linear mode: min at sunrise, max from sunrise+time_light until
    sunset-time_light, back to min at sunset (time_dark=0).
    """
    tzinfo, location = tzinfo_and_location
    settings = _make_color_settings(tzinfo, location, color_temp_mode="linear")
    date = dt.datetime(2022, 3, 21, tzinfo=tzinfo)
    sunrise = settings.sun.sunrise(date)
    sunset = settings.sun.sunset(date)
    hour = dt.timedelta(hours=1)

    assert _ct(settings, sunrise) == 2700
    assert _ct(settings, sunrise + hour) == 4600  # halfway up the 2 h ramp
    assert _ct(settings, sunrise + 2 * hour) == 6500
    assert _ct(settings, sunrise + 3 * hour) == 6500
    assert _ct(settings, sunset - 3 * hour) == 6500
    assert _ct(settings, sunset - 2 * hour) == 6500
    assert _ct(settings, sunset - hour) == 4600
    assert _ct(settings, sunset) == 2700
    assert _ct(settings, sunset + hour) == 2700
    assert _ct(settings, sunrise - hour) == 2700


def test_color_temp_mode_time_dark_extends_ramp_into_night(tzinfo_and_location):
    """time_dark moves the warm end of the ramp before sunrise / after sunset."""
    tzinfo, location = tzinfo_and_location
    settings = _make_color_settings(
        tzinfo,
        location,
        color_temp_mode="linear",
        time_dark=dt.timedelta(hours=1),
        time_light=dt.timedelta(hours=1),
    )
    date = dt.datetime(2022, 3, 21, tzinfo=tzinfo)
    sunrise = settings.sun.sunrise(date)
    sunset = settings.sun.sunset(date)
    hour = dt.timedelta(hours=1)
    assert _ct(settings, sunrise - hour) == 2700
    assert _ct(settings, sunrise) == 4600
    assert _ct(settings, sunrise + hour) == 6500
    assert _ct(settings, sunset - hour) == 6500
    assert _ct(settings, sunset) == 4600
    assert _ct(settings, sunset + hour) == 2700


def test_color_temp_mode_tanh_is_monotonic_and_holds(tzinfo_and_location):
    tzinfo, location = tzinfo_and_location
    settings = _make_color_settings(tzinfo, location, color_temp_mode="tanh")
    date = dt.datetime(2022, 3, 21, tzinfo=tzinfo)
    sunrise = settings.sun.sunrise(date)
    sunset = settings.sun.sunset(date)
    up = [_ct(settings, sunrise + dt.timedelta(minutes=m)) for m in range(0, 121, 10)]
    assert up == sorted(up)
    assert up[0] < 3000  # ~5 % of the range at sunrise
    assert up[-1] > 6200  # ~95 % of the range at sunrise + time_light
    assert _ct(settings, sunrise + dt.timedelta(hours=4)) == 6500
    down = [
        _ct(settings, sunset - dt.timedelta(minutes=m)) for m in range(120, -1, -10)
    ]
    assert down == sorted(down, reverse=True)


def test_color_temp_mode_default_is_unchanged(tzinfo_and_location):
    """Default mode ignores dt: same values as the sun-position curve."""
    tzinfo, location = tzinfo_and_location
    settings = _make_color_settings(tzinfo, location, color_temp_mode="default")
    date = dt.datetime(2022, 3, 21, tzinfo=tzinfo)
    sunrise = settings.sun.sunrise(date)
    for minutes in range(-120, 15 * 60, 37):
        when = sunrise + dt.timedelta(minutes=minutes)
        pos = settings.sun.sun_position(when)
        assert _ct(settings, when) == settings.color_temp_kelvin(pos)


def test_color_temp_mode_adapt_until_sleep_at_night(tzinfo_and_location):
    """After the ramp has reached min_color_temp, adapt_until_sleep still
    walks toward sleep_color_temp at night, as in default mode.
    """
    tzinfo, location = tzinfo_and_location
    linear = _make_color_settings(
        tzinfo,
        location,
        color_temp_mode="linear",
        adapt_until_sleep=True,
    )
    default = _make_color_settings(
        tzinfo,
        location,
        color_temp_mode="default",
        adapt_until_sleep=True,
    )
    date = dt.datetime(2022, 3, 21, tzinfo=tzinfo)
    sunset = linear.sun.sunset(date)
    for hours in (1, 3, 5):
        when = sunset + dt.timedelta(hours=hours)
        assert _ct(linear, when) == _ct(default, when)
        assert _ct(linear, when) < 2700


def _fixed_day_settings(color_temp_mode, dark, light, *, rgb=False):
    """Fixed sunrise 06:00 / sunset 18:00, adapt_until_sleep on, sleep 1000 K."""
    location = Location(LocationInfo("n", "r", "UTC", 52.0, 4.9))
    return SunLightSettings(
        name="test",
        astral_observer=location.observer,
        adapt_until_sleep=True,
        max_brightness=100,
        max_color_temp=6500,
        min_brightness=1,
        min_color_temp=2700,
        sleep_brightness=1,
        sleep_rgb_or_color_temp="rgb_color" if rgb else "color_temp",
        sleep_color_temp=1000,
        sleep_rgb_color=(255, 56, 0),
        sunrise_time=dt.time(6),
        min_sunrise_time=None,
        max_sunrise_time=None,
        sunset_time=dt.time(18),
        min_sunset_time=None,
        max_sunset_time=None,
        brightness_mode_time_dark=dt.timedelta(minutes=30),
        brightness_mode_time_light=dt.timedelta(minutes=30),
        color_temp_mode=color_temp_mode,
        color_temp_mode_time_dark=dt.timedelta(seconds=dark),
        color_temp_mode_time_light=dt.timedelta(seconds=light),
        timezone=dt.UTC,
    )


_DAY = dt.datetime(2022, 3, 21, tzinfo=dt.UTC)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh", "intensity"])
def test_planckian_white_before_rgb_sleep_blend(mode):
    """Switching from native XY to an HSV blend keeps the white point continuous."""
    dark = 900 if mode in ("linear", "tanh") else 0
    settings = dataclasses.replace(
        _fixed_day_settings(
            mode if mode != "intensity" else "default",
            dark,
            3600,
            rgb=True,
        ),
        min_color_temp=3500,
        use_xy_for_color_temp=True,
    )
    if mode == "intensity":
        start = after = _DAY + dt.timedelta(hours=12)
        blend = dataclasses.replace(settings, intensity=99)
    else:
        start = _DAY + dt.timedelta(hours=18, seconds=dark)
        after = start + dt.timedelta(seconds=1)
        blend = settings

    white = settings.brightness_and_color(start, is_sleep=False)
    assert not white["force_rgb_color"]
    result = blend.brightness_and_color(after, is_sleep=False)
    assert result["force_rgb_color"]
    assert result["xy_color"] == pytest.approx(
        color_temperature_to_planckian_xy(white["color_temp_kelvin"]),
        abs=0.007,
    )
    assert (
        blend.brightness_and_color(after, is_sleep=True)["rgb_color"]
        == settings.sleep_rgb_color
    )


@pytest.mark.parametrize(
    ("color_temp_mode", "dark", "rgb"),
    [
        ("linear", 3600, False),
        ("tanh", 900, False),
        ("linear", 3600, True),
        ("tanh", 900, True),
        ("linear", 0, False),
    ],
)
def test_color_temp_mode_evening_and_morning_have_no_jumps(color_temp_mode, dark, rgb):
    """Sampled every minute from 16:00 to 08:00: no step in color temperature or
    RGB, including where the dark ramp hands over to the night curve.
    """
    settings = _fixed_day_settings(color_temp_mode, dark, 3600, rgb=rgb)
    prev = None
    for minute in range(16 * 60, 32 * 60):
        cur = settings.brightness_and_color(
            _DAY + dt.timedelta(minutes=minute),
            is_sleep=False,
        )
        if prev is not None:
            assert abs(cur["color_temp_kelvin"] - prev["color_temp_kelvin"]) <= 100
            assert (
                max(
                    abs(a - b)
                    for a, b in zip(cur["rgb_color"], prev["rgb_color"], strict=True)
                )
                <= 10
            )
        prev = cur


def test_color_temp_mode_rgb_follows_ramp_after_sunset():
    """During the dark ramp the RGB sleep blend must not kick in yet."""
    settings = _fixed_day_settings("linear", 3600, 3600, rgb=True)
    during = settings.brightness_and_color(
        _DAY + dt.timedelta(hours=18, minutes=30),
        is_sleep=False,
    )
    assert not during["force_rgb_color"]
    after = settings.brightness_and_color(_DAY + dt.timedelta(hours=20), is_sleep=False)
    assert after["force_rgb_color"]


@pytest.mark.parametrize("mode", ["linear", "tanh"])
@pytest.mark.parametrize("adapt_until_sleep", [False, True])
@pytest.mark.parametrize("floor", ["minimum", "sleep"])
@pytest.mark.parametrize("rgb", [False, True])
def test_color_temp_ramps_blend_toward_the_intensity_floor(
    mode,
    adapt_until_sleep,
    floor,
    rgb,
):
    """Scale the ramp's output, and use sleep RGB only when applicable."""
    base = dataclasses.replace(
        _fixed_day_settings(mode, 3600, 3600, rgb=rgb),
        adapt_until_sleep=adapt_until_sleep,
        min_brightness=20,
        sleep_brightness=4,
        sleep_color_temp=1003,
    )
    sleep_floor = adapt_until_sleep or floor == "sleep"
    floor_kelvin = base.sleep_color_temp if sleep_floor else base.min_color_temp
    floor_brightness = base.sleep_brightness if sleep_floor else base.min_brightness
    for night, when in (
        (False, _DAY + dt.timedelta(hours=17, minutes=30)),
        (False, _DAY + dt.timedelta(hours=18, minutes=30)),
        (True, _DAY + dt.timedelta(hours=20)),
    ):
        adaptive = base.brightness_and_color(when, is_sleep=False)
        assert adaptive["force_rgb_color"] == (rgb and night and adapt_until_sleep)
        for intensity in (100, 50, 0):
            dialled = dataclasses.replace(
                base,
                intensity=intensity,
                intensity_floor=floor,
            )
            result = dialled.brightness_and_color(when, is_sleep=False)
            assert dialled.brightness_and_color(when, is_sleep=True) == (
                base.brightness_and_color(when, is_sleep=True)
            )
            if intensity == 100:
                assert result == adaptive
                continue
            factor = intensity / 100
            expected_kelvin = round(
                floor_kelvin + (adaptive["color_temp_kelvin"] - floor_kelvin) * factor,
            )
            assert result["color_temp_kelvin"] == expected_kelvin
            assert result["brightness_pct"] == pytest.approx(
                floor_brightness
                + (adaptive["brightness_pct"] - floor_brightness) * factor,
            )
            assert result["force_rgb_color"] == (rgb and sleep_floor)
            if rgb and sleep_floor:
                expected_rgb = lerp_color_hsv(
                    base.sleep_rgb_color,
                    adaptive["rgb_color"],
                    factor,
                )
            else:
                expected_rgb = tuple(
                    round(channel)
                    for channel in color_temperature_to_rgb(expected_kelvin)
                )
            assert result["rgb_color"] == expected_rgb


@pytest.mark.parametrize("mode", ["linear", "tanh"])
def test_zero_ramp_durations_switch_at_the_event(mode):
    """Both durations zero used to divide by zero; now it is a step at the event."""
    settings = _fixed_day_settings(mode, 0, 0)
    settings = dataclasses.replace(
        settings,
        adapt_until_sleep=False,
        brightness_mode=mode,
        brightness_mode_time_dark=dt.timedelta(0),
        brightness_mode_time_light=dt.timedelta(0),
    )
    for hour, before, at_event in (
        (6, (2700, 1), (6500, 100)),
        (18, (6500, 100), (2700, 1)),
    ):
        event = _DAY.replace(hour=hour)
        for when, expected in (
            (event - dt.timedelta(seconds=1), before),
            (event, at_event),
        ):
            result = settings.brightness_and_color(when, is_sleep=False)
            assert (result["color_temp_kelvin"], result["brightness_pct"]) == expected


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
@pytest.mark.parametrize("sleep_temp", [1000, 3200])
def test_color_modes_reach_sleep_color_at_midnight(mode, sleep_temp):
    settings = dataclasses.replace(
        _fixed_day_settings(mode, 900, 3600, rgb=True),
        sleep_color_temp=sleep_temp,
        sleep_rgb_color=(51, 84, 203),
    )
    result = settings.brightness_and_color(_DAY + dt.timedelta(days=1), is_sleep=False)
    assert result["color_temp_kelvin"] == sleep_temp
    assert result["rgb_color"] == settings.sleep_rgb_color
    assert result["force_rgb_color"]


@pytest.mark.parametrize("mode", ["linear", "tanh"])
def test_color_temp_ramp_with_equal_min_and_max(mode):
    settings = dataclasses.replace(
        _fixed_day_settings(mode, 900, 3600),
        min_color_temp=2701,
        max_color_temp=2701,
        sleep_color_temp=3202,
    )
    assert _ct(settings, _DAY.replace(hour=6)) == 2701
    assert _ct(settings, _DAY + dt.timedelta(days=1)) == 3202


@pytest.mark.parametrize("mode", ["linear", "tanh"])
@pytest.mark.parametrize(("minimum", "maximum"), [(2701, 2704), (2704, 2701)])
def test_color_temp_rounding_respects_ramp_bounds(mode, minimum, maximum):
    settings = dataclasses.replace(
        _fixed_day_settings(mode, 900, 3600),
        adapt_until_sleep=False,
        min_color_temp=minimum,
        max_color_temp=maximum,
    )
    start = _DAY.replace(hour=5, minute=45)
    temperatures = [_ct(settings, start + dt.timedelta(minutes=m)) for m in range(76)]
    assert all(2701 <= value <= 2704 for value in temperatures)
    assert temperatures == sorted(temperatures, reverse=minimum > maximum)


def test_color_temp_rounding_respects_sleep_blend_bounds():
    settings = dataclasses.replace(
        _fixed_day_settings("tanh", 900, 3600),
        min_color_temp=2701,
        max_color_temp=2701,
        sleep_color_temp=2704,
    )
    start = _DAY.replace(hour=18, minute=15)
    temperatures = [_ct(settings, start + dt.timedelta(minutes=m)) for m in range(346)]
    assert temperatures == sorted(temperatures)
    assert temperatures[0] == 2701
    assert temperatures[-1] == 2704


def test_tanh_sleep_transition_moves_directly_toward_higher_sleep_temperature():
    settings = dataclasses.replace(
        _fixed_day_settings("tanh", 3600, 3600),
        sleep_color_temp=3000,
    )
    start = _DAY.replace(hour=19)
    temperatures = [_ct(settings, start + dt.timedelta(minutes=m)) for m in range(301)]
    assert temperatures[0] == 2890
    assert temperatures == sorted(temperatures)
    assert temperatures[-1] == 3000


def test_tanh_sleep_blend_matches_the_rounded_ramp_endpoint():
    settings = dataclasses.replace(
        _fixed_day_settings("tanh", 900, 3600, rgb=True),
        max_color_temp=6475,
    )
    dusk = _DAY.replace(hour=18, minute=15)
    dawn = _DAY.replace(hour=5, minute=45)
    second = dt.timedelta(seconds=1)
    for ramp, blend in ((dusk, dusk + second), (dawn, dawn - second)):
        at_ramp = settings.brightness_and_color(ramp, is_sleep=False)
        at_blend = settings.brightness_and_color(blend, is_sleep=False)
        assert at_ramp["color_temp_kelvin"] == at_blend["color_temp_kelvin"] == 2890
        assert at_ramp["rgb_color"] == at_blend["rgb_color"]
        assert not at_ramp["force_rgb_color"]
        assert at_blend["force_rgb_color"]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("default", 2000), ("linear", 5500), ("tanh", 5500)],
)
def test_color_mode_with_sunset_after_solar_midnight(mode, expected):
    settings = dataclasses.replace(
        _make_color_settings(
            zoneinfo.ZoneInfo(TROMSO.timezone),
            TROMSO,
            color_temp_mode=mode,
            time_dark=dt.timedelta(minutes=15),
            time_light=dt.timedelta(hours=1),
        ),
        min_color_temp=2000,
        max_color_temp=5500,
        sunset_offset=dt.timedelta(hours=1),
    )
    when = dt.datetime(2026, 5, 15, 12, tzinfo=dt.UTC)
    assert _ct(settings, when) == expected

    if mode != "default":
        # This sunset-to-sunrise interval contains no solar midnight to blend toward.
        night = when.replace(hour=23, minute=5)
        adapted = dataclasses.replace(settings, adapt_until_sleep=True)
        assert _ct(adapted, night) == _ct(settings, night)

        # The May 17 and 18 daylight intervals overlap. Neither the old
        # midpoint switches nor the inner rise/set should change the color.
        for day in range(16, 20):
            assert _ct(settings, when.replace(day=day)) == 5500
        for midpoint in (
            when.replace(day=17, hour=11, minute=8, second=59),
            when.replace(day=18, hour=11, minute=0, second=5),
        ):
            for seconds in (-1, 0, 1):
                assert _ct(settings, midpoint + dt.timedelta(seconds=seconds)) == 5500
        assert _ct(settings, settings.sun.sunrise(when.date().replace(day=18))) == 5500
        assert _ct(settings, settings.sun.sunset(when.date().replace(day=17))) == 5500
        assert _ct(settings, when.replace(day=18, hour=22, minute=55)) < 2200


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Etc/GMT+12"])
def test_color_modes_with_fixed_times_at_extreme_utc_offsets(mode, zone):
    reference = dataclasses.replace(
        _fixed_day_settings(mode, 900, 3600),
        sunset_time=dt.time(13),
    )
    timezone = zoneinfo.ZoneInfo(zone)
    settings = dataclasses.replace(reference, timezone=timezone)
    for hour in (13, 5, 21):
        utc_wall_time = _DAY.replace(hour=hour, minute=30)
        local_time = utc_wall_time.replace(tzinfo=timezone)
        assert _ct(settings, local_time.astimezone(dt.UTC)) == _ct(
            reference,
            utc_wall_time,
        )


@pytest.mark.parametrize("mode", ["linear", "tanh"])
def test_color_mode_with_fixed_day_crossing_midnight(mode):
    settings = dataclasses.replace(
        _fixed_day_settings(mode, 900, 3600),
        sunrise_time=dt.time(23),
        sunset_time=dt.time(8),
        adapt_until_sleep=False,
    )
    assert _ct(settings, _DAY.replace(hour=3)) == settings.max_color_temp
    assert _ct(settings, _DAY.replace(hour=15)) == settings.min_color_temp


@pytest.mark.parametrize("mode", ["linear", "tanh"])
@pytest.mark.parametrize("date", [POLAR_NIGHT_DATE, MIDNIGHT_SUN_DATE])
def test_overlapping_color_ramps_join_on_asymmetric_polar_days(mode, date):
    winter = date == POLAR_NIGHT_DATE
    settings = dataclasses.replace(
        _fixed_day_settings(mode, 1500, 3600, rgb=True),
        astral_observer=TROMSO.observer,
        sunrise_time=None,
        sunset_time=None,
        sunrise_offset=dt.timedelta(minutes=10 if winter else -10),
    )
    noon, midnight = settings.sun.noon_and_midnight(
        dt.datetime.combine(date, dt.time(), dt.UTC),
    )
    anchor = noon if winter else midnight
    before = settings.brightness_and_color(
        anchor - dt.timedelta(seconds=1),
        is_sleep=False,
    )
    after = settings.brightness_and_color(anchor, is_sleep=False)
    assert abs(after["color_temp_kelvin"] - before["color_temp_kelvin"]) <= 5
    assert not before["force_rgb_color"]
    assert not after["force_rgb_color"]


@pytest.mark.parametrize(
    "kelvin",
    [1000, 1200, 1500, 2000, 2500, 2700, 3000, 4000, 5000, 6500, 8000, 10000],
)
def test_color_xy_to_cct_roundtrip(kelvin):
    """`color_xy_to_cct` inverts `color_temperature_to_rgb` across the range."""
    r, g, b = color_temperature_to_rgb(kelvin)
    xy = color_RGB_to_xy(round(r), round(g), round(b))
    cct = color_xy_to_cct(*xy)
    assert abs(cct - kelvin) / kelvin <= 0.02


def test_color_xy_to_cct_saturated_and_degenerate_inputs():
    """Handles saturated off-locus colors (including #1755's example) and zero inputs."""
    # Example from #1755: [255, 111, 44] has CCT ~1570 K (McCamy breaks down here).
    mid_orange_cct = color_xy_to_cct(*color_RGB_to_xy(255, 111, 44))
    assert 1540 <= mid_orange_cct <= 1600

    # Deep orange/red saturate at the warm end of the locus.
    assert color_xy_to_cct(*color_RGB_to_xy(255, 56, 0)) <= 1010
    assert color_xy_to_cct(*color_RGB_to_xy(255, 0, 0)) <= 1010

    # Saturated purple must find the global high-CCT minimum, not a local minimum.
    assert color_xy_to_cct(*color_RGB_to_xy(64, 0, 96)) > 10000
    assert color_xy_to_cct(*color_RGB_to_xy(0, 0, 255)) > 10000

    # Degenerate zero-denominator inputs return (0, 0) safely without ZeroDivisionError.
    assert _rgb_to_uv(0, 0, 0) == (0.0, 0.0)
    assert _xy_to_uv(1.5, 0.0) == (0.0, 0.0)


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
def test_adapt_until_sleep_ct_matches_rgb_blend(mode):
    """During `transition_until_sleep` with RGB sleep, CT tracks the RGB blend's CCT.

    CT-only lights stay warmer and visually aligned with RGB lights across the
    evening instead of lagging behind on the linear Kelvin curve (#1755).
    """
    dark = 900 if mode != "default" else 0
    settings = dataclasses.replace(
        _fixed_day_settings(mode, dark, 3600, rgb=True),
        min_color_temp=3000,
        sleep_color_temp=1000,
        sleep_rgb_color=(255, 56, 0),
    )
    linear_settings = dataclasses.replace(
        settings,
        sleep_rgb_or_color_temp="color_temp",
    )
    start = _DAY.replace(hour=18) + dt.timedelta(seconds=dark)
    midnight = _DAY + dt.timedelta(days=1)
    base_ct = settings.brightness_and_color(start, is_sleep=False)["color_temp_kelvin"]

    previous = base_ct
    warmer_points = 0
    for fraction in (0.05, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0):
        moment = start + (midnight - start) * fraction
        result = settings.brightness_and_color(moment, is_sleep=False)
        linear = linear_settings.brightness_and_color(moment, is_sleep=False)
        assert result["force_rgb_color"]
        assert not linear["force_rgb_color"]

        expected_cct = clamp(
            color_xy_to_cct(*result["xy_color"]),
            settings.sleep_color_temp,
            base_ct,
        )
        assert abs(result["color_temp_kelvin"] - expected_cct) <= 30
        assert settings.sleep_color_temp <= result["color_temp_kelvin"] <= base_ct
        assert result["color_temp_kelvin"] <= previous
        if 0.1 <= fraction <= 0.85:
            assert result["color_temp_kelvin"] < linear["color_temp_kelvin"]
            warmer_points += 1
        previous = result["color_temp_kelvin"]

    assert warmer_points >= 4
    assert previous == settings.sleep_color_temp


@pytest.mark.parametrize("mode", ["default", "linear", "tanh"])
@pytest.mark.parametrize("min_color_temp", [2000, 2700, 2701, 3000, 4000])
def test_adapt_until_sleep_rgb_no_step_at_boundary(mode, min_color_temp):
    """Anchoring prevents any CT jump right as the RGB sleep blend starts."""
    dark = 900 if mode != "default" else 0
    settings = dataclasses.replace(
        _fixed_day_settings(mode, dark, 3600, rgb=True),
        min_color_temp=min_color_temp,
    )
    boundary = _DAY.replace(hour=18) + dt.timedelta(seconds=dark)
    at_boundary = settings.brightness_and_color(boundary, is_sleep=False)
    just_after = settings.brightness_and_color(
        boundary + dt.timedelta(seconds=1),
        is_sleep=False,
    )
    assert not at_boundary["force_rgb_color"]
    assert just_after["force_rgb_color"]
    assert just_after["color_temp_kelvin"] == at_boundary["color_temp_kelvin"]


def test_adapt_until_sleep_rgb_black_falls_back_to_linear():
    """Black `sleep_rgb_color` has no chromaticity, so CT falls back to linear."""
    settings = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=2700,
        sleep_color_temp=1000,
        sleep_rgb_color=(0, 0, 0),
    )
    linear_settings = dataclasses.replace(
        settings,
        sleep_rgb_or_color_temp="color_temp",
    )
    sunset = _DAY.replace(hour=18)
    midnight = _DAY + dt.timedelta(days=1)

    previous = 2700
    for fraction in (0.01, 0.25, 0.5, 0.75, 0.99, 1.0):
        moment = sunset + (midnight - sunset) * fraction
        result = settings.brightness_and_color(moment, is_sleep=False)
        linear = linear_settings.brightness_and_color(moment, is_sleep=False)
        assert result["force_rgb_color"]
        assert result["color_temp_kelvin"] == linear["color_temp_kelvin"]
        assert result["color_temp_kelvin"] <= previous
        previous = result["color_temp_kelvin"]
    assert result["rgb_color"] == (0, 0, 0)
    assert result["color_temp_kelvin"] == settings.sleep_color_temp


@pytest.mark.parametrize(
    ("sleep_color_temp", "sleep_rgb_color"),
    [
        (1000, (51, 84, 203)),  # cool blue sleep RGB with warm CT target
        (1000, (127, 127, 127)),  # neutral gray sleep RGB with warm CT target
        (1000, (0, 255, 0)),  # green sleep RGB with warm CT target
        (3200, (255, 56, 0)),  # warm orange sleep RGB with cool CT target
    ],
)
def test_adapt_until_sleep_rgb_opposite_direction_falls_back_to_linear(
    sleep_color_temp,
    sleep_rgb_color,
):
    """When RGB sleep shifts opposite to `sleep_color_temp`, fall back to linear."""
    settings = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=2700,
        sleep_color_temp=sleep_color_temp,
        sleep_rgb_color=sleep_rgb_color,
    )
    linear_settings = dataclasses.replace(
        settings,
        sleep_rgb_or_color_temp="color_temp",
    )
    sunset = _DAY.replace(hour=18)
    midnight = _DAY + dt.timedelta(days=1)
    for fraction in (0.1, 0.5, 0.9, 1.0):
        moment = sunset + (midnight - sunset) * fraction
        result = settings.brightness_and_color(moment, is_sleep=False)
        linear = linear_settings.brightness_and_color(moment, is_sleep=False)
        assert result["force_rgb_color"]
        assert result["color_temp_kelvin"] == linear["color_temp_kelvin"]


def test_adapt_until_sleep_rgb_bounds_and_amber_target():
    """CT matching respects `sleep_color_temp` floor and matches mid-warm RGB targets."""
    sunset = _DAY.replace(hour=18)
    midnight = _DAY + dt.timedelta(days=1)

    # Pure red (CCT ~1000 K) with higher sleep_color_temp (2000 K) clamps at 2000 K.
    clamped = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=3000,
        sleep_color_temp=2000,
        sleep_rgb_color=(255, 0, 0),
    )
    for fraction in (0.1, 0.3, 0.6, 1.0):
        result = clamped.brightness_and_color(
            sunset + (midnight - sunset) * fraction,
            is_sleep=False,
        )
        assert 2000 <= result["color_temp_kelvin"] <= 3000
    assert (
        clamped.brightness_and_color(midnight, is_sleep=False)["color_temp_kelvin"]
        == 2000
    )

    # Warm amber (~2080 K) with sleep_color_temp=1000 K stays matched to ~2080 K.
    amber = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=3000,
        sleep_color_temp=1000,
        sleep_rgb_color=(255, 140, 40),
    )
    at_midnight = amber.brightness_and_color(midnight, is_sleep=False)
    expected_amber_cct = color_xy_to_cct(*color_RGB_to_xy(255, 140, 40))
    assert abs(at_midnight["color_temp_kelvin"] - expected_amber_cct) <= 25


def test_adapt_until_sleep_rgb_edge_configurations():
    """Equal, narrow, sleep-mode, and disabled configs stay well-behaved."""
    sunset = _DAY.replace(hour=18)
    evening = sunset + dt.timedelta(hours=3)
    noon = _DAY.replace(hour=12)

    # Equal min_color_temp and sleep_color_temp stays fixed.
    equal = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=2700,
        sleep_color_temp=2700,
    )
    assert (
        equal.brightness_and_color(evening, is_sleep=False)["color_temp_kelvin"] == 2700
    )

    # Very narrow inverted interval (start quantization straddles sleep_color_temp).
    narrow = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=2701,
        sleep_color_temp=2704,
        sleep_rgb_color=(51, 84, 203),
    )
    narrow_res = narrow.brightness_and_color(evening, is_sleep=False)
    assert 2701 <= narrow_res["color_temp_kelvin"] <= 2704

    # Disabled transition_until_sleep, daytime, and sleep mode are unaffected.
    disabled = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        adapt_until_sleep=False,
        min_color_temp=3000,
        sleep_color_temp=1000,
    )
    assert (
        disabled.brightness_and_color(evening, is_sleep=False)["color_temp_kelvin"]
        == 3000
    )
    assert not disabled.brightness_and_color(evening, is_sleep=False)["force_rgb_color"]

    enabled = dataclasses.replace(disabled, adapt_until_sleep=True)
    assert (
        enabled.brightness_and_color(noon, is_sleep=False)["color_temp_kelvin"] == 6500
    )
    asleep = enabled.brightness_and_color(evening, is_sleep=True)
    assert asleep["color_temp_kelvin"] == 1000
    assert asleep["rgb_color"] == enabled.sleep_rgb_color


def test_cct_search_finds_global_minimum_near_6600k_breakpoint():
    """CCT search finds the global minimum near ~6558 K rather than ~9755 K."""
    cct = color_xy_to_cct(*color_RGB_to_xy(45, 120, 0))
    assert 6500 <= cct <= 6600

    settings = dataclasses.replace(
        _fixed_day_settings("default", 0, 3600, rgb=True),
        min_color_temp=8000,
        max_color_temp=9000,
        sleep_color_temp=1000,
        sleep_rgb_color=(45, 120, 0),
    )
    midnight = _DAY + dt.timedelta(days=1)
    at_midnight = settings.brightness_and_color(midnight, is_sleep=False)
    assert 6500 <= at_midnight["color_temp_kelvin"] <= 6600
