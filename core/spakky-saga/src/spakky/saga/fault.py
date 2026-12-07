"""`Fault[EventT]`: the event that says a subscriber gave up on an event."""

from datetime import datetime
from threading import Lock
from types import new_class
from typing import Any, ClassVar, cast, override
from uuid import NAMESPACE_OID, uuid5

from spakky.core.common.mutability import immutable
from spakky.domain.models.event import (
    AbstractDomainEvent,
    AbstractEvent,
    AbstractIntegrationEvent,
)
from spakky.event.delivery import DeadLetter, EventRouting, HandlerFailure
from spakky.event.subscription import SubscriberName, SubscriberNames

from spakky.saga.error import UnsupportedFaultEventTypeError

FAULT_EVENT_NAME_SUFFIX = ".fault"
"""Appended to the name of an event to name the destination of its faults."""


@immutable
class Fault[EventT: AbstractEvent](AbstractEvent):
    """A subscriber could not handle `event` and gave up on it.

    `Fault[OrderPlaced]` is a concrete event class of its own. It is an
    integration event when `OrderPlaced` is one, so it travels through the same
    broker under the name `OrderPlaced.fault`, and a domain event otherwise, so
    it is dispatched in process. The service that emitted `OrderPlaced`
    receives it with `@on_fault(OrderPlaced)` and undoes its own work.
    """

    event: EventT
    """The event the subscriber gave up on, as it was delivered."""

    subscriber: SubscriberName | None
    """Subscriber that gave up; None is the unnamed subscriber."""

    failures: tuple[HandlerFailure, ...]
    """Handlers that had not succeeded when the subscriber gave up."""

    attempts: int
    """Number of delivery attempts made before giving up."""

    failed_at: datetime
    """When the last attempt ended."""

    _FAULTED: ClassVar[type[AbstractEvent]]
    """Event type a concrete fault class wraps; unset on the generic classes."""

    @classmethod
    def of_type[FaultedT: AbstractEvent](
        cls, event_type: type[FaultedT]
    ) -> type["Fault[FaultedT]"]:
        """Return the concrete fault class of `event_type`.

        The class is created on first use and reused afterwards, so consumers
        can register it, name its destination and deserialize it like any
        other event class.

        Raises:
            UnsupportedFaultEventTypeError: `event_type` is neither a domain nor
                an integration event, or is itself a fault.
        """
        return FaultTypes.of(event_type)

    @property
    @override
    def event_name(self) -> str:
        """Name faults of the wrapped event type are published under."""
        return f"{EventRouting.name_of(type(self)._FAULTED)}{FAULT_EVENT_NAME_SUFFIX}"

    @property
    def error(self) -> str:
        """One line naming every failed handler and its error."""
        return "; ".join(
            f"{failure.handler}: {failure.exception_type}: {failure.exception_message}"
            for failure in self.failures
        )

    @staticmethod
    def of[FaultedT: AbstractEvent](
        event: FaultedT, dead_letter: DeadLetter
    ) -> "Fault[FaultedT]":
        """Build the fault of `event` from what its subscriber recorded.

        The id is derived from the event and the subscriber and the timestamp
        is the time of the last attempt, so the same give-up reported twice
        yields an equal fault and `@idempotent` handlers run once.
        """
        return FaultTypes.of(type(event))(
            event_id=uuid5(
                NAMESPACE_OID,
                f"{event.event_id}:{SubscriberNames.key(dead_letter.subscriber)}",
            ),
            timestamp=dead_letter.failed_at,
            event=event,
            subscriber=dead_letter.subscriber,
            failures=dead_letter.failures,
            attempts=dead_letter.attempts,
            failed_at=dead_letter.failed_at,
        )

    def passed_to[ParentT: AbstractEvent](self, parent: ParentT) -> "Fault[ParentT]":
        """Build the fault of the event whose handler emitted this fault's event.

        The failure details stay those of the subscriber that gave up first.
        """
        return FaultTypes.of(type(parent))(
            event_id=uuid5(NAMESPACE_OID, f"{parent.event_id}:{self.event_id}"),
            timestamp=self.failed_at,
            event=parent,
            subscriber=self.subscriber,
            failures=self.failures,
            attempts=self.attempts,
            failed_at=self.failed_at,
        )


@immutable
class IntegrationFault[EventT: AbstractIntegrationEvent](
    Fault[EventT], AbstractIntegrationEvent
):
    """Fault of an integration event; travels through the broker."""

    @property
    @override
    def partition_key(self) -> str | None:
        """Keep the fault on the partition of the event it reports."""
        return self.event.partition_key


@immutable
class DomainFault[EventT: AbstractDomainEvent](Fault[EventT], AbstractDomainEvent):
    """Fault of a domain event; dispatched in process."""


class FaultTypes:
    """Creates and remembers one concrete fault class per event type."""

    # Any: each entry is the fault class of a different event type, so the
    # registry cannot name one type argument for all of them.
    _CONCRETE: ClassVar[dict[type[AbstractEvent], type[Fault[Any]]]] = {}
    _LOCK: ClassVar[Lock] = Lock()

    @classmethod
    def of[FaultedT: AbstractEvent](
        cls, event_type: type[FaultedT]
    ) -> type[Fault[FaultedT]]:
        """Return the concrete fault class of `event_type`.

        Raises:
            UnsupportedFaultEventTypeError: `event_type` is neither a domain nor
                an integration event, or is itself a fault.
        """
        with cls._LOCK:
            known = cls._CONCRETE.get(event_type)
            if known is None:
                known = cls._create(event_type)
                cls._CONCRETE[event_type] = known
            return known

    @classmethod
    def _create(cls, event_type: type[AbstractEvent]) -> type[Fault[Any]]:
        # Any: the base is chosen by the kind of event, generic over that event.
        base: type[Fault[Any]]
        if issubclass(event_type, Fault):
            raise UnsupportedFaultEventTypeError(event_type)
        if issubclass(event_type, AbstractIntegrationEvent):
            base = IntegrationFault
        elif issubclass(event_type, AbstractDomainEvent):
            base = DomainFault
        else:
            raise UnsupportedFaultEventTypeError(event_type)
        name = f"Fault[{event_type.__name__}]"

        def body(namespace: dict[str, object]) -> None:
            # 직렬화가 원래 이벤트의 타입으로 `event`를 읽고 쓰도록 필드를 좁힌다.
            namespace["__annotations__"] = {"event": event_type}
            namespace["__module__"] = event_type.__module__
            namespace["__qualname__"] = name
            namespace["_FAULTED"] = event_type

        # new_class is typed as returning `type`; the base makes it a fault class.
        return cast(
            type[Fault[Any]], immutable(new_class(name, (base,), exec_body=body))
        )
