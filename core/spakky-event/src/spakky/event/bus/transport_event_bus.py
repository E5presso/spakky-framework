"""Default EventBus implementations that delegate to EventTransport."""

from typing import override

from pydantic import TypeAdapter
from spakky.core.pod.annotations.pod import Pod
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.tracing.propagator import ITracePropagator

from spakky.event.auth_propagation import AuthContextSnapshotHeaderInjector
from spakky.event.delivery import IEventContextCarrier
from spakky.event.error import IntegrationEventTransportUnavailableError
from spakky.event.event_publisher import (
    IAsyncEventBus,
    IAsyncEventTransport,
    IEventBus,
    IEventTransport,
)
from spakky.event.telemetry import EventSpanKind, EventSpans, IEventTelemetry


@Pod()
class DirectEventBus(IEventBus):
    """Synchronous event bus that serializes and delegates to IEventTransport."""

    _transport: IEventTransport | None
    _propagator: ITracePropagator
    _auth_snapshot_headers: AuthContextSnapshotHeaderInjector
    _telemetry: IEventTelemetry | None
    _carrier: IEventContextCarrier | None
    _adapters: dict[type, TypeAdapter[AbstractIntegrationEvent]]

    def __init__(
        self,
        transport: IEventTransport | None,
        propagator: ITracePropagator,
        auth_snapshot_headers: AuthContextSnapshotHeaderInjector | None = None,
        telemetry: IEventTelemetry | None = None,
        carrier: IEventContextCarrier | None = None,
    ) -> None:
        """Initialize with the given transport and trace propagator."""
        self._transport = transport
        self._propagator = propagator
        self._auth_snapshot_headers = (
            auth_snapshot_headers or AuthContextSnapshotHeaderInjector()
        )
        self._telemetry = telemetry
        self._carrier = carrier
        self._adapters = {}

    @override
    def send(self, event: AbstractIntegrationEvent) -> None:
        """Serialize and send an integration event via transport.

        A direct publish is a batch of one, so the transport is flushed before
        returning and the caller gets the same delivery guarantee as before.
        """
        if self._transport is None:
            raise IntegrationEventTransportUnavailableError()
        event_type = type(event)
        if event_type not in self._adapters:
            self._adapters[event_type] = TypeAdapter(event_type)
        adapter = self._adapters[event_type]
        spans = EventSpans(self._telemetry, event.event_name)
        spans.open(EventSpanKind.PUBLISH)
        try:
            headers: dict[str, str] = {}
            self._propagator.inject(headers)
            self._auth_snapshot_headers.inject(headers)
            if self._carrier is not None:
                self._carrier.inject(headers)
            self._transport.send(
                event.event_name,
                adapter.dump_json(event),
                headers,
                event.partition_key,
            )
            self._transport.flush()
        except Exception as error:
            spans.fail(error)
            raise
        finally:
            spans.close()
            spans.emit()


@Pod()
class AsyncDirectEventBus(IAsyncEventBus):
    """Asynchronous event bus that serializes and delegates to IAsyncEventTransport."""

    _transport: IAsyncEventTransport | None
    _propagator: ITracePropagator
    _auth_snapshot_headers: AuthContextSnapshotHeaderInjector
    _telemetry: IEventTelemetry | None
    _carrier: IEventContextCarrier | None
    _adapters: dict[type, TypeAdapter[AbstractIntegrationEvent]]

    def __init__(
        self,
        transport: IAsyncEventTransport | None,
        propagator: ITracePropagator,
        auth_snapshot_headers: AuthContextSnapshotHeaderInjector | None = None,
        telemetry: IEventTelemetry | None = None,
        carrier: IEventContextCarrier | None = None,
    ) -> None:
        """Initialize with the given async transport and trace propagator."""
        self._transport = transport
        self._propagator = propagator
        self._auth_snapshot_headers = (
            auth_snapshot_headers or AuthContextSnapshotHeaderInjector()
        )
        self._telemetry = telemetry
        self._carrier = carrier
        self._adapters = {}

    @override
    async def send(self, event: AbstractIntegrationEvent) -> None:
        """Serialize and send an integration event via async transport.

        A direct publish is a batch of one, so the transport is flushed before
        returning and the caller gets the same delivery guarantee as before.
        """
        if self._transport is None:
            raise IntegrationEventTransportUnavailableError()
        event_type = type(event)
        if event_type not in self._adapters:
            self._adapters[event_type] = TypeAdapter(event_type)
        adapter = self._adapters[event_type]
        spans = EventSpans(self._telemetry, event.event_name)
        spans.open(EventSpanKind.PUBLISH)
        try:
            headers: dict[str, str] = {}
            self._propagator.inject(headers)
            self._auth_snapshot_headers.inject(headers)
            if self._carrier is not None:
                self._carrier.inject(headers)
            await self._transport.send(
                event.event_name,
                adapter.dump_json(event),
                headers,
                event.partition_key,
            )
            await self._transport.flush()
        except Exception as error:
            spans.fail(error)
            raise
        finally:
            spans.close()
            spans.emit()
