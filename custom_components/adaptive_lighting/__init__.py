"""Adaptive Lighting integration in Home-Assistant."""

import logging
from functools import partial
from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import CONF_SOURCE, MAJOR_VERSION, MINOR_VERSION, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import service

from .const import (
    _DOMAIN_SCHEMA,  # pyright: ignore[reportPrivateUsage]
    ATTR_ADAPTIVE_LIGHTING_MANAGER,
    CONF_NAME,
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_CHANGE_SWITCH_SETTINGS,
    SERVICE_SET_MANUAL_CONTROL,
    SET_MANUAL_CONTROL_SCHEMA,
    UNDO_UPDATE_LISTENER,
    apply_service_schema,
    change_switch_settings_schema,
)
from .switch import (
    AdaptiveLightingManager,
    handle_apply_service,
    handle_change_switch_settings,
    handle_set_manual_control_service,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.NUMBER, Platform.SWITCH]

# HA 2026.11 expects config entry methods to return None on success; older
# releases treat anything but a boolean as a failure.
_ENTRY_METHODS_RETURN_NONE = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 11)


def _entry_result(*, ok: bool) -> bool | None:
    """Return a config entry method result in the form this HA release expects."""
    if ok and _ENTRY_METHODS_RETURN_NONE:
        return None
    return ok


def _all_unique_names(value: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate that all entities have a unique profile name."""
    hosts = [device[CONF_NAME] for device in value]
    schema = vol.Schema(vol.Unique())
    schema(hosts)
    return value


CONFIG_SCHEMA = vol.Schema(
    {DOMAIN: vol.All(cv.ensure_list, [_DOMAIN_SCHEMA], _all_unique_names)},
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Import integration from config."""
    hass.services.async_register(
        domain=DOMAIN,
        service=SERVICE_APPLY,
        service_func=partial(handle_apply_service, hass),
        schema=apply_service_schema(),
    )

    hass.services.async_register(
        domain=DOMAIN,
        service=SERVICE_SET_MANUAL_CONTROL,
        service_func=partial(handle_set_manual_control_service, hass),
        schema=SET_MANUAL_CONTROL_SCHEMA,
    )

    if register_platform_service := getattr(
        service,
        "async_register_platform_entity_service",
        None,
    ):
        register_platform_service(
            hass,
            DOMAIN,
            SERVICE_CHANGE_SWITCH_SETTINGS,
            entity_domain=Platform.SWITCH,
            func=handle_change_switch_settings,
            schema=change_switch_settings_schema(),
        )

    if DOMAIN in config:
        # Existing entries can start setup before their import flows finish.
        hass.data.setdefault(DOMAIN, {})["__yaml__"] = {
            entry[CONF_NAME] for entry in config[DOMAIN]
        }
        for entry in config[DOMAIN]:
            hass.async_create_task(
                hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={CONF_SOURCE: SOURCE_IMPORT},
                    data=entry,
                ),
            )
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
) -> bool | None:
    """Set up the component."""
    if config_entry.source == SOURCE_IMPORT and config_entry.unique_id not in (
        hass.data.get(DOMAIN, {}).get("__yaml__", ())
    ):
        _LOGGER.warning(
            "Deleting Adaptive Lighting switch '%s' because it was removed from YAML",
            config_entry.unique_id,
        )
        # Removal takes the setup lock. Let this setup finish first, without
        # forwarding either platform or registering the update listener.
        hass.async_create_task(hass.config_entries.async_remove(config_entry.entry_id))
        return _entry_result(ok=True)

    data = hass.data.setdefault(DOMAIN, {})

    undo_listener = config_entry.add_update_listener(async_update_options)
    data[config_entry.entry_id] = {UNDO_UPDATE_LISTENER: undo_listener}
    # HA awaits each platform's entity additions. Forward one at a time so an
    # enabled number restores before the switch can send its first adaptation.
    for platform in PLATFORMS:
        await hass.config_entries.async_forward_entry_setups(config_entry, [platform])

    if (manager := data.get(ATTR_ADAPTIVE_LIGHTING_MANAGER)) is not None:
        manager.retire_pending_entry_lights(config_entry.entry_id)
    return _entry_result(ok=True)


async def async_update_options(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Update options."""
    await hass.config_entries.async_reload(config_entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
) -> bool | None:
    """Unload a config entry."""
    data = hass.data.get(DOMAIN, {})
    if config_entry.entry_id not in data:
        return _entry_result(ok=True)  # A deleted YAML import never set up platforms.

    # Unload every platform: leaving the number entity loaded here would
    # strand it when the entry is removed or reloaded.
    unload_ok = await hass.config_entries.async_unload_platforms(
        config_entry,
        PLATFORMS,
    )
    if not unload_ok:
        return False

    entry = data.pop(config_entry.entry_id)
    entry[UNDO_UPDATE_LISTENER]()
    if (switch := entry.get(Platform.SWITCH)) is not None:
        manager: AdaptiveLightingManager = switch.manager
        manual_lights = {
            light
            for light in switch.lights
            if manager.get_manual_control_attributes(light)
        }
        manager.remove_unowned_lights(set(switch.lights) - manual_lights)
        if manual_lights:
            # HA holds the same lock across unload and setup on reload. Let the
            # replacement claim its lights before retiring any manual state or timers.
            manager.pending_light_retirements[config_entry.entry_id] = manual_lights
            hass.async_create_task(
                _async_finish_unload(hass, config_entry, manager),
                eager_start=True,
            )
            return _entry_result(ok=True)

    _disable_unused_manager(hass)
    return _entry_result(ok=True)


async def _async_finish_unload(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    manager: AdaptiveLightingManager,
) -> None:
    async with config_entry.setup_lock:
        if config_entry.entry_id in manager.pending_light_retirements:
            manager.retire_pending_entry_lights(config_entry.entry_id)
            _disable_unused_manager(hass)


def _disable_unused_manager(hass: HomeAssistant) -> None:
    data = hass.data[DOMAIN]
    # "__yaml__" must outlive the entries so a later reload can tell imported
    # YAML switches from deleted ones.
    non_entry_keys = {ATTR_ADAPTIVE_LIGHTING_MANAGER, "__yaml__"}
    if (
        (manager := data.get(ATTR_ADAPTIVE_LIGHTING_MANAGER)) is not None
        and data.keys() <= non_entry_keys
        and not manager.pending_light_retirements
    ):
        del data[ATTR_ADAPTIVE_LIGHTING_MANAGER]
        manager.disable()

    if not data:
        hass.data.pop(DOMAIN)
