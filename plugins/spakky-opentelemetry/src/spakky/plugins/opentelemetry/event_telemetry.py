"""OpenTelemetry sink for finished event publish and handler operations."""

from contextvars import ContextVar
from typing import override

from opentelemetry import context, trace
from opentelemetry.sdk.trace.id_generator import IdGenerator, RandomIdGenerator
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanContext,
    SpanKind,
    Status,
    StatusCode,
    TraceFlags,
    Tracer,
    TraceState,
)
from opentelemetry.util.types import AttributeValue
from spakky.core.pod.annotations.pod import Pod
from spakky.event.telemetry import EventSpanKind, EventSpanRecord, IEventTelemetry

_HEX_BASE = 16


class PresetSpanIdGenerator(IdGenerator):
    """Hands out the identifiers of a span that was already named elsewhere.

    An event's `traceparent` header is written before its span is exported, so
    the exported span has to take the identifiers the header already carries.
    Outside `preset` the generator behaves like the SDK's random one.
    """

    _preset: ContextVar[tuple[int, int] | None] = ContextVar(
        "spakky_otel_preset_span_ids", default=None
    )
    _random: RandomIdGenerator

    def __init__(self) -> None:
        self._random = RandomIdGenerator()

    @classmethod
    def preset(cls, trace_id: int, span_id: int) -> None:
        """Make the next span started in this context take the given identifiers."""
        cls._preset.set((trace_id, span_id))

    @classmethod
    def clear(cls) -> None:
        """Return to random identifiers."""
        cls._preset.set(None)

    @override
    def generate_span_id(self) -> int:
        """Return the preset span id, or a random one."""
        preset = self._preset.get()
        return self._random.generate_span_id() if preset is None else preset[1]

    @override
    def generate_trace_id(self) -> int:
        """Return the preset trace id, or a random one."""
        preset = self._preset.get()
        return self._random.generate_trace_id() if preset is None else preset[0]


@Pod()
class OpenTelemetryEventTelemetry(IEventTelemetry):
    """Export event publishes as PRODUCER spans and handler calls as CONSUMER spans.

    The spans keep the identifiers of the records, which requires the tracer's
    provider to use `PresetSpanIdGenerator`; `OTelSetupPostProcessor` installs it.
    """

    _TRACER_NAME = "spakky.event"
    _MESSAGING_SYSTEM = "spakky"

    __tracer: Tracer | None

    def __init__(self, tracer: Tracer | None = None) -> None:
        self.__tracer = tracer

    @override
    def record(self, span: EventSpanRecord) -> None:
        """Create and end one OTel span with the record's identifiers and timestamps."""
        # 전역 TracerProvider는 이 Pod가 만들어진 뒤에 설정될 수 있어 기록할 때 찾는다.
        tracer = (
            self.__tracer
            if self.__tracer is not None
            else trace.get_tracer(self._TRACER_NAME)
        )
        trace_id = int(span.trace_id, _HEX_BASE)
        PresetSpanIdGenerator.preset(trace_id, int(span.span_id, _HEX_BASE))
        try:
            otel_span = tracer.start_span(
                f"{span.kind.value} {span.event_name}",
                context=self._parent_context(span, trace_id),
                kind=self._kind(span.kind),
                attributes=self._attributes(span),
                start_time=span.started_at_ns,
            )
        finally:
            PresetSpanIdGenerator.clear()
        try:
            otel_span.set_status(self._status(span))
        finally:
            otel_span.end(end_time=span.ended_at_ns)

    @staticmethod
    def _kind(kind: EventSpanKind) -> SpanKind:
        match kind:
            case EventSpanKind.PUBLISH:
                return SpanKind.PRODUCER
            case EventSpanKind.PROCESS:  # pragma: no branch - exhaustive StrEnum
                return SpanKind.CONSUMER

    @staticmethod
    def _parent_context(span: EventSpanRecord, trace_id: int) -> context.Context:
        if span.parent_span_id is None:
            return context.Context()
        parent = SpanContext(
            trace_id=trace_id,
            span_id=int(span.parent_span_id, _HEX_BASE),
            is_remote=span.kind is EventSpanKind.PROCESS,
            trace_flags=TraceFlags(span.trace_flags),
            trace_state=TraceState(),
        )
        return trace.set_span_in_context(NonRecordingSpan(parent))

    @classmethod
    def _attributes(cls, span: EventSpanRecord) -> dict[str, AttributeValue]:
        publishing = span.kind is EventSpanKind.PUBLISH
        attributes: dict[str, AttributeValue] = {
            "messaging.system": cls._MESSAGING_SYSTEM,
            "messaging.destination.name": span.event_name,
            "messaging.operation.type": "send" if publishing else "process",
            "messaging.operation.name": span.kind.value,
            "spakky.event.name": span.event_name,
        }
        if publishing:
            attributes["spakky.event.outbox"] = span.outbox
        if span.subscriber is not None:
            attributes["messaging.consumer.group.name"] = span.subscriber
            attributes["spakky.event.subscriber"] = span.subscriber
        if span.handler is not None:
            attributes["spakky.event.handler"] = span.handler
        if span.attempt is not None:
            attributes["spakky.event.attempt"] = span.attempt
        if span.result is not None:
            attributes["spakky.event.delivery.result"] = span.result.value
        if span.error_type is not None:
            attributes["error.type"] = span.error_type
        return attributes

    @staticmethod
    def _status(span: EventSpanRecord) -> Status:
        if span.error_type is None:
            return Status(StatusCode.OK)
        return Status(StatusCode.ERROR, span.error_message or span.error_type)
