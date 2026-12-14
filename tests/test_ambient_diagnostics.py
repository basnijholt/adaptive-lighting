"""Test signed signal attribution for the AL daylight explanation."""

from dataclasses import fields

import pytest
from homeassistant.components.adaptive_lighting.ambient import (
    AmbientWeights,
    ambient_adjustment,
)


def _explain(weights, **options):
    """Check the diagnostic path against the exact result used by the lights."""
    settings = {
        "weights": weights,
        "elevation": 15,
        "azimuth": 90,
        "rising": True,
        "condition": "sunny",
        "cloud": 0,
        "hour": 13,
        "span": 20,
        "curve": "linear",
        **options,
    }
    details = {"previous_contribution": 7.0}
    result = ambient_adjustment(**settings, details=details)
    assert result == ambient_adjustment(**settings)
    assert set(details) <= {field.name for field in fields(AmbientWeights)}
    assert all(details.values())
    span = settings["span"]
    assert result == pytest.approx(max(-span, min(span, sum(details.values()))))
    return result, details


@pytest.mark.parametrize("sign", [1, -1])
def test_saturated_contributions_are_visible_before_clipping(sign):
    result, details = _explain(
        AmbientWeights(sun=sign, east=sign, midday=-0.25 * sign),
        span=500,
    )
    assert result == sign * 500
    assert details == {"sun": sign * 500, "east": sign * 500, "midday": -sign * 125}


@pytest.mark.parametrize(
    ("hour", "parts"),
    [
        (0, {}),
        (4, {"morning": 10}),
        (8, {"morning": 20}),
        (10.5, {"morning": 10, "midday": -10}),
        (13, {"midday": -20}),
        (15.5, {"midday": -10, "evening": 5}),
        (18, {"evening": 10}),
        (21, {"evening": 5}),
        (24, {}),
    ],
)
def test_clock_parts_are_separate_even_if_they_cancel(hour, parts):
    _, details = _explain(
        AmbientWeights(morning=1, midday=-1, evening=0.5),
        hour=hour,
    )
    assert details == parts


@pytest.mark.parametrize(
    ("azimuth", "parts"),
    [
        (45, {"north": 2.5, "east": -2.5}),
        (135, {"east": -2.5, "south": 2.5}),
        (225, {"south": 2.5, "west": -2.5}),
        (315, {"west": -2.5, "north": 2.5}),
        (None, {}),
    ],
)
def test_facades_share_the_attenuated_solar_input(azimuth, parts):
    _, details = _explain(
        AmbientWeights(north=1, east=-1, south=1, west=-1, sun=-1, cloud=0.25),
        azimuth=azimuth,
        elevation=7.5,
        condition="partlycloudy",
        cloud=None,
    )
    assert details == {"sun": -5, "cloud": 2.5, **parts}


@pytest.mark.parametrize("curve", ["linear", "logarithmic", "tanh"])
def test_cloud_curve_affects_both_terms(curve):
    _, details = _explain(AmbientWeights(cloud=1, sun=1), cloud=25, curve=curve)
    assert set(details) == {"cloud", "sun"}
    assert details["sun"] + details["cloud"] == pytest.approx(20)


@pytest.mark.parametrize(
    ("elevation", "rising", "parts"),
    [
        (30, True, {"elevation": 10}),
        (0, True, {"sunrise": 20}),
        (0, False, {"sunset": -10}),
        (-3, False, {"sunset": -5, "twilight": -10}),
        (-3, True, {"sunrise": 10}),
        (-3, None, {}),
        (None, False, {}),
    ],
)
def test_solar_geometry_and_twilight_are_independent(elevation, rising, parts):
    _, details = _explain(
        AmbientWeights(elevation=1, sunrise=1, sunset=-0.5, twilight=-1),
        elevation=elevation,
        rising=rising,
    )
    assert details == pytest.approx(parts)


@pytest.mark.parametrize(
    ("condition", "parts"),
    [
        ("FOG", {"fog": 5}),
        ("rainy", {"precipitation": -10}),
        ("unknown", {}),
    ],
)
def test_available_inputs_can_contribute_without_sun(condition, parts):
    _, details = _explain(
        AmbientWeights(lux=-1, uv=0.5, fog=0.25, precipitation=-0.5, sun=1),
        condition=condition,
        elevation=None,
        uv_index="4",
        light_factor=0.5,
    )
    assert details == {"lux": -10, "uv": 5, **parts}


def test_no_stale_or_zero_terms_are_retained():
    assert _explain(AmbientWeights()) == (0, {})
    assert _explain(AmbientWeights(sun=1), span=0) == (0, {})
    assert _explain(AmbientWeights(uv=1), uv_index="nan") == (0, {})
