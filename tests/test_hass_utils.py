"""Tests for Adaptive Lighting HASS utils."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.adaptive_lighting.adaptation_utils import ServiceData
from homeassistant.components.adaptive_lighting.hass_utils import (
    ServiceCallInterception,
    is_nested_adapted_dispatch,
    setup_service_call_interceptor,
)
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON
from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.read_only_dict import ReadOnlyDict


async def test_setup_service_call_interceptor(hass):
    """Test setup and removal of service call interceptor."""
    service_func_mock = AsyncMock()
    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, service_func_mock)

    async def service_call():
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {},
            blocking=True,
        )

    # Test if service is called

    await service_call()
    assert service_func_mock.call_count == 1

    # Test if interceptor is called after setup

    intercept_func_mock = AsyncMock(return_value=None)
    remove_interceptor = setup_service_call_interceptor(
        hass,
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        intercept_func_mock,
    )

    await service_call()
    assert service_func_mock.call_count == 2
    assert intercept_func_mock.call_count == 1

    # Test if interceptor is no longer called after removal

    remove_interceptor()
    await service_call()
    assert service_func_mock.call_count == 3
    assert intercept_func_mock.call_count == 1


async def test_service_call_interceptor_data_manipulation(hass):
    """Test service call data manipulation by service call interceptor."""
    service_func_mock = AsyncMock()
    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, service_func_mock)

    async def intercept_func(call: ServiceCall, data: ServiceData):
        data["test1"] = "changed"
        data["test2"] = "added"

    setup_service_call_interceptor(
        hass,
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        intercept_func,
    )

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {"test1": "initial"},
        blocking=True,
    )

    (service_call,) = service_func_mock.call_args[0]
    assert service_call.data == {"test1": "changed", "test2": "added"}
    assert isinstance(service_call.data, ReadOnlyDict)


@pytest.mark.parametrize("driver_raises", [False, True])
async def test_adapted_dispatch_scope_does_not_leak(hass, driver_raises):
    """Only the original dispatch and its descendants inherit the active marker."""
    entity_id, context = "light.scope_test", Context()
    started, finish, check_child = asyncio.Event(), asyncio.Event(), asyncio.Event()
    child = None

    async def delayed_child():
        await check_child.wait()
        assert not is_nested_adapted_dispatch(hass, context.id, entity_id)

    async def dispatch(call):
        nonlocal child
        assert is_nested_adapted_dispatch(hass, call.context.id, entity_id)
        assert not is_nested_adapted_dispatch(hass, Context().id, entity_id)
        child = asyncio.create_task(delayed_child())
        started.set()
        await finish.wait()
        if driver_raises:
            msg = "driver failed"
            raise HomeAssistantError(msg)

    async def parallel_dispatch():
        await started.wait()
        assert not is_nested_adapted_dispatch(hass, context.id, entity_id)

    async def intercept(_call, _data):
        return ServiceCallInterception(
            adapted_entity_id=entity_id,
            additional=[parallel_dispatch],
        )

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, dispatch)
    setup_service_call_interceptor(hass, LIGHT_DOMAIN, SERVICE_TURN_ON, intercept)
    outer = asyncio.create_task(
        hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=context,
        ),
    )
    try:
        async with asyncio.timeout(5):
            await started.wait()
            assert not is_nested_adapted_dispatch(hass, context.id, entity_id)
            finish.set()
            if driver_raises:
                with pytest.raises(HomeAssistantError, match="driver failed"):
                    await outer
            else:
                await outer
            check_child.set()
            await child
    finally:
        outer.cancel()
        await asyncio.gather(outer, return_exceptions=True)
        if child is not None:
            child.cancel()
            await asyncio.gather(child, return_exceptions=True)
