"""Event classes and fakes shared by the spakky-saga unit tests."""

from datetime import UTC, datetime
from typing import override

from spakky.core.common.mutability import immutable
from spakky.domain.models.event import (
    AbstractDomainEvent,
    AbstractEvent,
    AbstractIntegrationEvent,
)
from spakky.event.bus.transport_event_bus import AsyncDirectEventBus, DirectEventBus
from spakky.event.delivery import DeadLetter, HandlerFailure
from spakky.event.event_dispatcher import IAsyncEventDispatcher, IEventDispatcher
from spakky.tracing.w3c_propagator import W3CTracePropagator

from spakky.saga.causation import Causation, Cause


@immutable
class DocumentSubmitted(AbstractDomainEvent):
    """A user submitted a document for registration."""

    document_id: str


@immutable
class QuotaReserved(AbstractIntegrationEvent):
    """Storage quota was reserved for a document."""

    reservation_id: str

    @property
    @override
    def partition_key(self) -> str | None:
        return self.reservation_id


@immutable
class UploadPromoted(AbstractIntegrationEvent):
    """An uploaded file was moved to permanent storage."""

    blob_key: str


@immutable
class Heartbeat(AbstractEvent):
    """An event that is neither a domain nor an integration event."""


def dead_letter(subscriber: str | None = "storage") -> DeadLetter:
    """Return what a subscriber records when it gives up after five attempts."""
    return DeadLetter(
        event_name="QuotaReserved",
        subscriber=subscriber,
        failures=(
            HandlerFailure(
                handler="StorageHandler.promote",
                exception_type="BlobStoreUnavailableError",
                exception_message="bucket is read-only",
                retryable=True,
            ),
        ),
        attempts=5,
        failed_at=datetime(2026, 3, 2, 9, 30, tzinfo=UTC),
    )


class RecordingEventBus(DirectEventBus):
    """Keeps every sent event with the causes it was emitted with."""

    sent: list[tuple[AbstractIntegrationEvent, tuple[Cause, ...]]]

    def __init__(self) -> None:
        super().__init__(None, W3CTracePropagator())
        self.sent = []

    @override
    def send(self, event: AbstractIntegrationEvent) -> None:
        self.sent.append((event, Causation.current().emitting))


class AsyncRecordingEventBus(AsyncDirectEventBus):
    """Keeps every sent event with the causes it was emitted with."""

    sent: list[tuple[AbstractIntegrationEvent, tuple[Cause, ...]]]

    def __init__(self) -> None:
        super().__init__(None, W3CTracePropagator())
        self.sent = []

    @override
    async def send(self, event: AbstractIntegrationEvent) -> None:
        self.sent.append((event, Causation.current().emitting))


class RecordingEventDispatcher(IEventDispatcher):
    """Keeps every dispatched event with the causes it was emitted with."""

    dispatched: list[tuple[AbstractEvent, tuple[Cause, ...]]]

    def __init__(self) -> None:
        self.dispatched = []

    @override
    def dispatch(self, event: AbstractEvent) -> None:
        self.dispatched.append((event, Causation.current().emitting))


class AsyncRecordingEventDispatcher(IAsyncEventDispatcher):
    """Keeps every dispatched event with the causes it was emitted with."""

    dispatched: list[tuple[AbstractEvent, tuple[Cause, ...]]]

    def __init__(self) -> None:
        self.dispatched = []

    @override
    async def dispatch(self, event: AbstractEvent) -> None:
        self.dispatched.append((event, Causation.current().emitting))
