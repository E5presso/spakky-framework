"""Tests for the publish records OutboxEventBus and AsyncOutboxEventBus emit."""

from collections.abc import Iterator
from typing import override

import pytest
from spakky.core.common.mutability import immutable
from spakky.data.persistency.transaction_synchronization import (
    TransactionSynchronization,
)
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.tracing import W3CTracePropagator
from spakky.tracing.context import TraceContext

from spakky.event.telemetry import EventSpanKind, EventSpanRecord, IEventTelemetry
from spakky.outbox.bus.outbox_event_bus import AsyncOutboxEventBus, OutboxEventBus
from spakky.outbox.common.message import OutboxMessage
from spakky.outbox.relay.wakeup import OutboxRelayWakeup


@immutable
class OrderConfirmed(AbstractIntegrationEvent):
    order_id: str


class RecordingTelemetry(IEventTelemetry):
    """Keeps every record it is given."""

    def __init__(self) -> None:
        self.records: list[EventSpanRecord] = []

    @override
    def record(self, span: EventSpanRecord) -> None:
        self.records.append(span)


class OutboxUnavailableError(Exception):
    """Storage failure used by the tests."""


class SavingStorage:
    """Outbox storage double that only supports `save`."""

    def __init__(self, error: Exception | None = None) -> None:
        self.saved: list[OutboxMessage] = []
        self._error = error

    def save(self, message: OutboxMessage) -> None:
        if self._error is not None:
            raise self._error
        self.saved.append(message)


class AsyncSavingStorage:
    """Async outbox storage double that only supports `save`."""

    def __init__(self, error: Exception | None = None) -> None:
        self.saved: list[OutboxMessage] = []
        self._error = error

    async def save(self, message: OutboxMessage) -> None:
        if self._error is not None:
            raise self._error
        self.saved.append(message)


@pytest.fixture(autouse=True)
def clean_trace_context() -> Iterator[None]:
    """Keep the ambient trace of one test out of the next."""
    TraceContext.clear()
    try:
        yield
    finally:
        TraceContext.clear()


def _bus(storage: SavingStorage, telemetry: IEventTelemetry | None) -> OutboxEventBus:
    return OutboxEventBus(
        storage,  # type: ignore[arg-type] - 테스트 더블은 send가 부르는 save만 구현한다
        W3CTracePropagator(),
        TransactionSynchronization(),
        OutboxRelayWakeup(),
        telemetry=telemetry,
    )


def _async_bus(
    storage: AsyncSavingStorage, telemetry: IEventTelemetry | None
) -> AsyncOutboxEventBus:
    return AsyncOutboxEventBus(
        storage,  # type: ignore[arg-type] - 테스트 더블은 send가 부르는 save만 구현한다
        W3CTracePropagator(),
        TransactionSynchronization(),
        OutboxRelayWakeup(),
        telemetry=telemetry,
    )


def test_send_expect_outbox_publish_record_named_in_stored_traceparent() -> None:
    """outbox에 저장한 traceparent가 outbox 발행 기록의 span id를 가리키는지 검증한다."""
    storage = SavingStorage()
    telemetry = RecordingTelemetry()

    _bus(storage, telemetry).send(OrderConfirmed(order_id="ORD-1"))

    [record] = telemetry.records
    assert record.kind is EventSpanKind.PUBLISH
    assert record.event_name == "OrderConfirmed"
    assert record.outbox is True
    assert record.parent_span_id is None
    assert record.error_type is None
    assert storage.saved[0].headers["traceparent"] == (
        f"00-{record.trace_id}-{record.span_id}-01"
    )
    assert TraceContext.get() is None


@pytest.mark.asyncio
async def test_async_send_inside_trace_expect_child_record_and_trace_restored() -> None:
    """진행 중인 트레이스 안의 outbox 발행은 그 자식이 되고 끝나면 원래 트레이스로 돌아오는지 검증한다."""
    storage = AsyncSavingStorage()
    telemetry = RecordingTelemetry()
    ambient = TraceContext.new_root()
    TraceContext.set(ambient)

    await _async_bus(storage, telemetry).send(OrderConfirmed(order_id="ORD-2"))

    [record] = telemetry.records
    assert record.outbox is True
    assert record.trace_id == ambient.trace_id
    assert record.parent_span_id == ambient.span_id
    assert record.span_id in storage.saved[0].headers["traceparent"]
    assert TraceContext.get() is ambient


def test_send_storage_failure_expect_error_recorded_and_raised() -> None:
    """저장 실패가 발행 기록에 남고 호출자에게 그대로 전달되는지 검증한다."""
    telemetry = RecordingTelemetry()
    bus = _bus(SavingStorage(OutboxUnavailableError("outbox down")), telemetry)

    with pytest.raises(OutboxUnavailableError):
        bus.send(OrderConfirmed(order_id="ORD-3"))

    [record] = telemetry.records
    assert record.error_type == "OutboxUnavailableError"
    assert record.error_message == "outbox down"
    assert record.outbox is True


@pytest.mark.asyncio
async def test_async_send_storage_failure_expect_error_recorded_and_raised() -> None:
    """비동기 저장 실패가 발행 기록에 남고 호출자에게 그대로 전달되는지 검증한다."""
    telemetry = RecordingTelemetry()
    bus = _async_bus(
        AsyncSavingStorage(OutboxUnavailableError("outbox down")), telemetry
    )

    with pytest.raises(OutboxUnavailableError):
        await bus.send(OrderConfirmed(order_id="ORD-4"))

    [record] = telemetry.records
    assert record.error_type == "OutboxUnavailableError"


def test_send_without_telemetry_expect_ambient_trace_stored_unchanged() -> None:
    """텔레메트리가 없으면 저장되는 traceparent가 진행 중인 트레이스 그대로인지 검증한다."""
    storage = SavingStorage()
    ambient = TraceContext.new_root()
    TraceContext.set(ambient)

    _bus(storage, None).send(OrderConfirmed(order_id="ORD-5"))

    assert storage.saved[0].headers["traceparent"] == ambient.to_traceparent()
    assert TraceContext.get() is ambient
