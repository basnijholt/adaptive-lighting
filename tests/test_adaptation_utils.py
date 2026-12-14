"""Tests for Adaptive Lighting utils."""

from unittest.mock import Mock

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes,
    ServiceData,
    _create_service_call_data_iterator,
    _has_relevant_service_data_attributes,
    _remove_redundant_attributes,
    _split_service_call_data,
    get_light_control_attributes,
    has_brightness_attribute,
    has_color_attribute,
    has_effect_attribute,
    manual_control_event_attribute_to_flags,
    prepare_adaptation_data,
    rgb_comparison_target,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_FLASH,
    ATTR_HS_COLOR,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    ColorMode,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_ON
from homeassistant.core import Context, State
from homeassistant.util.color import (
    color_hs_to_RGB,
    color_hs_to_xy,
    color_RGB_to_xy,
    color_xy_to_RGB,
)


@pytest.mark.parametrize(
    ("input_data", "expected_data_list"),
    [
        (
            {"foo": 1},
            [],
        ),
        (
            {ATTR_BRIGHTNESS: 10},
            [{ATTR_BRIGHTNESS: 10}],
        ),
        (
            {ATTR_COLOR_TEMP_KELVIN: 3500},
            [{ATTR_COLOR_TEMP_KELVIN: 3500}],
        ),
        (
            {ATTR_ENTITY_ID: "foo", ATTR_BRIGHTNESS: 10},
            [{ATTR_ENTITY_ID: "foo", ATTR_BRIGHTNESS: 10}],
        ),
        (
            {ATTR_BRIGHTNESS: 10, ATTR_COLOR_TEMP_KELVIN: 3500},
            [{ATTR_BRIGHTNESS: 10}, {ATTR_COLOR_TEMP_KELVIN: 3500}],
        ),
        (
            {ATTR_BRIGHTNESS: 10, ATTR_COLOR_TEMP_KELVIN: 3500, ATTR_TRANSITION: 2},
            [
                {ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 1},
                {ATTR_COLOR_TEMP_KELVIN: 3500, ATTR_TRANSITION: 1},
            ],
        ),
        (
            {ATTR_TRANSITION: 1},
            [],
        ),
    ],
    ids=[
        "remove irrelevant attributes",
        "brightness only yields one service call",
        "color only yields one service call",
        "include entity ID",
        "brightness and color are split into two with brightness first",
        "transition time is distributed among service calls",
        "ignore transition time without service calls",
    ],
)
async def test_split_service_call_data(input_data, expected_data_list):
    """Test splitting of service call data."""
    assert _split_service_call_data(input_data) == expected_data_list


@pytest.mark.parametrize(
    ("supported_modes", "expected"),
    [
        ([ColorMode.XY], color_xy_to_RGB(*color_RGB_to_xy(80, 0, 0))),
        ([ColorMode.XY, ColorMode.HS], (255, 0, 0)),
        ([ColorMode.HS, ColorMode.RGB], (80, 0, 0)),
    ],
)
def test_rgb_comparison_target(supported_modes, expected):
    """Use the same native mode that HA selects to send the RGB target."""
    assert (
        rgb_comparison_target((80, 0, 0), {ATTR_SUPPORTED_COLOR_MODES: supported_modes})
        == expected
    )


