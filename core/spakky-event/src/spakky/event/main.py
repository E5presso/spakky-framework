from spakky.core.application.application import SpakkyApplication

from spakky.event.aspects.idempotent import (
    AsyncIdempotentAspect,
    IdempotentAspect,
)
from spakky.event.aspects.transactional_event_publishing import (
    AsyncTransactionalEventPublishingAspect,
    TransactionalEventPublishingAspect,
)
from spakky.event.bus.transport_event_bus import (
    AsyncDirectEventBus,
    DirectEventBus,
)
from spakky.event.auth_propagation import AuthContextSnapshotHeaderInjector
from spakky.event.delivery import EventDeliveryInstruments
from spakky.event.post_processor import EventHandlerProviderValidationPostProcessor
from spakky.event.publisher.domain_event_publisher import (
    AsyncEventPublisher,
    EventPublisher,
)


def initialize(app: SpakkyApplication) -> None:
    """Initialize the spakky-event plugin.

    Registers publishing contracts and validates declared handler providers.
    """
    app.add(AsyncTransactionalEventPublishingAspect)
    app.add(TransactionalEventPublishingAspect)
    app.add(AsyncIdempotentAspect)
    app.add(IdempotentAspect)

    app.add(EventPublisher)
    app.add(AsyncEventPublisher)
    app.add(AuthContextSnapshotHeaderInjector)
    app.add(EventDeliveryInstruments)
    app.add(DirectEventBus)
    app.add(AsyncDirectEventBus)

    app.add(EventHandlerProviderValidationPostProcessor)
