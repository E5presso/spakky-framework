"""Tests for the context scope and delivery listener of the event mediators."""

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from typing import override

import pytest
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractDomainEvent, AbstractEvent
from spakky.event.delivery import (
    DeliveryCompleted,
    DeliveryDeadLettered,
    DeliveryHeaders,
    DeliveryOutcome,
    EventDeliveryInstruments,
    HandlerFailure,
    IAsyncDeliveryListener,
    IDeliveryListener,
    IEventContextCarrier,
)
from spakky.event.error import AbstractNonRetryableEventError, EventDeferredError

from spakky.plugins.mediator.mediator import AsyncEventMediator, EventMediator


@immutable
class SeatReserved(AbstractDomainEvent):
    """A seat was reserved."""

    seat: str


class SeatAlreadySoldError(AbstractNonRetryableEventError):
    """A failure another attempt cannot fix."""

    message = "seat already sold"


class TimelineCarrier(IEventContextCarrier):
    """Carrier that records when its scope opens and closes."""

    def __init__(self, timeline: list[str]) -> None:
        self.timeline = timeline
        self.arrived: list[dict[str, str]] = []

    @override
    def inject(self, headers: dict[str, str]) -> None:
        return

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

    def __init__(self, timeline: list[str], error: Exception | None = None) -> None:
        self.timeline = timeline
        self.error = error
        self.outcomes: list[DeliveryOutcome] = []

    @override
    def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.timeline.append("settled")
        self.outcomes.append(outcome)
        if self.error is not None:
            raise self.error


class AsyncRecordingListener(IAsyncDeliveryListener):
    """Async listener that keeps every outcome and fails on demand."""

    def __init__(self, timeline: list[str], error: Exception | None = None) -> None:
        self.timeline = timeline
        self.error = error
        self.outcomes: list[DeliveryOutcome] = []

    @override
    async def settled(self, event: AbstractEvent, outcome: DeliveryOutcome) -> None:
        self.timeline.append("settled")
        self.outcomes.append(outcome)
        if self.error is not None:
            raise self.error


def test_sync_mediator_all_handlers_succeed_expect_completed_told_inside_scope() -> (
    None
):
    """모든 처리기가 성공하면 scope 안에서 listener가 완료 판정을 한 번 받음을 검증한다."""
    timeline: list[str] = []
    carrier = TimelineCarrier(timeline)
    listener = RecordingListener(timeline)
    mediator = EventMediator(
        EventDeliveryInstruments(carrier=carrier, listener=listener)
    )
    mediator.register(SeatReserved, lambda event: timeline.append("hold"))
    mediator.register(SeatReserved, lambda event: timeline.append("notify"))

    mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "hold", "notify", "settled", "exit"]
    assert carrier.arrived == [{}]
    assert listener.outcomes == [DeliveryCompleted()]


def test_sync_mediator_handlers_fail_expect_dead_lettered_with_each_failure() -> None:
    """처리기가 실패하면 나머지도 실행한 뒤, 실패한 처리기마다 사유를 담은 dead letter 판정을 알림을 검증한다."""
    timeline: list[str] = []
    listener = RecordingListener(timeline)
    mediator = EventMediator(EventDeliveryInstruments(listener=listener))

    def hold(event: SeatReserved) -> None:
        raise RuntimeError("inventory down")

    def charge(event: SeatReserved) -> None:
        raise SeatAlreadySoldError()

    mediator.register(SeatReserved, hold, handler_name="SeatHandler.hold")
    mediator.register(SeatReserved, lambda event: timeline.append("notify"))
    mediator.register(SeatReserved, charge)
    before = datetime.now(UTC)

    mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["notify", "settled"]
    [outcome] = listener.outcomes
    assert isinstance(outcome, DeliveryDeadLettered)
    dead_letter = outcome.dead_letter
    assert dead_letter.event_name == "SeatReserved"
    assert dead_letter.subscriber is None
    assert dead_letter.attempts == 1
    assert before <= dead_letter.failed_at <= datetime.now(UTC)
    assert dead_letter.failures == (
        HandlerFailure(
            handler="SeatHandler.hold",
            exception_type="RuntimeError",
            exception_message="inventory down",
            retryable=True,
        ),
        HandlerFailure(
            handler="SeatReserved#2",
            exception_type="SeatAlreadySoldError",
            exception_message=str(SeatAlreadySoldError()),
            retryable=False,
        ),
    )