@pytest.mark.parametrize(
    ("service_data", "state", "service_data_expected"),
    [
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
            State("light.test", STATE_ON),
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
            State("light.test", STATE_ON, {ATTR_BRIGHTNESS: 10}),
            {ATTR_ENTITY_ID: "light.test", ATTR_TRANSITION: 2},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
            State("light.test", STATE_ON, {ATTR_BRIGHTNESS: 13}),
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 230, ATTR_TRANSITION: 2},
            State("light.test", STATE_ON, {ATTR_BRIGHTNESS: 229}),
            {ATTR_ENTITY_ID: "light.test", ATTR_TRANSITION: 2},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 230, ATTR_TRANSITION: 2},
            State("light.test", STATE_ON, {ATTR_BRIGHTNESS: 227}),
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 230, ATTR_TRANSITION: 2},
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_COLOR_TEMP_KELVIN: 5500,
                ATTR_TRANSITION: 2,
            },
            State("light.test", STATE_ON, {ATTR_COLOR_TEMP_KELVIN: 5495}),
            {ATTR_ENTITY_ID: "light.test", ATTR_TRANSITION: 2},
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_COLOR_TEMP_KELVIN: 5500,
                ATTR_TRANSITION: 2,
            },
            State("light.test", STATE_ON, {ATTR_COLOR_TEMP_KELVIN: 5524}),
            {ATTR_ENTITY_ID: "light.test", ATTR_TRANSITION: 2},
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_COLOR_TEMP_KELVIN: 6500,
                ATTR_TRANSITION: 2,
            },
            State("light.test", STATE_ON, {ATTR_COLOR_TEMP_KELVIN: 6494}),
            {ATTR_ENTITY_ID: "light.test", ATTR_TRANSITION: 2},
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_COLOR_TEMP_KELVIN: 5500,
                ATTR_TRANSITION: 2,
            },
            State("light.test", STATE_ON, {ATTR_COLOR_TEMP_KELVIN: 5400}),
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_COLOR_TEMP_KELVIN: 5500,
                ATTR_TRANSITION: 2,
            },
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_HS_COLOR: (30.0, 40.0)},
            State("light.test", STATE_ON, {ATTR_HS_COLOR: (30.0, 40.0)}),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10},
            State("light.test", STATE_ON, {ATTR_BRIGHTNESS: None}),
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: [255, 38, 0]},
            State("light.test", STATE_ON, {ATTR_RGB_COLOR: (255, 38, 0)}),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: [255, 38, 0]},
            State(
                "light.test",
                STATE_ON,
                {
                    ATTR_COLOR_MODE: ColorMode.XY,
                    ATTR_RGB_COLOR: (255, 42, 3),
                    ATTR_XY_COLOR: (0.691, 0.307),
                },
            ),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State(
                "light.test",
                STATE_ON,
                {ATTR_RGB_COLOR: (255, 56, 0), ATTR_XY_COLOR: (0.682, 0.315)},
            ),
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State(
                "light.test",
                STATE_ON,
                {ATTR_RGB_COLOR: (255, 42, 3), ATTR_XY_COLOR: (0.6925, 0.3055)},
            ),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State(
                "light.test",
                STATE_ON,
                {ATTR_RGB_COLOR: (255, 42, 3), ATTR_XY_COLOR: (0.694, 0.304)},
            ),
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State("light.test", STATE_ON, {ATTR_RGB_COLOR: (255, 40, 1)}),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State(
                "light.test",
                STATE_ON,
                {ATTR_RGB_COLOR: (255, 40, 1), ATTR_XY_COLOR: None},
            ),
            {ATTR_ENTITY_ID: "light.test"},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State("light.test", STATE_ON, {ATTR_RGB_COLOR: (255, 44, 0)}),
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State("light.test", STATE_ON, {ATTR_RGB_COLOR: (255, 56, 0)}),
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
            State("light.test", STATE_ON, {ATTR_RGB_COLOR: None}),
            {ATTR_ENTITY_ID: "light.test", ATTR_RGB_COLOR: (255, 38, 0)},
        ),
    ],
    ids=[
        "pass all attributes on empty state",
        "remove attributes whose values equal the state",
        "keep attributes whose values differ from the state",
        "remove brightness within quantization tolerance (0-99 device scale)",
        "keep brightness outside quantization tolerance",
        "remove color temp within one mired (round-converting integration)",
        "remove color temp within one mired (floor-converting HA core helpers)",
        "remove color temp within one mired (6500 K)",
        "keep color temp more than one mired away",
        "remove non-numeric attributes on exact equality",
        "keep attribute when state value is None",
        "remove rgb color given as a list on equal tuple",
        "remove rgb color whose reported xy matches (xy light rounds rgb)",
        "keep rgb color whose reported xy differs",
        "remove rgb color whose reported xy is within tolerance",
        "keep rgb color whose reported xy is just outside tolerance",
        "remove nearby rgb color through derived xy (no reported xy)",
        "remove nearby rgb color through derived xy (reported xy is None)",
        "keep rgb color just outside tolerance through derived xy",
        "keep rgb color whose chromaticity differs (no reported xy)",
        "keep rgb color when state value is None",
    ],
)
async def test_remove_redundant_attributes(
    service_data: ServiceData,
    state: State | None,
    service_data_expected: ServiceData,
):
    """Test filtering of service data."""
    assert _remove_redundant_attributes(service_data, state) == service_data_expected


