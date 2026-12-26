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
    BASIC_OPTIONS,
    CONF_COLOR_TEMP_MODE,
    CONF_COLOR_TEMP_MODE_TIME_DARK,
    CONF_COLOR_TEMP_MODE_TIME_LIGHT,
    CONF_DETECT_COLOR_MODE_CHANGES,
    CONF_EXPAND_LIGHT_GROUPS,
    CONF_INITIAL_TRANSITION,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_TIME,
    DEFAULT_INTERVAL,
    DEFAULT_MANUAL_CONTROL_ON_EXTERNAL_TURN_ON,
    DEFAULT_NAME,
    DOMAIN,
    NONE_STR,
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
OPTIONAL_TIMES = {key for key, default in DEFAULT_DATA.items() if default == NONE_STR}

# Split DEFAULT_DATA into basic and advanced for section-based input
BASIC_DATA = {key: value for key, value in DEFAULT_DATA.items() if key in BASIC_OPTIONS}
ADVANCED_DATA = {
    key: value for key, value in DEFAULT_DATA.items() if key not in BASIC_OPTIONS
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

    # Build input with advanced options nested in "advanced" section
    advanced_data = ADVANCED_DATA.copy()
    advanced_data[CONF_INITIAL_TRANSITION] = 23
    advanced_data[CONF_COLOR_TEMP_MODE] = "tanh"
    advanced_data[CONF_COLOR_TEMP_MODE_TIME_DARK] = 0
    advanced_data[CONF_COLOR_TEMP_MODE_TIME_LIGHT] = 7200
    advanced_data[CONF_EXPAND_LIGHT_GROUPS] = False
    advanced_data[CONF_DETECT_COLOR_MODE_CHANGES] = False
    advanced_data[CONF_SUNRISE_TIME] = NONE_STR
    advanced_data[CONF_SUNSET_TIME] = NONE_STR
    basic_data = {**BASIC_DATA, "min_brightness": 12}
    user_input = {
        **basic_data,
        "advanced": advanced_data,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input=user_input,
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY

    # Verify flattened data is saved correctly
    expected_data = {**basic_data, **advanced_data}
    for key, value in expected_data.items():
        assert result["data"][key] == value

    assert "advanced" not in result["data"]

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
    assert {key.schema for key in schema if key.schema != "advanced"} == BASIC_OPTIONS
    assert {key.schema for key in advanced.schema.schema} == set(
        DEFAULT_DATA,
    ) - BASIC_OPTIONS
    assert _schema_defaults(result["data_schema"])["interval"] == 120
    assert _schema_defaults(result["data_schema"])["min_brightness"] == 12

    serialized_schema = to_field_list(
        result["data_schema"],
        custom_serializer=cv.custom_serializer,
    )
    json.dumps(serialized_schema)
    serialized_advanced = next(
        field for field in serialized_schema if field["name"] == "advanced"
    )
    assert serialized_advanced["type"] == "expandable"
    assert serialized_advanced["expanded"] is False
    assert {field["name"] for field in serialized_advanced["schema"]} == set(
        DEFAULT_DATA,
    ) - BASIC_OPTIONS
    fields = {
        field["name"]: field
        for field in [*serialized_schema, *serialized_advanced["schema"]]
    }
    for name in DEFAULT_DATA:
        is_optional = name in OPTIONAL_TIMES | {CONF_LIGHTS}
        assert fields[name]["required"] is not is_optional
        assert ("default" in fields[name]) is not is_optional
    assert len(OPTIONAL_TIMES) == 6
    assert fields["min_brightness"]["default"] == 12
    assert fields["min_brightness"]["valueMin"] == 1
    assert fields["min_brightness"]["valueMax"] == 100
    assert fields[CONF_DETECT_COLOR_MODE_CHANGES]["type"] == "boolean"
    assert fields[CONF_LIGHTS]["selector"]["entity"]["multiple"] is True
    assert fields[CONF_LIGHTS]["selector"]["entity"]["domain"] == ["light"]


def test_change_switch_settings_boolean_selectors():
    """Only the on/off settings get a toggle in the service UI."""
    path = Path(const.__file__).with_name("services.yaml")
    services = yaml.safe_load(path.read_text(encoding="utf-8"))
    fields = services["change_switch_settings"]["fields"]
    for key, _, validation in VALIDATION_TUPLES:
        if key in fields:
            assert ("boolean" in fields[key]["selector"]) == (validation is bool), key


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
            user_input={CONF_INTERVAL: 0, "advanced": ADVANCED_DATA},
        )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_INTERVAL: 1, "advanced": ADVANCED_DATA},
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
    user_input = {
        **basic_data,
        "advanced": advanced_data,
    }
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
    assert all(entry.options[key] == NONE_STR for key in OPTIONAL_TIMES)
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
