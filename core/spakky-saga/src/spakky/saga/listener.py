"""Publishes faults: the part of spakky-saga that changes what delivery does.

Without spakky-saga an event a subscriber gives up on ends as a dead letter.
With it, the same moment also publishes `Fault[Event]`, and a handled fault is
passed on as the fault of the event that caused it.
"""

from typing import override

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.domain.models.event import AbstractEvent, AbstractIntegrationEvent
from spakky.event.bus.transport_event_bus import AsyncDirectEventBus, DirectEventBus
from spakky.event.delivery import (
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryOutcome,
    IAsyncDeliveryListener,
    IDeliveryListener,
)
from spakky.event.event_dispatcher import IAsyncEventDispatcher, IEventDispatcher

from spakky.saga.causation import Causation, Cause
from spakky.saga.error import FaultDispatcherUnavailableError
from spakky.saga.fault import Fault
from spakky.saga.known_events import KnownEvents


@Pod()
class FaultDeliveryListener(IDeliveryListener, IContainerAware):
    """Publishes faults for the sync consumers of the application."""

    _events: KnownEvents
    _bus: DirectEventBus
    _container: IContainer | None
    """None until the container hands itself over after construction."""

    def __init__(
        self,
        events: KnownEvents,
        bus: DirectEventBus,
    ) -> None:
        """Take the collaborators faults are published through.

        Args:
            events: Event types of this application, to rebuild a cause.
            bus: The bus that sends straight to the broker. A fault is
                published while a message is being consumed, where no business
                transaction commits, so it must not wait in an outbox table.
        """
        self._events = events
        self._bus = bus
        self._container = None

    @override
    def set_container(self, container: IContainer) -> None:
        """Keep the container the domain event dispatcher is looked up in.

        The dispatcher is not a constructor argument: an in-process dispatcher
        reports its deliveries to this listener, so each would need the other
        to be built first.
        """
        self._container = container

    @override
    def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        """Publish the fault a settled attempt calls for, if any."""
        causes = Causation.current().ancestors
        match outcome:
            case DeliveryDeadLettered(dead_letter=dead_letter):
                # 되돌리기까지 실패한 것은 dead letter로만 남긴다. Fault의 Fault는 없다.
                if not isinstance(event, Fault):
                    self._publish(Fault.of(event, dead_letter), causes)
            case DeliveryCompleted():
                if isinstance(event, Fault) and causes:
                    parent = self._events.restore(causes[0])
                    if parent is not None:
                        self._publish(event.passed_to(parent), causes[1:])
            case _:
                return

    def _publish(self, fault: Fault[AbstractEvent], causes: tuple[Cause, ...]) -> None:
        with Causation(emitting=causes).active():
            if isinstance(fault, AbstractIntegrationEvent):
                self._bus.send(fault)
                return
            dispatcher = (
                None
                if self._container is None
                else self._container.get_or_none(IEventDispatcher)
            )
            if dispatcher is None:
                raise FaultDispatcherUnavailableError(type(fault.event))
            dispatcher.dispatch(fault)


@Pod()
class AsyncFaultDeliveryListener(IAsyncDeliveryListener, IContainerAware):
    """Publishes faults for the async consumers of the application."""

    _events: KnownEvents
    _bus: AsyncDirectEventBus
    _container: IContainer | None
    """None until the container hands itself over after construction."""

    def __init__(
        self,
        events: KnownEvents,
        bus: AsyncDirectEventBus,
    ) -> None:
        """Take the collaborators faults are published through.

        Args:
            events: Event types of this application, to rebuild a cause.
            bus: The bus that sends straight to the broker. A fault is
                published while a message is being consumed, where no business
                transaction commits, so it must not wait in an outbox table.
        """
        self._events = events
        self._bus = bus
        self._container = None

    @override
    def set_container(self, container: IContainer) -> None:
        """Keep the container the domain event dispatcher is looked up in.

        The dispatcher is not a constructor argument: an in-process dispatcher
        reports its deliveries to this listener, so each would need the other
        to be built first.
        """
        self._container = container

    @override
    async def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        """Publish the fault a settled attempt calls for, if any."""
        causes = Causation.current().ancestors
        match outcome:
            case DeliveryDeadLettered(dead_letter=dead_letter):
                # 되돌리기까지 실패한 것은 dead letter로만 남긴다. Fault의 Fault는 없다.
                if not isinstance(event, Fault):
                    await self._publish(Fault.of(event, dead_letter), causes)
            case DeliveryCompleted():
                if isinstance(event, Fault) and causes:
                    parent = self._events.restore(causes[0])
                    if parent is not None:
                        await self._publish(event.passed_to(parent), causes[1:])
            case _:
                return

    async def _publish(
        self, fault: Fault[AbstractEvent], causes: tuple[Cause, ...]
    ) -> None:
        with Causation(emitting=causes).active():
            if isinstance(fault, AbstractIntegrationEvent):
                await self._bus.send(fault)
                return
            dispatcher = (
                None
                if self._container is None
                else self._container.get_or_none(IAsyncEventDispatcher)
            )
            if dispatcher is None:
                raise FaultDispatcherUnavailableError(type(fault.event))
            await dispatcher.dispatch(fault)