@pytest.mark.parametrize("target", [[255, 166, 87], [255, 167, 87]])
async def test_rgb_target_switches_out_of_color_temp(target):
    """A matching synthesized RGB color must not prevent switching modes."""
    rgb = (255, 167, 87)
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: 2700,
            ATTR_RGB_COLOR: rgb,
            ATTR_XY_COLOR: color_RGB_to_xy(*rgb),
        },
    )
    service_data = {ATTR_RGB_COLOR: target}
    assert _remove_redundant_attributes(service_data, state) == service_data


@pytest.mark.parametrize(
    "mode_attributes",
    [
        {ATTR_COLOR_MODE: ColorMode.RGB},
        {
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_SUPPORTED_COLOR_MODES: [ColorMode.HS, ColorMode.RGB],
            ATTR_HS_COLOR: (0, 100),
        },
    ],
    ids=["active-rgb", "rgb-supported-while-in-hs"],
)
async def test_native_rgb_color_requires_exact_channels(mode_attributes):
    """Chromaticity alone does not capture native RGB channel intensity."""
    rgb = (255, 0, 0)
    state = State(
        "light.test",
        STATE_ON,
        {
            **mode_attributes,
            ATTR_RGB_COLOR: rgb,
            ATTR_XY_COLOR: color_RGB_to_xy(*rgb),
        },
    )
    service_data = {ATTR_RGB_COLOR: [64, 0, 0]}
    assert _remove_redundant_attributes(service_data, state) == service_data
    assert _remove_redundant_attributes({ATTR_RGB_COLOR: [255, 0, 0]}, state) == {}


async def test_rgb_target_switches_from_hs_to_supported_rgbw():
    """A matching HS color must not suppress HA's native RGBW request."""
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_SUPPORTED_COLOR_MODES: [ColorMode.HS, ColorMode.RGBW],
            ATTR_HS_COLOR: (0, 100),
            ATTR_RGB_COLOR: (255, 0, 0),
        },
    )
    service_data = {ATTR_RGB_COLOR: [64, 0, 0]}
    assert _remove_redundant_attributes(service_data, state) == service_data


@pytest.mark.parametrize(
    ("mode", "native_attributes"),
    [
        (ColorMode.RGBW, {ATTR_RGBW_COLOR: (255, 130, 0, 15)}),
        (
            ColorMode.RGBWW,
            {
                ATTR_RGBWW_COLOR: [255, 131, 0, 35, 35],
                ATTR_MIN_COLOR_TEMP_KELVIN: 2000,
                ATTR_MAX_COLOR_TEMP_KELVIN: 6500,
            },
        ),
    ],
    ids=["rgbw", "rgbww"],
)
async def test_rgb_target_matches_native_white_channels(mode, native_attributes):
    """Skip the night color when HA's conversion matches all native channels."""
    state = State("light.test", STATE_ON, {ATTR_COLOR_MODE: mode, **native_attributes})
    assert _remove_redundant_attributes({ATTR_RGB_COLOR: [255, 137, 14]}, state) == {}


async def test_rgbww_only_target_matches_rgb_without_kelvin_limits():
    """Use exact RGB when HA does not expose the RGBWW conversion bounds."""
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.RGBWW,
            ATTR_SUPPORTED_COLOR_MODES: [ColorMode.RGBWW],
            ATTR_RGBWW_COLOR: (255, 137, 14, 0, 0),
            ATTR_RGB_COLOR: (255, 137, 14),
        },
    )
    assert _remove_redundant_attributes({ATTR_RGB_COLOR: [255, 137, 14]}, state) == {}


