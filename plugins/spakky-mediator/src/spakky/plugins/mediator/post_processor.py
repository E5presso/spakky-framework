"""Event handler registration post-processor."""

from dataclasses import dataclass
from logging import getLogger
from typing import Any, Final, override

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor
from spakky.domain.models.event import AbstractDomainEvent, AbstractEvent

from spakky.event.delivery import EventDeliveryContext
from spakky.event.event_consumer import (
    AsyncEventHandlerCallback,
    EventHandlerCallback,
    IAsyncDomainEventConsumer,
    IDomainEventConsumer,
)
from spakky.event.stereotype.event_handler import EventHandler
from spakky.event.subscription import HandlerName, SubscriberName, SubscriberNames

logger = getLogger(__name__)

DOMAIN_EVENT_ATTEMPT: Final = 1
"""Attempt number of an in-process dispatch, which is never redelivered."""


@dataclass(frozen=True, slots=True)
class DomainEventDelivery:
    """Calls a sync domain event handler as an identified delivery.

    The mediator knows only the callback. This wrapper names the handler call
    through `EventDeliveryContext`, the same way an integration consumer does,
    so `@Idempotent()` can key its record for a domain event handler too.
    """

    callback: EventHandlerCallback[
        Any
    ]  # Any: callback generic is erased by the event-keyed registry
    subscriber: SubscriberName
    handler: HandlerName

    def __call__(self, event: AbstractEvent) -> None:
        """Run the handler while its delivery is the one in progress."""
        token = EventDeliveryContext(
            subscriber=self.subscriber,
            handler=self.handler,
            event_id=event.event_id,
            attempt=DOMAIN_EVENT_ATTEMPT,
        ).activate()
        try:
            self.callback(event)
        finally:
            EventDeliveryContext.deactivate(token)


@dataclass(frozen=True, slots=True)
class AsyncDomainEventDelivery:
    """Async counterpart of `DomainEventDelivery`."""

    callback: AsyncEventHandlerCallback[
        Any
    ]  # Any: callback generic is erased by the event-keyed registry
    subscriber: SubscriberName
    handler: HandlerName

    async def __call__(self, event: AbstractEvent) -> None:
        """Await the handler while its delivery is the one in progress."""
        token = EventDeliveryContext(
            subscriber=self.subscriber,
            handler=self.handler,
            event_id=event.event_id,
            attempt=DOMAIN_EVENT_ATTEMPT,
        ).activate()
        try:
            await self.callback(event)
        finally:
            EventDeliveryContext.deactivate(token)


@Pod()
class EventHandlerRegistrationPostProcessor(IPostProcessor, IContainerAware):
    """Scans @EventHandler Pods and registers their @on_event methods with consumers."""

    __container: IContainer

    @override
    def set_container(self, container: IContainer) -> None:
        """Receive the container reference via IContainerAware."""
        self.__container = container

    @override
    def post_process(self, pod: object) -> object:
        """Register event handler methods with the appropriate consumer."""
        pod_type = type(pod)

        if not EventHandler.exists(pod_type):
            return pod

        sync_consumer = self.__container.get(IDomainEventConsumer)
        async_consumer = self.__container.get(IAsyncDomainEventConsumer)

        # Routes are read from the class: an advised Pod is an AOP proxy whose
        # attributes are not bound methods, so scanning the instance would skip it.
        stereotype = EventHandler.get(pod_type)
        subscriber = SubscriberNames.key(stereotype.subscriber)
        for declared in stereotype.routes():
            route = declared.route
            name = declared.method_name
            if not issubclass(route.event_type, AbstractDomainEvent):
                continue
            method = getattr(  # event handler method lookup
                pod, name
            )  # 프레임워크 내부: 선언된 이름으로 (프록시된) 처리기 메서드를 찾는다

            event_type = route.event_type

            if declared.asynchronous:
                async_consumer.register(
                    event_type,
                    AsyncDomainEventDelivery(
                        callback=method,
                        subscriber=subscriber,
                        handler=declared.handler_name,
                    ),
                    handler_name=declared.handler_name,
                )
                logger.debug(
                    f"Registered async handler {pod_type.__name__}.{name} "
                    f"for {event_type.__name__}"
                )
            else:
                sync_consumer.register(
                    event_type,
                    DomainEventDelivery(
                        callback=method,
                        subscriber=subscriber,
                        handler=declared.handler_name,
                    ),
                    handler_name=declared.handler_name,
                )
                logger.debug(
                    f"Registered sync handler {pod_type.__name__}.{name} "
                    f"for {event_type.__name__}"
                )

        return pod
