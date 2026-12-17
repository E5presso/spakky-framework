"""Unit tests for the bounded close of an aiokafka producer."""

import logging
from asyncio import (
    CancelledError,
    Event,
    Task,
    all_tasks,
    create_task,
    current_task,
    get_running_loop,
)
from collections import deque
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiokafka.errors import KafkaConnectionError, KafkaTimeoutError

from spakky.plugins.kafka.event.shutdown import close_producer

SILENT_BROKER_TIMEOUT = 0.01
"""Close timeout used where the broker never answers, so the test ends quickly."""


async def _broker_never_answers() -> None:
    """Stand in for a producer call waiting on a broker that does not answer."""
    await Event().wait()


def _producer_holding(records_per_batch: list[int]) -> AsyncMock:
    """Return a producer whose accumulator holds batches of the given sizes.

    The first batch waits in the accumulator; the rest were already sent out and
    wait for the broker's answer.
    """
    loop = get_running_loop()
    batches = [
        MagicMock(_msg_futures=[loop.create_future() for _ in range(count)])
        for count in records_per_batch
    ]
    producer = AsyncMock()
    producer._message_accumulator = MagicMock(
        _batches={"topic-0": deque(batches[:1])},
        _pending_batches=set(batches[1:]),
    )
    producer._sender = MagicMock(sender_task=None)
    return producer


async def _sender_routine() -> None:
    """Stand in for the aiokafka sender, which returns when it is cancelled."""
    try:
        await Event().wait()
    except CancelledError:
        return


@pytest.mark.asyncio
async def test_close_producer_broker_answers_expect_flushed_then_stopped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """브로커가 답하면 버퍼를 비우고 producer를 닫으며 오류 로그를 남기지 않는다."""
    producer = _producer_holding([1])

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, 10.0, owner="transport")

    producer.flush.assert_awaited_once()
    producer.stop.assert_awaited_once()
    producer._message_accumulator.fail_all.assert_not_called()
    producer.client.close.assert_not_awaited()
    assert caplog.records == []


@pytest.mark.asyncio
async def test_close_producer_flush_never_answered_expect_records_dropped_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """flush가 제한 시간 안에 끝나지 않으면 남은 레코드를 실패시키고 그 수를 로그로 남긴 뒤 닫는다."""
    producer = _producer_holding([2, 1])
    producer.flush.side_effect = _broker_never_answers

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    (failure,) = producer._message_accumulator.fail_all.call_args.args
    assert isinstance(failure, KafkaTimeoutError)
    assert (
        "transport: dropped 3 records the broker did not acknowledge within 0.01s"
        in caplog.text
    )
    producer.stop.assert_awaited_once()
    producer.client.close.assert_not_awaited()


@pytest.mark.asyncio
async def test_close_producer_stop_never_answered_expect_connections_closed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """stop이 제한 시간 안에 끝나지 않으면 취소하고 연결을 직접 닫는다."""
    producer = _producer_holding([])
    producer.stop.side_effect = _broker_never_answers

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert "transport: producer did not close within 0.01s" in caplog.text
    assert "transport: dropped 0 records" in caplog.text
    assert "tasks of the producer may still run" in caplog.text
    producer.client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_producer_stop_never_answered_expect_held_records_dropped_and_sender_cancelled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """stop이 제한 시간 안에 끝나지 않으면 남은 레코드를 실패시키고 sender 태스크를 취소해, stop이 태스크를 남기지 않고 끝나게 한다."""
    producer = _producer_holding([2])
    sender_task = create_task(_sender_routine())
    producer._sender = MagicMock(sender_task=sender_task)

    async def stop_waiting_on_sender() -> None:
        await sender_task

    producer.stop.side_effect = stop_waiting_on_sender

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert sender_task.done()
    producer._message_accumulator.fail_all.assert_called_once()
    assert "transport: dropped 2 records" in caplog.text
    assert "tasks of the producer may still run" not in caplog.text
    producer.client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_producer_stop_fails_after_sender_cancelled_expect_failure_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """sender 태스크를 취소한 뒤 stop이 오류로 끝나면 그 오류를 로그로 남기고 연결을 닫는다."""
    producer = _producer_holding([])
    sender_task = create_task(_sender_routine())
    producer._sender = MagicMock(sender_task=sender_task)

    async def stop_failing_after_sender() -> None:
        await sender_task
        raise KafkaConnectionError

    producer.stop.side_effect = stop_failing_after_sender

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert "transport: producer failed to close" in caplog.text
    producer.client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_producer_internals_missing_expect_error_logged_and_producer_stopped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """aiokafka의 비공개 속성이 없어도 오류를 로그로 남기고 producer의 stop을 부른다."""
    producer = AsyncMock()
    producer._message_accumulator = MagicMock(spec=[])
    producer.flush.side_effect = _broker_never_answers

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert "transport: cannot fail the records the producer still holds" in caplog.text
    assert "dropped" not in caplog.text
    producer.stop.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_producer_internals_missing_stop_never_answered_expect_connections_closed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """aiokafka의 비공개 속성이 없고 stop이 끝나지 않아도, 오류를 로그로 남기고 연결을 닫는다."""
    producer = AsyncMock()
    producer._message_accumulator = MagicMock(spec=[])
    producer._sender = MagicMock(spec=[])
    producer.flush.side_effect = _broker_never_answers
    producer.stop.side_effect = _broker_never_answers

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert "transport: cannot cancel the producer's sender task" in caplog.text
    assert "tasks of the producer may still run" in caplog.text
    producer.client.close.assert_awaited_once()


