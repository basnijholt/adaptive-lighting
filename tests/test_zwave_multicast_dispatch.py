"""Exercise real interval adaptations with a simulated Z-Wave service."""

import asyncio

import pytest
from homeassistant.components.adaptive_lighting import switch as al_switch
from homeassistant.components.adaptive_lighting import zwave_multicast
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes,
)
from homeassistant.components.adaptive_lighting.const import (
    CONF_DETECT_NON_HA_CHANGES,
    CONF_INITIAL_TRANSITION,
    CONF_INTERCEPT,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MIN_BRIGHTNESS,
    CONF_MULTI_LIGHT_INTERCEPT,
    CONF_SKIP_REDUNDANT_COMMANDS,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_TRANSITION,
    CONF_TRANSITION,
    CONF_ZWAVE_MULTICAST,
    DOMAIN,
    SERVICE_CHANGE_SWITCH_SETTINGS,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_TRANSITION,
    DATA_COMPONENT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.exceptions import ServiceNotFound
from homeassistant.setup import async_setup_component

from .test_switch import _call_light, _control_transition_clock, setup_switch


class _Dimmer(LightEntity):
    """Keep service requests separate from reported device levels."""

    _attr_supported_features = LightEntityFeature.TRANSITION
    _attr_should_poll = False
    _attr_color_mode = ColorMode.BRIGHTNESS

    def __init__(self, index, brightness):
        self._attr_name = f"Dimmer {index}"
        self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
        self._attr_brightness = brightness
        self._attr_is_on = bool(brightness)
        self._attr_available = brightness is not None
        self.commands = []

    async def async_turn_on(self, **kwargs):
        """Record a singlecast without immediately reporting the target."""
        self.commands.append(kwargs)

    def report(self, brightness):
        """Publish a device report."""
        self._attr_brightness = brightness
        self._attr_is_on = brightness > 0
        self.async_write_ha_state()


@pytest.fixture
async def dispatch(hass, monkeypatch):
    """Set up real light entities and a fixed 50% profile."""
    assert await async_setup_component(hass, "light", {})
    async with _control_transition_clock() as clock:

        async def setup(levels, *, unsupported=(), reject=False, **options):
            lights = [_Dimmer(i, value) for i, value in enumerate(levels)]
            await hass.data[DATA_COMPONENT].async_add_entities(lights)
            members = [light.entity_id for light in lights]
            groups = []

            async def multicast(call):
                groups.append(set(call.data[ATTR_ENTITY_ID]))
                if reject:
                    raise ServiceNotFound(
                        zwave_multicast.DOMAIN,
                        zwave_multicast.SERVICE,
                    )

            hass.services.async_register("zwave_js", "multicast_set_value", multicast)

            def get_node(_hass, entity_id):
                i = members.index(entity_id)
                if i in unsupported or not hass.states.is_state(entity_id, STATE_ON):
                    return None
                return ("network", i + 1)

            monkeypatch.setattr(al_switch, "eligible_node", get_node)
            monkeypatch.setattr(zwave_multicast, "eligible_node", get_node)
            _, switch = await setup_switch(
                hass,
                {
                    CONF_LIGHTS: members,
                    CONF_DETECT_NON_HA_CHANGES: False,
                    CONF_MIN_BRIGHTNESS: 50,
                    CONF_MAX_BRIGHTNESS: 50,
                    CONF_MULTI_LIGHT_INTERCEPT: False,
                    CONF_INITIAL_TRANSITION: 0,
                    CONF_TRANSITION: 55,
                    CONF_SKIP_REDUNDANT_COMMANDS: True,
                    CONF_ZWAVE_MULTICAST: True,
                    **options,
                },
            )
            assert not groups
            for light in lights:
                light.commands.clear()
            return switch, lights, groups, clock

        yield setup


@pytest.mark.parametrize(
    ("levels", "options", "group", "singles"),
    [
        pytest.param((120, 135), {CONF_ZWAVE_MULTICAST: False}, (), (0, 1), id="off"),
        pytest.param((126, 130), {}, (), (), id="all-redundant"),
        pytest.param((120, 130), {}, (), (0,), id="one-remaining"),
        pytest.param((120, 135), {"reject": True}, (0, 1), (0, 1), id="rejected"),
        pytest.param(
            (120, 135, 90, 126, 0, None),
            {"unsupported": (2,)},
            (0, 1),
            (2,),
            id="mixed",
        ),
    ],
)
async def test_periodic_dispatch(hass, dispatch, levels, options, group, singles):
    """Filter each light before grouping and retain AL transitions on fallback."""
    switch, lights, groups, _ = await dispatch(levels, **options)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    assert groups == ([{lights[i].entity_id for i in group}] if group else [])
    for i, light in enumerate(lights):
        assert light.commands == (
            [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}] if i in singles else []
        )
        assert switch.manager.is_transition_timer_running(light.entity_id) is (
            i in group or i in singles
        )


async def test_redundant_group_seeds_reported_brightness(hass, dispatch):
    """Seed manual-control baselines from reports when the whole group is skipped."""
    levels = (126, 130)
    switch, lights, groups, _ = await dispatch(levels)
    manager = switch.manager
    manager.last_service_data.clear()

    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()

    assert not groups
    for light, level in zip(lights, levels, strict=True):
        assert not light.commands
        assert not manager.is_transition_timer_running(light.entity_id)
        assert manager.last_service_data[light.entity_id][ATTR_BRIGHTNESS] == level


