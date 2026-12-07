"""Remembers, for every event, the chain of events it was emitted for.

A handler of `DocumentSubmitted` that emits `QuotaReserved` makes
`DocumentSubmitted` the cause of `QuotaReserved`. The chain travels in a header
of integration events and in a `ContextVar` inside one process, so that a fault
of `QuotaReserved` can later be passed on as a fault of `DocumentSubmitted`.
"""

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from logging import getLogger
from typing import ClassVar, override

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from pydantic_core import PydanticSerializationError
from spakky.core.pod.annotations.pod import Pod
from spakky.domain.models.event import AbstractEvent
from spakky.event.delivery import DeliveryHeaders, IEventContextCarrier

from spakky.saga.fault import Fault

logger = getLogger(__name__)

CAUSES_HEADER = "x-spakky-saga-causes"
"""Header carrying the causes of an integration event, nearest first."""

MAX_CAUSES = 16
"""Causes kept per event; older ones are dropped so headers stay bounded."""


class Cause(BaseModel):
    """One event of a cause chain, in the form it travels in."""

    model_config = ConfigDict(frozen=True)

    event_name: str
    """Destination name of the event, as `EventRouting.name_of` gives it."""

    payload: str
    """The event serialized as JSON."""

    _ADAPTERS: ClassVar[dict[type[AbstractEvent], TypeAdapter[AbstractEvent]]] = {}
    """One adapter per event type; building one is too slow to repeat per delivery."""

    @classmethod
    def of(cls, event: AbstractEvent) -> "Cause":
        """Record `event` as a cause."""
        adapter = cls._ADAPTERS.get(type(event))
        if adapter is None:
            adapter = TypeAdapter(type(event))
            cls._ADAPTERS[type(event)] = adapter
        return cls(
            event_name=event.event_name, payload=adapter.dump_json(event).decode()
        )


@dataclass(frozen=True, slots=True)
class Causation:
    """Where the code running now stands in a chain of events."""

    ancestors: tuple[Cause, ...] = ()
    """Causes of the event being handled, nearest first."""

    emitting: tuple[Cause, ...] = ()
    """Causes given to every event emitted now, nearest first."""

    _CURRENT: ClassVar[ContextVar["Causation | None"]] = ContextVar(
        "spakky_saga_causation", default=None
    )
    _CHAIN_ADAPTER: ClassVar[TypeAdapter[tuple[Cause, ...]]] = TypeAdapter(
        tuple[Cause, ...]
    )

    @classmethod
    def current(cls) -> "Causation":
        """Return the causation in effect; an empty one outside any handler."""
        return cls._CURRENT.get() or cls()

    @contextmanager
    def active(self) -> Generator[None]:
        """Put this causation in effect until the block ends."""
        token = self._CURRENT.set(self)
        try:
            yield
        finally:
            self._CURRENT.reset(token)

    @classmethod
    def handling(cls, event: AbstractEvent, causes: tuple[Cause, ...]) -> "Causation":
        """Return the causation to hold while the handlers of `event` run.

        Events emitted by a fault handler start a new chain: undoing work is
        not itself undone by passing faults further. An event holding a value
        that cannot be written as JSON cannot be a cause either: its handlers
        still run, and the events they emit carry no causes.
        """
        if isinstance(event, Fault):
            return cls(ancestors=causes)
        try:
            cause = Cause.of(event)
        except PydanticSerializationError as error:
            logger.warning(
                f"Events emitted while handling {event.event_name} carry no causes: "
                f"{error}"
            )
            return cls(ancestors=causes)
        return cls(ancestors=causes, emitting=(cause, *causes)[:MAX_CAUSES])

    @classmethod
    def encode(cls, causes: tuple[Cause, ...]) -> str:
        """Serialize a chain for the causes header."""
        return cls._CHAIN_ADAPTER.dump_json(causes).decode()

    @classmethod
    def decode(cls, header: str) -> tuple[Cause, ...]:
        """Read a chain from the causes header.

        A header that cannot be read yields no causes: the event is still
        delivered, and a fault of it stops at this service.
        """
        try:
            return cls._CHAIN_ADAPTER.validate_json(header)
        except ValidationError as error:
            logger.warning(f"Ignoring unreadable {CAUSES_HEADER} header: {error}")
            return ()


@Pod()
class CausationContextCarrier(IEventContextCarrier):
    """Gives every emitted event its causes and restores them on delivery."""

    @override
    def inject(self, headers: dict[str, str]) -> None:
        """Attach the causes of the event being sent."""
        emitting = Causation.current().emitting
        if emitting:
            headers[CAUSES_HEADER] = Causation.encode(emitting)

    @override
    def scope(
        self, event: AbstractEvent, headers: DeliveryHeaders
    ) -> AbstractContextManager[None]:
        """Hold the causes of `event` while its handlers run.

        An event dispatched in process has no headers; its causes are the ones
        the dispatching code is emitting with.
        """
        header = headers.get(CAUSES_HEADER)
        causes = (
            Causation.current().emitting if header is None else Causation.decode(header)
        )
        return Causation.handling(event, causes).active()
