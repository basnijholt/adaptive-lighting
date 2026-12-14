"""Signed adjustment of the AL brightness target."""

import math

import pytest
from homeassistant.components.adaptive_lighting.ambient import (
    AmbientWeights,
    ambient_adjustment,
)


def _adjust(
    weights,
    *,
    elevation=15,
    azimuth=90,
    rising=False,
    condition="sunny",
    cloud=None,
    hour=13,
    span=20,
    curve="linear",
    uv_index=None,
    light_factor=None,
):
    return ambient_adjustment(
        elevation,
        azimuth,
        rising,
        condition,
        cloud,
        hour,
        weights=weights,
        span=span,
        curve=curve,
        uv_index=uv_index,
        light_factor=light_factor,
    )


def test_neutral_and_clamping_after_sum():
    assert _adjust(AmbientWeights(), cloud=30) == 0
    assert _adjust(AmbientWeights(), condition="fog", elevation=-6) == 0
    assert _adjust(AmbientWeights(sun=1), span=0) == 0
    assert _adjust(AmbientWeights(sun=1, east=1), span=17) == 17
    assert _adjust(AmbientWeights(sun=-1, east=-1)) == -20
    assert _adjust(AmbientWeights(sun=1, east=0.5, midday=-1)) == 10


@pytest.mark.parametrize(
    ("elevation", "condition", "cloud", "points"),
    [
        (-1, "sunny", 0, 0),
        (0, "sunny", 0, 0),
        (5, "sunny", 0, 20 / 3),
        (7.5, "partlycloudy", "25", 7.5),
        (15, "sunny", 0, 20),
        (85, "sunny", None, 20),
        (15, "sunny", 100, 0),
        (15, "cloudy", 0, 0),
        (15, "fog", None, 0),
        (15, "unavailable", None, 0),
    ],
)
def test_sun_and_windows_share_direct_light(elevation, condition, cloud, points):
    for weights, sign in [(AmbientWeights(sun=1), 1), (AmbientWeights(east=-1), -1)]:
        assert _adjust(
            weights,
            elevation=elevation,
            condition=condition,
            cloud=cloud,
        ) == pytest.approx(sign * points)


@pytest.mark.parametrize(
    ("weights", "azimuth", "points"),
    [
        (AmbientWeights(north=1), 359, 20 * 89 / 90),
        (AmbientWeights(north=1), 1, 20 * 89 / 90),
        (AmbientWeights(east=-1), 90, -20),
        (AmbientWeights(south=1), 180, 20),
        (AmbientWeights(west=1), 270, 20),
        (AmbientWeights(west=1), 225, 10),
        (AmbientWeights(west=1), 180, 0),
        (AmbientWeights(west=1), 90, 0),
        (AmbientWeights(north=1, west=-1), 315, 0),
    ],
)
def test_window_direction(weights, azimuth, points):
    assert _adjust(weights, azimuth=azimuth) == pytest.approx(points)


@pytest.mark.parametrize(
    "cloud",
    [None, "nan", math.inf, "unknown", False, -1, 101, [], 10**500],
)
def test_invalid_coverage_uses_condition(cloud):
    weights = AmbientWeights(cloud=-1)
    assert _adjust(weights, condition="partlycloudy", cloud=cloud) == -10
    assert _adjust(weights, condition="cloudy", cloud=cloud) == -20
    assert _adjust(weights, condition="windy-variant", cloud=cloud) == -20
    assert _adjust(weights, condition="fog", cloud=cloud) == 0
    assert _adjust(AmbientWeights(sun=1), condition="partlycloudy", cloud=cloud) == 10


@pytest.mark.parametrize(
    ("curve", "opacity"),
    [
        ("linear", 0.25),
        ("logarithmic", math.log10(3.25)),
        ("tanh", 0.5 - 0.5 * math.tanh(1) / math.tanh(2)),
    ],
)
def test_cloud_curve_controls_opacity_and_direct_sun(curve, opacity):
    assert _adjust(
        AmbientWeights(cloud=1),
        condition="cloudy",
        cloud=25,
        curve=curve,
    ) == pytest.approx(20 * opacity)
    assert _adjust(AmbientWeights(sun=1), cloud=25, curve=curve) == pytest.approx(
        20 * (1 - opacity),
    )


