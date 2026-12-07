"""The delivery listeners publish faults and pass handled faults on."""

import pytest
from spakky.core.pod.interfaces.container import IContainer
from spakky.event.delivery import (
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryDeferred,
    DeliveryRetry,
    DeliveryState,
)

from unittest.mock import Mock

from spakky.saga.causation import Causation, Cause
from spakky.saga.error import FaultDispatcherUnavailableError
from spakky.saga.fault import Fault
from spakky.saga.known_events import KnownEvents
from spakky.saga.listener import AsyncFaultDeliveryListener, FaultDeliveryListener
from tests.unit.events import (
    AsyncRecordingEventBus,
    AsyncRecordingEventDispatcher,
    DocumentSubmitted,
    QuotaReserved,
    RecordingEventBus,
    RecordingEventDispatcher,
    UploadPromoted,
    dead_letter,
)

RESERVED = QuotaReserved(reservation_id="reservation-7")
SUBMITTED = DocumentSubmitted(document_id="document-3")
PROMOTED = UploadPromoted(blob_key="documents/3")
GAVE_UP = DeliveryDeadLettered(dead_letter=dead_letter())


def known(*event_types: type) -> KnownEvents:
    events = KnownEvents()
    for event_type in event_types:
        events.add(event_type)
    return events


def container_with(dispatcher: object | None) -> IContainer:
    """Return a container whose only lookup answers with `dispatcher`."""
    container = Mock(spec=IContainer)
    container.get_or_none.return_value = dispatcher
    return container


def sync_listener(
    events: KnownEvents,
    bus: RecordingEventBus,
    dispatcher: RecordingEventDispatcher | None,
) -> FaultDeliveryListener:
    listener = FaultDeliveryListener(events, bus)
    listener.set_container(container_with(dispatcher))
    return listener


def async_listener(
    events: KnownEvents,
    bus: AsyncRecordingEventBus,
    dispatcher: AsyncRecordingEventDispatcher | None,
) -> AsyncFaultDeliveryListener:
    listener = AsyncFaultDeliveryListener(events, bus)
    listener.set_container(container_with(dispatcher))
    return listener


def test_listener_integration_event_dead_lettered_expect_fault_sent_with_causes() -> (
    None
):
    """구독자가 통합 이벤트를 포기하면 그 Fault를 브로커로 보내고, 원래 이벤트의 원인을 싣는다."""
    bus = RecordingEventBus()
    listener = sync_listener(known(), bus, RecordingEventDispatcher())
    causes = (Cause.of(SUBMITTED),)

    with Causation(ancestors=causes, emitting=(Cause.of(RESERVED), *causes)).active():
        listener.settled(RESERVED, GAVE_UP)

    assert bus.sent == [(Fault.of(RESERVED, dead_letter()), causes)]


def test_listener_domain_event_dead_lettered_expect_fault_dispatched_in_process() -> (
    None
):
    """도메인 이벤트 핸들러가 실패하면 그 Fault를 프로세스 안에서 전달한다."""
    bus = RecordingEventBus()
    dispatcher = RecordingEventDispatcher()
    listener = sync_listener(known(), bus, dispatcher)

    listener.settled(SUBMITTED, GAVE_UP)

    assert bus.sent == []
    assert dispatcher.dispatched == [(Fault.of(SUBMITTED, dead_letter()), ())]


def test_listener_domain_fault_without_dispatcher_expect_unavailable_error() -> None:
    """도메인 이벤트의 Fault를 전달할 dispatcher가 없으면 오류로 알린다."""
    listener = FaultDeliveryListener(known(), RecordingEventBus())

    with pytest.raises(FaultDispatcherUnavailableError) as raised:
        listener.settled(SUBMITTED, GAVE_UP)

    assert raised.value.event_type is DocumentSubmitted


def test_listener_fault_dead_lettered_expect_nothing_published() -> None:
    """되돌리는 핸들러까지 실패하면 dead letter로만 남고 Fault를 더 만들지 않는다."""
    bus = RecordingEventBus()
    dispatcher = RecordingEventDispatcher()
    listener = sync_listener(known(), bus, dispatcher)

    listener.settled(Fault.of(RESERVED, dead_letter()), GAVE_UP)

    assert bus.sent == []
    assert dispatcher.dispatched == []


