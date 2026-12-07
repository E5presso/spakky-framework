"""Context carriers and delivery listeners reach every delivery through one Pod."""

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from typing import override
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import TypeAdapter
from spakky.auth import AuthVerificationProviderUnavailableError
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.core.common.mutability import immutable
from spakky.core.pod.annotations.pod import Pod
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)
from spakky.domain.models.event import AbstractEvent, AbstractIntegrationEvent
from spakky.tracing import W3CTracePropagator

from spakky.event import (
    EventDeliveryInstruments,
    IAsyncDeliveryListener,
    IDeliveryListener,
    IEventContextCarrier,
)
from spakky.event.bus.transport_event_bus import AsyncDirectEventBus, DirectEventBus
from spakky.event.delivery import (
    AsyncSubscriptionDelivery,
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryDeferred,
    DeliveryHeaders,
    DeliveryOutcome,
    DeliveryRetry,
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
from spakky.event.memory.transport import InMemoryEventTransport
from spakky.event.retry import RetryPolicy

TENANT_HEADER = "x-tenant"


@immutable
class InvoiceIssued(AbstractIntegrationEvent):
    """An invoice was issued."""

    invoice: str


class LedgerUnavailableError(Exception):
    """The ledger did not answer."""


class TenantCarrier(IEventContextCarrier):
    """Carrier that stamps a tenant header and records the scopes it opened."""

    def __init__(self) -> None:
        self.timeline: list[str] = []
        self.arrived: list[dict[str, str]] = []

    @override
    def inject(self, headers: dict[str, str]) -> None:
        headers[TENANT_HEADER] = "acme"

    @override
    def scope(
        self, event: AbstractEvent, headers: DeliveryHeaders
    ) -> AbstractContextManager[None]:
        return self._scope(dict(headers))

    @contextmanager
    def _scope(self, headers: dict[str, str]) -> Generator[None]:
        self.arrived.append(headers)
        self.timeline.append("enter")
        try:
            yield
        finally:
            self.timeline.append("exit")


class RecordingListener(IDeliveryListener):
    """Listener that keeps every outcome and fails on demand."""

    def __init__(
        self, timeline: list[str] | None = None, error: Exception | None = None
    ) -> None:
        self.outcomes: list[DeliveryOutcome] = []
        self.timeline = [] if timeline is None else timeline
        self.error = error

    @override
    def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.timeline.append("settled")
        self.outcomes.append(outcome)
        if self.error is not None:
            raise self.error


class AsyncRecordingListener(IAsyncDeliveryListener):
    """Async listener that keeps every outcome and fails on demand."""

    def __init__(
        self, timeline: list[str] | None = None, error: Exception | None = None
    ) -> None:
        self.outcomes: list[DeliveryOutcome] = []
        self.timeline = [] if timeline is None else timeline
        self.error = error

    @override
    async def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.timeline.append("settled")
        self.outcomes.append(outcome)
        if self.error is not None:
            raise self.error


class RecordingTransport(IEventTransport):
    """Transport that keeps the headers of every sent event."""

    def __init__(self) -> None:
        self.headers: list[dict[str, str]] = []

    @override
    def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        self.headers.append(headers)

    @override
    def flush(self) -> None:
        return


class AsyncRecordingTransport(IAsyncEventTransport):
    """Async transport that keeps the headers of every sent event."""

    def __init__(self) -> None:
        self.headers: list[dict[str, str]] = []

    @override
    async def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        self.headers.append(headers)

    @override
    async def flush(self) -> None:
        return


@Pod()
def transaction() -> AbstractTransaction:
    """Provide the transaction test double the publishing aspects require."""
    return Mock(spec=AbstractTransaction)


@Pod()
def async_transaction() -> AbstractAsyncTransaction:
    """Provide the async transaction test double the publishing aspects require."""
    return AsyncMock(spec=AbstractAsyncTransaction)


def publish(broker: InMemoryEventBroker, event: InvoiceIssued) -> None:
    InMemoryEventTransport(broker).send(
        event.event_name,
        TypeAdapter(InvoiceIssued).dump_json(event),
        {TENANT_HEADER: "acme"},
    )


def memory_config(monkeypatch: pytest.MonkeyPatch) -> InMemoryEventConfig:
    monkeypatch.setenv("SPAKKY_EVENT_MEMORY__RETRY__MAX_ATTEMPTS", "1")
    monkeypatch.setenv("SPAKKY_EVENT_MEMORY__RETRY__INITIAL_INTERVAL", "0")
    return InMemoryEventConfig()


def test_direct_bus_with_carrier_expect_carrier_headers_sent() -> None:
    """carrier가 있으면 발행하는 이벤트의 헤더에 carrier가 넣은 값이 실린다."""
    transport = RecordingTransport()
    bus = DirectEventBus(
        transport,
        W3CTracePropagator(),
        carrier=TenantCarrier(),
    )

    bus.send(InvoiceIssued(invoice="inv-1"))

    assert transport.headers[0][TENANT_HEADER] == "acme"


async def test_async_direct_bus_with_carrier_expect_carrier_headers_sent() -> None:
    """비동기 버스도 carrier가 넣은 값을 발행 헤더에 싣는다."""
    transport = AsyncRecordingTransport()
    bus = AsyncDirectEventBus(
        transport,
        W3CTracePropagator(),
        carrier=TenantCarrier(),
    )

    await bus.send(InvoiceIssued(invoice="inv-1"))

    assert transport.headers[0][TENANT_HEADER] == "acme"


def test_direct_bus_without_carrier_expect_no_carrier_header() -> None:
    """carrier를 주지 않으면 발행 헤더는 이전과 같다."""
    transport = RecordingTransport()

    DirectEventBus(transport, W3CTracePropagator()).send(InvoiceIssued(invoice="inv-1"))

    assert TENANT_HEADER not in transport.headers[0]


def test_sync_delivery_with_carrier_expect_scope_around_handlers_and_listener() -> None:
    """scope는 도착한 헤더로 열리고, 처리기와 listener가 끝난 뒤에 닫힌다."""
    carrier = TenantCarrier()
    listener = RecordingListener(carrier.timeline)
    delivery = SubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())
    delivery.add("post", lambda event: carrier.timeline.append("post"))
    delivery.add("notify", lambda event: carrier.timeline.append("notify"))

    outcome = delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(carrier=carrier, listener=listener),
        headers={TENANT_HEADER: "acme"},
    )

    assert isinstance(outcome, DeliveryCompleted)
    assert carrier.arrived == [{TENANT_HEADER: "acme"}]
    assert carrier.timeline == ["enter", "post", "notify", "settled", "exit"]
    assert listener.outcomes == [outcome]


