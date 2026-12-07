"""Tests for the event telemetry OpenTelemetry bridge."""

from collections.abc import Iterator
from unittest.mock import patch

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from opentelemetry.trace import SpanKind, StatusCode
from spakky.event.telemetry import (
    EventDeliveryResult,
    EventSpanKind,
    EventSpanRecord,
)

from spakky.plugins.opentelemetry.event_telemetry import (
    OpenTelemetryEventTelemetry,
    PresetSpanIdGenerator,
)

TRACE_ID = "0af7651916cd43dd8448eb211c80319c"
PUBLISH_SPAN_ID = "b7ad6b7169203331"
PROCESS_SPAN_ID = "00f067aa0ba902b7"


@pytest.fixture
def pipeline() -> Iterator[tuple[TracerProvider, InMemorySpanExporter]]:
    """Provide an isolated SDK pipeline that honours preset span identifiers."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider(id_generator=PresetSpanIdGenerator())
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    try:
        yield provider, exporter
    finally:
        provider.shutdown()


def test_publish_record_expect_root_producer_span_with_record_identifiers(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """발행 기록은 기록의 trace id와 span id를 그대로 가진 PRODUCER 스팬이 된다."""
    provider, exporter = pipeline
    telemetry = OpenTelemetryEventTelemetry(provider.get_tracer("test-event"))

    telemetry.record(
        EventSpanRecord(
            kind=EventSpanKind.PUBLISH,
            event_name="DocumentRegistered",
            trace_id=TRACE_ID,
            span_id=PUBLISH_SPAN_ID,
            parent_span_id=None,
            trace_flags=1,
            started_at_ns=1_000,
            ended_at_ns=2_000,
        )
    )

    [span] = exporter.get_finished_spans()
    assert span.name == "publish DocumentRegistered"
    assert span.kind is SpanKind.PRODUCER
    assert span.context is not None
    assert format(span.context.trace_id, "032x") == TRACE_ID
    assert format(span.context.span_id, "016x") == PUBLISH_SPAN_ID
    assert span.parent is None
    assert span.start_time == 1_000
    assert span.end_time == 2_000
    assert span.status.status_code is StatusCode.OK
    assert dict(span.attributes or {}) == {
        "messaging.system": "spakky",
        "messaging.destination.name": "DocumentRegistered",
        "messaging.operation.type": "send",
        "messaging.operation.name": "publish",
        "spakky.event.name": "DocumentRegistered",
        "spakky.event.outbox": False,
    }


def test_outbox_publish_record_expect_outbox_attribute_true(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """outbox에 저장한 발행 기록은 `spakky.event.outbox`가 참인 PRODUCER 스팬이 된다."""
    provider, exporter = pipeline
    telemetry = OpenTelemetryEventTelemetry(provider.get_tracer("test-event"))

    telemetry.record(
        EventSpanRecord(
            kind=EventSpanKind.PUBLISH,
            event_name="DocumentRegistered",
            trace_id=TRACE_ID,
            span_id=PUBLISH_SPAN_ID,
            parent_span_id=None,
            trace_flags=1,
            started_at_ns=1_000,
            ended_at_ns=2_000,
            outbox=True,
        )
    )

    [span] = exporter.get_finished_spans()
    assert span.kind is SpanKind.PRODUCER
    assert (span.attributes or {})["spakky.event.outbox"] is True


def test_failed_process_record_expect_consumer_child_span_with_error(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """실패한 처리 기록은 발행 스팬의 자식인 CONSUMER 스팬이 되고 오류와 판정을 싣는다."""
    provider, exporter = pipeline
    telemetry = OpenTelemetryEventTelemetry(provider.get_tracer("test-event"))

    telemetry.record(
        EventSpanRecord(
            kind=EventSpanKind.PROCESS,
            event_name="DocumentRegistered",
            trace_id=TRACE_ID,
            span_id=PROCESS_SPAN_ID,
            parent_span_id=PUBLISH_SPAN_ID,
            trace_flags=1,
            started_at_ns=3_000,
            ended_at_ns=4_000,
            subscriber="search",
            handler="IndexHandler.index",
            attempt=5,
            error_type="StorageUnavailableError",
            error_message="storage down",
            result=EventDeliveryResult.DEAD_LETTERED,
        )
    )

    [span] = exporter.get_finished_spans()
    assert span.name == "process DocumentRegistered"
    assert span.kind is SpanKind.CONSUMER
    assert span.context is not None
    assert format(span.context.span_id, "016x") == PROCESS_SPAN_ID
    assert span.parent is not None
    assert format(span.parent.trace_id, "032x") == TRACE_ID
    assert format(span.parent.span_id, "016x") == PUBLISH_SPAN_ID
    assert span.parent.is_remote
    assert span.status.status_code is StatusCode.ERROR
    assert span.status.description == "storage down"
    attributes = dict(span.attributes or {})
    assert attributes["messaging.operation.type"] == "process"
    assert attributes["messaging.consumer.group.name"] == "search"
    assert attributes["spakky.event.subscriber"] == "search"
    assert attributes["spakky.event.handler"] == "IndexHandler.index"
    assert attributes["spakky.event.attempt"] == 5
    assert attributes["spakky.event.delivery.result"] == "dead_lettered"
    assert attributes["error.type"] == "StorageUnavailableError"


def test_error_without_message_expect_error_type_as_status_description(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """오류 메시지가 비어 있으면 오류 타입 이름이 상태 설명이 된다."""
    provider, exporter = pipeline
    telemetry = OpenTelemetryEventTelemetry(provider.get_tracer("test-event"))

    telemetry.record(
        EventSpanRecord(
            kind=EventSpanKind.PUBLISH,
            event_name="DocumentRegistered",
            trace_id=TRACE_ID,
            span_id=PUBLISH_SPAN_ID,
            parent_span_id=None,
            trace_flags=1,
            started_at_ns=1_000,
            ended_at_ns=2_000,
            error_type="StorageUnavailableError",
            error_message="",
        )
    )

    [span] = exporter.get_finished_spans()
    assert span.status.description == "StorageUnavailableError"


def test_record_without_tracer_expect_global_tracer_looked_up_at_record_time(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """tracer를 주지 않으면 기록할 때의 전역 TracerProvider에서 tracer를 얻는다."""
    provider, exporter = pipeline
    telemetry = OpenTelemetryEventTelemetry()

    with patch(
        "spakky.plugins.opentelemetry.event_telemetry.trace.get_tracer",
        return_value=provider.get_tracer("global"),
    ) as get_tracer:
        telemetry.record(
            EventSpanRecord(
                kind=EventSpanKind.PUBLISH,
                event_name="DocumentRegistered",
                trace_id=TRACE_ID,
                span_id=PUBLISH_SPAN_ID,
                parent_span_id=None,
                trace_flags=1,
                started_at_ns=1_000,
                ended_at_ns=2_000,
            )
        )

    get_tracer.assert_called_once_with("spakky.event")
    assert len(exporter.get_finished_spans()) == 1


def test_span_started_outside_record_expect_random_identifiers(
    pipeline: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    """이벤트 기록이 아닌 스팬은 기록 뒤에도 무작위 식별자를 받는다."""
    provider, exporter = pipeline
    tracer = provider.get_tracer("test-event")
    OpenTelemetryEventTelemetry(tracer).record(
        EventSpanRecord(
            kind=EventSpanKind.PUBLISH,
            event_name="DocumentRegistered",
            trace_id=TRACE_ID,
            span_id=PUBLISH_SPAN_ID,
            parent_span_id=None,
            trace_flags=1,
            started_at_ns=1_000,
            ended_at_ns=2_000,
        )
    )

    tracer.start_span("unrelated").end()

    _event, unrelated = exporter.get_finished_spans()
    assert unrelated.context is not None
    assert format(unrelated.context.trace_id, "032x") != TRACE_ID
    assert format(unrelated.context.span_id, "016x") != PUBLISH_SPAN_ID
