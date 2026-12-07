"""Plugin initialization entry point."""

from spakky.core.application.application import SpakkyApplication

from spakky.saga.causation import CausationContextCarrier
from spakky.saga.known_events import KnownEventPostProcessor, KnownEvents
from spakky.saga.listener import AsyncFaultDeliveryListener, FaultDeliveryListener


def initialize(app: SpakkyApplication) -> None:
    """Initialize the spakky-saga plugin.

    Registers the Pods spakky-event's consumers and buses pick up through
    `EventDeliveryInstruments`: once they are present, an event a subscriber
    gives up on is published as a `Fault`, and every event carries its causes.

    Args:
        app: The SpakkyApplication instance.
    """
    app.add(KnownEvents)
    app.add(KnownEventPostProcessor)
    app.add(CausationContextCarrier)
    app.add(FaultDeliveryListener)
    app.add(AsyncFaultDeliveryListener)