@pytest.mark.parametrize("multi", [False, True])
async def test_intercept_then_interval(hass, dispatch, multi):
    """Intercept activation normally, then multicast once during the fade."""
    switch, lights, groups, clock = await dispatch(
        (0, 0),
        **{CONF_INTERCEPT: True, CONF_MULTI_LIGHT_INTERCEPT: multi},
    )
    members = [light.entity_id for light in lights]
    for target in [members] if multi else members:
        await _call_light(hass, SERVICE_TURN_ON, target)
    await asyncio.gather(*switch.manager.adaptation_tasks)
    await hass.async_block_till_done()
    assert not groups
    for light in lights:
        assert light.commands == [{ATTR_BRIGHTNESS: 128}]
        light.report(120)
        light.commands.clear()
    await hass.async_block_till_done()

    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert groups == [set(members)]
    await clock.advance(54)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert groups == [set(members)]
    assert all(not light.commands for light in lights)


@pytest.mark.parametrize("missing", [False, True], ids=["off", "removed"])
async def test_light_lost_during_refresh(hass, dispatch, monkeypatch, missing):
    """Skip a member that switches off or disappears during its own refresh."""
    switch, (remaining, lost), groups, _ = await dispatch(
        (120, 120),
        **{CONF_DETECT_NON_HA_CHANGES: True},
    )

    async def refresh(_hass, entity_id):
        if entity_id == lost.entity_id:
            if missing:
                hass.states.async_remove(entity_id)
            else:
                lost.report(0)

    monkeypatch.setattr(al_switch, "async_update_entity", refresh)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not groups
    assert remaining.commands == [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}]
    assert not lost.commands
    assert not switch.manager.is_transition_timer_running(lost.entity_id)


@pytest.mark.parametrize("change", ["off", "manual", "disable"])
async def test_superseded_candidate(hass, dispatch, monkeypatch, change):
    """Recheck the first candidate after the second light's state refresh."""
    switch, (first, second), groups, _ = await dispatch(
        (120, 120),
        **{CONF_DETECT_NON_HA_CHANGES: True},
    )

    async def refresh(_hass, entity_id):
        if entity_id != second.entity_id:
            return
        if change == "off":
            first.report(0)
        elif change == "manual":
            await _call_light(hass, SERVICE_TURN_ON, first.entity_id, brightness=124)
        else:
            await hass.services.async_call(
                DOMAIN,
                SERVICE_CHANGE_SWITCH_SETTINGS,
                {ATTR_ENTITY_ID: switch.entity_id, CONF_ZWAVE_MULTICAST: False},
                blocking=True,
            )

    monkeypatch.setattr(al_switch, "async_update_entity", refresh)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not groups
    if change == "disable":
        # Only the forced settings update may issue commands.
        assert first.commands == second.commands == [{ATTR_BRIGHTNESS: 128}]
        return
    if change == "manual":
        assert first.commands == [{ATTR_BRIGHTNESS: 124}]
        manual = switch.manager.get_manual_control_attributes(first.entity_id)
        assert LightControlAttributes.BRIGHTNESS in manual
    else:
        assert not first.commands
    assert second.commands == [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}]


async def test_sleep_change_uses_individual_transitions(hass, dispatch):
    """A forced sleep adaptation preserves its own target and duration."""
    switch, lights, groups, _ = await dispatch(
        (120, 120),
        **{CONF_SLEEP_BRIGHTNESS: 20, CONF_SLEEP_TRANSITION: 6},
    )
    await hass.services.async_call(
        "switch",
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: switch.sleep_mode_switch.entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not groups
    for light in lights:
        assert light.commands == [{ATTR_BRIGHTNESS: 51, ATTR_TRANSITION: 6}]


@pytest.mark.parametrize("replacement", ["reset", "command"])
async def test_rejection_after_newer_action(hass, dispatch, replacement):
    """A rejected group must not undo newer bookkeeping or resend that light."""
    switch, (first, second), _, _ = await dispatch((120, 120))
    manager = switch.manager

    async def reject(_call):
        if replacement == "reset":
            manager.reset(first.entity_id)
        else:
            manager.record_adaptation_command(
                {
                    ATTR_ENTITY_ID: first.entity_id,
                    ATTR_BRIGHTNESS: 90,
                    ATTR_TRANSITION: 7,
                },
                "newer",
                transition_grace=0,
            )
        raise ServiceNotFound(zwave_multicast.DOMAIN, zwave_multicast.SERVICE)

    hass.services.async_register("zwave_js", "multicast_set_value", reject)
    await switch._async_update_at_interval_action()
    await hass.async_block_till_done()
    assert not first.commands
    assert second.commands == [{ATTR_BRIGHTNESS: 128, ATTR_TRANSITION: 55}]
    if replacement == "reset":
        assert first.entity_id not in manager.last_service_data
        assert not manager.is_transition_timer_running(first.entity_id)
    else:
        assert manager.last_service_data[first.entity_id][ATTR_BRIGHTNESS] == 90
        assert manager.pending_transition_context_ids[first.entity_id] == "newer"
        assert manager.is_transition_timer_running(first.entity_id)


async def test_cancel_during_dispatch(hass, dispatch):
    """Cancellation after entering the service must not replay the group."""
    switch, lights, _, _ = await dispatch((120, 120))
    entered = asyncio.Event()

    async def pending(_call):
        entered.set()
        await asyncio.Event().wait()

    hass.services.async_register("zwave_js", "multicast_set_value", pending)
    task = hass.async_create_task(switch._async_update_at_interval_action())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert all(not light.commands for light in lights)
    assert all(
        switch.manager.is_transition_timer_running(light.entity_id) for light in lights
    )
