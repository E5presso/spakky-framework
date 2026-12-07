"""`@on_fault`: receive the fault of an event this service emitted."""

from collections.abc import Awaitable, Callable
from typing import Any

from spakky.domain.models.event import AbstractEvent
from spakky.event.stereotype.event_handler import EventRoute
from spakky.event.subscription import HandlerName

from spakky.saga.fault import Fault

# Any: the first parameter is the handler instance, whose class is not known here.
type FaultHandlerMethod[EventT: AbstractEvent] = Callable[
    [Any, Fault[EventT]], None | Awaitable[None]
]
"""Method of an `@EventHandler` class that receives the fault of an event."""


def on_fault[EventT: AbstractEvent](
    event_type: type[EventT],
    *,
    name: HandlerName | None = None,
) -> Callable[[FaultHandlerMethod[EventT]], FaultHandlerMethod[EventT]]:
    """Mark a method as the handler of faults of `event_type`.

    The method runs when a subscriber gave up on an event of `event_type`, or
    when a fault further down the flow was passed on to it. It belongs to the
    `@EventHandler` class like an `@on_event` method: same subscriber, same
    retry policy, same `@idempotent` and `@transactional` support.

    Args:
        event_type: Event this service emits and has to undo when it fails.
        name: Explicit handler name; None derives `<Class>.<method>`.

    Raises:
        UnsupportedFaultEventTypeError: `event_type` cannot have a fault.

    Example:
        @EventHandler()
        class QuotaHandler:
            @on_fault(QuotaReserved)
            async def release(self, fault: Fault[QuotaReserved]) -> None:
                await self._release.run(
                    ReleaseQuotaCommand(reservation_id=fault.event.reservation_id)
                )
    """
    route = EventRoute(Fault.of_type(event_type), name)

    def wrapper(method: FaultHandlerMethod[EventT]) -> FaultHandlerMethod[EventT]:
        return route(method)

    return wrapper
