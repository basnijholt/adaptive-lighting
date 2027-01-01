"""Check outdoor lux estimates, window effects and elapsed-time filtering."""

import math

import pytest
from homeassistant.components.adaptive_lighting.virtual_daylight import (
    VirtualDaylight,
    estimate_daylight,
)
from homeassistant.components.adaptive_lighting.window_daylight import parse_facades


def _estimate(
    elevation=5,
    azimuth=90,
    condition="sunny",
    cloud=None,
    windows="",
    reference=10000,
):
    return estimate_daylight(
        elevation,
        azimuth,
        condition,
        cloud,
        facades=parse_facades(windows),
        reference=reference,
    )


@pytest.mark.parametrize(
    ("elevation", "lux"),
    [
        (-30, 0),
        (-12, 0),
        (-6, 3),
        (-5, 11),
        (-2.9, round(math.sqrt(10.8 * 453))),
        (-0.8, 453),
        (-0.4, round(math.sqrt(453 * 732))),
        (0, 732),
        (2.5, 2746),
        (5, 4760),
        (7.5, 7830),
        (10, 10900),
        (15, 18600),
        (30, 47000),
        (50, 85000),
        (70, 113000),
        (90, 124000),
    ],
)
def test_clear_sky_and_interpolation(elevation, lux):
    assert _estimate(elevation) == (lux, min(1, lux / 10000))


@pytest.mark.parametrize(
    ("condition", "cloud", "lux"),
    [
        ("unknown", 100, 4760),
        ("unavailable", 100, 4760),
        ("", None, 4760),
        ("partlycloudy", None, 4314),
        ("partlycloudy", "bad", 4314),
        ("partlycloudy", True, 4314),
        ("cloudy", math.nan, 1190),
        ("cloudy", 101, 1190),
        ("windy-variant", -1, 1190),
        ("cloudy", 0, 4760),
        ("sunny", "50", 4314),
        ("fog", 100, 714),
        ("lightning", 100, 1190),
        ("pouring", 100, 952),
        ("rainy", 0, 952),
        ("snowy", None, 952),
        ("hail", 50, 952),
    ],
)
def test_cloud_fallback_and_weather_caps(condition, cloud, lux):
    assert _estimate(condition=condition, cloud=cloud) == (lux, lux / 10000)


@pytest.mark.parametrize(
    ("azimuth", "windows", "exposure"),
    [
        (90, "", 1),
        (90, "90:1:90", 1),
        (90, "270:1:90", 0.2),
        (45, "90:1:90", 0.6),
        (45, "90:1:45", 0.2),
        (359, "0:1:10", 0.92),
        (90, "90:1:90,270:3:90", 0.4),
        (90, "90:1e308:90,270:1e308:90", 0.6),
        (90, "270:0:90", 1),
        (None, "270:1:90", 1),
        (math.nan, "270:1:90", 1),
    ],
)
def test_direction_only_changes_room_signal(azimuth, windows, exposure):
    lux, factor = _estimate(azimuth=azimuth, windows=windows)
    assert lux == 4760
    assert factor == pytest.approx(0.476 * exposure)


def test_lux_reference_applies_after_exposure():
    assert _estimate(reference=4000) == (4760, 1)
    assert _estimate(reference=4000, windows="270:1:90") == pytest.approx((4760, 0.238))


def test_diffuse_light_at_low_elevation_and_in_cloud():
    windows = "270:1:90"
    assert _estimate(-0.8, windows=windows) == (453, 0.0453)
    assert _estimate(2.5, windows=windows) == pytest.approx((2746, 0.2746 * 0.6))
    assert _estimate(cloud=50, windows=windows) == pytest.approx((4314, 0.4314 * 0.3))
    assert _estimate(cloud=100, windows=windows) == (1190, 0.119)
    assert _estimate(condition="fog", windows=windows) == (714, 0.0714)


def test_filter_starts_immediately_and_clears_on_missing_sun():
    model = VirtualDaylight()
    assert model.value is None
    assert model.update(0.2, 0, smoothing=60, hysteresis=5) == 0.2
    assert model.update(0.9, 60, smoothing=60, hysteresis=5) == 0.2
    assert model.update(None, 90, smoothing=60, hysteresis=5) is None
    assert model.value is None
    assert model.update(0.3, 100, smoothing=60, hysteresis=5) == 0.3


def test_previous_target_applies_for_elapsed_interval():
    model = VirtualDaylight()
    assert model.update(0, 0, smoothing=60, hysteresis=0) == 0
    assert model.update(1, 120, smoothing=60, hysteresis=0) == 0
    step = 1 - math.exp(-1)
    assert model.update(0.2, 180, smoothing=60, hysteresis=0) == pytest.approx(step)
    assert model.update(0.2, 240, smoothing=60, hysteresis=0) == pytest.approx(
        step + step * (0.2 - step),
    )

    # Duplicate events even very close to an endpoint cannot advance time.
    model.update(0.0001, 300, smoothing=0, hysteresis=0)
    model.update(0, 300, smoothing=60, hysteresis=0)
    assert model.update(0, 300, smoothing=60, hysteresis=0) == 0.0001


@pytest.mark.parametrize("ticks", [[60], [15, 30, 45, 60], [30, 30, 25, 60]])
def test_ewma_independent_of_sample_frequency(ticks):
    model = VirtualDaylight()
    model.update(1, 0, smoothing=60, hysteresis=0)
    model.update(0, 0, smoothing=60, hysteresis=0)
    for now in ticks:
        model.update(0, now, smoothing=60, hysteresis=0)
    assert model.value == pytest.approx(math.exp(-1))


def test_hysteresis_compares_to_last_published_value():
    model = VirtualDaylight()
    assert model.update(0.30, 0, smoothing=0, hysteresis=5) == 0.30
    assert model.update(0.34, 0, smoothing=0, hysteresis=5) == 0.30
    assert model.update(0.35, 0, smoothing=0, hysteresis=5) == 0.35
    assert model.update(0.32, 0, smoothing=0, hysteresis=5) == 0.35
    assert model.update(0.31, 0, smoothing=0, hysteresis=0) == 0.31


def test_smoothing_accumulates_inside_deadband():
    model = VirtualDaylight()
    model.update(0, 0, smoothing=60, hysteresis=10)
    model.update(1, 0, smoothing=60, hysteresis=10)
    assert model.update(1, 5, smoothing=60, hysteresis=10) == 0
    assert model.update(1, 10, smoothing=60, hysteresis=10) == pytest.approx(
        1 - math.exp(-10 / 60),
    )


@pytest.mark.parametrize(("start", "target"), [(0.02, 0), (0.98, 1)])
@pytest.mark.parametrize("smoothing", [0, 60])
def test_deadband_does_not_block_fully_dark_or_bright(start, target, smoothing):
    model = VirtualDaylight()
    model.update(start, 0, smoothing=smoothing, hysteresis=5)
    model.update(target, 0, smoothing=smoothing, hysteresis=5)
    assert model.update(target, 600, smoothing=smoothing, hysteresis=5) == target
