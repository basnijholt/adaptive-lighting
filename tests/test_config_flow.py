"""Test Adaptive Lighting config flow."""

import json
from pathlib import Path

import pytest
import voluptuous as vol
import yaml

try:
    from probatio import to_field_list
except ImportError:
    from voluptuous_serialize import convert as to_field_list
from homeassistant.components.adaptive_lighting import const
from homeassistant.components.adaptive_lighting.const import (
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    CONF_COLOR_TEMP_MODE,
    CONF_COLOR_TEMP_MODE_TIME_DARK,
    CONF_COLOR_TEMP_MODE_TIME_LIGHT,
    CONF_DAYLIGHT_FACADES,
    CONF_DETECT_COLOR_MODE_CHANGES,
    CONF_EXPAND_LIGHT_GROUPS,
    CONF_INITIAL_TRANSITION,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_TIME,
    CONF_TRANSITION,
    CONF_WEATHER_ENTITY,
    DAYLIGHT_WEIGHT_DEFAULTS,
    DAYLIGHT_WINDOW_BEARINGS,
    DEFAULT_INTERVAL,
    DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    DEFAULT_NAME,
    DOMAIN,
    NONE_STR,
    OPTION_SECTIONS,
    PRESET_OPTIONS,
    VALIDATION_TUPLES,
    partition_options,
)
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import CONF_NAME
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.helpers import config_validation as cv

# HA 2026.11 moved the test helpers from `tests` into the `pytest_homeassistant` package.
try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    from tests.common import MockConfigEntry

DEFAULT_DATA = {key: default for key, default, _ in VALIDATION_TUPLES}
OPTIONAL_FIELDS = {key for key, default in DEFAULT_DATA.items() if default == NONE_STR}
OPTIONAL_TIMES = {name for name in OPTIONAL_FIELDS if name.endswith("_time")}

SECTIONS = (
    "sleep",
    "sunrise",
    "sunset",
    "transition",
    "virtual_daylight",
    "sun_weather",
    "window_exposure",
    "time_of_day",
    "windows_model",
    "misc",
)
REPO_ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = REPO_ROOT / "custom_components" / "adaptive_lighting"


def _section(result, name: str) -> section:
    """Return the named options section from a flow result."""
    group = result["data_schema"].schema[name]
    assert isinstance(group, section)
    return group


def _form_values(schema: vol.Schema) -> dict[str, object]:
    """Collect the initial values a form submits, including collapsed sections."""
    values = {}
    for marker, field in schema.schema.items():
        if isinstance(field, section):
            values[marker.schema] = _form_values(field.schema)
        elif callable(marker.default):
            values[marker.schema] = marker.default()
        elif marker.description and "suggested_value" in marker.description:
            values[marker.schema] = marker.description["suggested_value"]
    return values


def _grouped(values):
    """Submit partial edits under the same required sections as the UI."""
    top, sections = partition_options(values)
    return {**top, **sections}


