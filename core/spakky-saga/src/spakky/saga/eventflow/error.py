"""Errors of the event-flow analysis."""

from spakky.saga.error import AbstractSpakkySagaError


class EventFlowSourceNotFoundError(AbstractSpakkySagaError):
    """Raised when the path to analyze is not an existing directory."""

    message = "Event flow source directory does not exist"
