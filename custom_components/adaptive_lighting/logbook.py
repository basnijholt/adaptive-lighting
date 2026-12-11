"""Bounded initial light observations and their native Logbook descriptions."""

from __future__ import annotations

from math import isfinite
from typing import TYPE_CHECKING, Any

from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event

from .const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Callable

    from .switch import AdaptiveSwitch

EVENT_ESSENTIAL_LIGHT_STATE = f"{DOMAIN}.essential_light_state"
_OBSERVERS = f"{DOMAIN}.essential_observers"
_COLOR_ATTRIBUTES = {
    "color_temp": "color_temp_kelvin",
    "hs": "hs_color",
    "xy": "xy_color",
    "rgb": "rgb_color",
    "rgbw": "rgbw_color",
    "rgbww": "rgbww_color",
}
_COLOR_COMPONENTS = {"hs": 2, "xy": 2, "rgb": 3, "rgbw": 4, "rgbww": 5}


def _finite_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
    )


def initial_values(state: State, initial_at: str) -> dict[str, Any] | None:
    """Use the first complete reported value, never a computed adaptation target."""
    attributes = state.attributes
    mode = attributes.get("color_mode")
    if mode not in {"onoff", "brightness", "white", *_COLOR_ATTRIBUTES}:
        return None
    values: dict[str, Any] = {"initial_at": initial_at, "color_mode": mode}
    if mode != "onoff":
        brightness = attributes.get("brightness")
        if not _finite_number(brightness) or not 0 <= brightness <= 255:
            return None
        values["brightness"] = attributes["brightness"]
    if color_attribute := _COLOR_ATTRIBUTES.get(mode):
        color = attributes.get(color_attribute)
        if mode == "color_temp":
            if not _finite_number(color) or color <= 0:
                return None
        elif (
            not isinstance(color, (list, tuple))
            or len(color) != _COLOR_COMPONENTS[mode]
            or not all(_finite_number(value) for value in color)
        ):
            return None
        values["color"] = color
    return values