def test_sync_mediator_handler_failure_with_carrier_expect_scope_exited() -> None:
    """처리기가 실패해도 scope가 닫힘을 검증한다."""
    timeline: list[str] = []
    mediator = EventMediator(
        EventDeliveryInstruments(carrier=TimelineCarrier(timeline))
    )

    def hold(event: SeatReserved) -> None:
        raise RuntimeError("inventory down")

    mediator.register(SeatReserved, hold)

    mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "exit"]


def test_sync_mediator_no_handler_expect_nothing_told() -> None:
    """등록된 처리기가 없으면 scope를 열지 않고 listener에 알리지 않음을 검증한다."""
    timeline: list[str] = []
    listener = RecordingListener(timeline)
    mediator = EventMediator(
        EventDeliveryInstruments(carrier=TimelineCarrier(timeline), listener=listener)
    )

    mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == []
    assert listener.outcomes == []


def test_sync_mediator_deferral_expect_propagated_and_listener_not_told() -> None:
    """나중에 다시 달라는 처리기의 예외는 그대로 나가고 listener에 알리지 않음을 검증한다."""
    timeline: list[str] = []
    listener = RecordingListener(timeline)
    mediator = EventMediator(
        EventDeliveryInstruments(carrier=TimelineCarrier(timeline), listener=listener)
    )

    def hold(event: SeatReserved) -> None:
        raise EventDeferredError(retry_after=0.25)

    mediator.register(SeatReserved, hold)

    with pytest.raises(EventDeferredError):
        mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "exit"]
    assert listener.outcomes == []


def test_sync_mediator_listener_failure_expect_error_leaves_dispatch() -> None:
    """listener가 낸 예외가 dispatch 밖으로 나감을 검증한다."""
    timeline: list[str] = []
    listener = RecordingListener(timeline, RuntimeError("listener store is down"))
    mediator = EventMediator(
        EventDeliveryInstruments(carrier=TimelineCarrier(timeline), listener=listener)
    )
    mediator.register(SeatReserved, lambda event: None)

    with pytest.raises(RuntimeError, match="listener store is down"):
        mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "settled", "exit"]


def test_sync_mediator_expect_async_listener_not_called() -> None:
    """동기 mediator는 비동기 listener를 부르지 않음을 검증한다."""
    listener = AsyncRecordingListener([])
    mediator = EventMediator(EventDeliveryInstruments(async_listener=listener))
    handled: list[str] = []
    mediator.register(SeatReserved, lambda event: handled.append(event.seat))

    mediator.dispatch(SeatReserved(seat="A-1"))

    assert handled == ["A-1"]
    assert listener.outcomes == []


async def test_async_mediator_all_handlers_succeed_expect_completed_told_inside_scope() -> (
    None
):
    """비동기 mediator도 scope 안에서 listener에 완료 판정을 한 번 알림을 검증한다."""
    timeline: list[str] = []
    carrier = TimelineCarrier(timeline)
    listener = AsyncRecordingListener(timeline)
    mediator = AsyncEventMediator(
        EventDeliveryInstruments(carrier=carrier, async_listener=listener)
    )

    async def hold(event: SeatReserved) -> None:
        timeline.append("hold")

    mediator.register(SeatReserved, hold)

    await mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "hold", "settled", "exit"]
    assert carrier.arrived == [{}]
    assert listener.outcomes == [DeliveryCompleted()]


