"""Publishing and stopping the transports against a broker that stops answering.

Each test owns a broker container, because one of them pauses its broker and the
package broker is shared with the other integration tests.
"""

import logging
from asyncio import (
    CancelledError,
    Event,
    Task,
    all_tasks,
    create_task,
    current_task,
    sleep,
    wait,
)
from asyncio import timeout as within
from contextlib import contextmanager
from threading import Event as ThreadEvent
from threading import Thread, Timer
from collections.abc import Generator
from time import monotonic
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaTimeoutError
from confluent_kafka import Consumer, KafkaError, KafkaException
from testcontainers.kafka import (
    KafkaContainer,  # type: ignore[import-untyped]  # testcontainers lacks type stubs
)

from spakky.plugins.kafka.common.config import KafkaConnectionConfig
from spakky.plugins.kafka.common.constants import SPAKKY_KAFKA_CONFIG_ENV_PREFIX
from spakky.plugins.kafka.event.shutdown import close_producer
from spakky.plugins.kafka.event.transport import (
    AsyncKafkaEventTransport,
    KafkaEventTransport,
)

CLOSE_TIMEOUT = 2.0
"""`producer_close_timeout` of the transport under test, in seconds."""

SHUTDOWN_BOUND = 2 * CLOSE_TIMEOUT + 5.0
"""Longest a stop may take: the flush and the close each get `CLOSE_TIMEOUT`.

The extra seconds absorb a slow CI machine. Without the bound, the stop does
not end while the broker is paused.
"""

TOPIC_TIMEOUT = 2.0
"""`topic_creation_timeout` of the transport under test, in seconds."""

DELIVERY_TIMEOUT = 2.0
"""`producer_delivery_timeout` of the transport under test, in seconds."""

SLACK = 5.0
"""Seconds a bound allows on top of the configured timeouts for a slow CI machine."""

