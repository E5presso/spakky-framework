"""Domain event handlers run as identified deliveries, so `@Idempotent()` applies."""

from datetime import datetime

from spakky.core.application.application_context import ApplicationContext
from spakky.core.common.mutability import immutable
from spakky.core.pod.annotations.pod import Pod
from spakky.data.aspects.transactional import (
    AsyncTransactionalAspect,
    Transactional,
    TransactionalAspect,
)
from spakky.data.persistency.aggregate_collector import AggregateCollector
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)
from spakky.data.persistency.transaction_synchronization import (
    TransactionSynchronization,
)
from spakky.domain.models.event import AbstractDomainEvent
from spakky.event.aspects.idempotent import AsyncIdempotentAspect, IdempotentAspect
from spakky.event.delivery import EventDeliveryContext
from spakky.event.event_dispatcher import IAsyncEventDispatcher, IEventDispatcher
from spakky.event.idempotency import (
    IAsyncProcessedEventStore,
    Idempotent,
    IProcessedEventStore,
    ProcessedEventKey,
)
from spakky.event.stereotype.event_handler import EventHandler, on_event

from spakky.plugins.mediator.mediator import AsyncEventMediator, EventMediator
from spakky.plugins.mediator.post_processor import EventHandlerRegistrationPostProcessor


@immutable
class OrderPlaced(AbstractDomainEvent):
    """An order was placed."""

    order: str


@Pod()
class NoopTransaction(AbstractTransaction):
    def initialize(self) -> None: ...

    def dispose(self) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


@Pod()
class AsyncNoopTransaction(AbstractAsyncTransaction):
    async def initialize(self) -> None: ...

    async def dispose(self) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


@Pod()
class MemoryStore(IProcessedEventStore):
    def __init__(self) -> None:
        self.keys: set[ProcessedEventKey] = set()

    def exists(self, key: ProcessedEventKey) -> bool:
        return key in self.keys

    def record(self, key: ProcessedEventKey) -> None:
        self.keys.add(key)

    def purge(self, older_than: datetime) -> int:
        return 0


@Pod()
class AsyncMemoryStore(IAsyncProcessedEventStore):
    def __init__(self) -> None:
        self.keys: set[ProcessedEventKey] = set()

    async def exists(self, key: ProcessedEventKey) -> bool:
        return key in self.keys

    async def record(self, key: ProcessedEventKey) -> None:
        self.keys.add(key)

    async def purge(self, older_than: datetime) -> int:
        return 0


def started_context(*pods: type) -> ApplicationContext:
    """Start a context holding both mediators, the registrar and `pods`."""
    context = ApplicationContext()
    for pod in (
        AggregateCollector,
        TransactionSynchronization,
        EventMediator,
        AsyncEventMediator,
        EventHandlerRegistrationPostProcessor,
        *pods,
    ):
        context.add(pod)
    context.start()
    return context


def test_sync_domain_handler_expect_delivery_context_named_after_handler() -> None:
    """동기 도메인 처리기는 구독자·처리기 이름·event id가 채워진 전달 안에서 실행된다."""
    seen: list[EventDeliveryContext] = []

    @EventHandler(subscriber="billing")
    class Billing:
        @on_event(OrderPlaced)
        def charge(self, event: OrderPlaced) -> None:
            seen.append(EventDeliveryContext.current())

    context = started_context(Billing)
    event = OrderPlaced(order="order-1")
    try:
        context.get(IEventDispatcher).dispatch(event)
    finally:
        context.stop()

    assert seen == [
        EventDeliveryContext(
            subscriber="billing",
            handler=f"{Billing.__qualname__}.charge",
            event_id=event.event_id,
            attempt=1,
        )
    ]
    assert EventDeliveryContext.current_or_none() is None


