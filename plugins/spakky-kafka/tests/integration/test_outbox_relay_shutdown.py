"""Stopping the outbox relay and the transport while the broker does not answer.

The relay and the transport share the application's shutdown signal, and stop in
the order the application context stops them: the relay first, then the
transport it was built on. The broker waits are long, so a stop that still
waited on a flush or a topic lookup would run far past the bound.

Each test owns a broker container, because it pauses its broker.
"""

from asyncio import Event as AsyncEvent
from asyncio import timeout as within
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event, Lock, Timer
from time import monotonic
from uuid import UUID, uuid4

import pytest
from typing import override
from spakky.outbox.common.config import (
    SPAKKY_OUTBOX_CONFIG_ENV_PREFIX,
    OutboxConfig,
)
from spakky.outbox.common.message import OutboxMessage
from spakky.outbox.ports.storage import IAsyncOutboxStorage, IOutboxStorage
from spakky.outbox.relay.relay import (
    AsyncOutboxRelayBackgroundService,
    OutboxRelayBackgroundService,
)
from spakky.outbox.relay.wakeup import OutboxRelayWakeup
from testcontainers.kafka import (
    KafkaContainer,  # type: ignore[import-untyped]  # testcontainers lacks type stubs
)

from spakky.plugins.kafka.common.config import KafkaConnectionConfig
from spakky.plugins.kafka.common.constants import SPAKKY_KAFKA_CONFIG_ENV_PREFIX
from spakky.plugins.kafka.event.transport import (
    AsyncKafkaEventTransport,
    KafkaEventTransport,
)

CLOSE_TIMEOUT = 2.0
"""`producer_close_timeout` of the transport under test, in seconds."""

BROKER_WAIT_TIMEOUT = 30.0
"""`producer_delivery_timeout` and `topic_creation_timeout`, in seconds.

Far longer than the bound, so a stop that waits on one of them fails the test.
"""

SLACK = 5.0
"""Seconds the bound allows on top of `CLOSE_TIMEOUT` for a slow CI machine."""

SHUTDOWN_BOUND = CLOSE_TIMEOUT + SLACK
"""Longest the stop of the relay and the transport may take."""

READY_TIMEOUT = 30.0
"""Seconds a test waits for the relay to reach the state the test needs."""

UNPAUSE_AFTER = 60.0
"""Seconds after which a test resumes its paused broker on its own.

With the broker back, a stop that still waits returns late, and the test fails on
its bound instead of hanging.
"""

PENDING_ROWS = 3
"""Rows a test stores while the broker is paused."""


@pytest.fixture(name="broker")
def broker_fixture() -> Generator[KafkaContainer, None, None]:
    """Start a broker of this test's own."""
    with KafkaContainer() as container:
        yield container


@pytest.fixture(name="kafka_config")
def kafka_config_fixture(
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
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}TOPIC_CREATION_TIMEOUT",
        str(BROKER_WAIT_TIMEOUT),
    )
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}PRODUCER_DELIVERY_TIMEOUT",
        str(BROKER_WAIT_TIMEOUT),
    )
    return KafkaConnectionConfig()


@pytest.fixture(name="outbox_config")
def outbox_config_fixture(monkeypatch: pytest.MonkeyPatch) -> OutboxConfig:
    """Return a relay configuration that reads the outbox often."""
    monkeypatch.setenv(
        f"{SPAKKY_OUTBOX_CONFIG_ENV_PREFIX}POLLING_INTERVAL_SECONDS", "0.1"
    )
    monkeypatch.setenv(f"{SPAKKY_OUTBOX_CONFIG_ENV_PREFIX}BATCH_SIZE", "10")
    return OutboxConfig()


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


def _message(topic: str) -> OutboxMessage:
    """Return an outbox row for `topic`."""
    return OutboxMessage(
        id=uuid4(),
        event_name=topic,
        payload=b"{}",
        headers={},
        created_at=datetime.now(UTC),
    )


