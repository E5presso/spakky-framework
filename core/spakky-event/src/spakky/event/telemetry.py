"""Telemetry records for integration event publishing and handling.

A record describes one finished operation: an event bus publishing an event, or
a consumer running one handler for one delivery attempt. Records carry their own
trace identifiers, so a sink can export them as spans that line up with the
`traceparent` header the event travelled with.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from time import time_ns

from spakky.tracing.context import TraceContext

from spakky.event.subscription import HandlerName, SubscriberName


class EventSpanKind(StrEnum):
    """Which side of a message one record describes."""

    PUBLISH = "publish"
    PROCESS = "process"


class EventDeliveryResult(StrEnum):
    """What the delivery attempt a handler ran in settled to."""

    COMPLETED = "completed"
    RETRY = "retry"
    DEFERRED = "deferred"
    DEAD_LETTERED = "dead_lettered"


@dataclass(frozen=True, slots=True)
class EventSpanRecord:
    """One finished publish or handler call."""

    kind: EventSpanKind
    event_name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    trace_flags: int
    started_at_ns: int
    ended_at_ns: int
    subscriber: SubscriberName | None = None
    handler: HandlerName | None = None
    """`Class.method` unless the handler declared its own name."""

    attempt: int | None = None
    error_type: str | None = None
    error_message: str | None = None
    result: EventDeliveryResult | None = None
    """None for a publish, and for a handler whose delivery never settled."""

    outbox: bool = False
    """True for a publish that stored the event in an outbox instead of sending it."""


class IEventTelemetry(ABC):
    """Optional outbound port receiving finished event operations."""

    @abstractmethod
    def record(self, span: EventSpanRecord) -> None:
        """Record one finished operation without changing event delivery."""
        ...


@dataclass(slots=True)
class EventSpanScope:
    """One operation in progress, holding the ambient `TraceContext` it replaced.

    While the scope is open the ambient context is a child of the one that was
    active before, so headers injected inside it name this operation as parent.
    """

    kind: EventSpanKind
    event_name: str
    subscriber: SubscriberName | None
    handler: HandlerName | None
    attempt: int | None
    context: TraceContext
    previous: TraceContext | None
    started_at_ns: int
    ended_at_ns: int = 0
    error_type: str | None = None
    error_message: str | None = None
    outbox: bool = False

    @classmethod
    def open(
        cls,
        kind: EventSpanKind,
        event_name: str,
        *,
        subscriber: SubscriberName | None = None,
        handler: HandlerName | None = None,
        attempt: int | None = None,
        outbox: bool = False,
    ) -> "EventSpanScope":
        """Start an operation as a child of the ambient trace, or as a new root."""
        previous = TraceContext.get()
        context = previous.child() if previous is not None else TraceContext.new_root()
        TraceContext.set(context)
        return cls(
            kind=kind,
            event_name=event_name,
            subscriber=subscriber,
            handler=handler,
            attempt=attempt,
            context=context,
            previous=previous,
            started_at_ns=time_ns(),
            outbox=outbox,
        )

    def fail(self, error: Exception) -> None:
        """Keep the error the operation ended with."""
        self.error_type = type(error).__qualname__
        self.error_message = str(error)

    def close(self) -> None:
        """Stop the clock and restore the ambient trace that was active before."""
        self.ended_at_ns = time_ns()
        if self.previous is None:
            TraceContext.clear()
        else:
            TraceContext.set(self.previous)

    def to_record(self, result: EventDeliveryResult | None = None) -> EventSpanRecord:
        """Build the record of the closed operation."""
        return EventSpanRecord(
            kind=self.kind,
            event_name=self.event_name,
            trace_id=self.context.trace_id,
            span_id=self.context.span_id,
            parent_span_id=self.context.parent_span_id,
            trace_flags=self.context.trace_flags,
            started_at_ns=self.started_at_ns,
            ended_at_ns=self.ended_at_ns,
            subscriber=self.subscriber,
            handler=self.handler,
            attempt=self.attempt,
            error_type=self.error_type,
            error_message=self.error_message,
            result=result,
            outbox=self.outbox,
        )


@dataclass(slots=True)
class EventSpans:
    """Operations of one publish or one delivery attempt, sent to an optional sink.

    Every method does nothing when no sink is installed, so callers need no
    branch of their own and the ambient trace stays exactly as it was.
    """

    telemetry: IEventTelemetry | None
    event_name: str
    subscriber: SubscriberName | None = None
    attempt: int | None = None
    outbox: bool = False
    """Whether the publishes of this group store the event in an outbox."""

    closed: list[EventSpanScope] = field(default_factory=list[EventSpanScope])
    current: EventSpanScope | None = None

    def open(self, kind: EventSpanKind, handler: HandlerName | None = None) -> None:
        """Start the next operation."""
        if self.telemetry is None:
            return
        self.current = EventSpanScope.open(
            kind,
            self.event_name,
            subscriber=self.subscriber,
            handler=handler,
            attempt=self.attempt,
            outbox=self.outbox,
        )

    def fail(self, error: Exception) -> None:
        """Mark the operation in progress as failed."""
        if self.current is not None:
            self.current.fail(error)

    def close(self) -> None:
        """End the operation in progress."""
        if self.current is None:
            return
        self.current.close()
        self.closed.append(self.current)
        self.current = None

    def emit(self, result: EventDeliveryResult | None = None) -> None:
        """Send every ended operation to the sink, stamped with `result`."""
        if self.telemetry is None:
            return
        for scope in self.closed:
            self.telemetry.record(scope.to_record(result))
        self.closed.clear()
