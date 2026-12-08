"""storage나 transport provider가 없는 Outbox 애플리케이션의 시작 동작을 검증한다."""

from datetime import datetime
from typing import override
from uuid import UUID

import pytest
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.core.pod.annotations.pod import Pod
from spakky.event.event_publisher import IAsyncEventTransport, IEventTransport
from spakky.event.memory.broker import InMemoryEventBroker
from spakky.event.memory.transport import (
    AsyncInMemoryEventTransport,
    InMemoryEventTransport,
)

from spakky.outbox.bus.outbox_event_bus import AsyncOutboxEventBus, OutboxEventBus
from spakky.outbox.common.message import OutboxMessage
from spakky.outbox.error import OutboxProviderUnavailableError
from spakky.outbox.ports.storage import IAsyncOutboxStorage, IOutboxStorage

OUTBOX_AND_REQUIRED_PLUGINS = {
    Plugin(name="spakky-auth"),
    Plugin(name="spakky-data"),
    Plugin(name="spakky-domain"),
    Plugin(name="spakky-event"),
    Plugin(name="spakky-outbox"),
    Plugin(name="spakky-tracing"),
}


@Pod()
class EmptyOutboxStorage(IOutboxStorage):
    """메시지를 하나도 갖지 않는 동기 storage."""

    @override
    def save(self, message: OutboxMessage) -> None:
        return

    @override
    def fetch_pending(self, limit: int, max_retry: int) -> list[OutboxMessage]:
        return []

    @override
    def mark_published(self, message_id: UUID) -> None:
        return

    @override
    def increment_retry(self, message_id: UUID) -> None:
        return

    @override
    def mark_abandoned(self, message_id: UUID) -> None:
        return

    @override
    def release_claim(self, message: OutboxMessage) -> None:
        return

    @override
    def purge_published(self, older_than: datetime) -> int:
        return 0


@Pod()
class AsyncEmptyOutboxStorage(IAsyncOutboxStorage):
    """메시지를 하나도 갖지 않는 비동기 storage."""

    @override
    async def save(self, message: OutboxMessage) -> None:
        return

    @override
    async def fetch_pending(self, limit: int, max_retry: int) -> list[OutboxMessage]:
        return []

    @override
    async def mark_published(self, message_id: UUID) -> None:
        return

    @override
    async def increment_retry(self, message_id: UUID) -> None:
        return

    @override
    async def mark_abandoned(self, message_id: UUID) -> None:
        return

    @override
    async def release_claim(self, message: OutboxMessage) -> None:
        return

    @override
    async def purge_published(self, older_than: datetime) -> int:
        return 0


def outbox_application() -> SpakkyApplication:
    """Outbox와 그 필수 의존 플러그인만 올린, 아직 시작하지 않은 앱을 만든다."""
    return SpakkyApplication(ApplicationContext()).load_plugins(
        include=OUTBOX_AND_REQUIRED_PLUGINS
    )


def test_outbox_plugin_without_providers_expect_startup_error_naming_every_contract() -> (
    None
):
    """storage도 transport도 없으면 네 계약을 모두 담은 전용 오류로 시작이 실패한다."""
    app = outbox_application()

    with pytest.raises(OutboxProviderUnavailableError) as raised:
        app.start()

    assert raised.value.provider_types == (
        IOutboxStorage,
        IAsyncOutboxStorage,
        IEventTransport,
        IAsyncEventTransport,
    )


def test_outbox_plugin_with_transport_only_expect_startup_error_naming_storage_contracts() -> (
    None
):
    """transport만 있으면 빠진 두 storage 계약을 담아 시작이 실패한다."""
    app = (
        outbox_application()
        .add(InMemoryEventBroker)
        .add(InMemoryEventTransport)
        .add(AsyncInMemoryEventTransport)
    )

    with pytest.raises(OutboxProviderUnavailableError) as raised:
        app.start()

    assert raised.value.provider_types == (IOutboxStorage, IAsyncOutboxStorage)


def test_outbox_plugin_with_sync_providers_only_expect_startup_error_naming_async_contracts() -> (
    None
):
    """동기 storage와 transport만 있으면 빠진 비동기 계약만 담아 시작이 실패한다."""
    app = (
        outbox_application()
        .add(EmptyOutboxStorage)
        .add(InMemoryEventBroker)
        .add(InMemoryEventTransport)
    )

    with pytest.raises(OutboxProviderUnavailableError) as raised:
        app.start()

    assert raised.value.provider_types == (IAsyncOutboxStorage, IAsyncEventTransport)


def test_outbox_plugin_with_storage_only_expect_startup_error_naming_transport_contracts() -> (
    None
):
    """storage만 있으면 빠진 두 transport 계약을 담아 시작이 실패한다."""
    app = outbox_application().add(EmptyOutboxStorage).add(AsyncEmptyOutboxStorage)

    with pytest.raises(OutboxProviderUnavailableError) as raised:
        app.start()

    assert raised.value.provider_types == (IEventTransport, IAsyncEventTransport)


def test_outbox_plugin_with_storage_and_transport_expect_start() -> None:
    """storage와 transport 구현이 모두 있으면 Outbox bus를 갖춘 앱이 시작한다."""
    app = (
        outbox_application()
        .add(EmptyOutboxStorage)
        .add(AsyncEmptyOutboxStorage)
        .add(InMemoryEventBroker)
        .add(InMemoryEventTransport)
        .add(AsyncInMemoryEventTransport)
    )

    app.start()
    try:
        assert isinstance(app.container.get(OutboxEventBus), OutboxEventBus)
        assert isinstance(app.container.get(AsyncOutboxEventBus), AsyncOutboxEventBus)
    finally:
        app.stop()