class EssentialLightObserver:
    """Observe validated profile targets even while adaptation is switched off.

    Each profile keeps one current snapshot per light. Overlapping profiles use
    one deterministic event owner; membership changes establish a silent baseline.
    No listener or state survives unloading its profile.
    """

    def __init__(self, switch: AdaptiveSwitch) -> None:
        """Initialize an observer for a single profile."""
        self.switch = switch
        self.hass: HomeAssistant = switch.hass
        self.snapshots: dict[str, dict[str, Any]] = {}
        self.targets: set[str] = set()
        # Each pending snapshot keeps its timestamp and whether it is silent.
        self._pending: dict[str, tuple[str, bool]] = {}
        self._remove_listener: Callable[[], None] | None = None

    def _targets(self) -> set[str]:
        targets: set[str] = set()
        pending = list(self.switch._configured_lights)
        while pending:
            entity_id = pending.pop()
            if entity_id in targets or not entity_id.startswith("light."):
                continue
            targets.add(entity_id)
            if state := self.hass.states.get(entity_id):
                members = state.attributes.get("entity_id", ())
                if isinstance(members, (list, tuple)):
                    pending.extend(
                        member for member in members if isinstance(member, str)
                    )
        return targets

    def _capture_baseline(self, state: State) -> None:
        initial_at = state.last_changed.isoformat()
        if values := initial_values(state, initial_at):
            self.snapshots[state.entity_id] = values
            self._pending.pop(state.entity_id, None)
        else:
            self._pending[state.entity_id] = (initial_at, True)

    def _forget_light(self, entity_id: str) -> None:
        self.snapshots.pop(entity_id, None)
        self._pending.pop(entity_id, None)

    @callback
    def refresh(self) -> bool:
        """Update exact group membership, returning whether its projection changed."""
        if not self.switch._essential_logging:
            self.close()
            return False
        observers = self.hass.data.setdefault(_OBSERVERS, [])
        if self not in observers:
            observers.append(self)
        targets = self._targets()
        changed = targets != self.targets
        if not changed and self._remove_listener is not None:
            return False
        if self._remove_listener:
            self._remove_listener()
        for entity_id in self.targets - targets:
            self._forget_light(entity_id)
        for entity_id in targets - self.targets:
            if (state := self.hass.states.get(entity_id)) and state.state == "on":
                self._capture_baseline(state)
        self.targets = targets
        mode_ids = {
            self.switch.sleep_mode_switch.entity_id,
            self.switch.adapt_color_switch.entity_id,
            self.switch.adapt_brightness_switch.entity_id,
        }
        self._remove_listener = (
            async_track_state_change_event(
                self.hass,
                targets | mode_ids,
                self._state_changed,
            )
            if targets
            else None
        )
        return changed

    @callback
    def close(self) -> None:
        """Release only this profile's observer and bounded projection."""
        if self._remove_listener:
            self._remove_listener()
            self._remove_listener = None
        observers = self.hass.data.get(_OBSERVERS, [])
        if self in observers:
            observers.remove(self)
        if not observers:
            self.hass.data.pop(_OBSERVERS, None)
        self.targets.clear()
        self.snapshots.clear()
        self._pending.clear()

    @callback
    def _state_changed(self, event: Event) -> None:  # noqa: PLR0912
        entity_id = event.data["entity_id"]
        old: State | None = event.data.get("old_state")
        new: State | None = event.data.get("new_state")
        membership_changed = self.refresh()
        if entity_id not in self.targets:
            if membership_changed or (
                old is not None and new is not None and old.state != new.state
            ):
                self.switch.async_write_ha_state()
            return
        if new is None:
            self._forget_light(entity_id)
            self.switch.async_write_ha_state()
            return
        # Addition/restore is a baseline, not evidence of a physical turn-on.
        if (
            old is None
            or old.attributes.get("restored")
            or new.attributes.get("restored")
        ):
            if new.state == "on":
                self._capture_baseline(new)
            self.switch.async_write_ha_state()
            return
        transition = old.state != new.state
        completed: dict[str, Any] | None = None
        silent = False
        if new.state == "on":
            if old.state == "off":
                self.snapshots.pop(entity_id, None)
                self._pending[entity_id] = (new.last_changed.isoformat(), False)
            elif (
                old.state in {"unknown", "unavailable"}
                and entity_id not in self.snapshots
            ):
                self._pending.setdefault(
                    entity_id,
                    (new.last_changed.isoformat(), True),
                )
            if pending := self._pending.get(entity_id):
                initial_at, silent = pending
                if completed := initial_values(new, initial_at):
                    self.snapshots[entity_id] = completed
                    self._pending.pop(entity_id)
        elif new.state == "off":
            self._pending.pop(entity_id, None)
        if membership_changed or transition or completed is not None:
            self.switch.async_write_ha_state()
        if not transition and (completed is None or silent):
            return
        owners = (
            observer
            for observer in self.hass.data.get(_OBSERVERS, ())
            if entity_id in observer.targets
        )
        owner = min(
            owners,
            key=lambda observer: observer.switch.entity_id,
            default=None,
        )
        if owner is not self:
            return
        data = {
            "entity_id": self.switch.entity_id,
            "light_entity_id": entity_id,
            "light_name": new.name,
            "state": new.state,
            "previous_state": old.state,
            "initial_at": new.last_changed.isoformat(),
        }
        if completed is not None:
            data.update(completed)
            if not transition:
                data["initial_complete"] = True
        self.hass.bus.async_fire(
            EVENT_ESSENTIAL_LIGHT_STATE,
            data,
            context=event.context,
        )


@callback
def async_describe_events(_hass: HomeAssistant, async_describe_event: Callable) -> None:
    """Expose essential events on the recorded profile's native Logbook."""

    @callback
    def describe(event: Any) -> dict[str, Any]:
        data = event.data
        state = data["state"]
        if state in {"on", "off"} and data.get("previous_state") in {
            "unknown",
            "unavailable",
        }:
            state = f"available ({state})"
        message = f"{data.get('light_name', data['light_entity_id'])}: {state}"
        if data.get("initial_complete"):
            message += " (initial values)"
        for key in ("brightness", "color_mode", "color"):
            if key in data:
                message += f", {key}={data[key]}"
        return {
            "name": "Adaptive Lighting",
            "message": message,
            "entity_id": data["entity_id"],
            "context_id": event.context_id,
        }

    async_describe_event(DOMAIN, EVENT_ESSENTIAL_LIGHT_STATE, describe)
