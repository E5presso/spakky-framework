"""Spakky Saga error hierarchy."""

from abc import ABC

from spakky.core.common.error import AbstractSpakkyFrameworkError


class AbstractSpakkySagaError(AbstractSpakkyFrameworkError, ABC):
    """Base class for all spakky-saga errors."""

    ...


class UnsupportedFaultEventTypeError(AbstractSpakkySagaError):
    """Raised when a fault is requested for a type that cannot have one."""

    message = "A fault needs a domain or integration event type that is not a fault"

    event_type: type
    """What was given in place of an event type."""

    def __init__(self, event_type: type) -> None:
        super().__init__()
        self.event_type = event_type


class FaultDispatcherUnavailableError(AbstractSpakkySagaError):
    """Raised when the fault of a domain event has no in-process dispatcher."""

    message = "No domain event dispatcher is registered to deliver a fault"

    event_type: type
    """Domain event type whose fault could not be dispatched."""

    def __init__(self, event_type: type) -> None:
        super().__init__()
        self.event_type = event_type