def test_listener_fault_completed_expect_fault_of_cause_published() -> None:
    """Fault 처리가 끝나면 그 이벤트의 원인이던 이벤트의 Fault를 이어서 낸다."""
    bus = RecordingEventBus()
    dispatcher = RecordingEventDispatcher()
    listener = sync_listener(known(QuotaReserved, DocumentSubmitted), bus, dispatcher)
    fault = Fault.of(PROMOTED, dead_letter())
    causes = (Cause.of(RESERVED), Cause.of(SUBMITTED))

    with Causation(ancestors=causes).active():
        listener.settled(fault, DeliveryCompleted())

    assert bus.sent == [(fault.passed_to(RESERVED), (Cause.of(SUBMITTED),))]
    assert dispatcher.dispatched == []


def test_listener_fault_completed_with_domain_cause_expect_dispatch() -> None:
    """원인이 도메인 이벤트면 그 Fault는 프로세스 안에서 전달한다."""
    bus = RecordingEventBus()
    dispatcher = RecordingEventDispatcher()
    listener = sync_listener(known(DocumentSubmitted), bus, dispatcher)
    fault = Fault.of(RESERVED, dead_letter())

    with Causation(ancestors=(Cause.of(SUBMITTED),)).active():
        listener.settled(fault, DeliveryCompleted())

    assert dispatcher.dispatched == [(fault.passed_to(SUBMITTED), ())]


def test_listener_fault_completed_without_causes_expect_chain_ends() -> None:
    """원인이 없는 이벤트의 Fault는 거기서 끝난다."""
    bus = RecordingEventBus()
    listener = sync_listener(known(), bus, RecordingEventDispatcher())

    listener.settled(Fault.of(RESERVED, dead_letter()), DeliveryCompleted())

    assert bus.sent == []


def test_listener_fault_completed_with_unknown_cause_expect_chain_ends() -> None:
    """원인 이벤트를 이 애플리케이션이 받지 않으면 더 올리지 않는다."""
    bus = RecordingEventBus()
    listener = sync_listener(known(), bus, RecordingEventDispatcher())

    with Causation(ancestors=(Cause.of(RESERVED),)).active():
        listener.settled(Fault.of(PROMOTED, dead_letter()), DeliveryCompleted())

    assert bus.sent == []


def test_listener_event_completed_expect_nothing_published() -> None:
    """정상으로 끝난 이벤트에는 아무것도 내지 않는다."""
    bus = RecordingEventBus()
    listener = sync_listener(known(), bus, RecordingEventDispatcher())

    listener.settled(RESERVED, DeliveryCompleted())

    assert bus.sent == []


@pytest.mark.parametrize(
    "outcome",
    [
        DeliveryRetry(state=DeliveryState(attempt=2), delay=1.0, failures=()),
        DeliveryDeferred(state=DeliveryState(), retry_after=5.0),
    ],
)
def test_listener_attempt_not_final_expect_nothing_published(
    outcome: DeliveryRetry | DeliveryDeferred,
) -> None:
    """재시도나 대기로 끝난 시도는 아직 포기가 아니므로 Fault를 내지 않는다."""
    bus = RecordingEventBus()
    listener = sync_listener(known(), bus, RecordingEventDispatcher())

    listener.settled(RESERVED, outcome)

    assert bus.sent == []


async def test_async_listener_integration_event_dead_lettered_expect_fault_sent() -> (
    None
):
    """async 구독자가 통합 이벤트를 포기하면 그 Fault를 브로커로 보내고 원인을 싣는다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())
    causes = (Cause.of(SUBMITTED),)

    with Causation(ancestors=causes, emitting=(Cause.of(RESERVED), *causes)).active():
        await listener.settled(RESERVED, GAVE_UP)

    assert bus.sent == [(Fault.of(RESERVED, dead_letter()), causes)]


async def test_async_listener_domain_event_dead_lettered_expect_fault_dispatched() -> (
    None
):
    """async 도메인 이벤트 핸들러가 실패하면 그 Fault를 프로세스 안에서 전달한다."""
    bus = AsyncRecordingEventBus()
    dispatcher = AsyncRecordingEventDispatcher()
    listener = async_listener(known(), bus, dispatcher)

    await listener.settled(SUBMITTED, GAVE_UP)

    assert bus.sent == []
    assert dispatcher.dispatched == [(Fault.of(SUBMITTED, dead_letter()), ())]


async def test_async_listener_domain_fault_without_dispatcher_expect_error() -> None:
    """async 쪽도 dispatcher가 없으면 오류로 알린다."""
    listener = AsyncFaultDeliveryListener(known(), AsyncRecordingEventBus())

    with pytest.raises(FaultDispatcherUnavailableError):
        await listener.settled(SUBMITTED, GAVE_UP)


async def test_async_listener_fault_dead_lettered_expect_nothing_published() -> None:
    """async 쪽도 Fault의 Fault는 만들지 않는다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())

    await listener.settled(Fault.of(RESERVED, dead_letter()), GAVE_UP)

    assert bus.sent == []


