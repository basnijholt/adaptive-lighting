"""Config flow for Adaptive Lighting integration."""

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import (  # pylint: disable=unused-import
    CONF_AMBIENT_BASE_BRIGHTNESS,
    CONF_AMBIENT_BASE_COLOR_TEMP,
    CONF_AMBIENT_COLOR_RANGE,
    CONF_AMBIENT_LUX_HYSTERESIS,
    CONF_AMBIENT_LUX_REFERENCE,
    CONF_AMBIENT_LUX_SMOOTHING,
    CONF_AMBIENT_PRESET,
    CONF_DAYLIGHT_FACADES,
    CONF_DAYLIGHT_MIN_FACTOR,
    CONF_DAYLIGHT_REDUCTION,
    CONF_DAYLIGHT_RESPONSE_DOWN,
    CONF_DAYLIGHT_RESPONSE_UP,
    CONF_INTERVAL,
    CONF_LIGHTS,
    CONF_WEATHER_ENTITY,
    DAYLIGHT_VALIDATION_TUPLES,
    DEFAULT_AMBIENT_PRESET,
    DOMAIN,
    EXTRA_VALIDATION,
    NONE_STR,
    OPTION_SECTIONS,
    PROFILE_SLIDERS,
    VALIDATION_TUPLES,
    ProfileSlider,
    partition_options,
    validate_daylight_bounds,
    validate_interval,
)
from .presets import expand_preset
from .switch import validate

_LOGGER = logging.getLogger(__name__)