async def test_flow_manual_configuration(hass):
    """Test that config flow works."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["handler"] == "adaptive_lighting"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: "living room"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "living room"


async def test_import_success(hass):
    """Test import step is successful."""
    data = DEFAULT_DATA.copy()
    data[CONF_NAME] = DEFAULT_NAME
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "import"},
        data=data,
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == DEFAULT_NAME
    for key, value in data.items():
        assert result["data"][key] == value


async def test_options(hass):
    """Save flat options from every section and reopen them after reload."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME},
        options={},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    initial_profile = hass.data[DOMAIN][entry.entry_id]

    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] == FlowResultType.FORM
    assert form["step_id"] == "init"

    updates = {
        "sleep": {"sleep_brightness": 8},
        "sunrise": {CONF_SUNRISE_TIME: "06:45:00"},
        "sunset": {CONF_SUNSET_TIME: "18:20:00"},
        "transition": {
            CONF_TRANSITION: 45,
            CONF_INITIAL_TRANSITION: 23,
            CONF_COLOR_TEMP_MODE: "tanh",
            CONF_COLOR_TEMP_MODE_TIME_DARK: 0,
            CONF_COLOR_TEMP_MODE_TIME_LIGHT: 7200,
        },
        "virtual_daylight": {"ambient_lux_smoothing": 120},
        "sun_weather": {"ambient_sun_weight": -0.5},
        "window_exposure": {"ambient_west_weight": 0.3},
        "time_of_day": {"ambient_morning_weight": 0.1},
        "windows_model": {"daylight_window_west": 0.2},
        "misc": {
            CONF_INTERVAL: 120,
            CONF_EXPAND_LIGHT_GROUPS: False,
            CONF_DETECT_COLOR_MODE_CHANGES: False,
        },
    }
    user_input = _form_values(form["data_schema"])
    user_input["min_brightness"] = 12
    for name, values in updates.items():
        user_input[name].update(values)

    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=user_input,
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.data[DOMAIN][entry.entry_id] is not initial_profile
    expected = {**DEFAULT_DATA, "min_brightness": 12}
    for values in updates.values():
        expected.update(values)
    assert result["data"] == entry.options == expected

    form = await hass.config_entries.options.async_init(entry.entry_id)
    reopened = _form_values(form["data_schema"])
    assert reopened == user_input

    # A top-level edit preserves the current values of unopened groups.
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input={**reopened, "min_brightness": 13},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options == {**expected, "min_brightness": 13}