async def test_async_listener_fault_completed_expect_fault_of_cause_published() -> None:
    """async 쪽도 Fault 처리가 끝나면 원인 이벤트의 Fault를 이어서 낸다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(
        known(QuotaReserved, DocumentSubmitted), bus, AsyncRecordingEventDispatcher()
    )
    fault = Fault.of(PROMOTED, dead_letter())
    causes = (Cause.of(RESERVED), Cause.of(SUBMITTED))

    with Causation(ancestors=causes).active():
        await listener.settled(fault, DeliveryCompleted())

    assert bus.sent == [(fault.passed_to(RESERVED), (Cause.of(SUBMITTED),))]


async def test_async_listener_fault_completed_with_domain_cause_expect_dispatch() -> (
    None
):
    """async 쪽도 원인이 도메인 이벤트면 프로세스 안에서 전달한다."""
    dispatcher = AsyncRecordingEventDispatcher()
    listener = async_listener(
        known(DocumentSubmitted), AsyncRecordingEventBus(), dispatcher
    )
    fault = Fault.of(RESERVED, dead_letter())

    with Causation(ancestors=(Cause.of(SUBMITTED),)).active():
        await listener.settled(fault, DeliveryCompleted())

    assert dispatcher.dispatched == [(fault.passed_to(SUBMITTED), ())]


async def test_async_listener_fault_completed_without_causes_expect_chain_ends() -> (
    None
):
    """async 쪽도 원인이 없으면 거기서 끝난다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())

    await listener.settled(Fault.of(RESERVED, dead_letter()), DeliveryCompleted())

    assert bus.sent == []


async def test_async_listener_fault_completed_with_unknown_cause_expect_ends() -> None:
    """async 쪽도 원인 이벤트를 받지 않는 애플리케이션에서는 더 올리지 않는다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())

    with Causation(ancestors=(Cause.of(RESERVED),)).active():
        await listener.settled(Fault.of(PROMOTED, dead_letter()), DeliveryCompleted())

    assert bus.sent == []


async def test_async_listener_event_completed_expect_nothing_published() -> None:
    """async 쪽도 정상으로 끝난 이벤트에는 아무것도 내지 않는다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())

    await listener.settled(RESERVED, DeliveryCompleted())

    assert bus.sent == []


async def test_async_listener_attempt_not_final_expect_nothing_published() -> None:
    """async 쪽도 재시도로 끝난 시도에는 Fault를 내지 않는다."""
    bus = AsyncRecordingEventBus()
    listener = async_listener(known(), bus, AsyncRecordingEventDispatcher())

    await listener.settled(
        RESERVED, DeliveryRetry(state=DeliveryState(attempt=2), delay=1.0, failures=())
    )

    assert bus.sent == []


def test_listener_domain_fault_without_dispatcher_pod_expect_unavailable_error() -> (
    None
):
    """컨테이너에 sync dispatcher Pod가 없으면 오류로 알린다."""
    listener = sync_listener(known(), RecordingEventBus(), None)

    with pytest.raises(FaultDispatcherUnavailableError):
        listener.settled(SUBMITTED, GAVE_UP)


async def test_async_listener_domain_fault_without_dispatcher_pod_expect_error() -> (
    None
):
    """async 쪽도 컨테이너에 dispatcher Pod가 없으면 오류로 알린다."""
    listener = async_listener(known(), AsyncRecordingEventBus(), None)

    with pytest.raises(FaultDispatcherUnavailableError):
        await listener.settled(SUBMITTED, GAVE_UP)