def test_sync_delivery_without_headers_expect_scope_given_empty_headers() -> None:
    """헤더 없이 온 메시지의 scope는 빈 헤더를 받는다."""
    carrier = TenantCarrier()
    delivery = SubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())
    delivery.add("post", lambda event: None)

    delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(carrier=carrier),
    )

    assert carrier.arrived == [{}]


def test_sync_delivery_handler_failure_expect_scope_exited() -> None:
    """처리기가 실패해도 scope는 닫히고 전달은 재시도로 판정된다."""
    carrier = TenantCarrier()
    delivery = SubscriptionDelivery(
        InvoiceIssued, "ledger", RetryPolicy(max_attempts=2)
    )

    def post(event: InvoiceIssued) -> None:
        raise LedgerUnavailableError("ledger down")

    delivery.add("post", post)

    outcome = delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(carrier=carrier),
        headers={TENANT_HEADER: "acme"},
    )

    assert isinstance(outcome, DeliveryRetry)
    assert carrier.timeline == ["enter", "exit"]


def test_sync_delivery_auth_provider_outage_expect_scope_exited_and_no_notice() -> None:
    """판정 없이 끝난 전달은 scope를 닫고 listener에게 알리지 않는다."""
    carrier = TenantCarrier()
    listener = RecordingListener()
    delivery = SubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())

    def post(event: InvoiceIssued) -> None:
        raise AuthVerificationProviderUnavailableError()

    delivery.add("post", post)

    with pytest.raises(AuthVerificationProviderUnavailableError):
        delivery.deliver(
            InvoiceIssued(invoice="inv-1"),
            instruments=EventDeliveryInstruments(carrier=carrier, listener=listener),
        )

    assert carrier.timeline == ["enter", "exit"]
    assert listener.outcomes == []