async def test_options_schema_has_each_setting_once(hass):
    """Test grouping, field locations, and serialized validation and defaults."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME, "interval": 120, "min_brightness": 7},
        options={"min_brightness": 12},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    serialized = to_field_list(
        result["data_schema"],
        custom_serializer=cv.custom_serializer,
    )
    json.dumps(serialized)
    top = [field for field in serialized if field.get("type") != "expandable"]
    assert [field["name"] for field in top] == [
        "ambient_preset",
        CONF_WEATHER_ENTITY,
        "daylight_reduction",
        "daylight_mode",
        "daylight_apply_to_profile",
        "ambient_base_brightness",
        "ambient_range",
        "ambient_base_color_temp",
        "ambient_color_range",
        CONF_LIGHTS,
        "min_brightness",
        "max_brightness",
        "min_color_temp",
        "max_color_temp",
    ]
    groups = [field for field in serialized if field.get("type") == "expandable"]
    assert tuple(field["name"] for field in groups) == SECTIONS
    assert all(field["required"] and not field["expanded"] for field in groups)
    by_section = {
        field["name"]: {child["name"]: child for child in field["schema"]}
        for field in groups
    }
    for name, fields in by_section.items():
        assert tuple(fields) == OPTION_SECTIONS[name][1]
    assert set(by_section["sleep"]) >= {"sleep_brightness", "intensity_floor"}
    assert set(by_section["sunrise"]) >= {CONF_SUNRISE_TIME, "max_sunrise_time"}
    assert set(by_section["sunset"]) >= {CONF_SUNSET_TIME, "max_sunset_time"}
    assert set(by_section["transition"]) >= {CONF_TRANSITION, CONF_COLOR_TEMP_MODE}
    assert by_section["misc"].keys() >= {
        CONF_DETECT_COLOR_MODE_CHANGES,
        "use_xy_for_color_temp",
    }
    assert by_section["misc"][CONF_INTERVAL]["default"] == 120
    assert (
        by_section["misc"][CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON]["default"]
        is DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON
    )
    leaves = [*top, *(child for group in groups for child in group["schema"])]
    fields = {field["name"]: field for field in leaves}
    assert len(leaves) == len(fields)
    assert fields.keys() == DEFAULT_DATA.keys()
    for name in DEFAULT_DATA:
        is_optional = name in OPTIONAL_FIELDS | {CONF_LIGHTS, CONF_DAYLIGHT_FACADES}
        assert fields[name]["required"] is not is_optional
        assert ("default" in fields[name]) is not is_optional
    assert len(OPTIONAL_TIMES) == 6
    assert fields["ambient_preset"]["selector"]["select"]["options"] == PRESET_OPTIONS
    assert CONF_WEATHER_ENTITY in OPTIONAL_FIELDS
    assert fields[CONF_WEATHER_ENTITY]["selector"]["entity"]["domain"] == ["weather"]
    assert fields["daylight_reduction"]["selector"]["number"]["mode"] == "slider"
    assert fields["daylight_mode"]["selector"]["select"]["options"] == [
        "simple",
        "windows",
        "ambient",
        "virtual",
    ]
    assert fields["daylight_weather_curve"]["selector"]["select"]["options"] == [
        "linear",
        "logarithmic",
        "tanh",
    ]
    for name in (
        *DAYLIGHT_WINDOW_BEARINGS,
        *DAYLIGHT_WEIGHT_DEFAULTS,
        *AMBIENT_WEIGHT_KEYS.values(),
        *AMBIENT_COLOR_WEIGHT_KEYS.values(),
    ):
        control = fields[name]["selector"]["number"]
        assert (control["mode"], control["min"], control["max"], control["step"]) == (
            "slider",
            -1,
            1,
            0.01,
        )
    for name, default in (
        ("daylight_response_up", 30),
        ("daylight_response_down", 14),
        ("ambient_base_brightness", 0),
        ("ambient_range", 20),
    ):
        control = fields[name]["selector"]["number"]
        assert (control["mode"], control["min"], control["max"], control["step"]) == (
            "slider",
            0,
            100,
            1,
        )
        assert fields[name]["default"] == default
    assert (
        fields["ambient_base_brightness"]["selector"]["number"]["unit_of_measurement"]
        == "%"
    )
    assert "unit_of_measurement" not in fields["ambient_range"]["selector"]["number"]
    for name, minimum, maximum, unit in (
        ("ambient_base_color_temp", 1000, 10000, "K"),
        ("ambient_color_range", 0, 9000, "K"),
        ("ambient_lux_reference", 100, 150000, "lx"),
        ("ambient_lux_smoothing", 0, 1800, "s"),
        ("ambient_lux_hysteresis", 0, 25, "%"),
    ):
        control = fields[name]["selector"]["number"]
        assert (control["mode"], control["min"], control["max"], control["step"]) == (
            "slider",
            minimum,
            maximum,
            1,
        )
        assert control["unit_of_measurement"] == unit
    assert fields["ambient_lux_reference"]["default"] == 10000
    assert fields["ambient_lux_smoothing"]["default"] == 0
    assert fields["ambient_lux_hysteresis"]["default"] == 0
    assert fields["ambient_color_range"]["default"] == 500
    assert "default" not in fields["ambient_base_color_temp"]
    assert fields["min_brightness"]["default"] == 12
    assert fields["min_brightness"]["valueMin"] == 1
    assert fields["min_brightness"]["valueMax"] == 100
    assert fields[CONF_DETECT_COLOR_MODE_CHANGES]["type"] == "boolean"
    assert fields[CONF_LIGHTS]["selector"]["entity"]["multiple"] is True
    assert fields[CONF_LIGHTS]["selector"]["entity"]["domain"] == ["light"]
    assert fields["sleep_rgb_color"]["selector"] == {"color_rgb": {}}
    assert fields[CONF_COLOR_TEMP_MODE]["selector"]["select"]["options"] == [
        "default",
        "linear",
        "tanh",
    ]

    strings = json.loads((INTEGRATION / "strings.json").read_bytes())
    options = strings["options"]["step"]["init"]
    assert options["data"].keys() == {field["name"] for field in top}
    assert tuple(options["sections"]) == SECTIONS
    for name in SECTIONS:
        strings = options["sections"][name]
        assert strings["name"]
        assert strings["data"].keys() == by_section[name].keys()
    for catalog in (INTEGRATION / "translations").glob("*.json"):
        locale = json.loads(catalog.read_bytes()).get("options", {}).get("step", {})
        if "init" not in locale:
            continue
        translated = locale["init"]
        if catalog.name == "en.json":
            assert translated == options
        assert translated.get("sections", {}).keys() <= options["sections"].keys()
        for key in ("data", "data_description"):
            assert translated.get(key, {}).keys() <= options["data"].keys(), catalog
            for name, strings in translated.get("sections", {}).items():
                assert strings.get(key, {}).keys() <= by_section[name].keys(), catalog


def test_change_switch_settings_boolean_selectors():
    """Only the on/off settings get a toggle in the service UI."""
    path = Path(const.__file__).with_name("services.yaml")
    services = yaml.safe_load(path.read_text(encoding="utf-8"))
    fields = services["change_switch_settings"]["fields"]
    for key, _, validation in VALIDATION_TUPLES:
        if key in fields:
            is_boolean = validation is bool or validation is cv.boolean
            assert ("boolean" in fields[key]["selector"]) == is_boolean, key


async def test_options_interval_minimum(hass):
    """Show a safe default for legacy zero and require at least one second to save."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
        options={CONF_INTERVAL: 0},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = _section(result, "misc").schema
    assert _form_values(schema)[CONF_INTERVAL] == DEFAULT_INTERVAL
    fields = to_field_list(schema, custom_serializer=cv.custom_serializer)
    interval_field = next(field for field in fields if field["name"] == CONF_INTERVAL)
    assert interval_field["valueMin"] == 1

    user_input = {name: {} for name in SECTIONS}
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={**user_input, "misc": {CONF_INTERVAL: 0}},
        )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={**user_input, "misc": {CONF_INTERVAL: 1}},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_INTERVAL] == 1


