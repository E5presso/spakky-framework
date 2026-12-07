"""Spakky Event package - Event-driven architecture support."""

from spakky.event.aspects import (
    AsyncIdempotentAspect,
    AsyncTransactionalEventPublishingAspect,
    IdempotentAspect,
    TransactionalEventPublishingAspect,
)
from spakky.event.delivery import (
    DeadLetter,
    DeadLetterHeader,
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryDeferred,
    DeliveryHeader,
    DeliveryHeaders,
    DeliveryOutcome,
    DeliveryRetry,
    DeliveryState,
    EventDeliveryContext,
    EventDeliveryInstruments,
    HandlerFailure,
    IAsyncDeliveryListener,
    IDeliveryListener,
    IEventContextCarrier,
)
from spakky.event.retry import RetryMode, RetryPolicy
from spakky.event.idempotency import (
    IAsyncProcessedEventStore,
    Idempotent,
    IProcessedEventStore,
    ProcessedEventKey,
    ProcessedEventStoreUnavailableError,
    idempotent,
)
from spakky.event.redrive import IAsyncEventRedriver, IEventRedriver, RedriveResult
from spakky.event.subscription import (
    ConflictingSubscriberRetryPolicyError,
    DuplicateEventHandlerNameError,
    InvalidSubscriberNameError,
    MixedSubscriptionModeError,
)
from spakky.event.bus import (
    AsyncDirectEventBus,
    DirectEventBus,
)
from spakky.event.auth_propagation import AuthContextSnapshotHeaderInjector
from spakky.event.error import (
    AbstractSpakkyEventError,
    AuthSnapshotPropagationContextUnavailableError,
    AuthSnapshotPropagationSignerUnavailableError,
    EventDeliveryRejectedError,
    EventTransportNotRunningError,
    InvalidMessageError,
    EventDeferredError,
    InvalidEventDeferralError,
    DomainEventDispatcherUnavailableError,
    EventHandlerProviderUnavailableError,
    AbstractNonRetryableEventError,
    EventDeliveryContextUnavailableError,
    InvalidDeliveryHeaderError,
    SubscriptionNotFoundError,
)
from spakky.event.event_consumer import (
    IAsyncEventConsumer,
    IEventConsumer,
    IDomainEventConsumer,
    IAsyncDomainEventConsumer,
    IIntegrationEventConsumer,
    IAsyncIntegrationEventConsumer,
)
from spakky.event.event_dispatcher import (
    IAsyncEventDispatcher,
    IEventDispatcher,
)
from spakky.event.event_publisher import (
    IAsyncEventBus,
    IAsyncEventPublisher,
    IAsyncEventTransport,
    IEventBus,
    IEventPublisher,
    IEventTransport,
)
from spakky.event.publisher import (
    AsyncEventPublisher,
    EventPublisher,
)

__all__ = [
    # Publisher Interfaces
    "IAsyncEventPublisher",
    "IEventPublisher",
    # Bus Interfaces
    "IAsyncEventBus",
    "IEventBus",
    # Transport Interfaces
    "IAsyncEventTransport",
    "IEventTransport",
    # Consumer Interfaces
    "IAsyncEventConsumer",
    "IEventConsumer",
    "IDomainEventConsumer",
    "IAsyncDomainEventConsumer",
    "IIntegrationEventConsumer",
    "IAsyncIntegrationEventConsumer",
    # Dispatcher Interfaces
    "IAsyncEventDispatcher",
    "IEventDispatcher",
    # Publisher Implementations
    "AsyncEventPublisher",
    "EventPublisher",
    # Bus Implementations
    "AuthContextSnapshotHeaderInjector",
    "AsyncDirectEventBus",
    "DirectEventBus",
    # Aspects
    "AsyncTransactionalEventPublishingAspect",
    "TransactionalEventPublishingAspect",
    "AsyncIdempotentAspect",
    "IdempotentAspect",
    # Delivery contract
    "RetryMode",
    "RetryPolicy",
    "DeliveryHeader",
    "DeliveryHeaders",
    "DeliveryState",
    "DeliveryOutcome",
    "DeliveryCompleted",
    "DeliveryRetry",
    "DeliveryDeferred",
    "DeliveryDeadLettered",
    "DeadLetter",
    "DeadLetterHeader",
    "HandlerFailure",
    "EventDeliveryContext",
    "EventDeliveryInstruments",
    "IEventContextCarrier",
    "IDeliveryListener",
    "IAsyncDeliveryListener",
    "IEventRedriver",
    "IAsyncEventRedriver",
    "RedriveResult",
    # Idempotent consumption
    "Idempotent",
    "idempotent",
    "ProcessedEventKey",
    "IProcessedEventStore",
    "IAsyncProcessedEventStore",
    # Errors
    "AbstractSpakkyEventError",
    "AuthSnapshotPropagationContextUnavailableError",
    "AuthSnapshotPropagationSignerUnavailableError",
    "EventDeliveryRejectedError",
    "EventTransportNotRunningError",
    "InvalidMessageError",
    "EventDeferredError",
    "InvalidEventDeferralError",
    "DomainEventDispatcherUnavailableError",
    "EventHandlerProviderUnavailableError",
    "AbstractNonRetryableEventError",
    "EventDeliveryContextUnavailableError",
    "InvalidDeliveryHeaderError",
    "SubscriptionNotFoundError",
    "ProcessedEventStoreUnavailableError",
    "DuplicateEventHandlerNameError",
    "InvalidSubscriberNameError",
    "MixedSubscriptionModeError",
    "ConflictingSubscriberRetryPolicyError",
]

from spakky.core.application.plugin import Plugin

PLUGIN_NAME = Plugin(name="spakky-event")
"""Plugin identifier for the Spakky Event package."""
