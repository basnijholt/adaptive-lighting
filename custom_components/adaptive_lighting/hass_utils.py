"""Utility functions for HA core."""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import Unauthorized, UnknownUser
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_referenced_entity_ids,
)
from homeassistant.util.read_only_dict import ReadOnlyDict

from .adaptation_utils import ServiceData

_LOGGER = logging.getLogger(__name__)

type ServiceCallDispatch = Callable[[], Awaitable[None]]


def target_entities(
    hass: HomeAssistant,
    service_data: ServiceData,
    *,
    expand_group: bool = False,
) -> set[str]:
    """Resolve all directly and indirectly targeted entities."""
    selected = async_extract_referenced_entity_ids(
        hass,
        TargetSelection(service_data),
        expand_group=expand_group,
    )
    return selected.referenced | selected.indirectly_referenced


async def async_check_target_permissions(
    hass: HomeAssistant,
    call: ServiceCall,
) -> None:
    """Check control permissions for all targeted lights before splitting a call.

    Covers explicit light IDs and lights resolved via area, device, floor, or label.
    """
    if not call.context.user_id:
        return
    user = await hass.auth.async_get_user(call.context.user_id)
    if user is None:
        raise UnknownUser(context=call.context)
    if user.is_admin:
        return
    for entity_id in target_entities(hass, call.data, expand_group=True):
        if not entity_id.startswith("light."):
            continue
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(
                context=call.context,
                entity_id=entity_id,
                permission=POLICY_CONTROL,
            )


def setup_service_call_interceptor(
    hass: HomeAssistant,
    domain: str,
    service: str,
    intercept_func: Callable[
        [ServiceCall, ServiceData],
        Awaitable[list[ServiceCallDispatch] | None] | None,
    ],
) -> Callable[[], None]:
    """Inject a function into a registered service call to preprocess service data.

    The injected interceptor function receives the service call and a writeable data dictionary
    (the data of the service call is read-only) before the service call is executed.
    An async interceptor can return additional dispatches to await alongside the original.
    """
    try:
        # HACK: Access protected attribute of HA service registry.
        # This is necessary to replace a registered service handler with our
        # proxy handler to intercept calls.
        registered_services = (
            hass.services._services  # pylint: disable=protected-access  # type: ignore[attr-defined]
        )
    except AttributeError as error:
        msg = (
            "Intercept failed because registered services are no longer"
            " accessible (internal API may have changed)"
        )
        raise RuntimeError(msg) from error

    if domain not in registered_services or service not in registered_services[domain]:
        msg = f"Intercept failed because service {domain}.{service} is not registered"
        raise RuntimeError(msg)

    existing_service = registered_services[domain][service]

    async def dispatch_original(call: ServiceCall) -> None:
        target = existing_service.job.target
        if inspect.iscoroutinefunction(target):
            await target(call)
        else:
            target(call)

    async def service_func_proxy(call: ServiceCall) -> None:
        additional = None
        try:
            # Convert read-only data to writeable dictionary for modification by interceptor
            data = dict(call.data)

            # Call interceptor
            result = intercept_func(call, data)
            if result is not None:
                additional = await result

            # Convert data back to read-only
            call.data = ReadOnlyDict(data)
        except Unauthorized:
            # An authorization failure must never fall through to dispatch.
            raise
        except Exception:
            # Blindly catch all exceptions to avoid breaking light.turn_on
            _LOGGER.exception(
                "Error for call '%s' in service_func_proxy",
                call.data,
            )
        if not additional:
            await dispatch_original(call)
            return
        # Match HA's multi-entity dispatch: start together and wait for all drivers,
        # even if one fails. Driver errors are not interceptor errors.
        results = await asyncio.gather(
            dispatch_original(call),
            *(dispatch() for dispatch in additional),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result from None

    hass.services.async_register(
        domain,
        service,
        service_func_proxy,
        existing_service.schema,
    )

    def remove() -> None:
        # Remove the interceptor by reinstalling the original service handler
        hass.services.async_register(
            domain,
            service,
            existing_service.job.target,
            existing_service.schema,
        )

    return remove