@pytest.mark.parametrize("lights", [[], ["light.missing"]])
async def test_incorrect_options(hass, lights):
    """Retry after submitting invalid times and, optionally, a missing light."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME},
        options={},
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            **{name: {} for name in SECTIONS},
            "min_brightness": 12,
            CONF_LIGHTS: lights,
            "sunrise": {CONF_SUNRISE_TIME: "yolo"},
            "sunset": {CONF_SUNSET_TIME: "yolo"},
        },
    )
    # Should show form with errors
    assert result["type"] == FlowResultType.FORM
    expected_errors = {"base": "option_error"}
    if lights:
        expected_errors["lights"] = "entity_missing"
    assert result["errors"] == expected_errors
    lights_marker = next(
        key for key in result["data_schema"].schema if key == CONF_LIGHTS
    )
    assert (lights_marker.description or {}).get("suggested_value", []) == lights
    values = _form_values(result["data_schema"])
    assert values["min_brightness"] == 12
    assert values["sunrise"][CONF_SUNRISE_TIME] == "yolo"
    assert values["sunset"][CONF_SUNSET_TIME] == "yolo"


@pytest.mark.parametrize("legacy", [False, True])
async def test_options_clear_lights_and_times_on_retry(hass, legacy):
    """Omitted and empty optional values override saved values, even in entry.data."""
    saved = {name: "06:30" if "sunrise" in name else "17:30" for name in OPTIONAL_TIMES}
    saved[CONF_LIGHTS] = ["light.saved"]
    saved[CONF_WEATHER_ENTITY] = "weather.saved"
    hass.states.async_set("light.saved", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: DEFAULT_NAME, **(saved if legacy else {})},
        options={} if legacy else saved,
    )
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]

    def suggestions(result):
        keys = (
            *result["data_schema"].schema,
            *(
                key
                for name in ("sunrise", "sunset")
                for key in _section(result, name).schema.schema
            ),
        )
        return {
            key.schema: key.description["suggested_value"]
            for key in keys
            if key.description
        }

    assert suggestions(form) == saved
    form = await hass.config_entries.options.async_configure(
        flow_id,
        user_input={
            **{name: {} for name in SECTIONS},
            "sunrise": {CONF_SUNRISE_TIME: ""},
            "sunset": {CONF_SUNSET_TIME: "invalid"},
            "misc": {CONF_DETECT_COLOR_MODE_CHANGES: False},
            "transition": {CONF_COLOR_TEMP_MODE_TIME_DARK: 0},
        },
    )
    assert form["errors"] == {"base": "option_error"}
    assert suggestions(form) == {CONF_SUNSET_TIME: "invalid"}
    values = _form_values(form["data_schema"])
    assert values["misc"][CONF_DETECT_COLOR_MODE_CHANGES] is False
    assert values["transition"][CONF_COLOR_TEMP_MODE_TIME_DARK] == 0

    result = await hass.config_entries.options.async_configure(
        flow_id,
        user_input={CONF_LIGHTS: [], **{name: {} for name in SECTIONS}},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_LIGHTS] == []
    assert all(entry.options[key] == NONE_STR for key in OPTIONAL_FIELDS)
    assert entry.options[CONF_DETECT_COLOR_MODE_CHANGES] is False
    assert entry.options[CONF_COLOR_TEMP_MODE_TIME_DARK] == 0
    assert not suggestions(await hass.config_entries.options.async_init(entry.entry_id))


async def test_import_twice(hass):
    """Test importing twice."""
    data = DEFAULT_DATA.copy()
    data[CONF_NAME] = DEFAULT_NAME
    for _ in range(2):
        _ = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "import"},
            data=data,
        )


async def test_options_flow_for_yaml_import(hass):
    """Test that options flow for YAML-imported entries shows empty form.

    When a config entry is imported from YAML (source=SOURCE_IMPORT),
    the options flow should show an empty form since the user should
    modify the YAML configuration directly, not through the UI.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME},
        source=SOURCE_IMPORT,
        options={},
    )
    entry.add_to_hass(hass)

    # For YAML imports, the switch setup requires the unique_id to be in
    # hass.data[DOMAIN]["__yaml__"], otherwise it deletes the entry.
    # This simulates what async_step_import does.
    hass.data.setdefault(DOMAIN, {}).setdefault("__yaml__", set()).add(entry.unique_id)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)

    # For YAML imports, the options flow shows an empty form (data_schema=None)
    # This is intentional - users should modify YAML, not UI
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result.get("data_schema") is None
    assert result["description_placeholders"] == {
        "docs_url": "https://github.com/basnijholt/adaptive-lighting#readme",
        "webapp_url": "https://adaptive-lighting.nijho.lt/simulator/",
    }


