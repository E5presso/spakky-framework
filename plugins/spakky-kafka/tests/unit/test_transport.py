"""Unit tests for Kafka event transports.

Tests send, topic creation, and delivery reporting
for both synchronous and asynchronous Kafka event transports.
"""

from asyncio import (
    CancelledError,
    Future,
    create_task,
    get_running_loop,
    locks,
    new_event_loop,
    run_coroutine_threadsafe,
    sleep,
)
import gc
import logging
from threading import Event, Thread
from typing import Any, override
from collections.abc import Generator
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest
from aiokafka.errors import (
    KafkaConnectionError,
    KafkaTimeoutError,
    MessageSizeTooLargeError,
)
from aiokafka.structs import RecordMetadata, TopicPartition
from confluent_kafka import KafkaError, KafkaException
from spakky.event.error import (
    EventDeliveryRejectedError,
    EventTransportNotRunningError,
)

from spakky.plugins.kafka.common.config import KafkaConnectionConfig
from spakky.plugins.kafka.event.transport import (
    AsyncKafkaEventTransport,
    KafkaEventTransport,
    _pending_deliveries,
    _retrieve_outcome,
)


def _delivered_record() -> Future[RecordMetadata]:
    """Return the delivery an aiokafka producer resolves once the broker acked."""
    delivery: Future[RecordMetadata] = get_running_loop().create_future()
    delivery.set_result(
        RecordMetadata(
            topic="TestEvent",
            partition=0,
            topic_partition=TopicPartition("TestEvent", 0),
            offset=0,
            timestamp=0,
            timestamp_type=0,
            log_start_offset=0,
        )
    )
    return delivery


async def _delivered_record_async() -> Future[RecordMetadata]:
    """Return a resolved delivery created on the currently running loop."""
    return _delivered_record()


def _rejected_record(rejection: Exception) -> Future[RecordMetadata]:
    """Return the delivery an aiokafka producer resolves when the broker rejects."""
    delivery: Future[RecordMetadata] = get_running_loop().create_future()
    delivery.set_exception(rejection)
    return delivery


def _claimed_deliveries() -> list[Future[RecordMetadata]]:
    """Return the records this execution context still owes a flush."""
    return _pending_deliveries.get() or []


