"""Tests for EventHandlerRegistrationPostProcessor."""

from typing import overload
from collections.abc import Callable

from spakky.core.common.mutability import immutable
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.container import IContainer
from spakky.domain.models.event import (
    AbstractDomainEvent,
    AbstractEvent,
    AbstractIntegrationEvent,
)

from spakky.event.event_consumer import IAsyncDomainEventConsumer, IDomainEventConsumer
from spakky.plugins.mediator.post_processor import EventHandlerRegistrationPostProcessor
from spakky.event.stereotype.event_handler import EventHandler, on_event


@immutable
class SampleDomainEvent(AbstractDomainEvent):
    """Test domain event."""

    message: str


@immutable
class AnotherDomainEvent(AbstractDomainEvent):
    """Another test domain event."""

    value: int


@immutable
class NonDomainEvent(AbstractIntegrationEvent):
    """Non-domain event (integration event)."""

    data: str


class InMemorySyncConsumer(IDomainEventConsumer):
    """In-memory synchronous consumer for testing."""

    def __init__(self) -> None:
        self.registrations: list[tuple[type[AbstractEvent], object]] = []
        self.handler_names: list[str | None] = []

    def register(
        self,
        event: type[AbstractEvent],
        handler: object,
        *,
        handler_name: str | None = None,
    ) -> None:
        self.registrations.append((event, handler))
        self.handler_names.append(handler_name)


class InMemoryAsyncConsumer(IAsyncDomainEventConsumer):
    """In-memory asynchronous consumer for testing."""

    def __init__(self) -> None:
        self.registrations: list[tuple[type[AbstractEvent], object]] = []
        self.handler_names: list[str | None] = []

    def register(
        self,
        event: type[AbstractEvent],
        handler: object,
        *,
        handler_name: str | None = None,
    ) -> None:
        self.registrations.append((event, handler))
        self.handler_names.append(handler_name)


class InMemoryContainer(IContainer):
    """Mock container for testing."""

    def __init__(
        self,
        sync_consumer: IDomainEventConsumer,
        async_consumer: IAsyncDomainEventConsumer,
    ) -> None:
        self._sync_consumer = sync_consumer
        self._async_consumer = async_consumer

    @property
    def pods(self) -> dict[str, Pod]:
        """Not implemented for testing."""
        return {}

    def add(self, obj: object) -> None:
        """Not implemented for testing."""
        pass

    @overload
    def get[T: object](self, type_: type[T]) -> T: ...

    @overload
    def get[T: object](self, type_: type[T], name: str) -> T: ...

    def get[T: object](
        self,
        type_: type[T],
        name: str | None = None,
    ) -> T:
        """Get consumer based on type."""
        if type_ is IDomainEventConsumer:
            return self._sync_consumer  # type: ignore[return-value] - fake container returns requested interface
        if type_ is IAsyncDomainEventConsumer:
            return self._async_consumer  # type: ignore[return-value] - fake container returns requested interface
        raise ValueError(f"Unexpected type: {type_}")

    def get_or_none[T: object](
        self,
        type_: type[T],
        name: str | None = None,
    ) -> T | None:
        """Not implemented for testing."""
        return None

    def contains(self, type_: type, name: str | None = None) -> bool:
        """Not implemented for testing."""
        return False

    def find(self, selector: Callable[[Pod], bool]) -> set[object]:
        """Not implemented for testing."""
        return set()

    def register(
        self, pod_type: type[object], pod: object, name: str | None = None
    ) -> None:
        """Not implemented for testing."""
        pass


@EventHandler()
class SyncTestEventHandler:
    """Test sync event handler."""

    @on_event(SampleDomainEvent)
    def handle_test(self, event: SampleDomainEvent) -> None:
        """Handle test domain event."""
        ...

    def non_decorated(self, event: SampleDomainEvent) -> None:
        """Non-decorated method (should be ignored)."""
        ...


@EventHandler()
class AsyncTestEventHandler:
    """Test async event handler."""

    @on_event(SampleDomainEvent)
    async def handle_test(self, event: SampleDomainEvent) -> None:
        """Handle test domain event asynchronously."""
        ...


