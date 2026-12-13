"""Test Adaptive Lighting config flow."""

import json

import pytest
import voluptuous as vol

try:
    from probatio import to_field_list
except ImportError:
    from voluptuous_serialize import convert as to_field_list
from homeassistant.components.adaptive_lighting.const import (
    AMBIENT_COLOR_WEIGHT_KEYS,
    AMBIENT_WEIGHT_KEYS,
    BASIC_OPTIONS,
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
    PROFILE_SLIDERS,
    VALIDATION_TUPLES,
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

# The entity picker and optional sliders omit an empty selection.
BASIC_DATA = {
    key: value
    for key, value in DEFAULT_DATA.items()
    if key in BASIC_OPTIONS and key not in OPTIONAL_FIELDS
}
ADVANCED_DATA = {
    key: value
    for key, value in DEFAULT_DATA.items()
    if key not in BASIC_OPTIONS
    and not (key in PROFILE_SLIDERS and key in OPTIONAL_FIELDS)
}


def _schema_defaults(schema: vol.Schema) -> dict[str, object]:
    """Return the defaults from a voluptuous schema."""
    return {
        key.schema: key.default() if callable(key.default) else key.default
        for key in schema.schema
    }


def _advanced_section(result) -> section:
    """Return the advanced options section from a flow result."""
    advanced = result["data_schema"].schema["advanced"]
    assert isinstance(advanced, section)
    return advanced


def _grouped(values):
    """Submit fields under their UI sections, leaving basic controls at the top."""
    return {
        **{k: v for k, v in values.items() if k in BASIC_OPTIONS},
        **{
            name: {key: values[key] for key in keys if key in values}
            for name, keys in OPTION_SECTIONS.items()
        },
    }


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
    """Test updating options with collapsible sections."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME},
        options={},
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "init"

    # Build a complete settings form with changes across several sections.
    advanced_data = ADVANCED_DATA.copy()
    advanced_data["daylight_window_west"] = 0.2
    advanced_data[CONF_INITIAL_TRANSITION] = 23
    advanced_data[CONF_COLOR_TEMP_MODE] = "tanh"
    advanced_data[CONF_COLOR_TEMP_MODE_TIME_DARK] = 0
    advanced_data[CONF_COLOR_TEMP_MODE_TIME_LIGHT] = 7200
    advanced_data[CONF_EXPAND_LIGHT_GROUPS] = False
    advanced_data[CONF_DETECT_COLOR_MODE_CHANGES] = False
    advanced_data[CONF_SUNRISE_TIME] = NONE_STR
    advanced_data[CONF_SUNSET_TIME] = NONE_STR
    basic_data = {**BASIC_DATA, "min_brightness": 12}
    user_input = _grouped({**basic_data, **advanced_data})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input=user_input,
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY

    # Verify flattened data is saved correctly
    expected_data = {**basic_data, **advanced_data}
    for key, value in expected_data.items():
        assert result["data"][key] == value

    assert not set(OPTION_SECTIONS).intersection(result["data"])

    # Starting the flow again must load the saved flat options into both parts
    # of the sectioned form.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _schema_defaults(result["data_schema"])["min_brightness"] == 12
    advanced_defaults = _schema_defaults(_advanced_section(result).schema)
    assert advanced_defaults[CONF_INITIAL_TRANSITION] == 23
    assert advanced_defaults[CONF_COLOR_TEMP_MODE] == "tanh"
    assert advanced_defaults[CONF_COLOR_TEMP_MODE_TIME_DARK] == 0
    assert advanced_defaults[CONF_COLOR_TEMP_MODE_TIME_LIGHT] == 7200
    assert advanced_defaults[CONF_DETECT_COLOR_MODE_CHANGES] is False


async def test_options_schema_has_each_setting_once(hass):
    """Test that basic and advanced options partition all settings."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME, "interval": 120, "min_brightness": 7},
        options={"min_brightness": 12},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"].schema
    advanced = _advanced_section(result)

    assert advanced.options == {"collapsed": True}
    assert (
        _schema_defaults(advanced.schema)[CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON]
        is DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON
    )
    assert {key.schema for key in schema} == BASIC_OPTIONS | set(OPTION_SECTIONS)
    assert _schema_defaults(result["data_schema"])["interval"] == 120
    assert _schema_defaults(result["data_schema"])["min_brightness"] == 12

    serialized_schema = to_field_list(
        result["data_schema"],
        custom_serializer=cv.custom_serializer,
    )
    json.dumps(serialized_schema)
    all_fields = []
    for field in serialized_schema:
        if field["name"] in BASIC_OPTIONS:
            all_fields.append(field)
            continue
        assert field["type"] == "expandable"
        assert field["expanded"] is False
        assert [item["name"] for item in field["schema"]] == list(
            OPTION_SECTIONS[field["name"]],
        )
        all_fields.extend(field["schema"])
    fields = {field["name"]: field for field in all_fields}
    assert len(fields) == len(all_fields) == len(DEFAULT_DATA)
    assert fields["ambient_preset"]["selector"]["select"]["options"] == PRESET_OPTIONS
    for name in DEFAULT_DATA:
        is_optional = name in OPTIONAL_FIELDS | {CONF_LIGHTS, CONF_DAYLIGHT_FACADES}
        assert fields[name]["required"] is not is_optional
        assert ("default" in fields[name]) is not is_optional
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


async def test_options_interval_minimum(hass):
    """Show a safe default for legacy zero and require at least one second to save."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: DEFAULT_NAME},
        options={CONF_INTERVAL: 0},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"]
    assert _schema_defaults(schema)[CONF_INTERVAL] == DEFAULT_INTERVAL
    fields = to_field_list(schema, custom_serializer=cv.custom_serializer)
    interval_field = next(field for field in fields if field["name"] == CONF_INTERVAL)
    assert interval_field["valueMin"] == 1

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input=_grouped({CONF_INTERVAL: 0, **ADVANCED_DATA}),
        )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input=_grouped({CONF_INTERVAL: 1, **ADVANCED_DATA}),
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_INTERVAL] == 1


@pytest.mark.parametrize("lights", [[], ["light.missing"]])
async def test_incorrect_options(hass, lights):
    """Test updating incorrect options in advanced section."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEFAULT_NAME,
        data={CONF_NAME: DEFAULT_NAME},
        options={},
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Build input with invalid advanced options nested in section
    advanced_data = ADVANCED_DATA.copy()
    advanced_data[CONF_SUNRISE_TIME] = "yolo"
    advanced_data[CONF_SUNSET_TIME] = "yolo"
    basic_data = {**BASIC_DATA, "min_brightness": 12, "lights": lights}
    user_input = _grouped({**basic_data, **advanced_data})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input=user_input,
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
    assert _schema_defaults(result["data_schema"])["min_brightness"] == 12
    sunrise = next(
        key
        for key in _advanced_section(result).schema.schema
        if key == CONF_SUNRISE_TIME
    )
    assert sunrise.description == {"suggested_value": "yolo"}


@pytest.mark.parametrize("legacy", [False, True])
async def test_options_clear_lights_and_times_on_retry(hass, legacy):
    """Omitted and empty optional values override saved values, even in entry.data."""
    saved = {
        CONF_LIGHTS: ["light.saved"],
        CONF_WEATHER_ENTITY: "weather.saved",
        CONF_SUNRISE_TIME: "06:30",
        CONF_SUNSET_TIME: "17:30",
    }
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
        keys = (*result["data_schema"].schema, *_advanced_section(result).schema.schema)
        return {
            key.schema: key.description["suggested_value"]
            for key in keys
            if key.description
        }

    assert suggestions(form) == saved
    form = await hass.config_entries.options.async_configure(
        flow_id,
        user_input={
            "advanced": {
                CONF_SUNRISE_TIME: "",
                CONF_SUNSET_TIME: "invalid",
                CONF_DETECT_COLOR_MODE_CHANGES: False,
                CONF_COLOR_TEMP_MODE_TIME_DARK: 0,
            },
        },
    )
    assert form["errors"] == {"base": "option_error"}
    assert suggestions(form) == {CONF_SUNSET_TIME: "invalid"}
    defaults = _schema_defaults(_advanced_section(form).schema)
    assert defaults[CONF_DETECT_COLOR_MODE_CHANGES] is False
    assert defaults[CONF_COLOR_TEMP_MODE_TIME_DARK] == 0

    result = await hass.config_entries.options.async_configure(
        flow_id,
        user_input={CONF_LIGHTS: [], "advanced": {}},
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
        user_input={"advanced": {}},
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
    assert _schema_defaults(form["data_schema"])["daylight_mode"] == mode
    defaults = _schema_defaults(form["data_schema"])
    for name in OPTION_SECTIONS:
        defaults.update(_schema_defaults(form["data_schema"].schema[name].schema))
    assert {key: defaults[key] for key in advanced} == advanced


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
        user_input={"advanced": {}},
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
        user_input={"ambient_preset": preset},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert {name: entry.options[name] for name in saved} == saved
    assert entry.options["ambient_preset"] == preset
    assert entry.options["daylight_mode"] == "virtual"
    assert entry.options["ambient_color_sunrise_weight"] == 0
    assert entry.options[key] == expected
    assert not set(OPTION_SECTIONS).intersection(entry.options)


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