@pytest.fixture(name="config")
def config_fixture() -> Generator[KafkaConnectionConfig, Any, None]:
    """Create a test Kafka configuration."""
    from os import environ

    from spakky.plugins.kafka.common.constants import SPAKKY_KAFKA_CONFIG_ENV_PREFIX

    env_vars = {
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}GROUP_ID": "test-group",
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}CLIENT_ID": "test-client",
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}BOOTSTRAP_SERVERS": "localhost:9092",
    }
    original = {k: environ.get(k) for k in env_vars}
    for key, value in env_vars.items():
        environ[key] = value
    try:
        yield KafkaConnectionConfig()
    finally:
        for key, value in original.items():
            if value is None:
                environ.pop(key, None)
            else:
                environ[key] = value


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_init_expect_success(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 KafkaEventTransport가 멱등 발행 설정으로 producer를 만드는지 검증한다."""
    transport = KafkaEventTransport(config)

    assert transport.config is config
    mock_admin_cls.assert_called_once_with(config.connection_configuration_dict)
    producer_config = mock_producer_cls.call_args[0][0]
    assert producer_config["enable.idempotence"] is True
    assert producer_config["acks"] == "all"


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_create_topic_new_topic_expect_created(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport의 _create_topic이 새 토픽을 생성하는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"existing_topic"}
    mock_admin_cls.return_value = mock_admin

    transport = KafkaEventTransport(config)
    transport._create_topic("new_topic")

    mock_admin.create_topics.assert_called_once()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_create_topic_existing_topic_expect_skipped(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport의 _create_topic이 기존 토픽 생성을 건너뛰는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"existing_topic"}
    mock_admin_cls.return_value = mock_admin

    transport = KafkaEventTransport(config)
    transport._create_topic("existing_topic")

    mock_admin.create_topics.assert_not_called()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_message_delivery_report_success_expect_log(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport의 delivery report가 성공 시 로그를 출력하는지 검증한다."""
    transport = KafkaEventTransport(config)

    mock_message = MagicMock()
    mock_message.topic.return_value = "test_topic"
    mock_message.partition.return_value = 0
    mock_message.offset.return_value = 42

    # Should not raise
    transport._message_delivery_report(None, mock_message)


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_expect_produce_without_flush(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport의 send가 produce와 poll만 호출하고 flush는 미루는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin_cls.return_value = mock_admin

    mock_producer = MagicMock()
    mock_producer_cls.return_value = mock_producer

    transport = KafkaEventTransport(config)
    transport.send("TestEvent", b'{"key": "value"}', {})

    mock_producer.produce.assert_called_once_with(
        topic="TestEvent",
        value=b'{"key": "value"}',
        key=None,
        headers={},
        callback=transport._message_delivery_report,
    )
    mock_producer.poll.assert_called_once_with(0)
    mock_producer.flush.assert_not_called()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_message_too_large_expect_delivery_rejection(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """메시지 크기 거부는 해당 레코드의 EventDeliveryRejectedError로 변환한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    kafka_error = KafkaError(KafkaError.MSG_SIZE_TOO_LARGE)
    mock_producer_cls.return_value.produce.side_effect = KafkaException(kafka_error)

    transport = KafkaEventTransport(config)

    with pytest.raises(EventDeliveryRejectedError) as rejection:
        transport.send("TestEvent", b"{}", {})

    assert rejection.value.reasons == [str(kafka_error)]


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_queue_full_expect_buffer_error_propagated(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """로컬 producer 큐 포화는 레코드 거부로 변환하지 않는다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer_cls.return_value.produce.side_effect = BufferError("Queue full")

    transport = KafkaEventTransport(config)

    with pytest.raises(BufferError, match="Queue full"):
        transport.send("TestEvent", b"{}", {})


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_kafka_transport_error_expect_original_error_propagated(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """레코드 크기와 무관한 Kafka 장애는 원래 transport 예외를 유지한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    kafka_exception = KafkaException(KafkaError(KafkaError.BROKER_NOT_AVAILABLE))
    mock_producer_cls.return_value.produce.side_effect = kafka_exception

    transport = KafkaEventTransport(config)

    with pytest.raises(KafkaException) as raised:
        transport.send("TestEvent", b"{}", {})

    assert raised.value is kafka_exception


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_batch_expect_single_flush_for_two_sends(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport가 2건 발행 후 flush 1회로 배치를 확정하는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    mock_producer = MagicMock()
    mock_producer.flush.return_value = 0
    mock_producer_cls.return_value = mock_producer

    transport = KafkaEventTransport(config)
    transport.send("TestEvent", b"{}", {})
    transport.send("TestEvent", b"{}", {})
    transport.flush()

    assert mock_producer.produce.call_count == 2
    # The broker acknowledged both records in the first wait of the flush.
    mock_producer.flush.assert_called_once()
    # The second send reuses the topic the first one confirmed.
    mock_admin.list_topics.assert_called_once()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_stop_expect_queued_records_flushed(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션 종료 시 큐에 남은 레코드를 flush로 내보내는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    mock_producer = MagicMock()
    mock_producer_cls.return_value = mock_producer

    transport = KafkaEventTransport(config)
    transport.set_stop_event(Event())
    transport.start()
    transport.send("TestEvent", b"{}", {})
    mock_producer.flush.return_value = 0
    transport.stop()

    mock_producer.flush.assert_called_once_with(config.producer_close_timeout)


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_stop_broker_silent_expect_unsent_records_logged(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """종료 flush가 제한 시간 안에 끝나지 않으면 보내지 못한 레코드 수를 로그로 남긴다."""
    mock_producer = MagicMock()
    mock_producer.flush.return_value = 2
    mock_producer_cls.return_value = mock_producer

    transport = KafkaEventTransport(config)
    with caplog.at_level(logging.ERROR):
        transport.stop()

    assert (
        "Kafka event transport: 2 records still unsent after 10.0s of shutdown"
        in caplog.text
    )


@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_async_transport_init_expect_success(
    mock_admin_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """비동기 AsyncKafkaEventTransport가 올바르게 초기화되는지 검증한다."""
    transport = AsyncKafkaEventTransport(config)

    assert transport.config is config
    mock_admin_cls.assert_called_once_with(config.connection_configuration_dict)


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_expect_record_handed_to_started_producer(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """비동기 transport의 send가 시작된 producer에 레코드를 넘기는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin_cls.return_value = mock_admin

    mock_producer = AsyncMock()
    mock_producer.send.return_value = _delivered_record()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send(
        "TestEvent", b'{"key": "value"}', {"traceparent": "00-abc-def-01"}
    )

    mock_aio_producer_cls.assert_called_once_with(
        bootstrap_servers=config.bootstrap_servers,
        client_id=config.client_id,
        enable_idempotence=True,
        acks="all",
    )
    mock_producer.start.assert_awaited_once()
    mock_producer.send.assert_awaited_once_with(
        topic="TestEvent",
        value=b'{"key": "value"}',
        key=None,
        headers=[("traceparent", b"00-abc-def-01")],
    )
    mock_producer.stop.assert_not_awaited()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_message_too_large_expect_delivery_rejection(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """비동기 producer의 동기 레코드 크기 거부도 공통 예외로 변환한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    rejection = MessageSizeTooLargeError("Message exceeds max_request_size")
    mock_producer = AsyncMock()
    mock_producer.send.side_effect = rejection
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    with pytest.raises(EventDeliveryRejectedError) as raised:
        await transport.send("TestEvent", b"{}", {})

    assert raised.value.reasons == [str(rejection)]
    assert _claimed_deliveries() == []


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_transport_failures_expect_original_without_pending(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """연결·timeout send 장애는 원래 객체를 유지하고 delivery로 등록하지 않는다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    transport_failures = (
        KafkaConnectionError("Connection lost"),
        KafkaTimeoutError("Request timed out"),
    )
    for transport_failure in transport_failures:
        mock_producer.send.side_effect = transport_failure

        with pytest.raises((KafkaConnectionError, KafkaTimeoutError)) as raised:
            await transport.send("TestEvent", b"{}", {})

        assert raised.value is transport_failure
        assert _claimed_deliveries() == []


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_expect_no_broker_wait_before_flush(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """send가 broker ack를 기다리지 않아 두 레코드가 한 배치로 묶이는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    mock_producer = AsyncMock()
    mock_producer.send.side_effect = [_delivered_record(), _delivered_record()]
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.send("TestEvent", b"{}", {})

    assert mock_producer.send.await_count == 2
    mock_producer.flush.assert_not_awaited()

    await transport.flush()

    mock_aio_producer_cls.assert_called_once()
    mock_producer.flush.assert_awaited_once()
    assert _claimed_deliveries() == []


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_rejected_record_expect_broker_error_raised(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """broker가 거부한 레코드를 flush가 EventDeliveryRejectedError로 올리는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    record_rejection = MessageSizeTooLargeError("Message exceeds max_request_size")
    mock_producer = AsyncMock()
    mock_producer.send.side_effect = [
        _rejected_record(record_rejection),
        _delivered_record(),
    ]
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.send("TestEvent", b"{}", {})

    with pytest.raises(EventDeliveryRejectedError) as rejection:
        await transport.flush()

    assert rejection.value.reasons == [str(record_rejection)]


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_transport_failure_expect_original_error_propagated(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """delivery future의 연결 장애는 레코드 거부로 변환하지 않는다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    transport_failure = KafkaConnectionError("Connection lost")

    mock_producer = AsyncMock()
    mock_producer.send.return_value = _rejected_record(transport_failure)
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})

    with pytest.raises(KafkaConnectionError) as raised:
        await transport.flush()

    assert raised.value is transport_failure


@pytest.mark.asyncio
@pytest.mark.parametrize("transport_first", [False, True])
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_mixed_failures_expect_transport_failure_first(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
    *,
    transport_first: bool,
) -> None:
    """혼합 delivery 실패는 순서와 무관하게 transport 장애를 우선 보존한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    record_rejection = MessageSizeTooLargeError("Message exceeds max_request_size")
    transport_failure = KafkaConnectionError("Connection lost")
    failures = (
        (transport_failure, record_rejection)
        if transport_first
        else (record_rejection, transport_failure)
    )

    mock_producer = AsyncMock()
    mock_producer.send.side_effect = [_rejected_record(failure) for failure in failures]
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.send("TestEvent", b"{}", {})

    with pytest.raises(KafkaConnectionError) as raised:
        await transport.flush()

    assert raised.value is transport_failure
    assert _claimed_deliveries() == []

    mock_producer.send.side_effect = None
    mock_producer.send.return_value = _delivered_record()
    await transport.send("TestEvent", b"{}", {})
    await transport.flush()
    assert _claimed_deliveries() == []


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_concurrent_publishers_expect_rejection_to_its_own_sender(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동시 발행에서 거부된 레코드의 실패가 그 레코드를 보낸 발행자에게만 전달된다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    rejected_publisher_started = locks.Event()
    healthy_publisher_flushed = locks.Event()

    async def publish_rejected_record() -> None:
        """발행자 A: 거부될 레코드를 보내고, 동시 발행자가 flush를 마친 뒤 flush한다."""
        mock_producer.send.return_value = _rejected_record(
            MessageSizeTooLargeError("Message exceeds max_request_size")
        )
        await transport.send("TestEvent", b'{"sender": "rejected"}', {})
        rejected_publisher_started.set()
        await healthy_publisher_flushed.wait()
        await transport.flush()

    async def publish_healthy_record() -> None:
        """발행자 B: 정상 레코드를 보내고 먼저 flush한다."""
        await rejected_publisher_started.wait()
        mock_producer.send.return_value = _delivered_record()
        await transport.send("TestEvent", b'{"sender": "healthy"}', {})
        await transport.flush()
        healthy_publisher_flushed.set()

    healthy_publisher = create_task(publish_healthy_record())
    with pytest.raises(EventDeliveryRejectedError):
        await publish_rejected_record()
    await healthy_publisher


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_stop_async_expect_buffered_record_delivered_then_closed(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션 종료 시 남은 레코드를 내보낸 뒤 producer를 닫는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_producer.send.return_value = _delivered_record()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.stop_async()

    mock_producer.flush.assert_awaited_once()
    mock_producer.stop.assert_awaited_once()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_stop_async_with_rejected_record_expect_producer_closed(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """종료 시 마지막 레코드가 거부되어도 producer를 닫고 예외를 밖으로 내지 않는다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_producer.send.return_value = _rejected_record(
        MessageSizeTooLargeError("Message exceeds max_request_size")
    )
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.stop_async()

    mock_producer.stop.assert_awaited_once()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_stop_async_broker_silent_expect_stopped_within_timeout(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """브로커가 답하지 않아도 종료가 끝나고, 보내지 못한 레코드를 로그로 남긴다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    unanswered: Future[RecordMetadata] = get_running_loop().create_future()
    mock_producer = AsyncMock()
    mock_producer.send.return_value = unanswered
    mock_producer._message_accumulator = MagicMock(
        _batches={"TestEvent-0": [MagicMock(_msg_futures=[unanswered])]},
        _pending_batches=set(),
    )
    mock_producer._message_accumulator.fail_all.side_effect = lambda failure: (
        unanswered.set_exception(failure)
    )

    async def broker_never_answers() -> None:
        await locks.Event().wait()

    mock_producer.flush.side_effect = broker_never_answers
    mock_aio_producer_cls.return_value = mock_producer
    config.producer_close_timeout = 0.01

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    with caplog.at_level(logging.ERROR):
        await transport.stop_async()

    assert "Kafka event transport: dropped 1 records" in caplog.text
    assert "Failed to deliver records buffered at shutdown" in caplog.text
    assert isinstance(unanswered.exception(), KafkaTimeoutError)
    mock_producer.stop.assert_awaited_once()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_before_start_expect_not_running_error(
    mock_admin_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 transport를 시작하기 전 발행은 not-running 에러로 거부된다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    transport = AsyncKafkaEventTransport(config)

    with pytest.raises(EventTransportNotRunningError):
        await transport.send("TestEvent", b"{}", {})


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_after_stop_expect_not_running_error(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """종료 후 도착한 발행은 전달 실패가 아니라 not-running 에러로 구분된다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.stop_async()

    with pytest.raises(EventTransportNotRunningError):
        await transport.send("TestEvent", b"{}", {})
    with pytest.raises(EventTransportNotRunningError):
        await transport.flush()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_from_other_loop_expect_routed_to_producer_loop(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """producer를 만든 루프가 아닌 곳에서 발행해도 producer 루프로 라우팅됨을 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    producer_loop = new_event_loop()
    producer_loop_thread = Thread(target=producer_loop.run_forever, daemon=True)
    producer_loop_thread.start()
    try:
        run_coroutine_threadsafe(transport.start_async(), producer_loop).result()
        mock_producer.send.return_value = run_coroutine_threadsafe(
            _delivered_record_async(), producer_loop
        ).result()

        await transport.send("TestEvent", b"{}", {})
        await transport.flush()

        assert transport._running_producer.loop is producer_loop
        mock_producer.send.assert_awaited_once()
        mock_producer.flush.assert_awaited_once()
    finally:
        producer_loop.call_soon_threadsafe(producer_loop.stop)
        producer_loop_thread.join()
        producer_loop.close()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_start_async_with_sasl_config_expect_security_kwargs(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 producer 생성 시 SASL/security 설정을 aiokafka kwargs로 전달한다."""
    from spakky.plugins.kafka.common.constants import SPAKKY_KAFKA_CONFIG_ENV_PREFIX

    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}GROUP_ID", "test-group")
    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}CLIENT_ID", "secure-client")
    monkeypatch.setenv(
        f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}BOOTSTRAP_SERVERS", "secure:9093"
    )
    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}SECURITY_PROTOCOL", "SASL_SSL")
    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}SASL_MECHANISM", "PLAIN")
    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}SASL_USERNAME", "api-key")
    monkeypatch.setenv(f"{SPAKKY_KAFKA_CONFIG_ENV_PREFIX}SASL_PASSWORD", "api-secret")

    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer

    config = KafkaConnectionConfig()
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    mock_aio_producer_cls.assert_called_once_with(
        bootstrap_servers="secure:9093",
        client_id="secure-client",
        enable_idempotence=True,
        acks="all",
        security_protocol="SASL_SSL",
        sasl_mechanism="PLAIN",
        sasl_plain_username="api-key",
        sasl_plain_password="api-secret",
        ssl_context=ANY,
    )


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_with_partition_key_expect_encoded_key(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """동기 transport가 partition_key를 bytes key로 인코딩해 produce하는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin_cls.return_value = mock_admin

    mock_producer = MagicMock()
    mock_producer_cls.return_value = mock_producer

    transport = KafkaEventTransport(config)
    transport.send("TestEvent", b"{}", {}, "ORD-42")

    mock_producer.produce.assert_called_once_with(
        topic="TestEvent",
        value=b"{}",
        key=b"ORD-42",
        headers={},
        callback=transport._message_delivery_report,
    )


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_with_partition_key_expect_encoded_key(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """비동기 transport가 partition_key를 bytes key로 인코딩해 전송하는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin_cls.return_value = mock_admin

    mock_producer = AsyncMock()
    mock_producer.send.return_value = _delivered_record()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {}, "ORD-43")

    mock_producer.send.assert_awaited_once_with(
        topic="TestEvent",
        value=b"{}",
        key=b"ORD-43",
        headers=[],
    )


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_rejected_record_expect_broker_error_raised(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """delivery callback이 받은 거부를 flush가 예외로 올리는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    # flush() reports no record left in the queue: the broker acknowledged all.
    mock_producer_cls.return_value = MagicMock(**{"flush.return_value": 0})

    transport = KafkaEventTransport(config)
    transport.send("TestEvent", b"{}", {})
    transport._message_delivery_report(
        KafkaError(KafkaError.MSG_SIZE_TOO_LARGE), MagicMock()
    )

    with pytest.raises(EventDeliveryRejectedError):
        transport.flush()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_transport_failure_expect_kafka_error_propagated(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """delivery callback의 transport 장애는 원래 KafkaError를 보존한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    # flush() reports no record left in the queue: the broker acknowledged all.
    mock_producer_cls.return_value = MagicMock(**{"flush.return_value": 0})
    transport_failure = KafkaError(KafkaError._TRANSPORT)

    transport = KafkaEventTransport(config)
    transport._message_delivery_report(transport_failure, MagicMock())

    with pytest.raises(KafkaException) as raised:
        transport.flush()

    assert raised.value.args[0] is transport_failure

    transport.flush()


@pytest.mark.parametrize(
    "error_codes",
    [
        (KafkaError.MSG_SIZE_TOO_LARGE, KafkaError._TRANSPORT),
        (KafkaError._TRANSPORT, KafkaError.MSG_SIZE_TOO_LARGE),
    ],
)
@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_mixed_failures_expect_transport_failure_first(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
    error_codes: tuple[int, int],
) -> None:
    """혼합 callback 실패는 순서와 무관하게 transport 장애를 우선 보존한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    # flush() reports no record left in the queue: the broker acknowledged all.
    mock_producer_cls.return_value = MagicMock(**{"flush.return_value": 0})
    delivery_errors = [KafkaError(code) for code in error_codes]
    transport_failure = next(
        error for error in delivery_errors if error.code() == KafkaError._TRANSPORT
    )

    transport = KafkaEventTransport(config)
    for delivery_error in delivery_errors:
        transport._message_delivery_report(delivery_error, MagicMock())

    with pytest.raises(KafkaException) as raised:
        transport.flush()

    assert raised.value.args[0] is transport_failure

    transport.send("TestEvent", b"{}", {})
    transport.flush()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_after_rejection_expect_next_batch_unaffected(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """거부를 한 번 올린 뒤 다음 배치의 flush가 다시 실패하지 않는지 검증한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    # flush() reports no record left in the queue: the broker acknowledged all.
    mock_producer_cls.return_value = MagicMock(**{"flush.return_value": 0})

    transport = KafkaEventTransport(config)
    transport._message_delivery_report(
        KafkaError(KafkaError.MSG_SIZE_TOO_LARGE), MagicMock()
    )
    with pytest.raises(EventDeliveryRejectedError):
        transport.flush()

    transport.send("TestEvent", b"{}", {})
    transport.flush()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_topic_refused_expect_looked_up_again(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """broker가 토픽 생성을 거부하면 레코드는 보내고, 다음 send가 토픽을 다시 확인한다."""
    refused = MagicMock()
    refused.result.side_effect = KafkaException(
        KafkaError(KafkaError.TOPIC_AUTHORIZATION_FAILED)
    )
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin.create_topics.return_value = {"TestEvent": refused}
    mock_admin_cls.return_value = mock_admin

    transport = KafkaEventTransport(config)
    transport.send("TestEvent", b"{}", {})
    transport.send("TestEvent", b"{}", {})

    assert mock_admin.list_topics.call_count == 2
    assert mock_producer_cls.return_value.produce.call_count == 2


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_topic_unanswered_expect_timed_out_without_produce(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """broker가 토픽 조회에 답하지 않으면 send가 레코드를 넣지 않고 실패한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.side_effect = KafkaException(
        KafkaError(KafkaError._TIMED_OUT)
    )
    mock_admin_cls.return_value = mock_admin

    transport = KafkaEventTransport(config)

    with pytest.raises(KafkaException):
        transport.send("TestEvent", b"{}", {})

    mock_admin.list_topics.assert_called_once_with(
        timeout=config.topic_creation_timeout
    )
    mock_producer_cls.return_value.produce.assert_not_called()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_records_unacknowledged_expect_timed_out(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """제한 시간 안에 broker가 모든 레코드에 답하지 않으면 flush가 _TIMED_OUT으로 실패한다."""
    mock_producer_cls.return_value = MagicMock(**{"flush.return_value": 1})
    config.producer_delivery_timeout = 0.01
    transport = KafkaEventTransport(config)
    transport._message_delivery_report(
        KafkaError(KafkaError.MSG_SIZE_TOO_LARGE), MagicMock()
    )

    with pytest.raises(KafkaException) as raised:
        transport.flush()

    assert raised.value.args[0].code() == KafkaError._TIMED_OUT
    waits = [
        call.args[0] for call in mock_producer_cls.return_value.flush.call_args_list
    ]
    assert waits
    assert all(0 <= wait <= config.producer_delivery_timeout for wait in waits)
    # The timed-out flush reported the batch, so the next one starts clean.
    mock_producer_cls.return_value.flush.return_value = 0
    transport.flush()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_topic_lookup_blocked_expect_loop_keeps_running(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """토픽 조회가 막혀도 이벤트 루프는 계속 돌고, 확인한 토픽은 다시 조회하지 않는다."""
    lookup_started = Event()
    broker_answers = Event()

    def blocking_lookup(timeout: float) -> MagicMock:
        lookup_started.set()
        broker_answers.wait(timeout)
        metadata = MagicMock()
        metadata.topics.keys.return_value = {"TestEvent"}
        return metadata

    mock_admin = MagicMock()
    mock_admin.list_topics.side_effect = blocking_lookup
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_producer.send.side_effect = lambda **_: _delivered_record()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    sending = create_task(transport.send("TestEvent", b"{}", {}))
    loop = get_running_loop()
    # The loop runs the wait for the lookup itself, which a blocked loop cannot.
    await loop.run_in_executor(None, lookup_started.wait)
    assert not sending.done()
    broker_answers.set()
    await sending
    await transport.send("TestEvent", b"{}", {})

    mock_admin.list_topics.assert_called_once_with(
        timeout=config.topic_creation_timeout
    )
    assert mock_producer.send.await_count == 2


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_producer_never_takes_record_expect_timed_out(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """producer가 레코드를 받지 못하고 기다리면 send가 제한 시간에 KafkaTimeoutError로 실패한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin

    async def metadata_never_arrives(**_: object) -> Future[RecordMetadata]:
        await locks.Event().wait()
        raise AssertionError

    mock_producer = AsyncMock()
    mock_producer.send.side_effect = metadata_never_arrives
    mock_aio_producer_cls.return_value = mock_producer
    config.producer_delivery_timeout = 0.01

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()

    with pytest.raises(KafkaTimeoutError):
        await transport.send("TestEvent", b"{}", {})

    assert _claimed_deliveries() == []


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_broker_silent_expect_timed_out(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """broker가 답하지 않으면 flush가 제한 시간에 KafkaTimeoutError로 실패한다."""
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = {"TestEvent"}
    mock_admin_cls.return_value = mock_admin
    unanswered: Future[RecordMetadata] = get_running_loop().create_future()

    async def broker_never_answers() -> None:
        await locks.Event().wait()

    mock_producer = AsyncMock()
    mock_producer.send.return_value = unanswered
    mock_producer.flush.side_effect = broker_never_answers
    mock_aio_producer_cls.return_value = mock_producer
    config.producer_delivery_timeout = 0.01

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})

    with pytest.raises(KafkaTimeoutError):
        await transport.flush()

    assert _claimed_deliveries() == []


@pytest.mark.asyncio
async def test_retrieve_outcome_abandoned_delivery_fails_later_expect_no_unretrieved_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """flush가 포기한 레코드가 나중에 실패해도 asyncio가 회수되지 않은 예외로 로그하지 않는다."""
    abandoned: Future[RecordMetadata] = get_running_loop().create_future()
    abandoned.add_done_callback(_retrieve_outcome)

    abandoned.set_exception(KafkaTimeoutError())
    await sleep(0)
    del abandoned
    gc.collect()

    assert "exception was never retrieved" not in caplog.text


@pytest.mark.asyncio
async def test_retrieve_outcome_cancelled_delivery_expect_no_error() -> None:
    """flush가 포기한 레코드가 취소되면 결과를 꺼내지 않고 넘어간다."""
    abandoned: Future[RecordMetadata] = get_running_loop().create_future()
    abandoned.add_done_callback(_retrieve_outcome)

    abandoned.cancel()
    await sleep(0)

    assert abandoned.cancelled()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_topic_refused_expect_looked_up_again(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """broker가 토픽 생성을 거부하면 비동기 send도 레코드는 보내고, 다음 send가 토픽을 다시 확인한다."""
    refused = MagicMock()
    refused.result.side_effect = KafkaException(
        KafkaError(KafkaError.TOPIC_AUTHORIZATION_FAILED)
    )
    mock_admin = MagicMock()
    mock_admin.list_topics.return_value.topics.keys.return_value = set()
    mock_admin.create_topics.return_value = {"TestEvent": refused}
    mock_admin_cls.return_value = mock_admin
    mock_producer = AsyncMock()
    mock_producer.send.side_effect = lambda **_: _delivered_record()
    mock_aio_producer_cls.return_value = mock_producer

    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})
    await transport.send("TestEvent", b"{}", {})

    assert mock_admin.list_topics.call_count == 2
    assert mock_producer.send.await_count == 2


def _stopping_thread_event() -> Event:
    """Return the shutdown signal of an application that is stopping."""
    stop_event = Event()
    stop_event.set()
    return stop_event


def _stopping_task_event() -> locks.Event:
    """Return the shutdown signal of an application that is stopping (async)."""
    stop_event = locks.Event()
    stop_event.set()
    return stop_event


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_new_topic_while_stopping_expect_not_running_without_lookup(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 멈추는 중이면 동기 send가 확인하지 않은 토픽을 조회하지 않고 EventTransportNotRunningError로 거부한다."""
    transport = KafkaEventTransport(config)
    transport.set_stop_event(_stopping_thread_event())

    with pytest.raises(EventTransportNotRunningError):
        transport.send("TestEvent", b"{}", {})

    mock_admin_cls.return_value.list_topics.assert_not_called()
    mock_producer_cls.return_value.produce.assert_not_called()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_confirmed_topic_while_stopping_expect_produced(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 멈추는 중이어도 이미 확인한 토픽으로의 동기 send는 레코드를 producer에 넣는다."""
    mock_admin_cls.return_value.list_topics.return_value.topics.keys.return_value = {
        "TestEvent"
    }
    stop_event = Event()
    transport = KafkaEventTransport(config)
    transport.set_stop_event(stop_event)
    transport.send("TestEvent", b"first", {})
    stop_event.set()

    transport.send("TestEvent", b"second", {})

    assert mock_producer_cls.return_value.produce.call_count == 2
    mock_admin_cls.return_value.list_topics.assert_called_once()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_lookup_waiting_when_stop_signalled_expect_not_running(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """토픽 조회가 브로커를 기다리는 동안 정지 신호가 오면 동기 send가 조회를 기다리지 않고 EventTransportNotRunningError로 끝난다."""
    lookup_started = Event()
    broker_answers = Event()

    def blocking_lookup(timeout: float) -> MagicMock:
        lookup_started.set()
        broker_answers.wait(timeout)
        return MagicMock()

    mock_admin_cls.return_value.list_topics.side_effect = blocking_lookup
    stop_event = Event()
    transport = KafkaEventTransport(config)
    transport.set_stop_event(stop_event)
    failures: list[Exception] = []

    def send() -> None:
        try:
            transport.send("TestEvent", b"{}", {})
        except Exception as failure:
            failures.append(failure)

    sender = Thread(target=send)
    sender.start()
    lookup_started.wait()
    stop_event.set()
    sender.join()
    broker_answers.set()

    assert len(failures) == 1
    assert isinstance(failures[0], EventTransportNotRunningError)
    mock_producer_cls.return_value.produce.assert_not_called()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_unacknowledged_while_stopping_expect_not_running(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 멈추는 중이면 동기 flush가 producer_delivery_timeout을 다 기다리지 않고 EventTransportNotRunningError로 끝난다."""
    mock_producer_cls.return_value.flush.return_value = 1
    transport = KafkaEventTransport(config)
    transport.set_stop_event(_stopping_thread_event())
    transport._message_delivery_report(
        KafkaError(KafkaError.MSG_SIZE_TOO_LARGE), MagicMock()
    )

    with pytest.raises(EventTransportNotRunningError):
        transport.flush()

    # One short wait, not the whole producer_delivery_timeout.
    mock_producer_cls.return_value.flush.assert_called_once()
    assert (
        mock_producer_cls.return_value.flush.call_args.args[0]
        < config.producer_delivery_timeout
    )
    # The abandoned batch does not leak its rejection into the next flush.
    mock_producer_cls.return_value.flush.return_value = 0
    transport.flush()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_acknowledged_while_stopping_expect_success(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 멈추는 중이어도 브로커가 모든 레코드에 답하면 동기 flush는 성공한다."""
    mock_producer_cls.return_value.flush.return_value = 0
    transport = KafkaEventTransport(config)
    transport.set_stop_event(_stopping_thread_event())

    transport.flush()

    mock_producer_cls.return_value.flush.assert_called_once()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_flush_acknowledged_after_waits_expect_success(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """브로커가 여러 번의 짧은 기다림 뒤에 답해도, 정지 신호가 없으면 동기 flush는 성공한다."""
    mock_producer_cls.return_value.flush.side_effect = [2, 1, 0]
    transport = KafkaEventTransport(config)

    transport.flush()

    assert mock_producer_cls.return_value.flush.call_count == 3


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_new_topic_while_stopping_expect_not_running_without_lookup(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """애플리케이션이 멈추는 중이면 비동기 send가 확인하지 않은 토픽을 조회하지 않고 EventTransportNotRunningError로 거부한다."""
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer
    transport = AsyncKafkaEventTransport(config)
    transport.set_stop_event(_stopping_task_event())
    await transport.start_async()

    with pytest.raises(EventTransportNotRunningError):
        await transport.send("TestEvent", b"{}", {})

    mock_admin_cls.return_value.list_topics.assert_not_called()
    mock_producer.send.assert_not_awaited()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_send_lookup_waiting_when_stop_signalled_expect_not_running(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """토픽 조회가 브로커를 기다리는 동안 정지 신호가 오면 비동기 send가 조회를 기다리지 않고 EventTransportNotRunningError로 끝난다."""
    lookup_started = Event()
    broker_answers = Event()

    def blocking_lookup(timeout: float) -> MagicMock:
        lookup_started.set()
        broker_answers.wait(timeout)
        return MagicMock()

    mock_admin_cls.return_value.list_topics.side_effect = blocking_lookup
    mock_producer = AsyncMock()
    mock_aio_producer_cls.return_value = mock_producer
    stop_event = locks.Event()
    transport = AsyncKafkaEventTransport(config)
    transport.set_stop_event(stop_event)
    await transport.start_async()
    sending = create_task(transport.send("TestEvent", b"{}", {}))
    await get_running_loop().run_in_executor(None, lookup_started.wait)

    stop_event.set()
    with pytest.raises(EventTransportNotRunningError):
        await sending
    broker_answers.set()

    mock_producer.send.assert_not_awaited()


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_unanswered_when_stop_signalled_expect_not_running(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """flush가 브로커를 기다리는 동안 정지 신호가 오면 producer_delivery_timeout을 다 기다리지 않고 EventTransportNotRunningError로 끝나고, 그 레코드의 결과는 나중에 회수된다."""
    mock_admin_cls.return_value.list_topics.return_value.topics.keys.return_value = {
        "TestEvent"
    }
    unanswered: Future[RecordMetadata] = get_running_loop().create_future()
    stop_event = locks.Event()
    flush_cancelled = locks.Event()

    async def broker_never_answers_until_stopped() -> None:
        # The application starts stopping while the flush waits on the broker.
        stop_event.set()
        try:
            await locks.Event().wait()
        finally:
            flush_cancelled.set()

    mock_producer = AsyncMock()
    mock_producer.send.return_value = unanswered
    mock_producer.flush.side_effect = broker_never_answers_until_stopped
    mock_aio_producer_cls.return_value = mock_producer
    transport = AsyncKafkaEventTransport(config)
    transport.set_stop_event(stop_event)
    await transport.start_async()
    await transport.send("TestEvent", b"{}", {})

    with pytest.raises(EventTransportNotRunningError):
        await transport.flush()

    assert flush_cancelled.is_set()
    assert _claimed_deliveries() == []
    # The record fails later; its outcome is retrieved instead of logged as lost.
    unanswered.set_exception(KafkaTimeoutError())
    await sleep(0)
    assert unanswered.exception() is not None


@pytest.mark.asyncio
@patch("spakky.plugins.kafka.event.transport.AIOKafkaProducer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
async def test_async_transport_flush_waiting_caller_cancelled_expect_flush_cancelled(
    mock_admin_cls: MagicMock,
    mock_aio_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """flush를 기다리던 호출자가 취소되면 producer의 flush도 취소되고 남지 않는다."""
    flush_started = locks.Event()
    flush_cancelled = locks.Event()

    async def broker_never_answers() -> None:
        flush_started.set()
        try:
            await locks.Event().wait()
        finally:
            flush_cancelled.set()

    mock_producer = AsyncMock()
    mock_producer.flush.side_effect = broker_never_answers
    mock_aio_producer_cls.return_value = mock_producer
    transport = AsyncKafkaEventTransport(config)
    await transport.start_async()
    flushing = create_task(transport.flush())
    await flush_started.wait()

    flushing.cancel()
    with pytest.raises(CancelledError):
        await flushing

    assert flush_cancelled.is_set()


class _CountingStopEvent(Event):
    """Shutdown signal that is never set and reports how often it was read."""

    def __init__(self, reads_to_report: int) -> None:
        super().__init__()
        self._reads = 0
        self._reads_to_report = reads_to_report
        self.read_enough = Event()

    @override
    def is_set(self) -> bool:
        self._reads += 1
        if self._reads >= self._reads_to_report:
            self.read_enough.set()
        return super().is_set()


@patch("spakky.plugins.kafka.event.transport.Producer")
@patch("spakky.plugins.kafka.event.transport.AdminClient")
def test_sync_transport_send_lookup_answers_late_without_stop_expect_produced(
    mock_admin_cls: MagicMock,
    mock_producer_cls: MagicMock,
    config: KafkaConnectionConfig,
) -> None:
    """정지 신호가 없으면 동기 send가 늦게 답하는 토픽 조회를 끝까지 기다린 뒤 레코드를 producer에 넣는다."""
    # Read once before the lookup starts and once while it still waits.
    stop_event = _CountingStopEvent(reads_to_report=2)

    def late_lookup(timeout: float) -> MagicMock:
        stop_event.read_enough.wait(timeout)
        metadata = MagicMock()
        metadata.topics.keys.return_value = {"TestEvent"}
        return metadata

    mock_admin_cls.return_value.list_topics.side_effect = late_lookup
    transport = KafkaEventTransport(config)
    transport.set_stop_event(stop_event)

    transport.send("TestEvent", b"{}", {})

    assert stop_event.read_enough.is_set()
    mock_producer_cls.return_value.produce.assert_called_once()
