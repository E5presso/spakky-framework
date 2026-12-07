"""Choreography sagas for Spakky: faults of events and the handlers that undo."""

from spakky.core.application.plugin import Plugin

from spakky.saga.causation import (
    CAUSES_HEADER,
    MAX_CAUSES,
    Causation,
    CausationContextCarrier,
    Cause,
)
from spakky.saga.error import (
    AbstractSpakkySagaError,
    FaultDispatcherUnavailableError,
    UnserializableCauseEventError,
    UnsupportedFaultEventTypeError,
)
from spakky.saga.fault import (
    FAULT_EVENT_NAME_SUFFIX,
    DomainFault,
    Fault,
    FaultTypes,
    IntegrationFault,
)
from spakky.saga.known_events import KnownEventPostProcessor, KnownEvents
from spakky.saga.listener import AsyncFaultDeliveryListener, FaultDeliveryListener
from spakky.saga.routing import FaultHandlerMethod, on_fault

PLUGIN_NAME = Plugin(name="spakky-saga")
"""Plugin identifier for the Spakky Saga package."""

__all__ = [
    "CAUSES_HEADER",
    "FAULT_EVENT_NAME_SUFFIX",
    "MAX_CAUSES",
    "PLUGIN_NAME",
    "AbstractSpakkySagaError",
    "AsyncFaultDeliveryListener",
    "Causation",
    "CausationContextCarrier",
    "Cause",
    "DomainFault",
    "Fault",
    "FaultDeliveryListener",
    "FaultDispatcherUnavailableError",
    "FaultHandlerMethod",
    "FaultTypes",
    "IntegrationFault",
    "KnownEventPostProcessor",
    "KnownEvents",
    "UnserializableCauseEventError",
    "UnsupportedFaultEventTypeError",
    "on_fault",
]
