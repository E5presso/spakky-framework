"""Event mediator implementations.

This module provides in-process mediator implementations that combine Consumer
and Dispatcher interfaces. Mediators manage handler registration and event
dispatching within the same bounded context.
"""

from datetime import UTC, datetime
from logging import getLogger
from typing import Any, override

from spakky.core.pod.annotations.pod import Pod
from spakky.domain.models.event import AbstractEvent

from spakky.event.delivery import (
    DeadLetter,
    DeliveryCompleted,
    DeliveryDeadLettered,
    EventDeliveryInstruments,
    HandlerFailure,
    RegisteredEventHandler,
)
from spakky.event.error import AbstractNonRetryableEventError, EventDeferredError
from spakky.event.event_consumer import (
    AsyncEventHandlerCallback,
    EventHandlerCallback,
    IAsyncDomainEventConsumer,
    IDomainEventConsumer,
)
from spakky.event.event_dispatcher import (
    IAsyncEventDispatcher,
    IEventDispatcher,
)
from spakky.event.subscription import HandlerName

logger = getLogger(__name__)


class MediatorSettlement:
    """Names what one in-process dispatch settled to for a delivery listener.

    A mediator runs every handler once and never retries, so a dispatch either
    completed or is dead-lettered by its first failure.
    """

    @staticmethod
    def handler_name(
        event: type[AbstractEvent], index: int, declared: HandlerName | None
    ) -> HandlerName:
        """Return the declared handler name, or a positional one."""
        return declared if declared is not None else f"{event.__name__}#{index}"

    @staticmethod
    def failure(handler: HandlerName, error: Exception) -> HandlerFailure:
        """Describe why one handler did not complete."""
        return HandlerFailure(
            handler=handler,
            exception_type=type(error).__qualname__,
            exception_message=str(error),
            retryable=not isinstance(error, AbstractNonRetryableEventError),
        )

    @staticmethod
    def outcome(
        event: AbstractEvent, failures: list[HandlerFailure]
    ) -> DeliveryCompleted | DeliveryDeadLettered:
        """Settle one dispatch from the failures of its handlers."""
        if not failures:
            return DeliveryCompleted()
        return DeliveryDeadLettered(
            dead_letter=DeadLetter(
                event_name=event.event_name,
                subscriber=None,
                failures=tuple(failures),
                attempts=1,
                failed_at=datetime.now(UTC),
            )
        )


@Pod()
class EventMediator(IDomainEventConsumer, IEventDispatcher):
    """In-process synchronous event mediator combining consumer and dispatcher roles."""

    _handlers: dict[
        type[AbstractEvent],
        list[
            RegisteredEventHandler[EventHandlerCallback[Any]]
        ],  # Any: callback generic is erased by event-keyed registry
    ]
    _instruments: EventDeliveryInstruments

    def __init__(self, instruments: EventDeliveryInstruments | None = None) -> None:
        """Initialize an empty handler registry.

        Args:
            instruments: Context carrier and delivery listener of the
                application; None dispatches without them.
        """
        self._handlers = {}
        self._instruments = (
            EventDeliveryInstruments() if instruments is None else instruments
        )

    @override
    def register(
        self,
        event: type[AbstractEvent],
        handler: EventHandlerCallback[
            Any
        ],  # Any: callback generic is erased by event-keyed registry
        *,
        handler_name: HandlerName | None = None,
    ) -> None:
        """Register a handler callback for the given event type.

        Args:
            event: Event type the handler receives.
            handler: Callback invoked with the event.
            handler_name: Stable name reported to the delivery listener when
                the handler fails; None derives `<EventType>#<position>`.
        """
        handlers = self._handlers.setdefault(event, [])
        handlers.append(
            RegisteredEventHandler(
                MediatorSettlement.handler_name(event, len(handlers), handler_name),
                handler,
            )
        )
        logger.debug(f"Registered handler for {event.__name__}")

    @override
    def dispatch(self, event: AbstractEvent) -> None:
        """Dispatch an event to all registered handlers.

        Every handler runs inside the context carrier's scope even when another
        one fails. The delivery listener is then told, still inside the scope,
        whether the dispatch completed or which handlers failed.

        Raises:
            EventDeferredError: A handler asked for a later delivery; the
                listener is not told.
            Exception: The delivery listener failed.
        """
        event_type = type(event)
        handlers = self._handlers.get(event_type, [])

        if not handlers:
            logger.debug(f"No handlers registered for {event_type.__name__}")
            return

        failures: list[HandlerFailure] = []
        with self._instruments.scope(event, None):
            for handler in handlers:
                try:
                    handler.callback(event)
                except EventDeferredError:
                    raise
                except Exception as e:
                    logger.error(
                        f"Handler {handler.name} failed for {event_type.__name__}: {e}",
                        exc_info=True,
                    )
                    failures.append(MediatorSettlement.failure(handler.name, e))
            if self._instruments.listener is not None:
                self._instruments.listener.settled(
                    event, MediatorSettlement.outcome(event, failures)
                )


