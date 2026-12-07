"""Test doubles for the instruments a consumer hands to its deliveries."""

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from typing import override

from spakky.domain.models.event import AbstractEvent
from spakky.event.delivery import (
    DeliveryHeaders,
    DeliveryOutcome,
    EventDeliveryInstruments,
    IAsyncDeliveryListener,
    IDeliveryListener,
    IEventContextCarrier,
)
from spakky.event.telemetry import EventSpanRecord, IEventTelemetry


class DeliveryProbe(IEventTelemetry, IEventContextCarrier):
    """Records what a consumer hands to its instruments.

    It is the telemetry sink and the context carrier itself, and builds the sync
    and the async listener over the same outcome list.
    """

    records: list[EventSpanRecord]
    arrived: list[dict[str, str]]
    """Headers every opened scope was given."""

    open_scopes: int
    outcomes: list[DeliveryOutcome]
    error: Exception | None
    """Raised by the listener after it recorded the outcome."""

    def __init__(self) -> None:
        self.records = []
        self.arrived = []
        self.open_scopes = 0
        self.outcomes = []
        self.error = None

    @override
    def record(self, span: EventSpanRecord) -> None:
        self.records.append(span)

    @override
    def inject(self, headers: dict[str, str]) -> None:
        return

    @override
    def scope(
        self, event: AbstractEvent, headers: DeliveryHeaders
    ) -> AbstractContextManager[None]:
        return self._scope(dict(headers))

    @contextmanager
    def _scope(self, headers: dict[str, str]) -> Generator[None]:
        self.arrived.append(headers)
        self.open_scopes += 1
        try:
            yield
        finally:
            self.open_scopes -= 1

    def settled(self, outcome: DeliveryOutcome) -> None:
        """Keep an outcome a listener was told, then fail if asked to."""
        self.outcomes.append(outcome)
        if self.error is not None:
            raise self.error

    def instruments(self, telemetry: bool = False) -> EventDeliveryInstruments:
        """Build instruments whose carrier and listeners report to this probe."""
        return EventDeliveryInstruments(
            telemetry=self if telemetry else None,
            carrier=self,
            listener=ProbeListener(self),
            async_listener=AsyncProbeListener(self),
        )


class ProbeListener(IDeliveryListener):
    """Sync listener reporting to a probe."""

    def __init__(self, probe: DeliveryProbe) -> None:
        self.probe = probe

    @override
    def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.probe.settled(outcome)


class AsyncProbeListener(IAsyncDeliveryListener):
    """Async listener reporting to a probe."""

    def __init__(self, probe: DeliveryProbe) -> None:
        self.probe = probe

    @override
    async def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.probe.settled(outcome)
