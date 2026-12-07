"""Event types this application handles, by the name they travel under."""

from logging import getLogger
from typing import override

from pydantic import PydanticSchemaGenerationError, TypeAdapter, ValidationError
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.post_processor import IPostProcessor
from spakky.domain.models.event import AbstractEvent
from spakky.event.delivery import EventRouting
from spakky.event.stereotype.event_handler import EventHandler

from spakky.saga.causation import Cause
from spakky.saga.error import UnserializableCauseEventError
from spakky.saga.fault import Fault

logger = getLogger(__name__)


@Pod()
class KnownEvents:
    """Turns a recorded cause back into the event object it was.

    Only event types some `@on_event` method of this application receives are
    known: a cause is by definition an event one of those methods handled.
    """

    _adapters: dict[str, TypeAdapter[AbstractEvent]]

    def __init__(self) -> None:
        self._adapters = {}

    def add(self, event_type: type[AbstractEvent]) -> None:
        """Remember an event type a handler of this application receives.

        Raises:
            UnserializableCauseEventError: The event has a field pydantic
                cannot write as JSON, so it could never be recorded as a cause.
        """
        if issubclass(event_type, Fault):
            return
        name = EventRouting.name_of(event_type)
        if name in self._adapters:
            return
        try:
            self._adapters[name] = TypeAdapter(event_type)
        except PydanticSchemaGenerationError as error:
            raise UnserializableCauseEventError(event_type) from error

    def restore(self, cause: Cause) -> AbstractEvent | None:
        """Return the event `cause` recorded.

        Returns:
            None when no handler of this application receives that event or
            its recorded payload no longer fits the event class; a fault is
            then not passed on any further.
        """
        adapter = self._adapters.get(cause.event_name)
        if adapter is None:
            logger.warning(
                f"Cannot pass a fault on to {cause.event_name}: "
                "no handler of this application receives that event"
            )
            return None
        try:
            return adapter.validate_json(cause.payload)
        except ValidationError as error:
            logger.warning(f"Cannot pass a fault on to {cause.event_name}: {error}")
            return None


@Pod()
class KnownEventPostProcessor(IPostProcessor):
    """Collects the event types of every `@EventHandler` into `KnownEvents`."""

    _events: KnownEvents

    def __init__(self, events: KnownEvents) -> None:
        self._events = events

    @override
    def post_process(self, pod: object) -> object:
        """Record the event types `pod` handles; other Pods pass through."""
        if not EventHandler.exists(type(pod)):
            return pod
        for declared in EventHandler.get(type(pod)).routes():
            self._events.add(declared.route.event_type)
        return pod
