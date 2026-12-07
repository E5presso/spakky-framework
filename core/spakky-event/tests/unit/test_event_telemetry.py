"""Event publishing and handling report finished operations to an optional sink."""

from collections.abc import Iterator

import pytest
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.tracing import W3CTracePropagator
from spakky.tracing.context import TraceContext

from spakky.event.bus.transport_event_bus import AsyncDirectEventBus, DirectEventBus
from spakky.event.delivery import (
    AsyncSubscriptionDelivery,
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryRetry,
    EventDeliveryInstruments,
    SubscriptionDelivery,
)
from spakky.event.error import EventDeferredError
from spakky.event.event_publisher import IAsyncEventTransport, IEventTransport
from spakky.event.memory.broker import InMemoryEventBroker
from spakky.event.memory.config import InMemoryEventConfig
from spakky.event.memory.consumer import (
    AsyncInMemoryEventConsumer,
    InMemoryEventConsumer,
)
from spakky.event.memory.transport import (
    AsyncInMemoryEventTransport,
    InMemoryEventTransport,
)
from spakky.event.retry import RetryPolicy
from spakky.event.telemetry import (
    EventDeliveryResult,
    EventSpanKind,
    EventSpanRecord,
    IEventTelemetry,
)


@immutable
class DocumentRegistered(AbstractIntegrationEvent):
    """A document finished uploading."""

    blob_key: str


@immutable
class DocumentIndexed(AbstractIntegrationEvent):
    """A document was indexed."""

    chunk_count: int


class RecordingTelemetry(IEventTelemetry):
    """Sink that keeps every record."""

    def __init__(self) -> None:
        self.records: list[EventSpanRecord] = []

    def record(self, span: EventSpanRecord) -> None:
        self.records.append(span)


class RecordingTransport(IEventTransport):
    """Transport that keeps the headers of every sent event."""

    def __init__(self, error: Exception | None = None) -> None:
        self.headers: list[dict[str, str]] = []
        self.error = error

    def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        if self.error is not None:
            raise self.error
        self.headers.append(headers)

    def flush(self) -> None:
        return


class AsyncRecordingTransport(IAsyncEventTransport):
    """Async transport that keeps the headers of every sent event."""

    def __init__(self, error: Exception | None = None) -> None:
        self.headers: list[dict[str, str]] = []
        self.error = error

    async def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        if self.error is not None:
            raise self.error
        self.headers.append(headers)

    async def flush(self) -> None:
        return


class StorageUnavailableError(Exception):
    """The blob storage did not answer."""


@pytest.fixture(autouse=True)
def clean_trace_context() -> Iterator[None]:
    TraceContext.clear()
    yield
    TraceContext.clear()


def test_publish_without_ambient_trace_expect_root_span_named_in_traceparent() -> None:
    """트레이스 없이 발행하면 새 트레이스의 발행 기록이 남고 헤더가 그 기록을 가리킨다."""
    telemetry = RecordingTelemetry()
    transport = RecordingTransport()
    bus = DirectEventBus(
        transport,
        W3CTracePropagator(),
        telemetry=telemetry,
    )

    bus.send(DocumentRegistered(blob_key="documents/1"))

    [record] = telemetry.records
    assert record.kind is EventSpanKind.PUBLISH
    assert record.event_name == "DocumentRegistered"
    assert record.parent_span_id is None
    assert record.handler is None
    assert record.result is None
    assert record.error_type is None
    assert record.ended_at_ns >= record.started_at_ns
    assert transport.headers[0]["traceparent"] == (
        f"00-{record.trace_id}-{record.span_id}-01"
    )
    assert TraceContext.get() is None


async def test_async_publish_inside_trace_expect_child_span_and_trace_restored() -> (
    None
):
    """진행 중인 트레이스 안에서 발행하면 그 자식 기록이 남고 원래 트레이스로 돌아온다."""
    telemetry = RecordingTelemetry()
    transport = AsyncRecordingTransport()
    bus = AsyncDirectEventBus(
        transport,
        W3CTracePropagator(),
        telemetry=telemetry,
    )
    ambient = TraceContext.new_root()
    TraceContext.set(ambient)

    await bus.send(DocumentRegistered(blob_key="documents/1"))

    [record] = telemetry.records
    assert record.trace_id == ambient.trace_id
    assert record.parent_span_id == ambient.span_id
    assert transport.headers[0]["traceparent"] == (
        f"00-{ambient.trace_id}-{record.span_id}-01"
    )
    assert TraceContext.get() == ambient


