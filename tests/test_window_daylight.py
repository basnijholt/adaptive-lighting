"""Directional daylight model and filter tests using synthetic observations."""

import pytest
from homeassistant.components.adaptive_lighting.window_daylight import (
    WeatherWeights,
    WindowDaylight,
    parse_facades,
    weighted_facades,
)

SETTINGS = {
    "facades": parse_facades("90:1.55:90"),
    "calibration": 0.0,
    "rise": 0.30,
    "fall": 0.14,
    "minimum": 0.70,
    "maximum": 1.00,
}


def test_parse_facades():
    assert parse_facades("  ") == ()
    assert parse_facades(" 90 : 0.95 : 85 , 360:0.5:20 ") == (
        (90, 0.95, 85),
        (0, 0.5, 20),
    )


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        [90, 2, 90],
        "east",
        "10:5",
        "0:1:5:4",
        "0:1:45,",
        "-1:1:25",
        "361:1:25",
        "90:-1:10",
        "90:nan:90",
        "90:inf:90",
        "NaN:1:90",
        "0:1:0",
        "0:1:181",
        ",".join(["0:1:90"] * 17),
    ],
)
def test_invalid_facade_strings(invalid):
    with pytest.raises(ValueError, match=r"window|Window|azimuth"):
        parse_facades(invalid)


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        ("pouring", 0.92),
        ("lightning-rainy", 0.92),
        ("rainy", 0.92),
        ("snowy-rainy", 0.92),
        ("hail", 0.92),
        ("snowy", 0.88),
        ("lightning", 0.88),
        ("fog", 0.88),
        ("cloudy", 0.85),
        ("windy-variant", 0.85),
        ("partlycloudy", 0.78),
        ("windy", 0.78),
        ("sunny", 0.70),
        ("clear-night", 0.70),
        ("exceptional", 0.82),
        (None, 0.82),
    ],
)
def test_weather_penalty(condition, expected):
    assert WindowDaylight().update(90, 90, condition, 0, **SETTINGS) == expected


def test_directional_gain_clips_and_wraps_at_north():
    settings = {**SETTINGS, "facades": parse_facades("0:1.55:90")}
    assert WindowDaylight().update(90, 359, "sunny", 0, **settings) == 0.701
    assert WindowDaylight().update(90, 1, "sunny", 0, **settings) == 0.701
    assert WindowDaylight().update(90, 180, "sunny", 0, **settings) == 0.78
    assert (
        WindowDaylight().update(
            90,
            1,
            "sunny",
            0,
            **{**settings, "facades": ()},
        )
        == 0.78
    )
    assert (
        WindowDaylight().update(
            90,
            0,
            "sunny",
            0,
            **{**settings, "facades": parse_facades("0:3:90")},
        )
        == 0.70
    )


def test_low_sun_and_missing_observations():
    model = WindowDaylight()
    assert model.update(-5, 90, "sunny", 0, **SETTINGS) == 0.888
    assert WindowDaylight().update(10, 90, "sunny", 0, **SETTINGS) == 0.837
    assert WindowDaylight().update(20, 90, "sunny", 0, **SETTINGS) == 0.784
    assert (
        WindowDaylight().update(
            None,
            float("nan"),
            None,
            "bad",
            **{**SETTINGS, "calibration": -0.15},
        )
        == 0.878
    )
    assert (
        WindowDaylight().update(
            90,
            90,
            "sunny",
            0,
            **{**SETTINGS, "calibration": -0.15},
        )
        == 0.70
    )


def test_response_deadband_duplicate_signals_and_startup():
    model = WindowDaylight()
    assert model.update(90, 90, "sunny", 0, **SETTINGS) == 0.70
    assert model.update(90, 90, "rainy", 100, **SETTINGS) == 0.79
    assert model.raw == 1
    assert model.update(90, 90, "rainy", 100, **SETTINGS) == 0.79
    assert model.update(90, 90, "sunny", 0, **SETTINGS) == 0.777
    # No weather change in a new packet. The raw value still rounds to 0.700.
    assert model.update(90, 90, "sunny", 0.1, **SETTINGS) == 0.777
    restored = WindowDaylight()
    restored.restore("0.700", "0.777")
    assert restored.update(90, 90, "sunny", 0, **SETTINGS) == 0.777
    assert restored.update(90, 90, "sunny", 0, force=True, **SETTINGS) == 0.766
    # At a difference of 0.066 the proposed fall is 0.00924, below the deadband.
    assert restored.update(90, 90, "sunny", 0, force=True, **SETTINGS) == 0.766