@pytest.mark.parametrize(
    "condition",
    ["rainy", "pouring", "snowy", "snowy-rainy", "lightning-rainy", "hail"],
)
def test_fog_and_precipitation_are_independent(condition):
    weights = AmbientWeights(fog=0.5, precipitation=-0.5, cloud=0.25)
    assert _adjust(weights, condition=condition) == -10
    assert _adjust(weights, condition="fog") == 10
    assert _adjust(weights, condition="fog", cloud=50) == 12.5
    assert _adjust(weights, condition="lightning") == 0


@pytest.mark.parametrize(
    ("elevation", "rising", "points"),
    [
        (1, False, 0),
        (0, False, 0),
        (-3, False, -10),
        (-6, False, -20),
        (-30, False, -20),
        (-3, True, 0),
        (-3, None, 0),
    ],
)
def test_twilight_only_while_sun_descends(elevation, rising, points):
    assert (
        _adjust(
            AmbientWeights(twilight=-1),
            elevation=elevation,
            rising=rising,
            condition="",
        )
        == points
    )


@pytest.mark.parametrize(
    ("hour", "points"),
    [
        (0, 0),
        (4, 10),
        (8, 20),
        (10.5, 5),
        (13, -10),
        (15.5, -2.5),
        (18, 5),
        (21, 2.5),
        (24, 0),
    ],
)
def test_local_clock_interpolation(hour, points):
    weights = AmbientWeights(morning=1, midday=-0.5, evening=0.25)
    assert _adjust(weights, hour=hour, condition="") == pytest.approx(points)


@pytest.mark.parametrize(
    ("elevation", "condition", "cloud", "brightness"),
    [
        (10, "sunny", 25, 95),
        (5, "fog", 65, 90),
        (-3.3, "partlycloudy", 30, 79),
        (-4.8, "partlycloudy", 30, 74),
        (-12, "clear-night", 20, 70),
    ],
)
def test_sun_and_dusk_preview(elevation, condition, cloud, brightness):
    weights = AmbientWeights(sun=0.5, twilight=-1)
    points = _adjust(weights, elevation=elevation, condition=condition, cloud=cloud)
    assert round(90 + points) == brightness


@pytest.mark.parametrize(
    ("uv", "points"),
    [
        (None, 0),
        ("unknown", 0),
        (True, 0),
        (-1, 0),
        (float("inf"), 0),
        (0, 0),
        ("0.2", 0.5),
        (4, 10),
        (8, 20),
        (14, 20),
    ],
)
def test_uv_is_independent_of_lux_and_solar_coordinates(uv, points):
    assert _adjust(AmbientWeights(uv=1), elevation=None, uv_index=uv) == points
    assert _adjust(AmbientWeights(lux=1), uv_index=uv, light_factor=0.25) == 5


@pytest.mark.parametrize(
    ("elevation", "points"),
    [(None, 0), (-6, 0), (0, 0), (30, 10), (90, 20)],
)
def test_elevation_does_not_require_sunny_weather(elevation, points):
    assert _adjust(
        AmbientWeights(elevation=-1),
        elevation=elevation,
        condition="fog",
    ) == pytest.approx(-points)


@pytest.mark.parametrize(
    ("elevation", "points"),
    [(None, 0), (-7, 0), (-6, 0), (-3, 10), (0, 20), (7.5, 10), (15, 0), (30, 0)],
)
def test_rising_and_setting_use_opposite_halves_of_the_day(elevation, points):
    weights = AmbientWeights(sunrise=1, sunset=-1)
    assert _adjust(weights, elevation=elevation, rising=True) == points
    assert _adjust(weights, elevation=elevation, rising=False) == -points
    assert _adjust(weights, elevation=elevation, rising=None) == 0


def test_signed_solar_inputs_share_the_total_limit():
    weights = AmbientWeights(lux=1, uv=1, elevation=-0.5)
    assert _adjust(weights, elevation=90, uv_index=4, light_factor=0.5) == 10
    assert _adjust(weights, elevation=90, uv_index=8, light_factor=1) == 20
    assert _adjust(weights, elevation=None, uv_index=None, light_factor=None) == 0