def test_publish_failure_expect_error_recorded_and_raised() -> None:
    """전송이 실패하면 오류가 기록되고 예외는 그대로 나간다."""
    telemetry = RecordingTelemetry()
    bus = DirectEventBus(
        RecordingTransport(StorageUnavailableError("broker down")),
        W3CTracePropagator(),
        telemetry=telemetry,
    )

    with pytest.raises(StorageUnavailableError):
        bus.send(DocumentRegistered(blob_key="documents/1"))

    [record] = telemetry.records
    assert record.error_type == "StorageUnavailableError"
    assert record.error_message == "broker down"


async def test_async_publish_failure_expect_error_recorded_and_raised() -> None:
    """비동기 전송이 실패해도 오류가 기록되고 예외는 그대로 나간다."""
    telemetry = RecordingTelemetry()
    bus = AsyncDirectEventBus(
        AsyncRecordingTransport(StorageUnavailableError("broker down")),
        W3CTracePropagator(),
        telemetry=telemetry,
    )

    with pytest.raises(StorageUnavailableError):
        await bus.send(DocumentRegistered(blob_key="documents/1"))

    assert telemetry.records[0].error_type == "StorageUnavailableError"


def test_publish_without_telemetry_expect_ambient_trace_injected_unchanged() -> None:
    """수신처가 없으면 헤더에는 진행 중인 트레이스가 그대로 실린다."""
    transport = RecordingTransport()
    bus = DirectEventBus(transport, W3CTracePropagator())
    ambient = TraceContext.new_root()
    TraceContext.set(ambient)

    bus.send(DocumentRegistered(blob_key="documents/1"))

    assert transport.headers[0]["traceparent"] == ambient.to_traceparent()


def test_delivery_expect_one_record_per_handler_with_settled_result() -> None:
    """한 번의 전달에서 처리기마다 기록이 남고, 실패한 처리기 때문에 재시도로 판정된다."""
    telemetry = RecordingTelemetry()
    delivery = SubscriptionDelivery(
        DocumentRegistered, "search", RetryPolicy(max_attempts=3)
    )
    seen: list[TraceContext | None] = []

    def index(event: DocumentRegistered) -> None:
        seen.append(TraceContext.get())

    def thumbnail(event: DocumentRegistered) -> None:
        raise StorageUnavailableError("storage down")

    delivery.add("IndexHandler.index", index)
    delivery.add("ThumbnailHandler.render", thumbnail)
    publisher = TraceContext.new_root()
    TraceContext.set(publisher)

    outcome = delivery.deliver(
        DocumentRegistered(blob_key="documents/1"),
        instruments=EventDeliveryInstruments(telemetry=telemetry),
    )

    assert isinstance(outcome, DeliveryRetry)
    indexed, rendered = telemetry.records
    assert indexed.kind is EventSpanKind.PROCESS
    assert indexed.handler == "IndexHandler.index"
    assert indexed.subscriber == "search"
    assert indexed.attempt == 1
    assert indexed.parent_span_id == publisher.span_id
    assert indexed.error_type is None
    assert indexed.result is EventDeliveryResult.RETRY
    assert rendered.handler == "ThumbnailHandler.render"
    assert rendered.error_type == "StorageUnavailableError"
    assert rendered.result is EventDeliveryResult.RETRY
    assert seen[0] is not None and seen[0].span_id == indexed.span_id
    assert TraceContext.get() == publisher


async def test_async_delivery_last_attempt_expect_dead_lettered_result() -> None:
    """재시도 한도를 다 쓴 전달의 처리 기록은 dead letter로 판정된다."""
    telemetry = RecordingTelemetry()
    delivery = AsyncSubscriptionDelivery(
        DocumentRegistered, None, RetryPolicy(max_attempts=1)
    )

    async def promote(event: DocumentRegistered) -> None:
        raise StorageUnavailableError("storage down")

    delivery.add("StorageHandler.promote", promote)

    outcome = await delivery.deliver(
        DocumentRegistered(blob_key="documents/1"),
        instruments=EventDeliveryInstruments(telemetry=telemetry),
    )

    assert isinstance(outcome, DeliveryDeadLettered)
    [record] = telemetry.records
    assert record.result is EventDeliveryResult.DEAD_LETTERED
    assert record.subscriber is None
    assert record.parent_span_id is None
    assert TraceContext.get() is None