def test_restore_invalid_data_and_changed_bounds():
    model = WindowDaylight()
    model.restore("NaN", "unavailable")
    assert model.raw is model.filtered is None
    assert model.update(90, 90, "sunny", 0, **SETTINGS) == 0.70
    model.restore(1, 0.65)
    assert model.update(90, 90, "rainy", 100, **SETTINGS) == 0.755


def test_cardinal_sliders_override_weights_without_losing_angles():
    facades = parse_facades("90:0.95:85,180:0.95:95,270:1.20:85,225:0.5:40")
    assert weighted_facades(facades, {}) == facades
    assert (
        weighted_facades(facades, {90: -0.05, 180: -0.05, 270: 0.20, 0: -1}) == facades
    )
    assert weighted_facades((), {0: -1, 90: 0, 270: 1}) == (
        (90, 1, 90),
        (270, 2, 90),
    )
    assert weighted_facades(facades, {270: -1})[2] == (270, 0, 85)


def test_cardinal_slider_distributes_total_weight_among_matching_windows():
    assert weighted_facades(parse_facades("0:1:45,0:3:85"), {0: 1}) == (
        (0, 0.5, 45),
        (0, 1.5, 85),
    )
    assert weighted_facades(parse_facades("0:0:45,0:0:85"), {0: 1}) == (
        (0, 1, 45),
        (0, 1, 85),
    )
    assert weighted_facades(parse_facades("0:1.7e308:45,0:1.7e308:85"), {0: 1}) == (
        (0, 1, 45),
        (0, 1, 85),
    )


def weighted_demand(condition="sunny", coverage=0, **weights):
    """Measure the unfiltered effect away from the two factor limits."""
    return WindowDaylight().update(
        90,
        90,
        condition,
        coverage,
        **{**SETTINGS, "minimum": 0, "calibration": -0.15},
        weights=WeatherWeights(**weights),
    )


def test_weighted_cloud_percentage_and_condition():
    assert weighted_demand("cloudy", 50) == 0.74
    # Above neutral, increase only the percentage term if the provider supplies it.
    assert weighted_demand("cloudy", 50, cloud=1) == 0.78
    assert weighted_demand("cloudy", 0, cloud=1) == 0.70
    assert weighted_demand("cloudy", None, cloud=1) == 0.85
    for coverage in (None, "unavailable", 0, 50, 100):
        assert weighted_demand("cloudy", coverage, cloud=-1) == weighted_demand()


@pytest.mark.parametrize(
    "condition",
    ["fog", "snowy", "rainy", "snowy-rainy", "hail", "pouring", "lightning-rainy"],
)
def test_independent_condition_weights(condition):
    name = "fog" if condition == "fog" else "precipitation"
    other = "precipitation" if name == "fog" else "fog"
    normal = weighted_demand(condition)
    clear = weighted_demand()
    assert weighted_demand(condition, **{name: -1}) == clear
    assert weighted_demand(condition, **{name: 1}) == pytest.approx(2 * normal - clear)
    assert weighted_demand(condition, **{other: -1}) == normal


@pytest.mark.parametrize("condition", ["windy", "exceptional", None, "lightning"])
def test_other_conditions_are_independent_of_fog_precipitation_and_cloud(condition):
    assert weighted_demand(
        condition,
        cloud=1,
        fog=-1,
        precipitation=-1,
    ) == weighted_demand(condition)


def test_solar_weight_changes_only_the_solar_height_term():
    assert weighted_demand(sun=-1) == 0.69
    assert weighted_demand(sun=1) == 0.41
    east = parse_facades("90:1:85")
    settings = {**SETTINGS, "minimum": 0, "facades": east}
    for elevation in (0, -4):
        assert WindowDaylight().update(
            elevation,
            90,
            "sunny",
            0,
            **settings,
            weights=WeatherWeights(sun=-1),
        ) == WindowDaylight().update(
            elevation,
            90,
            "sunny",
            0,
            **settings,
            weights=WeatherWeights(sun=1),
        )


@pytest.mark.parametrize("curve", ["linear", "logarithmic", "tanh"])
def test_cloud_curves_are_bounded_monotonic_and_preserve_endpoints(curve):
    observed = [weighted_demand(coverage=c, curve=curve) for c in range(0, 101, 10)]
    assert sorted(observed) == observed
    assert observed[0] == weighted_demand(coverage=0)
    assert observed[-1] == weighted_demand(coverage=100)
    linear_low = weighted_demand(coverage=10)
    linear_high = weighted_demand(coverage=90)
    if curve == "tanh":
        assert observed[1] < linear_low
        assert observed[-2] > linear_high
    if curve == "logarithmic":
        assert observed[1] > linear_low
        assert observed[-2] > linear_high
