"""A given-up event travels back through the handlers that caused it."""

import pytest
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.core.common.mutability import immutable
from spakky.core.pod.annotations.pod import Pod
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.core.pod.annotations.primary import Primary
from spakky.event.bus.transport_event_bus import AsyncDirectEventBus
from spakky.event.error import AbstractNonRetryableEventError
from spakky.event.event_publisher import IAsyncEventBus, IAsyncEventPublisher
from spakky.event.memory.broker import InMemoryEventBroker
from spakky.event.memory.main import initialize as initialize_memory
from spakky.event.stereotype.event_handler import EventHandler, on_event
from typing import override
from unittest.mock import AsyncMock, Mock

from spakky.saga.causation import CAUSES_HEADER, Causation
from spakky.saga.fault import Fault
from spakky.saga.main import initialize as initialize_saga
from spakky.saga.routing import on_fault


@immutable
class RegistrationRequested(AbstractIntegrationEvent):
    """A user asked to register a document."""

    document_id: str


@immutable
class QuotaReserved(AbstractIntegrationEvent):
    """Storage quota was reserved for a document."""

    document_id: str


@immutable
class UploadPromoted(AbstractIntegrationEvent):
    """An uploaded file was moved to permanent storage."""

    document_id: str


class BucketReadOnlyError(AbstractNonRetryableEventError):
    """The permanent bucket refuses writes."""

    message = "bucket is read-only"


@Pod()
def transaction() -> AbstractTransaction:
    """Transaction double required by the publishing aspects."""
    double = Mock(spec=AbstractTransaction)
    # Instance attribute: spec cannot see it, and the aspect reads it after commit.
    double.autocommit_enabled = True
    return double


@Pod()
def async_transaction() -> AbstractAsyncTransaction:
    """Async transaction double required by the publishing aspects."""
    double = AsyncMock(spec=AbstractAsyncTransaction)
    # Instance attribute: spec cannot see it, and the aspect reads it after commit.
    double.autocommit_enabled = True
    return double


def build_app(*pods: type[object]) -> SpakkyApplication:
    app = SpakkyApplication(ApplicationContext()).load_plugins(
        include={
            Plugin(name="spakky-event"),
            Plugin(name="spakky-data"),
            Plugin(name="spakky-tracing"),
        }
    )
    initialize_memory(app)
    initialize_saga(app)
    app.add(transaction).add(async_transaction)
    for pod in pods:
        app.add(pod)
    return app


