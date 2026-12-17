"""Stopping the asynchronous transport against a broker that stops answering.

Each test owns a broker container, because one of them pauses its broker and the
package broker is shared with the other integration tests.
"""

import logging
from asyncio import CancelledError, Event, Task, all_tasks, create_task, current_task
from collections.abc import Generator
from time import monotonic
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaTimeoutError
from confluent_kafka import Consumer
from testcontainers.kafka import (
    KafkaContainer,  # type: ignore[import-untyped]  # testcontainers lacks type stubs
)

from spakky.plugins.kafka.common.config import KafkaConnectionConfig
from spakky.plugins.kafka.common.constants import SPAKKY_KAFKA_CONFIG_ENV_PREFIX
from spakky.plugins.kafka.event.shutdown import close_producer
from spakky.plugins.kafka.event.transport import AsyncKafkaEventTransport

CLOSE_TIMEOUT = 2.0
"""`producer_close_timeout` of the transport under test, in seconds."""

SHUTDOWN_BOUND = 2 * CLOSE_TIMEOUT + 5.0
"""Longest a stop may take: the flush and the close each get `CLOSE_TIMEOUT`.

The extra seconds absorb a slow CI machine. Without the bound, the stop does
not end while the broker is paused.
"""

READ_TIMEOUT = 30.0
"""Seconds the check consumer waits for a record the transport delivered."""


@pytest.fixture(name="broker")
def broker_fixture() -> Generator[KafkaContainer, None, None]:
    """Start a broker of this test's own."""
    with KafkaContainer() as container:
        yield container


@pytest.fixture(name="config")
def config_fixture(
    broker: KafkaContainer, monkeypatch: pytest.MonkeyPatch
) -> KafkaConnectionConfig:
    """Return a transport configuration pointed at this test's broker."""
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}BOOTSTRAP_SERVERS",
        broker.get_bootstrap_server(),
    )
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}PRODUCER_CLOSE_TIMEOUT", str(CLOSE_TIMEOUT)
    )
    return KafkaConnectionConfig()


def _tasks_left_by(tasks_before_start: set[Task[object]]) -> list[str]:
    """Name the tasks still running that were not in `tasks_before_start`."""
    return [
        repr(task.get_coro())
        for task in all_tasks() - tasks_before_start
        if not task.done()
    ]