@pytest.mark.parametrize(
    ("mode", "native_attributes"),
    [
        (ColorMode.RGBW, {ATTR_RGBW_COLOR: (255, 255, 255, 0)}),
        (
            ColorMode.RGBWW,
            {
                ATTR_RGBWW_COLOR: (255, 255, 255, 0, 0),
                ATTR_MIN_COLOR_TEMP_KELVIN: 2000,
                ATTR_MAX_COLOR_TEMP_KELVIN: 6500,
            },
        ),
        (ColorMode.RGBW, {}),
        (ColorMode.RGBW, {ATTR_RGBW_COLOR: (0, 0, 0, 255.0)}),
        (
            ColorMode.RGBWW,
            {
                ATTR_RGBWW_COLOR: (0, 76, 141, 255, 255),
                ATTR_MAX_COLOR_TEMP_KELVIN: 6500,
            },
        ),
    ],
    ids=[
        "different-rgbw",
        "different-rgbww",
        "missing-rgbw",
        "malformed-rgbw",
        "missing-rgbww-kelvin-limit",
    ],
)
async def test_rgb_target_kept_without_native_white_match(mode, native_attributes):
    """Synthesized RGB is not proof that the white emitters match."""
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: mode,
            ATTR_RGB_COLOR: (255, 255, 255),
            **native_attributes,
        },
    )
    service_data = {ATTR_RGB_COLOR: [255, 255, 255]}
    assert _remove_redundant_attributes(service_data, state) == service_data


@pytest.mark.parametrize(
    ("hs", "keep_target"),
    [((20, 55), True), ((20, 75), False)],
    ids=["different-saturation-similar-xy", "matching-hs-different-rgb"],
)
async def test_rgb_target_compares_native_hs(hs, keep_target):
    """Compare the native HS color, not the synthesized RGB or XY."""
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: hs,
            ATTR_RGB_COLOR: color_hs_to_RGB(*hs),
            ATTR_XY_COLOR: color_hs_to_xy(*hs),
        },
    )
    service_data = {ATTR_RGB_COLOR: [32, 16, 8]}
    assert _remove_redundant_attributes(service_data, state) == (
        service_data if keep_target else {}
    )


async def test_rgb_target_matches_quantized_hs_via_exact_rgb():
    """Do not resend a color just because the LIFX HS report is quantized."""
    state = State(
        "light.test",
        STATE_ON,
        {
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_SUPPORTED_COLOR_MODES: [ColorMode.HS],
            ATTR_HS_COLOR: (30.619, 94.510),
            ATTR_RGB_COLOR: (255, 137, 14),
        },
    )
    assert _remove_redundant_attributes({ATTR_RGB_COLOR: [255, 137, 14]}, state) == {}


@pytest.mark.parametrize(
    ("target", "rgb", "xy"),
    [
        (None, (255, 38, 0), None),
        ([255, 38, 0], 255, None),
        ([255, 38], (255, 38), None),
        ([255, 38, 0], (255, "38", 0), None),
        ([255, 38, 0], (255, 42, 3), (0.691,)),
        ([255, 38, 0], (255, 42, 3), (0.691, "0.307")),
    ],
)
async def test_malformed_rgb_comparison_keeps_target(target, rgb, xy):
    """Unexpected RGB or XY values do not crash the redundant command filter."""
    state = State("light.test", STATE_ON, {ATTR_RGB_COLOR: rgb, ATTR_XY_COLOR: xy})
    service_data = {ATTR_RGB_COLOR: target}
    assert _remove_redundant_attributes(service_data, state) == service_data


@pytest.mark.parametrize(
    ("service_data", "expected_relevant"),
    [
        (
            {ATTR_ENTITY_ID: "light.test"},
            False,
        ),
        (
            {ATTR_TRANSITION: 2},
            False,
        ),
        (
            {ATTR_BRIGHTNESS: 10},
            True,
        ),
        (
            {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10, ATTR_TRANSITION: 2},
            True,
        ),
    ],
)
async def test_has_relevant_service_data_attributes(
    service_data: ServiceData,
    expected_relevant: bool,
):
    """Test the determination of relevancy of service data."""
    assert _has_relevant_service_data_attributes(service_data) == expected_relevant


