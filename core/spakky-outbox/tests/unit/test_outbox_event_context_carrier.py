"""Tests for the context carrier headers OutboxEventBus and AsyncOutboxEventBus store."""

from contextlib import AbstractContextManager, nullcontext
from typing import override

import pytest
from spakky.core.common.mutability import immutable
from spakky.data.persistency.transaction_synchronization import (
    TransactionSynchronization,
)
from spakky.domain.models.event import AbstractEvent, AbstractIntegrationEvent
from spakky.tracing import W3CTracePropagator

from spakky.event.delivery import (
    DeliveryHeaders,
    IEventContextCarrier,
)
from spakky.outbox.bus.outbox_event_bus import AsyncOutboxEventBus, OutboxEventBus
from spakky.outbox.common.message import OutboxMessage
from spakky.outbox.relay.wakeup import OutboxRelayWakeup

TENANT_HEADER = "x-tenant"


@immutable
class OrderConfirmed(AbstractIntegrationEvent):
    order_id: str


class TenantCarrier(IEventContextCarrier):
    """Carrier that stamps a tenant header on every outgoing event."""

    @override
    def inject(self, headers: dict[str, str]) -> None:
        headers[TENANT_HEADER] = "acme"

    @override
    def scope(
        self, event: AbstractEvent, headers: DeliveryHeaders
    ) -> AbstractContextManager[None]:
        return nullcontext()


class SavingStorage:
    """Outbox storage double that only supports `save`."""

    def __init__(self) -> None:
        self.saved: list[OutboxMessage] = []

    def save(self, message: OutboxMessage) -> None:
        self.saved.append(message)


class AsyncSavingStorage:
    """Async outbox storage double that only supports `save`."""

    def __init__(self) -> None:
        self.saved: list[OutboxMessage] = []

    async def save(self, message: OutboxMessage) -> None:
        self.saved.append(message)


def test_send_with_carrier_expect_carrier_headers_stored() -> None:
    """carrier가 넣은 헤더가 outbox 메시지에 저장되는지 검증한다."""
    storage = SavingStorage()
    bus = OutboxEventBus(
        storage,  # type: ignore[arg-type] - 테스트 더블은 send가 부르는 save만 구현한다
        W3CTracePropagator(),
        TransactionSynchronization(),
        OutboxRelayWakeup(),
        carrier=TenantCarrier(),
    )

    bus.send(OrderConfirmed(order_id="ORD-1"))

    assert storage.saved[0].headers[TENANT_HEADER] == "acme"


@pytest.mark.asyncio
async def test_async_send_with_carrier_expect_carrier_headers_stored() -> None:
    """비동기 버스도 carrier가 넣은 헤더를 outbox 메시지에 저장하는지 검증한다."""
    storage = AsyncSavingStorage()
    bus = AsyncOutboxEventBus(
        storage,  # type: ignore[arg-type] - 테스트 더블은 send가 부르는 save만 구현한다
        W3CTracePropagator(),
        TransactionSynchronization(),
        OutboxRelayWakeup(),
        carrier=TenantCarrier(),
    )

    await bus.send(OrderConfirmed(order_id="ORD-2"))

    assert storage.saved[0].headers[TENANT_HEADER] == "acme"


def test_send_without_carrier_expect_no_carrier_header() -> None:
    """carrier가 없으면 저장되는 헤더가 이전과 같은지 검증한다."""
    storage = SavingStorage()
    bus = OutboxEventBus(
        storage,  # type: ignore[arg-type] - 테스트 더블은 send가 부르는 save만 구현한다
        W3CTracePropagator(),
        TransactionSynchronization(),
        OutboxRelayWakeup(),
    )

    bus.send(OrderConfirmed(order_id="ORD-3"))

    assert TENANT_HEADER not in storage.saved[0].headers
