"""YAML validation for Adaptive Lighting profiles."""

import logging
from collections.abc import Mapping
from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.core import HomeAssistant, callback

from .const import (
    _DOMAIN_SCHEMA,  # pyright: ignore[reportPrivateUsage]
    CONF_INTERVAL,
    CONF_NAME,
    DOMAIN,
    INTERVAL_MIN_ERROR,
    MIN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)
PACKAGE_MERGE_HINT = "list"


def _all_unique_names(value: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate that all entities have a unique profile name."""
    vol.Unique()([profile[CONF_NAME] for profile in value])
    return value


def _yaml_schema(saved_intervals: Mapping[str | None, Any]) -> vol.Schema:
    def validate_profile(profile: dict[str, Any]) -> dict[str, Any]:
        seconds = profile[CONF_INTERVAL]
        if seconds >= MIN_INTERVAL:
            return profile
        name = profile[CONF_NAME]
        if seconds != saved_intervals.get(name):
            raise vol.Invalid(INTERVAL_MIN_ERROR, path=[CONF_INTERVAL])
        _LOGGER.warning(
            "Adaptive Lighting profile '%s' has YAML interval %g below the "
            "%d-second minimum; update the interval in YAML",
            name,
            seconds,
            MIN_INTERVAL,
        )
        # Keep the original interval for the next startup; runtime uses a safe default.
        return profile

    return vol.Schema(
        {
            DOMAIN: vol.All(
                cv.ensure_list,
                [vol.All(_DOMAIN_SCHEMA, validate_profile)],
                _all_unique_names,
            ),
        },
        extra=vol.ALLOW_EXTRA,
    )


CONFIG_SCHEMA = _yaml_schema({})


@callback
def async_update_yaml_entry(hass: HomeAssistant, profile: dict[str, Any]) -> bool:
    """Apply YAML to an existing entry without changing its source or options."""
    entry = hass.config_entries.async_entry_for_domain_unique_id(
        DOMAIN,
        profile[CONF_NAME],
    )
    if entry is None:
        return False
    hass.config_entries.async_update_entry(entry, data=profile)
    return True


async def async_validate_config(
    hass: HomeAssistant,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Validate YAML before setup, allowing only unchanged legacy intervals."""
    # A YAML import writes seconds to entry.data without changing the entry source.
    saved_intervals = {
        entry.unique_id: entry.data[CONF_INTERVAL]
        for entry in hass.config_entries.async_entries(DOMAIN)
        if CONF_INTERVAL in entry.data
    }
    schema = _yaml_schema(saved_intervals) if saved_intervals else CONFIG_SCHEMA
    return await cv.async_validate(hass, schema, config)