async def test_menu_shown_when_entries_exist(hass):
    """Test that menu step is shown when existing entries exist."""
    # Create an existing entry
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="existing",
        data={CONF_NAME: "existing"},
        options={"min_brightness": 10},
    )
    entry.add_to_hass(hass)

    # Start a new config flow - should show menu
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "menu"


async def test_menu_create_new_instance(hass):
    """Test creating a new instance through the menu."""
    # Create an existing entry
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="existing",
        data={CONF_NAME: "existing"},
        options={"min_brightness": 10},
    )
    entry.add_to_hass(hass)

    # Start config flow - shows menu
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    assert result["step_id"] == "menu"

    # Choose to create new instance
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"action": "new"},
    )

    # Should show name form
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    # Enter name
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: "new instance"},
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "new instance"
    # New instance should have no options (not duplicated)
    assert result["options"] == {}


@pytest.mark.parametrize("interval", [0, 30])
async def test_menu_duplicate_instance(hass, interval):
    """Test duplicating an existing instance through the menu."""
    # Create an existing entry with custom options
    source_options = {
        "min_brightness": 20,
        "max_brightness": 80,
        CONF_INTERVAL: interval,
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="source",
        data={CONF_NAME: "source"},
        options=source_options,
    )
    entry.add_to_hass(hass)

    # Start config flow - shows menu
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    assert result["step_id"] == "menu"

    # Choose to duplicate existing entry
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"action": entry.entry_id},
    )

    # Should show name form
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    # Enter name for duplicated instance
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: "duplicated"},
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "duplicated"
    # Preserve valid options but don't save a new zero interval.
    assert result["options"] == {
        **source_options,
        CONF_INTERVAL: interval or DEFAULT_INTERVAL,
    }
    assert entry.options[CONF_INTERVAL] == interval