@Pod()
class AsyncEventMediator(IAsyncDomainEventConsumer, IAsyncEventDispatcher):
    """In-process asynchronous event mediator combining consumer and dispatcher roles."""

    _handlers: dict[
        type[AbstractEvent],
        list[
            RegisteredEventHandler[AsyncEventHandlerCallback[Any]]
        ],  # Any: callback generic is erased by event-keyed registry
    ]
    _instruments: EventDeliveryInstruments

    def __init__(self, instruments: EventDeliveryInstruments | None = None) -> None:
        """Initialize an empty async handler registry.

        Args:
            instruments: Context carrier and delivery listener of the
                application; None dispatches without them.
        """
        self._handlers = {}
        self._instruments = (
            EventDeliveryInstruments() if instruments is None else instruments
        )

    @override
    def register(
        self,
        event: type[AbstractEvent],
        handler: AsyncEventHandlerCallback[
            Any
        ],  # Any: callback generic is erased by event-keyed registry
        *,
        handler_name: HandlerName | None = None,
    ) -> None:
        """Register an async handler callback for the given event type.

        Args:
            event: Event type the handler receives.
            handler: Callback awaited with the event.
            handler_name: Stable name reported to the delivery listener when
                the handler fails; None derives `<EventType>#<position>`.
        """
        handlers = self._handlers.setdefault(event, [])
        handlers.append(
            RegisteredEventHandler(
                MediatorSettlement.handler_name(event, len(handlers), handler_name),
                handler,
            )
        )
        logger.debug(f"Registered async handler for {event.__name__}")

    @override
    async def dispatch(self, event: AbstractEvent) -> None:
        """Dispatch an event to all registered async handlers.

        Every handler runs inside the context carrier's scope even when another
        one fails. The delivery listener is then told, still inside the scope,
        whether the dispatch completed or which handlers failed.

        Raises:
            EventDeferredError: A handler asked for a later delivery; the
                listener is not told.
            Exception: The delivery listener failed.
        """
        event_type = type(event)
        handlers = self._handlers.get(event_type, [])

        if not handlers:
            logger.debug(f"No handlers registered for {event_type.__name__}")
            return

        failures: list[HandlerFailure] = []
        with self._instruments.scope(event, None):
            for handler in handlers:
                try:
                    await handler.callback(event)
                except EventDeferredError:
                    raise
                except Exception as e:
                    logger.error(
                        f"Handler {handler.name} failed for {event_type.__name__}: {e}",
                        exc_info=True,
                    )
                    failures.append(MediatorSettlement.failure(handler.name, e))
            if self._instruments.async_listener is not None:
                await self._instruments.async_listener.settled(
                    event, MediatorSettlement.outcome(event, failures)
                )