def _read_values(config: KafkaConnectionConfig, topic: str) -> list[bytes]:
    """Read every record of a topic from its beginning."""
    consumer = Consumer(
        {
            **config.connection_configuration_dict,
            "group.id": f"check-{uuid4()}",
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([topic])
    values: list[bytes] = []
    deadline = monotonic() + READ_TIMEOUT
    try:
        while not values and monotonic() < deadline:
            message = consumer.poll(0.5)
            if message is None or message.error() is not None:
                continue
            if (value := message.value()) is not None:
                values.append(value)
    finally:
        consumer.close()
    return values


@pytest.mark.asyncio
async def test_async_transport_stop_broker_answers_expect_buffered_record_delivered(
    config: KafkaConnectionConfig,
) -> None:
    """브로커가 답하면 종료가 버퍼에 남은 레코드를 브로커에 보낸 뒤 끝난다."""
    topic = f"ShutdownDelivered{uuid4().hex}"
    tasks_before_start = all_tasks()
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    await transport.send(topic, b"buffered", {})
    await transport.stop_async()

    assert _tasks_left_by(tasks_before_start) == []
    assert _read_values(config, topic) == [b"buffered"]


@pytest.mark.asyncio
async def test_async_transport_stop_broker_paused_expect_stopped_within_timeout(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """브로커가 답하지 않아도 종료가 제한 시간 안에 끝나고, 버린 레코드 수를 로그로 남기며, producer가 만든 태스크를 남기지 않는다."""
    topic = f"ShutdownDropped{uuid4().hex}"
    tasks_before_start = all_tasks()
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send(topic, b"delivered", {})
    await transport.flush()

    broker.get_wrapped_container().pause()
    try:
        # The topic exists; the paused broker would block the admin lookup.
        transport.admin = MagicMock()
        transport.admin.list_topics.return_value.topics.keys.return_value = {topic}
        await transport.send(topic, b"unanswered", {})

        started = monotonic()
        with caplog.at_level(logging.ERROR):
            await transport.stop_async()
        elapsed = monotonic() - started
        tasks_left = _tasks_left_by(tasks_before_start)
    finally:
        broker.get_wrapped_container().unpause()

    assert elapsed < SHUTDOWN_BOUND
    assert tasks_left == []
    assert "Kafka event transport: dropped 1 records" in caplog.text
    assert "after its sender was cancelled" not in caplog.text


@pytest.mark.asyncio
async def test_close_producer_record_after_flush_broker_paused_expect_no_task_left(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """flush 뒤에 받은 레코드가 남은 채 브로커가 답하지 않아도, 닫기가 제한 시간 안에 끝나고 producer가 만든 태스크를 남기지 않는다."""
    topic = f"ShutdownAfterFlush{uuid4().hex}"
    tasks_before_start = all_tasks()
    producer = AIOKafkaProducer(**config.async_producer_configuration_dict)
    await producer.start()
    await producer.send_and_wait(topic, b"delivered")

    broker.get_wrapped_container().pause()
    try:
        delivery = await producer.send(topic, b"unanswered")
        # The record arrives after the flush, so stop() still has it to deliver.
        monkeypatch.setattr(producer, "flush", AsyncMock())

        started = monotonic()
        with caplog.at_level(logging.ERROR):
            await close_producer(producer, CLOSE_TIMEOUT, owner="producer")
        elapsed = monotonic() - started
        tasks_left = _tasks_left_by(tasks_before_start)
    finally:
        broker.get_wrapped_container().unpause()

    assert elapsed < SHUTDOWN_BOUND
    assert tasks_left == []
    assert "producer: dropped 1 records" in caplog.text
    # stop() returned after its sender was cancelled, so it was not cancelled.
    assert "producer: producer did not close within" in caplog.text
    assert "after its sender was cancelled" not in caplog.text
    assert isinstance(delivery.exception(), KafkaTimeoutError)


@pytest.mark.asyncio
async def test_close_producer_cancelled_broker_paused_expect_no_task_left(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """브로커가 답하지 않는 동안 닫기를 부른 쪽이 취소돼도, 닫기가 제한 시간 안에 취소를 다시 올리고 producer가 만든 태스크를 남기지 않는다."""
    topic = f"ShutdownCancelled{uuid4().hex}"
    tasks_before_start = all_tasks()
    producer = AIOKafkaProducer(**config.async_producer_configuration_dict)
    await producer.start()
    await producer.send_and_wait(topic, b"delivered")

    async def flush_cancelling_caller() -> None:
        caller = current_task()
        assert caller is not None
        caller.cancel()
        await Event().wait()

    broker.get_wrapped_container().pause()
    try:
        delivery = await producer.send(topic, b"unanswered")
        # The caller is cancelled while it flushes, so the real stop() runs
        # only on the cancellation path.
        monkeypatch.setattr(producer, "flush", flush_cancelling_caller)

        started = monotonic()
        with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
            await create_task(close_producer(producer, CLOSE_TIMEOUT, owner="producer"))
        elapsed = monotonic() - started
        tasks_left = _tasks_left_by(tasks_before_start)
    finally:
        broker.get_wrapped_container().unpause()

    assert elapsed < CLOSE_TIMEOUT + 5.0
    assert tasks_left == []
    assert "producer: closing the producer was cancelled" in caplog.text
    assert "producer: dropped 1 records" in caplog.text
    assert isinstance(delivery.exception(), KafkaTimeoutError)