async def test_async_delivery_deferred_expect_deferred_result() -> None:
    """나중에 다시 달라는 처리기의 기록은 deferred로 판정된다."""
    telemetry = RecordingTelemetry()
    delivery = AsyncSubscriptionDelivery(
        DocumentRegistered, "search", RetryPolicy(max_attempts=3)
    )

    async def index(event: DocumentRegistered) -> None:
        raise EventDeferredError(retry_after=1.0)

    delivery.add("IndexHandler.index", index)

    await delivery.deliver(
        DocumentRegistered(blob_key="documents/1"),
        instruments=EventDeliveryInstruments(telemetry=telemetry),
    )

    [record] = telemetry.records
    assert record.result is EventDeliveryResult.DEFERRED
    assert record.error_type == "EventDeferredError"


def test_delivery_without_telemetry_expect_ambient_trace_untouched() -> None:
    """수신처가 없으면 처리기는 전달 전의 트레이스를 그대로 본다."""
    delivery = SubscriptionDelivery(DocumentRegistered, "search", RetryPolicy())
    seen: list[TraceContext | None] = []
    delivery.add("IndexHandler.index", lambda event: seen.append(TraceContext.get()))
    ambient = TraceContext.new_root()
    TraceContext.set(ambient)

    outcome = delivery.deliver(DocumentRegistered(blob_key="documents/1"))

    assert isinstance(outcome, DeliveryCompleted)
    assert seen == [ambient]


def test_in_memory_flow_expect_handler_span_child_of_publish_span() -> None:
    """인메모리 브로커를 거친 처리 기록은 발행 기록의 자식이고, 처리기 안의 발행은 처리 기록의 자식이다."""
    telemetry = RecordingTelemetry()
    propagator = W3CTracePropagator()
    broker = InMemoryEventBroker()
    consumer = InMemoryEventConsumer(
        broker,
        InMemoryEventConfig(),
        propagator,
        EventDeliveryInstruments(telemetry=telemetry),
    )
    bus = DirectEventBus(
        InMemoryEventTransport(broker),
        propagator,
        telemetry=telemetry,
    )

    def index(event: DocumentRegistered) -> None:
        bus.send(DocumentIndexed(chunk_count=3))

    consumer.register(
        DocumentRegistered,
        index,
        subscriber="search",
        handler_name="IndexHandler.index",
    )
    outer = TraceContext.new_root()
    TraceContext.set(outer)

    bus.send(DocumentRegistered(blob_key="documents/1"))
    broker.drain()

    registered, indexed, handled = telemetry.records
    assert registered.event_name == "DocumentRegistered"
    assert registered.parent_span_id == outer.span_id
    assert handled.kind is EventSpanKind.PROCESS
    assert handled.parent_span_id == registered.span_id
    assert handled.result is EventDeliveryResult.COMPLETED
    assert indexed.event_name == "DocumentIndexed"
    assert indexed.parent_span_id == handled.span_id
    assert {registered.trace_id, indexed.trace_id, handled.trace_id} == {outer.trace_id}
    assert TraceContext.get() == outer


async def test_async_in_memory_flow_without_trace_headers_expect_root_handler_span() -> (
    None
):
    """트레이스 헤더가 없는 메시지의 처리 기록은 새 트레이스의 뿌리가 된다."""
    telemetry = RecordingTelemetry()
    propagator = W3CTracePropagator()
    broker = InMemoryEventBroker()
    consumer = AsyncInMemoryEventConsumer(
        broker,
        InMemoryEventConfig(),
        propagator,
        EventDeliveryInstruments(telemetry=telemetry),
    )
    seen: list[DocumentRegistered] = []

    async def index(event: DocumentRegistered) -> None:
        seen.append(event)

    consumer.register(DocumentRegistered, index, handler_name="IndexHandler.index")
    transport = AsyncInMemoryEventTransport(broker)

    await transport.send("DocumentRegistered", b'{"blob_key":"documents/1"}', {})
    await broker.drain_async()

    assert len(seen) == 1
    [record] = telemetry.records
    assert record.parent_span_id is None
    assert TraceContext.get() is None
