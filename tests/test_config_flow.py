"""Test Adaptive Lighting config flow."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import voluptuous as vol

try:
    from probatio import to_field_list
except ImportError:
    from voluptuous_serialize import convert as to_field_list
from homeassistant.components.adaptive_lighting.const import (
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
    CONF_TRANSITION,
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

SECTIONS = ("sleep", "sunrise", "sunset", "transition", "misc")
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


def test_option_translation_generation_is_idempotent(tmp_path):
    """Regeneration leaves English and sparse or complete locales unchanged."""
    paths = (
        INTEGRATION / "strings.json",
        INTEGRATION / "services.yaml",
        *(INTEGRATION / "translations").glob("*.json"),
    )
    expected = {}
    for path in paths:
        target = tmp_path / path.relative_to(REPO_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        expected[target] = path.read_bytes()
        target.write_bytes(expected[target])

    for _ in range(2):
        subprocess.run(  # noqa: S603
            [sys.executable, str(REPO_ROOT / ".github" / "update-strings.py")],
            cwd=tmp_path,
            check=True,
        )
        for path, contents in expected.items():
            assert path.read_bytes() == contents, path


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
