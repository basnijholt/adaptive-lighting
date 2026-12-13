"""Exercise Adaptive Lighting through Home Assistant's Z-Wave service."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.components.adaptive_lighting import zwave_multicast
from homeassistant.components.adaptive_lighting.adaptation_utils import (
    LightControlAttributes,
)
from homeassistant.components.adaptive_lighting.switch import (
    AdaptiveLightingManager,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    MAJOR_VERSION,
    MINOR_VERSION,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import Context
from homeassistant.setup import async_setup_component

try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:  # Home Assistant < 2026.11
    from tests.common import MockConfigEntry

# Earlier Core versions report these target errors as generic schema failures.
# Without an unambiguous pre-send signal AL must avoid duplicate commands.
_TARGET_ERROR_SINGLECASTS = 2 if (MAJOR_VERSION, MINOR_VERSION) >= (2026, 12) else 0


def test_brightness_matches_singlecast():
    """Match the Z-Wave light platform for every nonzero Home Assistant level."""
    from homeassistant.components.zwave_js.light import byte_to_zwave_brightness

    for level in range(1, 256):
        command = {"entity_id": "light.example", "brightness": level, "transition": 1}
        assert zwave_multicast.command_key(("network", 2), command) == (
            "network",
            byte_to_zwave_brightness(level),
            1,
        )


@pytest.fixture
def register_dimmer(hass, device_registry, entity_registry):
    """Use Core's actual device and entity resolution with a fake controller."""

    def register(network, endpoint=0, node_id=2):
        metadata = SimpleNamespace(
            type="number",
            writeable=True,
            value_change_options=["transitionDuration"],
        )
        node = SimpleNamespace(
            node_id=node_id,
            ready=True,
            is_listening=True,
            is_secure=False,
            status=SimpleNamespace(name="ALIVE"),
            command_classes=[SimpleNamespace(id=38, version=2, is_secure=False)],
            values={f"{node_id}-38-0-targetValue": SimpleNamespace(metadata=metadata)},
        )
        entry = MockConfigEntry(domain="zwave_js", state=ConfigEntryState.LOADED)
        entry.add_to_hass(hass)
        controller = SimpleNamespace(nodes={node_id: node})
        entry.runtime_data = SimpleNamespace(
            client=SimpleNamespace(driver=SimpleNamespace(controller=controller)),
        )
        device = device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("zwave_js", f"{network}-{node_id}")},
        )
        light = entity_registry.async_get_or_create(
            "light",
            "zwave_js",
            f"{network}.{node_id}-38-{endpoint}-currentValue",
            config_entry=entry,
            device_id=device.id,
        ).entity_id
        hass.states.async_set(
            light,
            STATE_ON,
            {"supported_color_modes": ["brightness"]},
        )
        return light, entry, node, metadata

    return register


async def test_eligible_node_network_and_state(hass, register_dimmer):
    """Match only on-state root dimmers and keep identical node IDs separate."""
    first, entry, _, _ = register_dimmer("first")
    second, other, _, _ = register_dimmer("second")
    child, _, _, _ = register_dimmer("third", endpoint=1)
    out_of_range, _, _, _ = register_dimmer("fourth", node_id=233)
    assert zwave_multicast.eligible_node(hass, first) is None
    hass.services.async_register("zwave_js", "multicast_set_value", AsyncMock())
    assert zwave_multicast.eligible_node(hass, first) == (entry.entry_id, 2)
    assert zwave_multicast.eligible_node(hass, second) == (other.entry_id, 2)
    assert zwave_multicast.eligible_node(hass, child) is None
    assert zwave_multicast.eligible_node(hass, out_of_range) is None
    for state in (STATE_OFF, STATE_UNAVAILABLE):
        hass.states.async_set(first, state, {"supported_color_modes": ["brightness"]})
        assert zwave_multicast.eligible_node(hass, first) is None
    hass.states.async_set(first, STATE_ON, {"supported_color_modes": ["color_temp"]})
    assert zwave_multicast.eligible_node(hass, first) is None
    other.runtime_data.client.driver = None
    assert zwave_multicast.eligible_node(hass, second) is None


@pytest.mark.parametrize(
    ("attribute", "value"),
    [
        ("ready", False),
        ("is_listening", False),
        ("is_secure", True),
        ("is_secure", None),
        ("status", SimpleNamespace(name="DEAD")),
        ("command_classes", []),
        ("command_classes", [SimpleNamespace(id=32, version=2, is_secure=False)]),
        ("command_classes", [SimpleNamespace(id=38, version=1, is_secure=False)]),
        ("command_classes", [SimpleNamespace(id=38, version=2, is_secure=True)]),
        ("values", {}),
        ("type", "boolean"),
        ("writeable", False),
        ("value_change_options", []),
    ],
)
async def test_ineligible_node_or_metadata(hass, register_dimmer, attribute, value):
    """Reject unsafe nodes and unsupported CC38 targets."""
    hass.services.async_register("zwave_js", "multicast_set_value", AsyncMock())
    light, entry, node, metadata = register_dimmer("example")
    assert zwave_multicast.eligible_node(hass, light) == (entry.entry_id, 2)
    setattr(node if hasattr(node, attribute) else metadata, attribute, value)
    assert zwave_multicast.eligible_node(hass, light) is None