async def test_window_options_validate_facades_and_bounds(hass):
    """Validate the window model in the options editor and permit clearing directions."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: "windows"})
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]

    def options(**advanced):
        return _grouped({"daylight_mode": "windows", **advanced})

    result = await hass.config_entries.options.async_configure(
        flow_id,
        user_input=options(daylight_facades="west"),
    )
    assert result["errors"] == {"daylight_facades": "invalid_daylight_facades"}
    result = await hass.config_entries.options.async_configure(
        flow_id,
        user_input=options(
            daylight_facades="270:1:85",
            daylight_min_factor=0.95,
            daylight_max_factor=0.75,
        ),
    )
    assert result["errors"] == {"daylight_min_factor": "invalid_daylight_bounds"}
    result = await hass.config_entries.options.async_configure(
        flow_id,
        user_input=options(
            daylight_facades="270:1:85",
            daylight_min_factor=0.6,
            daylight_max_factor=0.8,
            daylight_calibration=-0.12,
        ),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["daylight_mode"] == "windows"
    assert entry.options["daylight_facades"] == "270:1:85"
    assert entry.options["daylight_calibration"] == -0.12
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=options(),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["daylight_facades"] == ""


async def test_window_override_zero_and_clear(hass):
    """A saved zero is a unit weight and can be cleared on a legacy entry."""
    key = "daylight_window_west"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_NAME: "windows", key: 0.20})
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({key: 0}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[key] == 0

    form = await hass.config_entries.options.async_init(entry.entry_id)
    markers = form["data_schema"].schema["windows_model"].schema.schema
    field = next(marker for marker in markers if marker.schema == key)
    assert field.description == {"suggested_value": 0}
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[key] == NONE_STR


@pytest.mark.parametrize("source", [SOURCE_IMPORT, "user"])
@pytest.mark.parametrize("mode", ["windows", "ambient", "virtual"])
async def test_duplicate_keeps_effective_daylight_settings(hass, source, mode):
    """Keep the configured source, explicit zero and the authoritative weather curve."""
    entry = MockConfigEntry(
        source=source,
        domain=DOMAIN,
        title="Source",
        data={
            CONF_NAME: "Source",
            CONF_WEATHER_ENTITY: "weather.home",
            "daylight_mode": mode,
            "daylight_window_west": 0,
            "daylight_weather_curve": "linear",
            "daylight_apply_to_profile": False,
            "ambient_base_brightness": 80,
            "ambient_sun_weight": 0.0,
            "ambient_cloud_weight": -0.4,
            "ambient_base_color_temp": 4200,
            "ambient_color_range": 750,
            "ambient_color_fog_weight": 0,
            "ambient_lux_reference": 15000,
            "ambient_lux_weight": 0,
            "ambient_color_sunrise_weight": -0.3,
        },
        options={
            "daylight_weather_curve": "tanh",
            "ambient_sun_weight": 0.8,
            "ambient_color_fog_weight": 0.65,
            "ambient_base_color_temp": NONE_STR,
            "ambient_lux_weight": 0.6,
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"action": entry.entry_id},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: "Duplicate"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        CONF_WEATHER_ENTITY: "weather.home",
        "daylight_mode": mode,
        "daylight_window_west": 0,
        "daylight_weather_curve": "linear" if source == SOURCE_IMPORT else "tanh",
        "daylight_apply_to_profile": False,
        "ambient_base_brightness": 80,
        "ambient_sun_weight": 0.0 if source == SOURCE_IMPORT else 0.8,
        "ambient_cloud_weight": -0.4,
        "ambient_base_color_temp": 4200 if source == SOURCE_IMPORT else NONE_STR,
        "ambient_color_range": 750,
        "ambient_color_fog_weight": 0 if source == SOURCE_IMPORT else 0.65,
        "ambient_lux_reference": 15000,
        "ambient_lux_weight": 0 if source == SOURCE_IMPORT else 0.6,
        "ambient_color_sunrise_weight": -0.3,
    }


@pytest.mark.parametrize("mode", ["ambient", "virtual"])
async def test_ambient_options_round_trip(hass, mode):
    """Save the selected ambient model and keep the independent Windows weights."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Ambient"},
        options={"daylight_sun_weight": -0.8},
    )
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    for key, value in (
        ("ambient_base_brightness", 50.5),
        ("ambient_range", True),
        ("ambient_sun_weight", False),
        ("ambient_fog_weight", float("nan")),
        ("ambient_morning_weight", -1.1),
        ("ambient_color_range", 9001),
        ("ambient_color_range", 0.2),
        ("ambient_base_color_temp", 3000.5),
        ("ambient_base_color_temp", 999),
        ("ambient_color_sun_weight", True),
        ("ambient_color_fog_weight", 1.01),
        ("ambient_lux_reference", 99),
        ("ambient_lux_smoothing", 10.5),
        ("ambient_lux_hysteresis", True),
        ("ambient_color_lux_weight", -1.1),
        ("ambient_uv_weight", float("inf")),
    ):
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                form["flow_id"],
                user_input=_grouped({"daylight_mode": mode, key: value}),
            )
    advanced = {
        "ambient_base_brightness": 80,
        "ambient_range": 20,
        "ambient_sun_weight": 1,
        "ambient_cloud_weight": -0.4,
        "ambient_north_weight": 0,
        "ambient_twilight_weight": -0.5,
        "ambient_color_range": 900,
        "ambient_color_sun_weight": -0.65,
        "ambient_color_fog_weight": 1,
        "ambient_lux_reference": 25000,
        "ambient_lux_smoothing": 120,
        "ambient_lux_hysteresis": 3,
        "ambient_lux_weight": -1,
        "ambient_color_lux_weight": 0.5,
        "ambient_uv_weight": 1,
        "ambient_color_sunset_weight": -0.35,
        "daylight_weather_curve": "tanh",
        "daylight_apply_to_profile": False,
    }
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({"daylight_mode": mode, **advanced}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["daylight_mode"] == mode
    assert entry.options["daylight_sun_weight"] == -0.8
    assert isinstance(entry.options["ambient_base_brightness"], int)
    assert isinstance(entry.options["ambient_range"], int)
    assert isinstance(entry.options["ambient_color_range"], int)
    assert isinstance(entry.options["ambient_lux_reference"], int)
    assert isinstance(entry.options["ambient_lux_smoothing"], int)
    assert isinstance(entry.options["ambient_lux_hysteresis"], int)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    reopened = _form_values(form["data_schema"])
    assert reopened["daylight_mode"] == mode
    for name, fields in _grouped(advanced).items():
        if name in SECTIONS:
            assert reopened[name].items() >= fields.items()
        else:
            assert reopened[name] == fields


async def test_ambient_color_base_set_and_clear(hass):
    """A cleared color temperature follows the profile even with stale entry data."""
    key = "ambient_base_color_temp"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Ambient", "daylight_mode": "ambient", key: 4000},
    )
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({key: 4250, "ambient_color_fog_weight": 0.75}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert isinstance(entry.options[key], int)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    marker = next(item for item in form["data_schema"].schema if item == key)
    assert marker.description == {"suggested_value": 4250}
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[key] == NONE_STR
    assert entry.options["ambient_color_fog_weight"] == 0.75
    form = await hass.config_entries.options.async_init(entry.entry_id)
    marker = next(item for item in form["data_schema"].schema if item == key)
    assert marker.description is None


@pytest.mark.parametrize(
    ("preset", "key", "expected"),
    [
        ("balanced", "ambient_base_brightness", 80),
        ("daylight", "ambient_lux_weight", -1),
        ("rhythm", "ambient_evening_weight", -1),
        ("strong_sun", "ambient_lux_weight", 0.5),
        ("weather", "ambient_cloud_weight", 0.25),
    ],
)
async def test_preset_replaces_untouched_defaults_without_changing_installation(
    hass,
    preset,
    key,
    expected,
):
    """A preset-only submission preserves existing sources, limits and schedules."""
    saved = {
        CONF_LIGHTS: ["light.saved"],
        CONF_WEATHER_ENTITY: "weather.local",
        CONF_DAYLIGHT_FACADES: "90:1:85",
        CONF_SUNRISE_TIME: "07:00",
        "max_brightness": 65,
        "ambient_base_color_temp": 3500,
        "daylight_apply_to_profile": False,
    }
    hass.states.async_set("light.saved", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Existing"},
        options={**saved, "ambient_color_sunrise_weight": -0.9},
    )
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input=_grouped({"ambient_preset": preset}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert {name: entry.options[name] for name in saved} == saved
    assert entry.options["ambient_preset"] == preset
    assert entry.options["daylight_mode"] == "virtual"
    assert entry.options["ambient_color_sunrise_weight"] == 0
    assert entry.options[key] == expected
    assert all(not isinstance(entry.options.get(name), dict) for name in SECTIONS)


async def test_changed_preset_preserves_edits_then_stays_editable(hass):
    """The values displayed when selecting a preset are replaced exactly once."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Tuned"},
        options={
            "ambient_cloud_weight": 0.75,
            "ambient_color_fog_weight": 0.4,
            "ambient_lux_weight": -1,
        },
    )
    entry.add_to_hass(hass)

    async def save(**changes):
        form = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            form["flow_id"],
            user_input=_grouped(changes),
        )
        assert result["type"] == FlowResultType.CREATE_ENTRY

    await save(
        ambient_preset="balanced",
        ambient_cloud_weight=0.75,
        ambient_color_fog_weight=0,
        ambient_range=17,
    )
    assert entry.options["ambient_cloud_weight"] == 0
    assert entry.options["ambient_color_fog_weight"] == 0
    assert entry.options["ambient_lux_weight"] == 1
    assert entry.options["ambient_range"] == 17
    await save(ambient_lux_weight=0, ambient_color_twilight_weight=0.8)
    await save(interval=200)
    assert entry.options["ambient_preset"] == "balanced"
    assert entry.options["ambient_lux_weight"] == 0
    assert entry.options["ambient_color_twilight_weight"] == 0.8
    await save(ambient_preset="weather")
    assert entry.options["ambient_color_twilight_weight"] == 0
    assert entry.options["ambient_cloud_weight"] == 0.25
    before = dict(entry.options)
    await save(ambient_preset="custom")
    assert entry.options == {**before, "ambient_preset": "custom"}


async def test_duplicate_yaml_preset_keeps_zero_overrides(hass):
    """Default-valued overrides to a named preset survive UI duplication."""
    entry = MockConfigEntry(
        source=SOURCE_IMPORT,
        domain=DOMAIN,
        data={
            CONF_NAME: "Source",
            "ambient_preset": "balanced",
            "daylight_mode": "virtual",
            "ambient_lux_weight": 0,
            "ambient_color_fog_weight": 0,
        },
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        user_input={"action": entry.entry_id},
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        user_input={CONF_NAME: "Clone"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["options"]["ambient_preset"] == "balanced"
    assert result["options"]["ambient_lux_weight"] == 0
    assert result["options"]["ambient_color_fog_weight"] == 0