@EventHandler()
class MultiEventHandler:
    """Event handler with multiple event handlers."""

    @on_event(SampleDomainEvent)
    async def handle_test(self, event: SampleDomainEvent) -> None:
        """Handle test domain event."""
        ...

    @on_event(AnotherDomainEvent)
    async def handle_another(self, event: AnotherDomainEvent) -> None:
        """Handle another domain event."""
        ...

    async def regular_method(self) -> None:
        """Regular method without @on_event decorator (should be ignored)."""
        ...


@EventHandler()
class NonDomainEventHandler:
    """Event handler with non-domain event (should be ignored)."""

    @on_event(NonDomainEvent)
    async def handle_non_domain(self, event: NonDomainEvent) -> None:
        """Handle non-domain event (should be ignored by PostProcessor)."""
        ...


def test_post_processor_registers_sync_handler_methods() -> None:
    """sync 핸들러 메서드가 sync consumer에 등록됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    handler_instance = SyncTestEventHandler()
    post_processor.post_process(handler_instance)

    assert len(sync_consumer.registrations) == 1
    assert sync_consumer.registrations[0][0] is SampleDomainEvent
    assert len(async_consumer.registrations) == 0


def test_post_processor_ignore_non_decorated_methods() -> None:
    """@on_event 데코레이터가 없는 메서드는 무시됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    handler_instance = SyncTestEventHandler()
    post_processor.post_process(handler_instance)

    # Only one decorated method should be registered
    assert len(sync_consumer.registrations) == 1
    assert sync_consumer.registrations[0][0] is SampleDomainEvent


def test_post_processor_registers_async_handler_methods() -> None:
    """async 핸들러 메서드가 async consumer에 등록됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    handler_instance = AsyncTestEventHandler()
    post_processor.post_process(handler_instance)

    assert len(async_consumer.registrations) == 1
    assert async_consumer.registrations[0][0] is SampleDomainEvent
    assert len(sync_consumer.registrations) == 0


def test_post_processor_registers_multiple_event_handlers() -> None:
    """여러 이벤트 핸들러가 있는 클래스에서 모든 핸들러가 등록됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    handler_instance = MultiEventHandler()
    post_processor.post_process(handler_instance)

    assert len(async_consumer.registrations) == 2
    event_types = {reg[0] for reg in async_consumer.registrations}
    assert SampleDomainEvent in event_types
    assert AnotherDomainEvent in event_types


def test_post_processor_ignores_non_event_handler_objects() -> None:
    """@EventHandler가 아닌 객체는 무시됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    class NotAnEventHandler:
        def some_method(self) -> None: ...

    obj = NotAnEventHandler()
    post_processor.post_process(obj)

    assert len(sync_consumer.registrations) == 0
    assert len(async_consumer.registrations) == 0


def test_post_processor_ignores_non_domain_event_handlers() -> None:
    """DomainEvent가 아닌 이벤트를 처리하는 핸들러는 무시됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)

    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    handler_instance = NonDomainEventHandler()
    post_processor.post_process(handler_instance)

    assert len(sync_consumer.registrations) == 0
    assert len(async_consumer.registrations) == 0


def test_post_processor_expect_declared_handler_names_passed_to_consumers() -> None:
    """선언된 처리기 이름(<클래스>.<메서드>)이 sync·async consumer에 함께 전달됨을 검증한다."""
    sync_consumer = InMemorySyncConsumer()
    async_consumer = InMemoryAsyncConsumer()
    container = InMemoryContainer(sync_consumer, async_consumer)
    post_processor = EventHandlerRegistrationPostProcessor()
    post_processor.set_container(container)

    post_processor.post_process(SyncTestEventHandler())
    post_processor.post_process(MultiEventHandler())

    assert sync_consumer.handler_names == ["SyncTestEventHandler.handle_test"]
    assert sorted(name for name in async_consumer.handler_names if name) == [
        "MultiEventHandler.handle_another",
        "MultiEventHandler.handle_test",
    ]
