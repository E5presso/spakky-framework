"""Unit tests for the bounded close of an aiokafka producer."""

import logging
from asyncio import Event, get_running_loop
from collections import deque
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiokafka.errors import KafkaTimeoutError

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
    return producer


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
    producer.client.close.assert_awaited_once()