UNPAUSE_AFTER = 20.0
"""Seconds after which a test resumes its paused broker on its own.

A call without a time limit would otherwise wait for the broker forever. With
the broker back, such a call returns late, and the test fails on its bound
instead of hanging.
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
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}TOPIC_CREATION_TIMEOUT", str(TOPIC_TIMEOUT)
    )
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}PRODUCER_DELIVERY_TIMEOUT",
        str(DELIVERY_TIMEOUT),
    )
    return KafkaConnectionConfig()


@contextmanager
def _paused(broker: KafkaContainer) -> Generator[None, None, None]:
    """Pause the broker, resuming it on exit or after `UNPAUSE_AFTER` seconds."""
    container = broker.get_wrapped_container()
    container.pause()
    resume = Timer(UNPAUSE_AFTER, container.unpause)
    resume.start()
    try:
        yield
    finally:
        resume.cancel()
        resume.join()
        container.reload()
        if container.status == "paused":
            container.unpause()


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
        # The first send confirmed the topic, so this one does not look it up.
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


@pytest.mark.asyncio
async def test_async_transport_send_new_topic_broker_paused_expect_loop_free_and_timed_out(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
) -> None:
    """브로커가 답하지 않으면 새 토픽으로의 send가 이벤트 루프를 막지 않고 제한 시간 안에 실패하며, 정지도 제한 시간 안에 끝나고 태스크를 남기지 않는다."""
    tasks_before_start = all_tasks()
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    # The application published before the broker stopped answering.
    await transport.send(f"Running{uuid4().hex}", b"delivered", {})
    await transport.flush()
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await sleep(0.1)
            ticks += 1

    with _paused(broker):
        ticker = create_task(tick())
        started = monotonic()
        with pytest.raises(KafkaException):
            await transport.send(f"PausedTopic{uuid4().hex}", b"unconfirmed", {})
        elapsed = monotonic() - started
        ticker.cancel()
        await wait({ticker})
        stop_started = monotonic()
        await transport.stop_async()
        stop_elapsed = monotonic() - stop_started
        tasks_left = _tasks_left_by(tasks_before_start)

    assert elapsed < TOPIC_TIMEOUT + SLACK
    # The loop ran other tasks during the lookup instead of waiting on it.
    assert ticks >= TOPIC_TIMEOUT / 0.1 / 2
    assert stop_elapsed < 3 * CLOSE_TIMEOUT + SLACK
    assert tasks_left == []


@pytest.mark.asyncio
async def test_async_transport_publisher_flushing_broker_paused_expect_stop_within_bound(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
) -> None:
    """배치 flush 중에 브로커가 멈춰도 flush가 실패로 끝나고, 발행 루프와 transport의 정지가 제한 시간 안에 끝나며 태스크를 남기지 않는다."""
    topic = f"PausedFlush{uuid4().hex}"
    tasks_before_start = all_tasks()
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send(topic, b"delivered", {})
    await transport.flush()
    stopping = Event()
    failures: list[Exception] = []

    async def publish_until_stopped() -> None:
        """Send and flush one record per batch, as the outbox relay does."""
        while not stopping.is_set():
            try:
                await transport.send(topic, b"batch", {})
                await transport.flush()
            except Exception as failure:
                failures.append(failure)
            await sleep(0.05)

    with _paused(broker):
        publisher = create_task(publish_until_stopped())
        await sleep(DELIVERY_TIMEOUT + 1.0)
        started = monotonic()
        stopping.set()
        async with within(DELIVERY_TIMEOUT + SLACK):
            await publisher
        await transport.stop_async()
        elapsed = monotonic() - started
        tasks_left = _tasks_left_by(tasks_before_start)

    assert any(isinstance(failure, KafkaTimeoutError) for failure in failures)
    assert elapsed < DELIVERY_TIMEOUT + 3 * CLOSE_TIMEOUT + SLACK
    assert tasks_left == []


def test_sync_transport_send_new_topic_broker_answers_expect_created_and_delivered(
    config: KafkaConnectionConfig,
) -> None:
    """브로커가 답하면 동기 send가 새 토픽을 만들고 flush 뒤 레코드가 브로커에 있다."""
    topic = f"SyncDelivered{uuid4().hex}"
    transport = KafkaEventTransport(config)

    transport.send(topic, b"delivered", {})
    transport.flush()
    transport.stop()

    assert _read_values(config, topic) == [b"delivered"]


def test_sync_transport_send_new_topic_broker_paused_expect_timed_out(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
) -> None:
    """브로커가 답하지 않으면 새 토픽으로의 동기 send가 제한 시간 안에 KafkaException으로 실패한다."""
    transport = KafkaEventTransport(config)
    # The application published before the broker stopped answering.
    transport.send(f"Running{uuid4().hex}", b"delivered", {})
    transport.flush()
    failures: list[Exception] = []

    def send() -> None:
        try:
            transport.send(f"PausedTopic{uuid4().hex}", b"unconfirmed", {})
        except Exception as failure:
            failures.append(failure)

    with _paused(broker):
        sender = Thread(target=send, daemon=True)
        started = monotonic()
        sender.start()
        sender.join(TOPIC_TIMEOUT + SLACK)
        elapsed = monotonic() - started
        still_sending = sender.is_alive()

    assert not still_sending
    assert elapsed < TOPIC_TIMEOUT + SLACK
    assert len(failures) == 1
    assert isinstance(failures[0], KafkaException)


def test_sync_transport_publisher_flushing_broker_paused_expect_stop_within_bound(
    broker: KafkaContainer,
    config: KafkaConnectionConfig,
) -> None:
    """배치 flush 중에 브로커가 멈춰도 동기 flush가 실패로 끝나고, 발행 스레드와 transport의 정지가 제한 시간 안에 끝나며 스레드를 남기지 않는다."""
    topic = f"SyncPausedFlush{uuid4().hex}"
    transport = KafkaEventTransport(config)
    transport.send(topic, b"delivered", {})
    transport.flush()
    stopping = ThreadEvent()
    failures: list[Exception] = []

    def publish_until_stopped() -> None:
        """Send and flush one record per batch, as the outbox relay thread does."""
        while not stopping.is_set():
            try:
                transport.send(topic, b"batch", {})
                transport.flush()
            except Exception as failure:
                failures.append(failure)
            stopping.wait(0.05)

    with _paused(broker):
        publisher = Thread(target=publish_until_stopped, daemon=True)
        publisher.start()
        stopping.wait(DELIVERY_TIMEOUT + 1.0)
        started = monotonic()
        stopping.set()
        publisher.join(DELIVERY_TIMEOUT + SLACK)
        still_publishing = publisher.is_alive()
        transport.stop()
        elapsed = monotonic() - started

    assert not still_publishing
    assert elapsed < DELIVERY_TIMEOUT + CLOSE_TIMEOUT + SLACK
    assert any(
        isinstance(failure, KafkaException)
        and failure.args[0].code() == KafkaError._TIMED_OUT
        for failure in failures
    )