@pytest.mark.parametrize(
    ("service_datas", "filter_by_state", "service_datas_expected"),
    [
        (
            [{ATTR_ENTITY_ID: "light.test"}],
            False,
            [{ATTR_ENTITY_ID: "light.test"}],
        ),
        (
            [{ATTR_ENTITY_ID: "light.test"}, {ATTR_ENTITY_ID: "light.test2"}],
            False,
            [{ATTR_ENTITY_ID: "light.test"}, {ATTR_ENTITY_ID: "light.test2"}],
        ),
        (
            [{ATTR_ENTITY_ID: "light.test"}],
            True,
            [],
        ),
        (
            [{ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10}],
            True,
            [],
        ),
        (
            [{ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 15}],
            True,
            [{ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 15}],
        ),
        (
            [
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 15},
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 22},
            ],
            True,
            [
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 15},
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 22},
            ],
        ),
        (
            [
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 10},
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 22},
            ],
            True,
            [
                {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 22},
            ],
        ),
        (
            [{ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 11}],
            True,
            [],
        ),
    ],
    ids=[
        "single item passed through without filtering",
        "two items passed through without filtering",
        "filter removes item without relevant attributes",
        "filter removes item with relevant attribute that equals the state",
        "filter keeps item with relevant attribute that is different from state",
        "filter keeps two items with relevant attributes that are different from state",
        "filter removes item that equals state and keeps items that differs from state",
        "filter removes item with relevant attribute within tolerance of the state",
    ],
)
async def test_create_service_call_data_iterator(
    service_datas: list[ServiceData],
    filter_by_state: bool,
    service_datas_expected: list[ServiceData],
    hass_states_mock,
):
    """Test the generator function for correct enumeration and filtering."""
    generated_service_datas = [
        data
        async for data in _create_service_call_data_iterator(
            hass_states_mock,
            service_datas,
            filter_by_state,
        )
    ]

    assert generated_service_datas == service_datas_expected
    assert (
        hass_states_mock.states.get.call_count == 0
        if not filter_by_state
        else len(service_datas)
    )


@pytest.mark.parametrize(
    (
        "service_data",
        "split",
        "filter_by_state",
        "service_datas_expected",
        "sleep_time_expected",
    ),
    [
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_BRIGHTNESS: 10,
                ATTR_COLOR_TEMP_KELVIN: 4000,
            },
            False,
            False,
            [
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_BRIGHTNESS: 10,
                    ATTR_COLOR_TEMP_KELVIN: 4000,
                },
            ],
            1.2,
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_BRIGHTNESS: 10,
                ATTR_COLOR_TEMP_KELVIN: 4000,
            },
            True,
            False,
            [
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_BRIGHTNESS: 10,
                },
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_COLOR_TEMP_KELVIN: 4000,
                },
            ],
            0.7,
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_BRIGHTNESS: 10,
                ATTR_COLOR_TEMP_KELVIN: 4000,
            },
            False,
            True,
            [
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_COLOR_TEMP_KELVIN: 4000,
                },
            ],
            1.2,
        ),
        (
            {
                ATTR_ENTITY_ID: "light.test",
                ATTR_BRIGHTNESS: 10,
                ATTR_COLOR_TEMP_KELVIN: 4000,
            },
            True,
            True,
            [
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_COLOR_TEMP_KELVIN: 4000,
                },
            ],
            0.7,
        ),
    ],
    ids=[
        "service data passed through",
        "service data split",
        "service data filtered",
        "service data split and filtered",
    ],
)
async def test_prepare_adaptation_data(
    hass_states_mock,
    service_data,
    split,
    filter_by_state,
    service_datas_expected,
    sleep_time_expected,
):
    """Test creation of correct service data objects."""
    data = prepare_adaptation_data(
        hass_states_mock,
        "test.entity",
        Context(id="test-id"),
        1,
        0.2,
        service_data,
        split,
        filter_by_state,
        force=False,
    )

    generated_service_datas = [item async for item in data.service_call_datas]

    assert data.entity_id == "test.entity"
    assert data.context.id == "test-id"
    assert data.sleep_time == sleep_time_expected
    assert generated_service_datas == service_datas_expected


@pytest.fixture(name="hass_states_mock")
def fixture_hass_states_mock():
    """Mocks a HA state machine which returns a mock state."""
    hass = Mock()
    hass.states.get.return_value = Mock(attributes={ATTR_BRIGHTNESS: 10})
    return hass


