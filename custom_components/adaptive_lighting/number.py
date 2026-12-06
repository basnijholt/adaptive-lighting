"""A per-switch intensity dial for Adaptive Lighting.

Adds one number entity per configuration, sitting alongside the Sleep Mode /
Adapt Brightness / Adapt Color switches on the same device:

    number.adaptive_lighting_<name>_intensity

100% is the normal adaptive behaviour. 0% is the switch's floor, set by the
``intensity_floor`` option: its sleep settings (``sleep_brightness`` and
``sleep_color_temp``) by default, or its ``min_brightness``/``min_color_temp``.
Anything in between blends the two, recomputed continuously so the sun still
moves the light through a smaller range. At 0%, the target stays at the endpoint.

The entity is disabled by default, which leaves the profile at 100%. When
enabled, the value survives restarts via RestoreEntity. Changes are applied to
the switch immediately instead of waiting for the next adaptation interval.
"""

from __future__ import annotations

from contextlib import suppress
from math import isfinite
from typing import TYPE_CHECKING

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import PERCENTAGE
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_NAME,
    DEFAULT_INTENSITY,
    DOMAIN,
    ICON_INTENSITY,
    INTENSITY_NUMBER,
)
from .helpers import clamp
from .switch import validate

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .switch import AdaptiveSwitch


async def async_setup_entry(
    _hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register the intensity number for one Adaptive Lighting configuration."""
    async_add_entities([AdaptiveIntensityNumber(config_entry)])


class AdaptiveIntensityNumber(NumberEntity, RestoreEntity):
    """A 0-100% dial between the adaptive settings and the switch's floor."""

    _attr_native_min_value = 0.0
    _attr_native_max_value = DEFAULT_INTENSITY
    _attr_native_value = DEFAULT_INTENSITY
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_should_poll = False
    _attr_entity_registry_enabled_default = False
    # Matches the sibling switches: the device supplies "Adaptive Lighting:
    # <name>" and this entity contributes only "Intensity".
    _attr_has_entity_name = True
    _attr_translation_key = "intensity"
    _attr_icon = ICON_INTENSITY

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Initialize the intensity number."""
        self._config_entry_id = config_entry.entry_id
        self._config_name = validate(config_entry)[CONF_NAME]
        self._attr_unique_id = f"{self._config_name}_intensity"

    @property
    def device_info(self) -> DeviceInfo:
        """Group with the other entities for this configuration."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._config_name)},
            name=f"Adaptive Lighting: {self._config_name}",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _switch(self) -> AdaptiveSwitch | None:
        """The AdaptiveSwitch this dial belongs to, if it is set up yet."""
        entry = self.hass.data.get(DOMAIN, {}).get(self._config_entry_id, {})
        return entry.get(SWITCH_DOMAIN)

    async def async_added_to_hass(self) -> None:
        """Restore the last value before the switch starts adapting lights."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            with suppress(ValueError):  # Ignore non-numeric states (e.g. unavailable).
                self._attr_native_value = self._bounded_value(float(last_state.state))
        # HA does not call this hook for disabled entities. Publish only the
        # live dial, after it has restored the value the switch should start at.
        self.hass.data[DOMAIN][self._config_entry_id][INTENSITY_NUMBER] = self
        await self._push(self._attr_native_value, adapt=False)

    async def async_will_remove_from_hass(self) -> None:
        """Forget the live dial and leave the profile at its default intensity."""
        await super().async_will_remove_from_hass()
        entry = self.hass.data.get(DOMAIN, {}).get(self._config_entry_id, {})
        if entry.get(INTENSITY_NUMBER) is self:
            del entry[INTENSITY_NUMBER]
            await self._push(DEFAULT_INTENSITY, adapt=False)

    async def async_set_native_value(self, value: float) -> None:
        """Set a new intensity and re-adapt the lights straight away."""
        self._attr_native_value = self._bounded_value(value)
        self.async_write_ha_state()
        await self._push(self._attr_native_value, adapt=True)

    def _bounded_value(self, value: float) -> float:
        if not isfinite(value):
            return DEFAULT_INTENSITY
        return clamp(
            float(value),
            self._attr_native_min_value,
            self._attr_native_max_value,
        )

    async def _push(self, value: float, *, adapt: bool) -> None:
        if (
            (switch := self._switch) is not None
            and switch.hass is not None
            and switch.is_on is not None
            and not switch._removed
        ):
            await switch.async_set_intensity(value, adapt=adapt)