@pytest.mark.parametrize(
    ("error", "max_attempts", "expected"),
    [
        (None, 1, DeliveryCompleted),
        (LedgerUnavailableError("ledger down"), 2, DeliveryRetry),
        (EventDeferredError(retry_after=1.0), 1, DeliveryDeferred),
        (LedgerUnavailableError("ledger down"), 1, DeliveryDeadLettered),
    ],
)
def test_sync_delivery_listener_expect_each_outcome_once(
    error: Exception | None, max_attempts: int, expected: type
) -> None:
    """listener는 시도 한 번마다 그 시도의 판정을 한 번 받는다."""
    listener = RecordingListener()
    delivery = SubscriptionDelivery(
        InvoiceIssued, "ledger", RetryPolicy(max_attempts=max_attempts)
    )

    def post(event: InvoiceIssued) -> None:
        if error is not None:
            raise error

    delivery.add("post", post)

    outcome = delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(listener=listener),
    )

    assert isinstance(outcome, expected)
    assert listener.outcomes == [outcome]


def test_sync_delivery_listener_failure_expect_error_leaves_deliver() -> None:
    """listener가 낸 예외는 deliver 밖으로 나가고 scope는 닫힌다."""
    carrier = TenantCarrier()
    listener = RecordingListener(error=LedgerUnavailableError("ledger down"))
    delivery = SubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())
    delivery.add("post", lambda event: None)

    with pytest.raises(LedgerUnavailableError):
        delivery.deliver(
            InvoiceIssued(invoice="inv-1"),
            instruments=EventDeliveryInstruments(carrier=carrier, listener=listener),
        )

    assert carrier.timeline == ["enter", "exit"]


def test_sync_delivery_expect_async_listener_not_called() -> None:
    """동기 전달은 비동기 listener를 부르지 않는다."""
    listener = AsyncRecordingListener()
    delivery = SubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())
    delivery.add("post", lambda event: None)

    outcome = delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(async_listener=listener),
    )

    assert isinstance(outcome, DeliveryCompleted)
    assert listener.outcomes == []


async def test_async_delivery_with_carrier_expect_scope_around_handlers_and_listener() -> (
    None
):
    """비동기 전달도 도착한 헤더로 scope를 열고 listener가 끝난 뒤에 닫는다."""
    carrier = TenantCarrier()
    listener = AsyncRecordingListener(carrier.timeline)
    delivery = AsyncSubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())

    async def post(event: InvoiceIssued) -> None:
        carrier.timeline.append("post")

    delivery.add("post", post)

    outcome = await delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(carrier=carrier, async_listener=listener),
        headers={TENANT_HEADER: "acme"},
    )

    assert isinstance(outcome, DeliveryCompleted)
    assert carrier.arrived == [{TENANT_HEADER: "acme"}]
    assert carrier.timeline == ["enter", "post", "settled", "exit"]
    assert listener.outcomes == [outcome]