@pytest.mark.parametrize(
    ("attribute", "expected_str", "has_any", "has_none", "has_all"),
    [
        (LightControlAttributes.NONE, "NONE", False, True, False),
        (LightControlAttributes.BRIGHTNESS, "BRIGHTNESS", True, False, False),
        (LightControlAttributes.COLOR, "COLOR", True, False, False),
        (
            LightControlAttributes.BRIGHTNESS | LightControlAttributes.COLOR,
            "BRIGHTNESS|COLOR",
            True,
            False,
            True,
        ),
        (
            LightControlAttributes.ALL,
            "BRIGHTNESS|COLOR",
            True,
            False,
            True,
        ),
    ],
)
def test_light_control_attribute_flags(
    attribute: LightControlAttributes,
    expected_str: str,
    has_any: bool,
    has_none: bool,
    has_all: bool,
):
    """Test helper methods and string conversion for the light attribute flag."""
    assert str(attribute) == expected_str
    assert attribute.has_any() is has_any
    assert attribute.has_none() is has_none
    assert attribute.has_all() is has_all


@pytest.mark.parametrize(
    ("manual_control_attribute", "expected_flag"),
    [
        (True, LightControlAttributes.ALL),
        (False, LightControlAttributes.NONE),
        ("brightness", LightControlAttributes.BRIGHTNESS),
        ("color", LightControlAttributes.COLOR),
        ("unsupported", LightControlAttributes.NONE),
    ],
)
def test_manual_control_event_attribute_to_flags(
    manual_control_attribute: bool | str,
    expected_flag: LightControlAttributes,
):
    """Test mapping of manual control events to attribute flags."""
    assert (
        manual_control_event_attribute_to_flags(manual_control_attribute)
        == expected_flag
    )


@pytest.mark.parametrize(
    ("service_data", "expected"),
    [
        ({ATTR_BRIGHTNESS: 125}, True),
        ({ATTR_BRIGHTNESS_PCT: 50}, True),
        ({ATTR_BRIGHTNESS_PCT: 50, ATTR_COLOR_TEMP_KELVIN: 3500}, True),
        ({ATTR_BRIGHTNESS_PCT: 50, "unknown": "foo"}, True),
        ({ATTR_COLOR_TEMP_KELVIN: 3500}, False),
        ({}, False),
    ],
)
def test_has_brightness_attribute(service_data: ServiceData, expected: bool):
    """Test detection of brightness attributes in service data."""
    assert has_brightness_attribute(service_data) is expected


@pytest.mark.parametrize(
    ("service_data", "expected"),
    [
        ({ATTR_HS_COLOR: (10, 20)}, True),
        ({ATTR_COLOR_TEMP_KELVIN: 5000}, True),
        ({ATTR_COLOR_TEMP_KELVIN: 5000, ATTR_BRIGHTNESS: 125}, True),
        ({ATTR_COLOR_TEMP_KELVIN: 5000, "unknown": "foo"}, True),
        ({ATTR_BRIGHTNESS: 125}, False),
        ({}, False),
    ],
)
def test_has_color_attribute(service_data: ServiceData, expected: bool):
    """Test detection of color attributes in service data."""
    assert has_color_attribute(service_data) is expected


@pytest.mark.parametrize(
    ("service_data", "expected"),
    [
        ({ATTR_EFFECT: "colorloop"}, True),
        ({ATTR_FLASH: "short"}, True),
        ({ATTR_EFFECT: "colorloop", ATTR_FLASH: "short"}, True),
        ({ATTR_EFFECT: "colorloop", "unknown": "foo"}, True),
        ({}, False),
    ],
)
def test_has_effect_attribute(service_data: ServiceData, expected: bool):
    """Test detection of effect attributes in service data."""
    assert has_effect_attribute(service_data) is expected


@pytest.mark.parametrize(
    ("service_data", "expected_flags"),
    [
        ({ATTR_BRIGHTNESS: 1}, LightControlAttributes.BRIGHTNESS),
        ({ATTR_HS_COLOR: (1, 2)}, LightControlAttributes.COLOR),
        (
            {ATTR_BRIGHTNESS: 1, ATTR_HS_COLOR: (1, 2)},
            LightControlAttributes.BRIGHTNESS | LightControlAttributes.COLOR,
        ),
        (
            {ATTR_EFFECT: "colorloop"},
            LightControlAttributes.BRIGHTNESS | LightControlAttributes.COLOR,
        ),
        (
            {ATTR_FLASH: "short"},
            LightControlAttributes.BRIGHTNESS | LightControlAttributes.COLOR,
        ),
        ({}, LightControlAttributes.NONE),
    ],
)
def test_get_light_control_attributes(
    service_data: ServiceData,
    expected_flags: LightControlAttributes,
):
    """Test determination of light control attributes."""
    assert get_light_control_attributes(service_data) == expected_flags