async def test_async_domain_handler_expect_delivery_context_named_after_handler() -> (
    None
):
    """비동기 도메인 처리기는 명시한 처리기 이름과 빈 구독자 키로 전달 안에서 실행된다."""
    seen: list[EventDeliveryContext] = []

    @EventHandler()
    class Billing:
        @on_event(OrderPlaced, name="billing.charge")
        async def charge(self, event: OrderPlaced) -> None:
            seen.append(EventDeliveryContext.current())

    context = started_context(Billing)
    event = OrderPlaced(order="order-1")
    try:
        await context.get(IAsyncEventDispatcher).dispatch(event)
    finally:
        context.stop()

    assert seen == [
        EventDeliveryContext(
            subscriber="",
            handler="billing.charge",
            event_id=event.event_id,
            attempt=1,
        )
    ]
    assert EventDeliveryContext.current_or_none() is None


def test_sync_domain_handler_failure_expect_delivery_context_restored() -> None:
    """처리기가 실패해도 진행 중이던 전달 표시는 호출 전 상태로 돌아간다."""

    @EventHandler()
    class Billing:
        @on_event(OrderPlaced)
        def charge(self, event: OrderPlaced) -> None:
            raise RuntimeError("boom")

    context = started_context(Billing)
    try:
        context.get(IEventDispatcher).dispatch(OrderPlaced(order="order-1"))
    finally:
        context.stop()

    assert EventDeliveryContext.current_or_none() is None


def test_sync_idempotent_domain_handler_expect_same_event_processed_once() -> None:
    """같은 도메인 이벤트를 두 번 보내면 @Idempotent 처리기 본문은 한 번만 실행된다."""
    charged: list[str] = []

    @EventHandler()
    class Billing:
        @on_event(OrderPlaced)
        @Transactional()
        @Idempotent()
        def charge(self, event: OrderPlaced) -> None:
            charged.append(event.order)

    context = started_context(
        NoopTransaction, MemoryStore, TransactionalAspect, IdempotentAspect, Billing
    )
    first = OrderPlaced(order="order-1")
    second = OrderPlaced(order="order-2")
    try:
        dispatcher = context.get(IEventDispatcher)
        dispatcher.dispatch(first)
        dispatcher.dispatch(first)
        dispatcher.dispatch(second)
    finally:
        context.stop()

    assert charged == ["order-1", "order-2"]


async def test_async_idempotent_domain_handler_expect_same_event_processed_once() -> (
    None
):
    """비동기 @Idempotent 도메인 처리기도 같은 이벤트의 본문을 한 번만 실행한다."""
    charged: list[str] = []

    @EventHandler()
    class Billing:
        @on_event(OrderPlaced)
        @Transactional()
        @Idempotent()
        async def charge(self, event: OrderPlaced) -> None:
            charged.append(event.order)

    context = started_context(
        AsyncNoopTransaction,
        AsyncMemoryStore,
        AsyncTransactionalAspect,
        AsyncIdempotentAspect,
        Billing,
    )
    first = OrderPlaced(order="order-1")
    try:
        dispatcher = context.get(IAsyncEventDispatcher)
        await dispatcher.dispatch(first)
        await dispatcher.dispatch(first)
    finally:
        context.stop()

    assert charged == ["order-1"]


def test_idempotent_domain_handlers_expect_each_handler_keyed_separately() -> None:
    """한 이벤트를 받는 두 처리기는 서로의 처리 기록에 막히지 않고 각자 한 번씩 실행된다."""
    calls: list[str] = []

    @EventHandler()
    class Billing:
        @on_event(OrderPlaced)
        @Transactional()
        @Idempotent()
        def charge(self, event: OrderPlaced) -> None:
            calls.append("charge")

        @on_event(OrderPlaced)
        @Transactional()
        @Idempotent()
        def notify(self, event: OrderPlaced) -> None:
            calls.append("notify")

    context = started_context(
        NoopTransaction, MemoryStore, TransactionalAspect, IdempotentAspect, Billing
    )
    event = OrderPlaced(order="order-1")
    try:
        dispatcher = context.get(IEventDispatcher)
        dispatcher.dispatch(event)
        dispatcher.dispatch(event)
    finally:
        context.stop()

    assert sorted(calls) == ["charge", "notify"]