class _InMemoryOutbox:
    """Outbox rows shared by the relay and the test, safe across threads."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._rows: dict[UUID, OutboxMessage] = {}
        self._claimed: set[UUID] = set()
        self.published: set[UUID] = set()
        self.published_any = Event()

    def save(self, message: OutboxMessage) -> None:
        with self._lock:
            self._rows[message.id] = message

    def fetch_pending(self, limit: int) -> list[OutboxMessage]:
        with self._lock:
            pending = [
                row
                for row_id, row in self._rows.items()
                if row_id not in self.published and row_id not in self._claimed
            ][:limit]
            self._claimed.update(row.id for row in pending)
            return pending

    def mark_published(self, message_id: UUID) -> None:
        with self._lock:
            self.published.add(message_id)
        self.published_any.set()

    def release_claim(self, message: OutboxMessage) -> None:
        with self._lock:
            self._claimed.discard(message.id)

    def unpublished(self) -> set[UUID]:
        """Rows neither published nor claimed: the next start sends them."""
        with self._lock:
            return {
                row_id
                for row_id in self._rows
                if row_id not in self.published and row_id not in self._claimed
            }


class _SyncOutboxStorage(IOutboxStorage):
    def __init__(self, outbox: _InMemoryOutbox) -> None:
        self.outbox = outbox

    @override
    def save(self, message: OutboxMessage) -> None:
        self.outbox.save(message)

    @override
    def fetch_pending(self, limit: int, max_retry: int) -> list[OutboxMessage]:
        return self.outbox.fetch_pending(limit)

    @override
    def mark_published(self, message_id: UUID) -> None:
        self.outbox.mark_published(message_id)

    @override
    def increment_retry(self, message_id: UUID) -> None:
        raise AssertionError("an unreachable broker must not spend a retry")

    @override
    def mark_abandoned(self, message_id: UUID) -> None:
        raise AssertionError("an unreachable broker must not abandon a message")

    @override
    def release_claim(self, message: OutboxMessage) -> None:
        self.outbox.release_claim(message)

    @override
    def purge_published(self, older_than: datetime) -> int:
        raise AssertionError("the relay does not purge")


class _AsyncOutboxStorage(IAsyncOutboxStorage):
    def __init__(self, outbox: _InMemoryOutbox) -> None:
        self.outbox = outbox
        self.published_any = AsyncEvent()

    @override
    async def save(self, message: OutboxMessage) -> None:
        self.outbox.save(message)

    @override
    async def fetch_pending(self, limit: int, max_retry: int) -> list[OutboxMessage]:
        return self.outbox.fetch_pending(limit)

    @override
    async def mark_published(self, message_id: UUID) -> None:
        self.outbox.mark_published(message_id)
        self.published_any.set()

    @override
    async def increment_retry(self, message_id: UUID) -> None:
        raise AssertionError("an unreachable broker must not spend a retry")

    @override
    async def mark_abandoned(self, message_id: UUID) -> None:
        raise AssertionError("an unreachable broker must not abandon a message")

    @override
    async def release_claim(self, message: OutboxMessage) -> None:
        self.outbox.release_claim(message)

    @override
    async def purge_published(self, older_than: datetime) -> int:
        raise AssertionError("the relay does not purge")


class _ObservedSyncTransport(KafkaEventTransport):
    """Sync transport that reports when the relay starts waiting on the broker."""

    flushing: Event
    looking_up: Event

    def __init__(self, config: KafkaConnectionConfig) -> None:
        super().__init__(config)
        self.flushing = Event()
        self.looking_up = Event()

    @override
    def _create_topic(self, topic: str) -> None:
        if topic not in self._confirmed_topics:
            self.looking_up.set()
        super()._create_topic(topic)

    @override
    def flush(self) -> None:
        self.flushing.set()
        super().flush()


class _ObservedAsyncTransport(AsyncKafkaEventTransport):
    """Async transport that reports when the relay starts waiting on the broker."""

    flushing: AsyncEvent
    looking_up: AsyncEvent

    def __init__(self, config: KafkaConnectionConfig) -> None:
        super().__init__(config)
        self.flushing = AsyncEvent()
        self.looking_up = AsyncEvent()

    @override
    async def _create_topic(self, topic: str) -> None:
        if topic not in self._confirmed_topics:
            self.looking_up.set()
        await super()._create_topic(topic)

    @override
    async def flush(self) -> None:
        self.flushing.set()
        await super().flush()


def _start_sync(
    kafka_config: KafkaConnectionConfig, outbox_config: OutboxConfig
) -> tuple[_ObservedSyncTransport, OutboxRelayBackgroundService, _InMemoryOutbox]:
    """Start a sync transport and relay that share one shutdown signal."""
    outbox = _InMemoryOutbox()
    stop_event = Event()
    transport = _ObservedSyncTransport(kafka_config)
    relay = OutboxRelayBackgroundService(
        _SyncOutboxStorage(outbox), transport, outbox_config, OutboxRelayWakeup()
    )
    transport.set_stop_event(stop_event)
    relay.set_stop_event(stop_event)
    transport.start()
    relay.start()
    return transport, relay, outbox


async def _start_async(
    kafka_config: KafkaConnectionConfig, outbox_config: OutboxConfig
) -> tuple[
    _ObservedAsyncTransport, AsyncOutboxRelayBackgroundService, _AsyncOutboxStorage
]:
    """Start an async transport and relay that share one shutdown signal."""
    storage = _AsyncOutboxStorage(_InMemoryOutbox())
    stop_event = AsyncEvent()
    transport = _ObservedAsyncTransport(kafka_config)
    relay = AsyncOutboxRelayBackgroundService(
        storage, transport, outbox_config, OutboxRelayWakeup()
    )
    transport.set_stop_event(stop_event)
    relay.set_stop_event(stop_event)
    await transport.start_async()
    await relay.start_async()
    return transport, relay, storage


def _store_pending(outbox: _InMemoryOutbox, topic: str) -> set[UUID]:
    """Store `PENDING_ROWS` rows for `topic` and return their ids."""
    rows = [_message(topic) for _ in range(PENDING_ROWS)]
    for row in rows:
        outbox.save(row)
    return {row.id for row in rows}


def test_sync_relay_flushing_broker_paused_expect_stop_within_close_timeout(
    broker: KafkaContainer,
    kafka_config: KafkaConnectionConfig,
    outbox_config: OutboxConfig,
) -> None:
    """동기 전달기가 답하지 않는 브로커로 flush하는 중에 멈추면, 정지가 producer_close_timeout 안팎에 끝나고 보내지 못한 행은 미전송으로 남는다."""
    topic = f"SyncRelayFlush{uuid4().hex}"
    transport, relay, outbox = _start_sync(kafka_config, outbox_config)
    # The broker confirms the topic before it stops answering.
    outbox.save(_message(topic))
    assert outbox.published_any.wait(READY_TIMEOUT)
    transport.flushing.clear()

    with _paused(broker):
        pending = _store_pending(outbox, topic)
        relay.wake()
        assert transport.flushing.wait(READY_TIMEOUT)
        started = monotonic()
        relay.stop()
        transport.stop()
        elapsed = monotonic() - started

    assert elapsed < SHUTDOWN_BOUND
    assert pending <= outbox.unpublished()


def test_sync_relay_creating_topic_broker_paused_expect_stop_within_close_timeout(
    broker: KafkaContainer,
    kafka_config: KafkaConnectionConfig,
    outbox_config: OutboxConfig,
) -> None:
    """동기 전달기가 답하지 않는 브로커에 새 토픽을 묻는 중에 멈추면, 정지가 producer_close_timeout 안팎에 끝나고 그 행은 미전송으로 남는다."""
    transport, relay, outbox = _start_sync(kafka_config, outbox_config)
    # The producer reaches the broker before it stops answering.
    outbox.save(_message(f"SyncRelayWarmUp{uuid4().hex}"))
    assert outbox.published_any.wait(READY_TIMEOUT)
    transport.looking_up.clear()

    with _paused(broker):
        pending = _store_pending(outbox, f"SyncRelayNewTopic{uuid4().hex}")
        relay.wake()
        assert transport.looking_up.wait(READY_TIMEOUT)
        started = monotonic()
        relay.stop()
        transport.stop()
        elapsed = monotonic() - started

    assert elapsed < SHUTDOWN_BOUND
    assert pending <= outbox.unpublished()


@pytest.mark.asyncio
async def test_async_relay_flushing_broker_paused_expect_stop_within_close_timeout(
    broker: KafkaContainer,
    kafka_config: KafkaConnectionConfig,
    outbox_config: OutboxConfig,
) -> None:
    """비동기 전달기가 답하지 않는 브로커로 flush하는 중에 멈추면, 정지가 producer_close_timeout 안팎에 끝나고 보내지 못한 행은 미전송으로 남는다."""
    topic = f"AsyncRelayFlush{uuid4().hex}"
    transport, relay, storage = await _start_async(kafka_config, outbox_config)
    outbox = storage.outbox
    # The broker confirms the topic before it stops answering.
    outbox.save(_message(topic))
    async with within(READY_TIMEOUT):
        await storage.published_any.wait()
    transport.flushing.clear()

    with _paused(broker):
        pending = _store_pending(outbox, topic)
        relay.wake()
        async with within(READY_TIMEOUT):
            await transport.flushing.wait()
        started = monotonic()
        await relay.stop_async()
        await transport.stop_async()
        elapsed = monotonic() - started

    assert elapsed < SHUTDOWN_BOUND
    assert pending <= outbox.unpublished()


@pytest.mark.asyncio
async def test_async_relay_creating_topic_broker_paused_expect_stop_within_close_timeout(
    broker: KafkaContainer,
    kafka_config: KafkaConnectionConfig,
    outbox_config: OutboxConfig,
) -> None:
    """비동기 전달기가 답하지 않는 브로커에 새 토픽을 묻는 중에 멈추면, 정지가 producer_close_timeout 안팎에 끝나고 그 행은 미전송으로 남는다."""
    transport, relay, storage = await _start_async(kafka_config, outbox_config)
    outbox = storage.outbox
    # The producer reaches the broker before it stops answering.
    outbox.save(_message(f"AsyncRelayWarmUp{uuid4().hex}"))
    async with within(READY_TIMEOUT):
        await storage.published_any.wait()
    transport.looking_up.clear()

    with _paused(broker):
        pending = _store_pending(outbox, f"AsyncRelayNewTopic{uuid4().hex}")
        relay.wake()
        async with within(READY_TIMEOUT):
            await transport.looking_up.wait()
        started = monotonic()
        await relay.stop_async()
        await transport.stop_async()
        elapsed = monotonic() - started

    assert elapsed < SHUTDOWN_BOUND
    assert pending <= outbox.unpublished()