@pytest.fixture(autouse=True)
def single_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let a subscriber give up on the first failure."""
    monkeypatch.setenv("SPAKKY_EVENT_MEMORY__RETRY__MAX_ATTEMPTS", "1")


async def test_given_up_event_expect_each_emitter_undoes_in_reverse_order() -> None:
    """마지막 처리기가 포기하면 Fault가 원인 이벤트를 낸 쪽으로 한 단계씩 올라간다."""
    seen: list[str] = []

    @EventHandler(subscriber="registration")
    class Registration:
        @on_fault(RegistrationRequested)
        async def reject(self, fault: Fault[RegistrationRequested]) -> None:
            seen.append(f"reject:{fault.event.document_id}:{fault.subscriber}")

    @EventHandler(subscriber="quota")
    class Quota:
        def __init__(self, publisher: IAsyncEventPublisher) -> None:
            self.publisher = publisher

        @on_event(RegistrationRequested)
        async def reserve(self, event: RegistrationRequested) -> None:
            seen.append(f"reserve:{event.document_id}")
            await self.publisher.publish(QuotaReserved(document_id=event.document_id))

        @on_fault(QuotaReserved)
        async def release(self, fault: Fault[QuotaReserved]) -> None:
            seen.append(
                f"release:{fault.event.document_id}:{fault.failures[0].exception_type}"
            )

    @EventHandler(subscriber="storage")
    class Storage:
        @on_event(QuotaReserved)
        async def promote(self, event: QuotaReserved) -> None:
            seen.append(f"promote:{event.document_id}")
            raise BucketReadOnlyError()

    app = build_app(Registration, Quota, Storage)
    app.start()
    try:
        broker = app.container.get(InMemoryEventBroker)
        await app.container.get(IAsyncEventPublisher).publish(
            RegistrationRequested(document_id="doc-7")
        )
        await broker.drain_async()
    finally:
        app.stop()

    assert seen == [
        "reserve:doc-7",
        "promote:doc-7",
        "release:doc-7:BucketReadOnlyError",
        "reject:doc-7:storage",
    ]
    assert [message.event_name for message in broker.published] == [
        "RegistrationRequested",
        "QuotaReserved",
        "QuotaReserved.fault",
        "RegistrationRequested.fault",
    ]
    reserved, quota_fault, request_fault = broker.published[1:]
    assert [
        cause.event_name for cause in Causation.decode(reserved.headers[CAUSES_HEADER])
    ] == ["RegistrationRequested"]
    assert quota_fault.headers[CAUSES_HEADER] == reserved.headers[CAUSES_HEADER]
    assert CAUSES_HEADER not in request_fault.headers
    assert len(broker.dead_letters("QuotaReserved", "storage")) == 1


async def test_fault_without_handler_expect_chain_stops_there() -> None:
    """Fault를 받는 처리기가 없는 이벤트에서 전파가 멈춘다."""
    seen: list[str] = []

    @EventHandler(subscriber="registration")
    class Registration:
        @on_fault(RegistrationRequested)
        async def reject(self, fault: Fault[RegistrationRequested]) -> None:
            seen.append("reject")

    @EventHandler(subscriber="quota")
    class Quota:
        def __init__(self, publisher: IAsyncEventPublisher) -> None:
            self.publisher = publisher

        @on_event(RegistrationRequested)
        async def reserve(self, event: RegistrationRequested) -> None:
            await self.publisher.publish(QuotaReserved(document_id=event.document_id))

    @EventHandler(subscriber="storage")
    class Storage:
        @on_event(QuotaReserved)
        async def promote(self, event: QuotaReserved) -> None:
            raise BucketReadOnlyError()

    app = build_app(Registration, Quota, Storage)
    app.start()
    try:
        broker = app.container.get(InMemoryEventBroker)
        await app.container.get(IAsyncEventPublisher).publish(
            RegistrationRequested(document_id="doc-7")
        )
        await broker.drain_async()
    finally:
        app.stop()

    assert seen == []
    assert [message.event_name for message in broker.published] == [
        "RegistrationRequested",
        "QuotaReserved",
        "QuotaReserved.fault",
    ]


async def test_event_emitted_while_undoing_expect_new_chain() -> None:
    """되돌리는 처리기가 낸 이벤트는 원인 목록 없이 새 흐름으로 나간다."""

    @EventHandler(subscriber="quota")
    class Quota:
        def __init__(self, publisher: IAsyncEventPublisher) -> None:
            self.publisher = publisher

        @on_event(RegistrationRequested)
        async def reserve(self, event: RegistrationRequested) -> None:
            await self.publisher.publish(QuotaReserved(document_id=event.document_id))

        @on_fault(QuotaReserved)
        async def release(self, fault: Fault[QuotaReserved]) -> None:
            await self.publisher.publish(
                UploadPromoted(document_id=fault.event.document_id)
            )

    @EventHandler(subscriber="storage")
    class Storage:
        @on_event(QuotaReserved)
        async def promote(self, event: QuotaReserved) -> None:
            raise BucketReadOnlyError()

    app = build_app(Quota, Storage)
    app.start()
    try:
        broker = app.container.get(InMemoryEventBroker)
        await app.container.get(IAsyncEventPublisher).publish(
            RegistrationRequested(document_id="doc-7")
        )
        await broker.drain_async()
    finally:
        app.stop()

    promoted = [m for m in broker.published if m.event_name == "UploadPromoted"]
    assert len(promoted) == 1
    assert CAUSES_HEADER not in promoted[0].headers


async def test_primary_bus_installed_expect_faults_skip_it() -> None:
    """`@Primary` 버스(outbox가 등록하는 방식)가 있어도 Fault는 브로커로 바로 나간다."""
    seen: list[str] = []
    stored: list[str] = []

    @Primary()
    @Pod()
    class StoringEventBus(IAsyncEventBus):
        """Stands in for an outbox bus: records the event, then sends it."""

        def __init__(self, direct: AsyncDirectEventBus) -> None:
            self.direct = direct

        @override
        async def send(self, event: AbstractIntegrationEvent) -> None:
            stored.append(event.event_name)
            await self.direct.send(event)

    @EventHandler(subscriber="quota")
    class Quota:
        def __init__(self, publisher: IAsyncEventPublisher) -> None:
            self.publisher = publisher

        @on_event(RegistrationRequested)
        async def reserve(self, event: RegistrationRequested) -> None:
            await self.publisher.publish(QuotaReserved(document_id=event.document_id))

        @on_fault(QuotaReserved)
        async def release(self, fault: Fault[QuotaReserved]) -> None:
            seen.append(f"release:{fault.event.document_id}")

    @EventHandler(subscriber="storage")
    class Storage:
        @on_event(QuotaReserved)
        async def promote(self, event: QuotaReserved) -> None:
            raise BucketReadOnlyError()

    app = build_app(StoringEventBus, Quota, Storage)
    app.start()
    try:
        broker = app.container.get(InMemoryEventBroker)
        await app.container.get(IAsyncEventPublisher).publish(
            RegistrationRequested(document_id="doc-7")
        )
        await broker.drain_async()
    finally:
        app.stop()

    assert seen == ["release:doc-7"]
    assert stored == ["RegistrationRequested", "QuotaReserved"]
    reserved = next(m for m in broker.published if m.event_name == "QuotaReserved")
    assert CAUSES_HEADER in reserved.headers