@pytest.mark.parametrize(
    ("already_applied", "expected"),
    [
        (
            LightControlAttributes.BRIGHTNESS,
            [
                {
                    ATTR_ENTITY_ID: "light.test",
                    ATTR_COLOR_TEMP_KELVIN: 3448,
                    ATTR_TRANSITION: 1,
                },
            ],
        ),
        (
            LightControlAttributes.COLOR,
            [{ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 171, ATTR_TRANSITION: 1}],
        ),
        (LightControlAttributes.ALL, []),
    ],
)
async def test_remaining_split_commands_preserve_transition(
    hass,
    already_applied,
    expected,
):
    """Removing the shared command must not redistribute its transition time."""
    data = prepare_adaptation_data(
        hass,
        "light.test",
        Context(),
        transition=2,
        split_delay=0.1,
        service_data={
            ATTR_ENTITY_ID: "light.test",
            ATTR_BRIGHTNESS: 171,
            ATTR_COLOR_TEMP_KELVIN: 3448,
            ATTR_TRANSITION: 2,
        },
        split=True,
        filter_by_state=False,
        force=False,
        already_applied=already_applied,
    )
    assert [command async for command in data.service_call_datas] == expected
    assert data.sleep_time == 1.1


@pytest.mark.parametrize(
    ("target", "reported", "tolerance", "redundant"),
    [
        (102, 106, 2, False),
        (102, 106, 4, True),
        (102, 106, 3, False),
        (106, 102, 4, True),
        (102, 102, 0, True),
        (102, 103, 0, False),
        (102, 112, 10, True),
        (102, 113, 10, False),
    ],
)
def test_profile_brightness_tolerance(target, reported, tolerance, redundant):
    """Only differences within the selected inclusive tolerance are redundant."""
    state = State("light.test", STATE_ON, {ATTR_BRIGHTNESS: reported})
    command = {ATTR_BRIGHTNESS: target}
    assert _remove_redundant_attributes(
        command,
        state,
        brightness_tolerance=tolerance,
    ) == ({} if redundant else command)


@pytest.mark.parametrize("filter_by_state", [True, False])
async def test_profile_brightness_tolerance_iterator(hass, filter_by_state):
    """The custom tolerance only filters outgoing commands when enabled."""
    hass.states.async_set("light.test", STATE_ON, {ATTR_BRIGHTNESS: 106})
    command = {ATTR_ENTITY_ID: "light.test", ATTR_BRIGHTNESS: 102}
    results = [
        data
        async for data in _create_service_call_data_iterator(
            hass,
            [command],
            filter_by_state,
            brightness_tolerance=4,
        )
    ]
    assert results == ([] if filter_by_state else [command])


@pytest.mark.parametrize("tolerance", [0, 1, 2, 3, 4, 5, 10])
@pytest.mark.parametrize(("target", "direction"), [(1, 1), (255, -1)])
def test_brightness_tolerance_endpoints(tolerance, target, direction):
    """A reported endpoint only drops brightness up to the inclusive limit."""
    command = {ATTR_BRIGHTNESS: target}
    for offset in (0, tolerance, tolerance + 1):
        state = State(
            "light.test",
            STATE_ON,
            {ATTR_BRIGHTNESS: target + direction * offset},
        )
        assert _remove_redundant_attributes(command, state, tolerance) == (
            command if offset > tolerance else {}
        )


@pytest.mark.parametrize("tolerance", [0, 2, 10])
def test_missing_brightness_keeps_target_and_color_policy(tolerance):
    """The brightness setting never relaxes RGB or mired comparisons."""
    for key, target, reported, redundant in (
        (ATTR_COLOR_TEMP_KELVIN, 4000, 4016, True),
        (ATTR_COLOR_TEMP_KELVIN, 4000, 4040, False),
        (ATTR_RGB_COLOR, (1, 2, 3), (1, 2, 3), True),
        (ATTR_RGB_COLOR, (1, 2, 3), (2, 2, 3), False),
    ):
        state = State("light.test", STATE_ON, {key: reported})
        command = {ATTR_BRIGHTNESS: 1, key: target}
        assert _remove_redundant_attributes(command, state, tolerance) == (
            {ATTR_BRIGHTNESS: 1} if redundant else command
        )
