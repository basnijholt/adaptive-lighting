"""Utility functions for HA core."""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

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
type _DispatchKey = tuple[HomeAssistant, str, str]


@dataclass(slots=True, kw_only=True)
class ServiceCallInterception:
    """Additional dispatches and the adapted singleton, if dispatched in place."""

    additional: list[ServiceCallDispatch] = field(default_factory=list)
    adapted_entity_id: str | None = None


@dataclass(slots=True)
class _AdaptedDispatch:
    key: _DispatchKey | None


_adapted_dispatches: ContextVar[tuple[_AdaptedDispatch, ...]] = ContextVar(
    "adapted_dispatches",
    default=(),
)


def is_nested_adapted_dispatch(
    hass: HomeAssistant,
    context_id: str,
    entity_id: str,
) -> bool:
    """Check for a matching in-flight original dispatch in this task's ancestry."""
    key = (hass, context_id, entity_id)
    return any(dispatch.key == key for dispatch in _adapted_dispatches.get())


@contextmanager
def _adapted_dispatch_scope(
    hass: HomeAssistant,
    context_id: str,
    entity_id: str | None,
) -> Iterator[None]:
    if entity_id is None:
        yield
        return

    dispatch = _AdaptedDispatch((hass, context_id, entity_id))
    active = tuple(
        marker for marker in _adapted_dispatches.get() if marker.key is not None
    )
    token = _adapted_dispatches.set((*active, dispatch))
    try:
        yield
    finally:
        # Reset alone cannot clear the marker from contexts copied by child tasks.
        dispatch.key = None
        _adapted_dispatches.reset(token)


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
        Awaitable[ServiceCallInterception | None] | None,
    ],
) -> Callable[[], None]:
    """Inject a function into a registered service call to preprocess service data.

    The injected interceptor function receives the service call and a writeable data dictionary
    (the data of the service call is read-only) before the service call is executed.
    An async interceptor can return a dispatch plan for the original and any additional calls.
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

    async def dispatch_original(
        call: ServiceCall,
        adapted_entity_id: str | None,
    ) -> None:
        target = existing_service.job.target
        with _adapted_dispatch_scope(hass, call.context.id, adapted_entity_id):
            if inspect.iscoroutinefunction(target):
                await target(call)
            else:
                target(call)

    async def service_func_proxy(call: ServiceCall) -> None:
        interception = None
        try:
            # Convert read-only data to writeable dictionary for modification by interceptor
            data = dict(call.data)

            # Call interceptor
            result = intercept_func(call, data)
            if result is not None:
                interception = await result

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
        original = dispatch_original(
            call,
            interception.adapted_entity_id if interception else None,
        )
        if interception is None or not interception.additional:
            await original
            return
        # Match HA's multi-entity dispatch: start together and wait for all drivers,
        # even if one fails. Driver errors are not interceptor errors.
        results = await asyncio.gather(
            original,
            *(dispatch() for dispatch in interception.additional),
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