def _tasks_left_by(tasks_before: set[Task[object]]) -> set[Task[object]]:
    """Return the unfinished tasks that were not in `tasks_before`."""
    return {task for task in all_tasks() - tasks_before if not task.done()}


@pytest.mark.asyncio
async def test_close_producer_cancelled_while_stopping_expect_no_task_left_and_cancellation_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """stop을 기다리는 중에 호출자가 취소되면 레코드를 실패시키고 sender를 취소해 stop을 끝낸 뒤, 태스크를 남기지 않고 취소를 다시 올린다."""
    tasks_before = all_tasks()
    producer = _producer_holding([2])
    sender_task = create_task(_sender_routine())
    producer._sender = MagicMock(sender_task=sender_task)
    callers: list[Task[None]] = []

    async def stop_cancelling_caller() -> None:
        callers[0].cancel()
        await sender_task

    producer.stop.side_effect = stop_cancelling_caller
    callers.append(create_task(close_producer(producer, 10.0, owner="transport")))

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await callers[0]

    assert "transport: closing the producer was cancelled" in caplog.text
    assert "transport: dropped 2 records" in caplog.text
    assert sender_task.done()
    producer.stop.assert_awaited_once()
    producer.client.close.assert_not_awaited()
    assert _tasks_left_by(tasks_before) == set()


@pytest.mark.asyncio
async def test_close_producer_cancelled_stop_never_answers_expect_stop_cancelled_and_connections_closed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """호출자가 취소된 뒤에도 stop이 제한 시간 안에 끝나지 않으면, stop을 취소해 회수하고 연결을 직접 닫은 뒤 취소를 다시 올린다."""
    tasks_before = all_tasks()
    producer = _producer_holding([])
    callers: list[Task[None]] = []

    async def stop_cancelling_caller_never_answers() -> None:
        callers[0].cancel()
        await _broker_never_answers()

    producer.stop.side_effect = stop_cancelling_caller_never_answers
    # The caller is cancelled right after stop() starts, long before the first
    # timeout; the timeout then bounds the wait for stop() after cancellation.
    callers.append(create_task(close_producer(producer, 0.2, owner="transport")))

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await callers[0]

    assert "transport: producer did not close" not in caplog.text
    producer.client.close.assert_awaited_once()
    assert _tasks_left_by(tasks_before) == set()


@pytest.mark.asyncio
async def test_close_producer_cancelled_stop_fails_expect_failure_logged_and_connections_closed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """호출자가 취소된 뒤 stop이 오류로 끝나면 그 오류를 로그로 남기고 연결을 닫은 뒤 취소를 다시 올린다."""
    producer = _producer_holding([])
    sender_task = create_task(_sender_routine())
    producer._sender = MagicMock(sender_task=sender_task)
    callers: list[Task[None]] = []

    async def stop_cancelling_caller_then_failing() -> None:
        callers[0].cancel()
        await sender_task
        raise KafkaConnectionError

    producer.stop.side_effect = stop_cancelling_caller_then_failing
    callers.append(create_task(close_producer(producer, 10.0, owner="transport")))

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await callers[0]

    assert "transport: producer failed to close" in caplog.text
    producer.client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_producer_cancelled_while_flushing_expect_producer_stopped_and_cancellation_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """flush 중에 호출자가 취소돼도 레코드를 실패시키고 sender를 취소한 뒤 stop을 부르고, 취소를 다시 올린다."""
    tasks_before = all_tasks()
    producer = _producer_holding([1])
    sender_task = create_task(_sender_routine())
    producer._sender = MagicMock(sender_task=sender_task)

    async def flush_cancelling_caller() -> None:
        caller = current_task()
        assert caller is not None
        caller.cancel()
        await _broker_never_answers()

    async def stop_waiting_on_sender() -> None:
        await sender_task

    producer.flush.side_effect = flush_cancelling_caller
    producer.stop.side_effect = stop_waiting_on_sender

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await create_task(close_producer(producer, 10.0, owner="transport"))

    assert "transport: dropped 1 records" in caplog.text
    producer.stop.assert_awaited_once()
    assert sender_task.done()
    assert _tasks_left_by(tasks_before) == set()


@pytest.mark.asyncio
async def test_close_producer_failing_records_raises_expect_error_logged_and_producer_stopped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """남은 레코드를 실패시키는 aiokafka 내부 호출이 예외를 내도 오류를 로그로 남기고 producer의 stop을 부른다."""
    producer = _producer_holding([1])
    producer._message_accumulator.fail_all.side_effect = RuntimeError
    producer.flush.side_effect = _broker_never_answers

    with caplog.at_level(logging.ERROR):
        await close_producer(producer, SILENT_BROKER_TIMEOUT, owner="transport")

    assert "transport: cannot fail the records the producer still holds" in caplog.text
    assert "dropped" not in caplog.text
    producer.stop.assert_awaited_once()