OPTIONS_FLOW_DESCRIPTION_PLACEHOLDERS = {
    "webapp_url": "https://adaptive-lighting.nijho.lt/simulator/",
    "docs_url": "https://github.com/basnijholt/adaptive-lighting#readme",
}
PROFILE_SLIDER_UNITS = {
    CONF_AMBIENT_BASE_BRIGHTNESS: "%",
    CONF_DAYLIGHT_RESPONSE_UP: "%",
    CONF_DAYLIGHT_RESPONSE_DOWN: "%",
    CONF_AMBIENT_BASE_COLOR_TEMP: "K",
    CONF_AMBIENT_COLOR_RANGE: "K",
    CONF_AMBIENT_LUX_REFERENCE: "lx",
    CONF_AMBIENT_LUX_SMOOTHING: "s",
    CONF_AMBIENT_LUX_HYSTERESIS: "%",
}
OPTIONAL_FIELDS = {
    name for name, default, _ in VALIDATION_TUPLES if default == NONE_STR
}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Adaptive Lighting."""

    VERSION = 1

    source_options: dict[str, Any] | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Handle the initial step."""
        if user_input is None and self._async_current_entries():
            return await self.async_step_menu()
        return await self.async_step_wait_for_name(user_input)

    async def async_step_menu(self, user_input: dict[str, Any] | None = None):
        """Handle the menu step."""
        if user_input is not None:
            if user_input["action"] != "new":
                entry_id = user_input["action"]
                entry = self.hass.config_entries.async_get_entry(entry_id)
                if entry:
                    self.source_options = dict(entry.options)
                    # YAML imports also store defaults. Only bring daylight defaults
                    # across when they need to supersede a stale option.
                    # A neutral value may override a named preset in an import.
                    preset = entry.data.get(CONF_AMBIENT_PRESET, DEFAULT_AMBIENT_PRESET)
                    copied_keys = {
                        key
                        for key, default, _ in DAYLIGHT_VALIDATION_TUPLES
                        if preset != DEFAULT_AMBIENT_PRESET
                        or key in entry.options
                        or entry.data.get(key, default) != default
                    }
                    for key in copied_keys.intersection(entry.data):
                        if (
                            entry.source == config_entries.SOURCE_IMPORT
                            or key not in self.source_options
                        ):
                            self.source_options[key] = entry.data[key]
                    if (interval := self.source_options.get(CONF_INTERVAL)) is not None:
                        self.source_options[CONF_INTERVAL] = validate_interval(
                            interval,
                            fallback_to_default=True,
                        ).total_seconds()
            return await self.async_step_wait_for_name()

        entries = self._async_current_entries()
        options = {"new": "Create new instance"}
        for entry in entries:
            options[entry.entry_id] = f"Duplicate '{entry.title}'"

        return self.async_show_form(
            step_id="menu",
            data_schema=vol.Schema(
                {vol.Required("action", default="new"): vol.In(options)},
            ),
        )

    async def async_step_wait_for_name(self, user_input: dict[str, Any] | None = None):
        """Handle the name step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_NAME])
            self._abort_if_unique_id_configured()
            options = self.source_options
            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data=user_input,
                options=options,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_NAME): str}),
            errors=errors,
        )

    async def async_step_import(self, user_input: dict[str, Any] | None = None):
        """Handle configuration by YAML file."""
        if user_input is None:
            return self.async_abort(reason="no_data")

        await self.async_set_unique_id(user_input[CONF_NAME])
        # Keep a list of switches that are configured via YAML
        data = self.hass.data.setdefault(DOMAIN, {})
        data.setdefault("__yaml__", set()).add(self.unique_id)

        for entry in self._async_current_entries():
            if entry.unique_id == self.unique_id:
                self.hass.config_entries.async_update_entry(entry, data=user_input)
                self._abort_if_unique_id_configured()

        return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,  # noqa: ARG004
    ) -> "OptionsFlowHandler":
        """Get the options flow for this handler."""
        return OptionsFlowHandler()


def validate_options(user_input: dict[str, Any], errors: dict[str, str]) -> None:
    """Validate the options in the OptionsFlow.

    This is an extra validation step because the validators
    in `EXTRA_VALIDATION` cannot be serialized to json.
    """
    for key, (_validate, _) in EXTRA_VALIDATION.items():
        # these are unserializable validators
        value = user_input.get(key)
        try:
            if value is not None and value != NONE_STR:
                validated = _validate(value)
                if key in PROFILE_SLIDERS:
                    user_input[key] = validated
        except vol.Invalid:
            _LOGGER.exception("Configuration option %s=%s is incorrect", key, value)
            if key == CONF_DAYLIGHT_FACADES:
                errors[key] = "invalid_daylight_facades"
            else:
                errors["base"] = "option_error"
    if not errors:
        try:
            validate_daylight_bounds(user_input)
        except vol.Invalid:
            errors[CONF_DAYLIGHT_MIN_FACTOR] = "invalid_daylight_bounds"


def _apply_selected_preset(
    submitted: dict[str, Any],
    current: dict[str, Any],
    stored: dict[str, Any],
) -> None:
    """Apply a newly selected preset once, keeping intentional form edits."""
    selected = submitted[CONF_AMBIENT_PRESET]
    if selected == current[CONF_AMBIENT_PRESET]:
        return

    # A client selecting only a preset may omit the configured light list,
    # weather entity, window directions, optional sliders and timestamps.
    for key in (CONF_LIGHTS, CONF_DAYLIGHT_FACADES, *OPTIONAL_FIELDS):
        if key in stored:
            submitted.setdefault(key, stored[key])

    # HA submits all required fields, including unchanged sliders in collapsed
    # sections. Only a change relative to the displayed value is an override.
    for key, value in expand_preset({CONF_AMBIENT_PRESET: selected}).items():
        if submitted.get(key) == current.get(key):
            submitted[key] = value


def _option_selectors() -> dict[str, Any]:
    """Build the entity pickers and sliders for the options form."""
    to_replace: dict[str, Any] = {
        CONF_WEATHER_ENTITY: EntitySelector(EntitySelectorConfig(domain="weather")),
        CONF_DAYLIGHT_REDUCTION: NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=100,
                step=1,
                mode=NumberSelectorMode.SLIDER,
                unit_of_measurement="%",
            ),
        ),
        CONF_LIGHTS: EntitySelector(
            EntitySelectorConfig(
                domain="light",
                multiple=True,
            ),
        ),
    }

    to_replace[CONF_DAYLIGHT_FACADES] = str
    for name, (low, high, step) in PROFILE_SLIDERS.items():
        config = NumberSelectorConfig(
            min=low,
            max=high,
            step=step,
            mode=NumberSelectorMode.SLIDER,
        )
        if name in PROFILE_SLIDER_UNITS:
            config["unit_of_measurement"] = PROFILE_SLIDER_UNITS[name]
        to_replace[name] = ProfileSlider(config)
    return to_replace


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle a option flow for Adaptive Lighting."""

    def _flatten_section_input(self, user_input: dict[str, Any]) -> dict[str, Any]:
        """Flatten form sections into the persisted options."""
        flat_input: dict[str, Any] = {}
        for key, value in user_input.items():
            if key in OPTION_SECTIONS and isinstance(value, dict):
                flat_input.update(value)
            else:
                flat_input[key] = value
        return flat_input

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Handle options flow with collapsible sections."""
        conf = self.config_entry
        data = validate(conf)
        if conf.source == config_entries.SOURCE_IMPORT:
            return self.async_show_form(
                step_id="init",
                data_schema=None,
                description_placeholders=OPTIONS_FLOW_DESCRIPTION_PLACEHOLDERS,
            )

        form_data = {**conf.data, **conf.options}
        # Prefill the effective interval rather than a rejected legacy value.
        if (interval := data[CONF_INTERVAL]) is not None:
            form_data[CONF_INTERVAL] = interval.total_seconds()

        errors: dict[str, str] = {}
        if user_input is not None:
            flat_input = self._flatten_section_input(user_input)
            _apply_selected_preset(flat_input, data, form_data)
            # Explicitly override legacy values in entry.data when fields are cleared.
            flat_input.setdefault(CONF_LIGHTS, [])
            flat_input.setdefault(CONF_DAYLIGHT_FACADES, "")
            for name in OPTIONAL_FIELDS:
                value = flat_input.get(name)
                flat_input[name] = NONE_STR if value in (None, "") else value
            validate_options(flat_input, errors)
            if not errors:
                return self.async_create_entry(title="", data=flat_input)
            data.update(flat_input)
            form_data.update(flat_input)

        # Validate that all configured lights still exist
        all_lights = set(self.hass.states.async_entity_ids("light"))
        for configured_light in data[CONF_LIGHTS]:
            if configured_light not in all_lights:
                errors[CONF_LIGHTS] = "entity_missing"
                _LOGGER.error(
                    "%s: light entity %s is configured, but was not found",
                    data[CONF_NAME],
                    configured_light,
                )

        to_replace = _option_selectors()
        fields: dict[str, tuple[vol.Marker, Any]] = {}
        for name, default, validation in VALIDATION_TUPLES:
            current = form_data.get(name, default)
            key: vol.Marker
            if name in (CONF_LIGHTS, CONF_DAYLIGHT_FACADES) or name in OPTIONAL_FIELDS:
                # A schema default would reinsert the old value when the field is cleared.
                description = (
                    {"suggested_value": current}
                    if current not in (None, "", NONE_STR, [])
                    else None
                )
                key = vol.Optional(name, description=description)
            else:
                key = vol.Required(name, default=current)
            fields[name] = (key, to_replace.get(name, validation))

        top, sections = partition_options(fields)
        full_schema: dict[vol.Marker, Any] = dict(top.values())
        for section, section_fields in sections.items():
            full_schema[vol.Required(section)] = data_entry_flow.section(
                vol.Schema(dict(section_fields.values())),
                data_entry_flow.SectionConfig(collapsed=True),
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(full_schema),
            errors=errors,
            description_placeholders=OPTIONS_FLOW_DESCRIPTION_PLACEHOLDERS,
        )