@pytest.mark.parametrize(
    ("error", "max_attempts", "expected"),
    [
        (None, 1, DeliveryCompleted),
        (LedgerUnavailableError("ledger down"), 2, DeliveryRetry),
        (EventDeferredError(retry_after=1.0), 1, DeliveryDeferred),
        (LedgerUnavailableError("ledger down"), 1, DeliveryDeadLettered),
    ],
)
async def test_async_delivery_listener_expect_each_outcome_once(
    error: Exception | None, max_attempts: int, expected: type
) -> None:
    """비동기 listener도 시도 한 번마다 그 시도의 판정을 한 번 받는다."""
    carrier = TenantCarrier()
    listener = AsyncRecordingListener()
    delivery = AsyncSubscriptionDelivery(
        InvoiceIssued, "ledger", RetryPolicy(max_attempts=max_attempts)
    )

    async def post(event: InvoiceIssued) -> None:
        if error is not None:
            raise error

    delivery.add("post", post)

    outcome = await delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(carrier=carrier, async_listener=listener),
    )

    assert isinstance(outcome, expected)
    assert listener.outcomes == [outcome]
    assert carrier.timeline == ["enter", "exit"]


async def test_async_delivery_listener_failure_expect_error_leaves_deliver() -> None:
    """비동기 listener가 낸 예외도 deliver 밖으로 나간다."""
    listener = AsyncRecordingListener(error=LedgerUnavailableError("ledger down"))
    delivery = AsyncSubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())

    async def post(event: InvoiceIssued) -> None:
        return

    delivery.add("post", post)

    with pytest.raises(LedgerUnavailableError):
        await delivery.deliver(
            InvoiceIssued(invoice="inv-1"),
            instruments=EventDeliveryInstruments(async_listener=listener),
        )


async def test_async_delivery_expect_sync_listener_not_called() -> None:
    """비동기 전달은 동기 listener를 부르지 않는다."""
    listener = RecordingListener()
    delivery = AsyncSubscriptionDelivery(InvoiceIssued, "ledger", RetryPolicy())

    async def post(event: InvoiceIssued) -> None:
        return

    delivery.add("post", post)

    outcome = await delivery.deliver(
        InvoiceIssued(invoice="inv-1"),
        instruments=EventDeliveryInstruments(listener=listener),
    )

    assert isinstance(outcome, DeliveryCompleted)
    assert listener.outcomes == []


def test_in_memory_consumer_expect_scope_given_message_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """인메모리 소비자는 메시지에 실려 온 헤더를 scope에 넘긴다."""
    carrier = TenantCarrier()
    listener = RecordingListener()
    broker = InMemoryEventBroker()
    consumer = InMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(carrier=carrier, listener=listener),
    )
    consumer.register(InvoiceIssued, lambda event: None, subscriber="ledger")
    publish(broker, InvoiceIssued(invoice="inv-1"))

    assert consumer.drain() == 1

    assert carrier.arrived == [{TENANT_HEADER: "acme"}]
    assert [type(outcome) for outcome in listener.outcomes] == [DeliveryCompleted]


async def test_async_in_memory_consumer_expect_scope_given_message_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 인메모리 소비자도 메시지에 실려 온 헤더를 scope에 넘긴다."""
    carrier = TenantCarrier()
    listener = AsyncRecordingListener()
    broker = InMemoryEventBroker()
    consumer = AsyncInMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(carrier=carrier, async_listener=listener),
    )

    async def post(event: InvoiceIssued) -> None:
        return

    consumer.register(InvoiceIssued, post, subscriber="ledger")
    publish(broker, InvoiceIssued(invoice="inv-1"))

    assert await consumer.drain_async() == 1

    assert carrier.arrived == [{TENANT_HEADER: "acme"}]
    assert [type(outcome) for outcome in listener.outcomes] == [DeliveryCompleted]


def test_in_memory_consumer_listener_failure_expect_message_stays_queued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """listener가 실패하면 메시지는 큐에 남고, listener가 살아나면 다시 전달된다."""
    listener = RecordingListener(error=LedgerUnavailableError("ledger down"))
    broker = InMemoryEventBroker()
    consumer = InMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(listener=listener),
    )
    handled: list[str] = []
    consumer.register(
        InvoiceIssued, lambda event: handled.append(event.invoice), subscriber="ledger"
    )
    publish(broker, InvoiceIssued(invoice="inv-1"))

    with pytest.raises(LedgerUnavailableError):
        consumer.drain()

    assert len(broker.queued("InvoiceIssued", "ledger")) == 1
    assert broker.dead_letters("InvoiceIssued", "ledger") == []

    listener.error = None
    assert consumer.drain() == 1
    assert handled == ["inv-1", "inv-1"]
    assert broker.idle


async def test_async_in_memory_consumer_listener_failure_expect_message_stays_queued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 소비자도 listener가 실패하면 메시지를 큐에 남긴다."""
    listener = AsyncRecordingListener(error=LedgerUnavailableError("ledger down"))
    broker = InMemoryEventBroker()
    consumer = AsyncInMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(async_listener=listener),
    )
    handled: list[str] = []

    async def post(event: InvoiceIssued) -> None:
        handled.append(event.invoice)

    consumer.register(InvoiceIssued, post, subscriber="ledger")
    publish(broker, InvoiceIssued(invoice="inv-1"))

    with pytest.raises(LedgerUnavailableError):
        await consumer.drain_async()

    assert len(broker.queued("InvoiceIssued", "ledger")) == 1

    listener.error = None
    assert await consumer.drain_async() == 1
    assert handled == ["inv-1", "inv-1"]
    assert broker.idle


