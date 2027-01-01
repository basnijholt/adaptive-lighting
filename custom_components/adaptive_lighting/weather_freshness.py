"""Track freshness of Home Assistant weather reports, including identical updates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import (
        CALLBACK_TYPE,
        Event,
        EventStateChangedData,
        EventStateReportedData,
        HomeAssistant,
        State,
    )

WEATHER_TIMEOUT = timedelta(hours=3)


def weather_status(state: State | None, now: datetime) -> str:
    """Use the last report, including identical updates, to detect stale weather."""
    if state is None:
        return "missing"
    if state.attributes.get("restored") is True:
        return "restored"
    if state.state in ("unknown", "unavailable", ""):
        return "unavailable"

    reported = getattr(state, "last_reported", None)
    if (
        not isinstance(reported, datetime)
        or reported.utcoffset() is None
        or now.utcoffset() is None
    ):
        return "stale"
    # Compare instants, including across a local DST transition or a clock reset.
    try:
        age = now.astimezone(UTC) - reported.astimezone(UTC)
    except OverflowError:
        return "stale"
    return "current" if timedelta(0) <= age < WEATHER_TIMEOUT else "stale"


@callback
def async_track_weather(
    hass: HomeAssistant,
    entity_id: str,
    refresh: Callable[[], None],
) -> CALLBACK_TYPE:
    """Notify on changed data, expiration and recovery without polling."""
    attached = True
    cancel: CALLBACK_TYPE | None = None

    def sync_deadline() -> bool:
        """Check the latest report and arm at most one expiry per profile."""
        nonlocal cancel
        state = hass.states.get(entity_id)
        if state is None or weather_status(state, dt_util.utcnow()) != "current":
            if cancel is not None:
                cancel()
                cancel = None
            return False
        # A new report normally extends the deadline. Recheck when the old
        # timer fires instead of churning timer handles at every observation.
        if cancel is None:
            cancel = async_track_point_in_utc_time(
                hass,
                expire,
                state.last_reported.astimezone(UTC) + WEATHER_TIMEOUT,
            )
        return True

    @callback
    def expire(_: datetime) -> None:
        nonlocal cancel
        if not attached or cancel is None:
            return
        cancel = None
        if not sync_deadline():
            refresh()

    @callback
    def observe(
        event: Event[EventStateChangedData] | Event[EventStateReportedData],
    ) -> None:
        if not attached:
            return
        was_current = cancel is not None
        current = sync_deadline()
        if event.event_type == EVENT_STATE_CHANGED or was_current != current:
            refresh()

    remove_change = async_track_state_change_event(hass, entity_id, observe)
    remove_report = async_track_state_report_event(hass, entity_id, observe)
    sync_deadline()

    @callback
    def remove() -> None:
        nonlocal attached
        attached = False
        remove_change()
        remove_report()
        if cancel is not None:
            cancel()

    return remove