@pytest.fixture
async def manager(hass):
    """Set up AL's real bookkeeping and release timers on teardown."""
    assert await async_setup_component(hass, "light", {})
    manager = AdaptiveLightingManager(hass)
    try:
        yield manager
    finally:
        manager.disable()


@pytest.mark.parametrize(
    ("failure", "expected_multicasts", "expected_singlecasts"),
    [
        ("none", 1, 0),
        ("no_nodes", 0, _TARGET_ERROR_SINGLECASTS),
        ("mixed_networks", 0, _TARGET_ERROR_SINGLECASTS),
        ("driver_not_ready", 0, _TARGET_ERROR_SINGLECASTS),
        ("callback", 1, 0),
    ],
)
async def test_core_service_dispatch(
    hass,
    manager,
    monkeypatch,
    failure,
    expected_multicasts,
    expected_singlecasts,
):
    """Fall back only if the Core service rejects the call before sending."""
    from homeassistant.components.zwave_js import services
    from zwave_js_server.exceptions import FailedZWaveCommand

    services.async_setup_services(hass)
    lights = ("light.first_dimmer", "light.second_dimmer")
    for light in lights:
        hass.states.async_set(light, STATE_ON, {"brightness": 64})
        manager.last_service_data[light] = {"brightness": 64}

    send_command = AsyncMock(return_value={"result": {"status": 255}})
    if failure == "callback":
        send_command.side_effect = FailedZWaveCommand(
            "multicast",
            204,
            "Controller callback failed",
        )
    client = SimpleNamespace(
        driver=SimpleNamespace(controller=SimpleNamespace(home_id=1234)),
        async_send_command=send_command,
    )
    nodes = {
        light: Mock(node_id=node_id, client=client, values={})
        for node_id, light in enumerate(lights, start=1)
    }
    if failure == "mixed_networks":
        nodes[lights[1]].client = SimpleNamespace(
            driver=SimpleNamespace(controller=SimpleNamespace(home_id=5678)),
        )
    if failure == "driver_not_ready":
        nodes[lights[1]].client = SimpleNamespace(driver=None)
    monkeypatch.setattr(
        zwave_multicast,
        "eligible_node",
        lambda _, light: ("network", nodes[light].node_id),
    )
    resolve = Mock(return_value=set() if failure == "no_nodes" else set(nodes.values()))
    monkeypatch.setattr(services, "async_get_nodes_from_targets", resolve)

    async def prepare(light, **kwargs):
        return SimpleNamespace(
            max_length=1,
            initial_sleep=False,
            next_service_call_data=AsyncMock(
                return_value={"entity_id": light, "brightness": 128, "transition": 55},
            ),
        )

    settings = object()
    switch = SimpleNamespace(
        hass=hass,
        manager=manager,
        lights=lights,
        is_on=True,
        _removed=False,
        _sun_light_settings=settings,
        sleep_mode_switch=SimpleNamespace(is_on=False),
        enabled_adaptation_attributes=LightControlAttributes.BRIGHTNESS,
        _zwave_multicast=True,
        _name="Core multicast",
        prepare_adaptation_data=prepare,
        _adapt_light=AsyncMock(),
    )
    context = Context()
    await zwave_multicast.adapt_multicast(
        switch,
        [
            (light, hass.states.get(light), ("network", nodes[light].node_id))
            for light in lights
        ],
        context,
        55,
        2,
        settings,
        False,
    )

    resolve.assert_called_once()
    assert send_command.await_count == expected_multicasts
    assert switch._adapt_light.await_count == expected_singlecasts
    if expected_singlecasts:
        assert not manager.transition_timers
        for light in lights:
            switch._adapt_light.assert_any_await(light, context, 55, force=False)
            assert manager.last_service_data[light] == {"brightness": 64}
    else:
        assert all(manager.is_transition_timer_running(light) for light in lights)
        assert all(
            manager.last_service_data[light]["brightness"] == 128 for light in lights
        )
    if expected_multicasts:
        message, _schema = send_command.await_args.args
        assert message["command"] == "multicast_group.set_value"
        assert set(message["nodeIDs"]) == {1, 2}
        assert message["valueId"] == {
            "commandClass": 38,
            "endpoint": 0,
            "property": "targetValue",
        }
        assert message["value"] == 50
        assert message["options"] == {"transitionDuration": "55s"}