def test_in_memory_redrive_listener_failure_expect_dead_letters_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """다시 넣는 중에 listener가 실패하면 꺼낸 dead letter는 그대로 남는다."""
    listener = RecordingListener()
    broker = InMemoryEventBroker()
    consumer = InMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(listener=listener),
    )

    def post(event: InvoiceIssued) -> None:
        raise LedgerUnavailableError("ledger down")

    consumer.register(InvoiceIssued, post, subscriber="ledger")
    publish(broker, InvoiceIssued(invoice="inv-1"))
    publish(broker, InvoiceIssued(invoice="inv-2"))
    consumer.drain()
    listener.error = LedgerUnavailableError("listener down")

    with pytest.raises(LedgerUnavailableError):
        consumer.redrive(InvoiceIssued, subscriber="ledger")

    assert len(broker.dead_letters("InvoiceIssued", "ledger")) == 2


async def test_async_in_memory_redrive_listener_failure_expect_dead_letters_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 소비자도 다시 넣는 중에 listener가 실패하면 dead letter를 남긴다."""
    listener = AsyncRecordingListener()
    broker = InMemoryEventBroker()
    consumer = AsyncInMemoryEventConsumer(
        broker,
        memory_config(monkeypatch),
        instruments=EventDeliveryInstruments(async_listener=listener),
    )

    async def post(event: InvoiceIssued) -> None:
        raise LedgerUnavailableError("ledger down")

    consumer.register(InvoiceIssued, post, subscriber="ledger")
    publish(broker, InvoiceIssued(invoice="inv-1"))
    publish(broker, InvoiceIssued(invoice="inv-2"))
    await consumer.drain_async()
    listener.error = LedgerUnavailableError("listener down")

    with pytest.raises(LedgerUnavailableError):
        await consumer.redrive(InvoiceIssued, subscriber="ledger")

    assert len(broker.dead_letters("InvoiceIssued", "ledger")) == 2


def test_application_with_carrier_pod_expect_instruments_hold_it() -> None:
    """컨테이너에 등록한 carrier는 EventDeliveryInstruments Pod에 주입된다."""

    @Pod()
    class RegisteredCarrier(TenantCarrier): ...

    app = SpakkyApplication(ApplicationContext()).load_plugins(
        include={
            Plugin(name="spakky-event"),
            Plugin(name="spakky-data"),
            Plugin(name="spakky-tracing"),
        }
    )
    app.add(transaction).add(async_transaction).add(RegisteredCarrier)
    app.start()
    try:
        instruments = app.container.get(EventDeliveryInstruments)
        assert isinstance(instruments.carrier, RegisteredCarrier)
        assert instruments.telemetry is None
        assert instruments.listener is None
        assert instruments.async_listener is None
    finally:
        app.stop()