async def test_async_mediator_handlers_fail_expect_dead_lettered_with_each_failure() -> (
    None
):
    """비동기 처리기가 실패하면 실패한 처리기마다 사유를 담은 dead letter 판정을 알림을 검증한다."""
    timeline: list[str] = []
    listener = AsyncRecordingListener(timeline)
    mediator = AsyncEventMediator(EventDeliveryInstruments(async_listener=listener))

    async def hold(event: SeatReserved) -> None:
        raise RuntimeError("inventory down")

    async def notify(event: SeatReserved) -> None:
        timeline.append("notify")

    async def charge(event: SeatReserved) -> None:
        raise SeatAlreadySoldError()

    mediator.register(SeatReserved, hold, handler_name="SeatHandler.hold")
    mediator.register(SeatReserved, notify)
    mediator.register(SeatReserved, charge)

    await mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["notify", "settled"]
    [outcome] = listener.outcomes
    assert isinstance(outcome, DeliveryDeadLettered)
    assert outcome.dead_letter.event_name == "SeatReserved"
    assert outcome.dead_letter.subscriber is None
    assert outcome.dead_letter.attempts == 1
    assert [
        (failure.handler, failure.exception_type, failure.retryable)
        for failure in outcome.dead_letter.failures
    ] == [
        ("SeatHandler.hold", "RuntimeError", True),
        ("SeatReserved#2", "SeatAlreadySoldError", False),
    ]


async def test_async_mediator_no_handler_expect_nothing_told() -> None:
    """비동기 mediator도 등록된 처리기가 없으면 listener에 알리지 않음을 검증한다."""
    timeline: list[str] = []
    listener = AsyncRecordingListener(timeline)
    mediator = AsyncEventMediator(
        EventDeliveryInstruments(
            carrier=TimelineCarrier(timeline), async_listener=listener
        )
    )

    await mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == []
    assert listener.outcomes == []


async def test_async_mediator_deferral_expect_propagated_and_listener_not_told() -> (
    None
):
    """비동기 처리기의 지연 요청도 그대로 나가고 listener에 알리지 않음을 검증한다."""
    timeline: list[str] = []
    listener = AsyncRecordingListener(timeline)
    mediator = AsyncEventMediator(
        EventDeliveryInstruments(
            carrier=TimelineCarrier(timeline), async_listener=listener
        )
    )

    async def hold(event: SeatReserved) -> None:
        raise EventDeferredError(retry_after=0.25)

    mediator.register(SeatReserved, hold)

    with pytest.raises(EventDeferredError):
        await mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "exit"]
    assert listener.outcomes == []


async def test_async_mediator_listener_failure_expect_error_leaves_dispatch() -> None:
    """비동기 listener가 낸 예외도 dispatch 밖으로 나감을 검증한다."""
    timeline: list[str] = []
    listener = AsyncRecordingListener(timeline, RuntimeError("listener store is down"))
    mediator = AsyncEventMediator(
        EventDeliveryInstruments(
            carrier=TimelineCarrier(timeline), async_listener=listener
        )
    )

    async def hold(event: SeatReserved) -> None:
        return

    mediator.register(SeatReserved, hold)

    with pytest.raises(RuntimeError, match="listener store is down"):
        await mediator.dispatch(SeatReserved(seat="A-1"))

    assert timeline == ["enter", "settled", "exit"]


async def test_async_mediator_expect_sync_listener_not_called() -> None:
    """비동기 mediator는 동기 listener를 부르지 않음을 검증한다."""
    listener = RecordingListener([])
    mediator = AsyncEventMediator(EventDeliveryInstruments(listener=listener))
    handled: list[str] = []

    async def hold(event: SeatReserved) -> None:
        handled.append(event.seat)

    mediator.register(SeatReserved, hold)

    await mediator.dispatch(SeatReserved(seat="A-1"))

    assert handled == ["A-1"]
    assert listener.outcomes == []
