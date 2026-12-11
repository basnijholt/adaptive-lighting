"""Tests for the essential-logging observer."""

from itertools import pairwise
from unittest.mock import Mock

from homeassistant.core import Event, State

from custom_components.adaptive_lighting.const import DEFAULT_ESSENTIAL_LOGGING
from custom_components.adaptive_lighting.logbook import (
    EVENT_ESSENTIAL_LIGHT_STATE,
    EssentialLightObserver,
)


def test_essential_logging_is_opt_in(monkeypatch):
    """The default mode attaches no essential-logging listener."""
    switch = Mock(_essential_logging=DEFAULT_ESSENTIAL_LOGGING)
    switch.hass.data = {}
    subscribe = Mock()
    monkeypatch.setattr(
        "custom_components.adaptive_lighting.logbook.async_track_state_change_event",
        subscribe,
    )

    observer = EssentialLightObserver(switch)
    assert observer.refresh() is False
    subscribe.assert_not_called()


def test_restored_baseline_replaces_a_pending_turn_on(monkeypatch):
    """A complete restored baseline cannot emit a delayed turn-on event."""
    light = "light.test"
    switch = Mock(_essential_logging=True, _configured_lights=[light])
    switch.hass.data = {}
    switch.hass.states.get.return_value = None
    subscribe = Mock()
    monkeypatch.setattr(
        "custom_components.adaptive_lighting.logbook.async_track_state_change_event",
        subscribe,
    )
    observer = EssentialLightObserver(switch)
    observer.refresh()

    sequence = [
        State(light, "off"),
        State(light, "on", {"color_mode": "brightness"}),
        *[
            State(
                light,
                "on",
                {
                    "color_mode": "brightness",
                    "brightness": brightness,
                    "restored": restored,
                },
            )
            for brightness, restored in ((100, True), (110, False), (120, False))
        ],
    ]
    for old_state, new_state in pairwise(sequence):
        observer._state_changed(
            Event(
                "state_changed",
                {"entity_id": light, "old_state": old_state, "new_state": new_state},
            ),
        )

    switch.hass.bus.async_fire.assert_called_once()
    event_type, payload = switch.hass.bus.async_fire.call_args.args
    assert event_type == EVENT_ESSENTIAL_LIGHT_STATE
    assert payload["previous_state"] == "off"
    assert observer.snapshots[light]["brightness"] == 110
