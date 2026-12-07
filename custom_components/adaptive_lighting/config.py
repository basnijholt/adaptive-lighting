"""YAML validation for Adaptive Lighting profiles."""

import logging
from collections.abc import Collection
from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.core import HomeAssistant

from .const import (
    _DOMAIN_SCHEMA,  # pyright: ignore[reportPrivateUsage]
    CONF_INTERVAL,
    CONF_NAME,
    DOMAIN,
    validate_interval,
)

_LOGGER = logging.getLogger(__name__)
PACKAGE_MERGE_HINT = "list"


def _all_unique_names(value: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate that all entities have a unique profile name."""
    vol.Unique()([profile[CONF_NAME] for profile in value])
    return value


def _yaml_schema(imported_names: Collection[str | None] = ()) -> vol.Schema:
    def validate_profile(profile: dict[str, Any]) -> dict[str, Any]:
        name = profile[CONF_NAME]
        seconds = profile[CONF_INTERVAL]
        try:
            interval = validate_interval(
                seconds,
                fallback_to_default=name in imported_names,
            )
        except vol.Invalid as err:
            err.prepend([CONF_INTERVAL])
            raise
        if (effective_seconds := interval.total_seconds()) != seconds:
            _LOGGER.warning(
                "Adaptive Lighting profile '%s' has YAML interval %g (minimum: 1 second); "
                "using %g seconds. Update the interval in YAML",
                name,
                seconds,
                effective_seconds,
            )
            return {**profile, CONF_INTERVAL: effective_seconds}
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


CONFIG_SCHEMA = _yaml_schema()


async def async_validate_config(
    hass: HomeAssistant,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Validate YAML before setup, allowing existing imports a safe fallback."""
    # Match by name: import updates the saved data, but the YAML is unchanged.
    imported_names = {
        entry.unique_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.source == SOURCE_IMPORT
    }
    schema = _yaml_schema(imported_names) if imported_names else CONFIG_SCHEMA
    return await cv.async_validate(hass, schema, config)
