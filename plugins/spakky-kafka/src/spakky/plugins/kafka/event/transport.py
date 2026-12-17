from asyncio import (
    AbstractEventLoop,
    Future,
    create_task,
    gather,
    get_running_loop,
    locks,
    run_coroutine_threadsafe,
    wait,
    wrap_future,
)
from asyncio import timeout as within
from collections.abc import Coroutine
from concurrent.futures import Future as ConcurrentFuture
from concurrent.futures import TimeoutError as FutureTimeoutError
from contextvars import ContextVar
from logging import getLogger
from threading import Event
from time import monotonic
from typing import Any

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaTimeoutError, MessageSizeTooLargeError
from aiokafka.structs import RecordMetadata
from confluent_kafka import KafkaError, KafkaException, Message, Producer
from confluent_kafka.admin import AdminClient, NewTopic
from typing import override

from spakky.core.common.mutability import Immutable
from spakky.core.pod.annotations.pod import Pod
from spakky.core.service.interfaces.service import IAsyncService, IService
from spakky.event.error import (
    EventDeliveryRejectedError,
    EventTransportNotRunningError,
)
from spakky.event.event_publisher import (
    IAsyncEventTransport,
    IEventTransport,
)

from spakky.plugins.kafka.common.config import KafkaConnectionConfig
from spakky.plugins.kafka.event.shutdown import close_producer
from spakky.plugins.kafka.event.topics import start_topic_lookup

logger = getLogger(__name__)

_pending_deliveries: ContextVar[list[Future[RecordMetadata]] | None] = ContextVar(
    "spakky_kafka_pending_deliveries",
    default=None,
)
"""Records the publisher in this execution context handed over, awaiting its flush.

Publishers share the transport Pod, so delivery outcomes are tracked per execution
context (asyncio task or thread) instead of per transport. A publisher's flush then
reports exactly the records it sent, and never consumes the rejection belonging to a
publisher running next to it. send() and flush() of one batch therefore belong to the
same task — which is how the event bus and the outbox relay call them.
"""


_STOP_CHECK_INTERVAL = 0.05
"""Seconds a transport waits on the broker before it checks the shutdown signal again.

While the application stops, a transport gives up a flush or a topic lookup that
still waits on the broker, instead of waiting for its own timeout. The check runs
this often, so the transport notices the shutdown signal within this time.
"""


def _retrieve_outcome(delivery: Future[RecordMetadata]) -> None:
    """Retrieve the outcome of a delivery that no publisher awaits anymore.

    A flush that timed out or stopped at shutdown gives up on its records, which
    resolve later. Their failure is then reported by the flush or the stop, so
    asyncio must not log it again as an exception nobody retrieved.
    """
    if not delivery.cancelled():
        delivery.exception()


@Pod()
class KafkaEventTransport(IEventTransport, IService):
    """Synchronous Kafka event transport using confluent_kafka Producer.

    One producer is created with the transport and reused for every publish.
    send() only queues a record for the producer's own batching, so the transport
    flushes when the application stops, closing the window where a queued record
    would die with the process.
    """

    config: KafkaConnectionConfig
    admin: AdminClient
    producer: Producer
    _delivery_errors: list[KafkaError]
    _confirmed_topics: set[str]
    """Topics the broker confirmed exist, so send() does not look them up again."""
    _stop_event: Event
    """Application shutdown signal. Set while the application stops its services."""

    def __init__(self, config: KafkaConnectionConfig) -> None:
        """Initialize the Kafka producer with connection config."""
        self.config = config
        self.admin = AdminClient(self.config.connection_configuration_dict)
        self.producer = Producer(
            self.config.producer_configuration_dict,
            logger=logger,
        )
        self._delivery_errors = []
        self._confirmed_topics = set()
        self._stop_event = Event()

    def _create_topic(self, topic: str) -> None:
        """Create the topic once, waiting at most `topic_creation_timeout`.

        While the application stops, no new lookup starts, and a lookup that
        still waits on the broker is given up.

        Raises:
            EventTransportNotRunningError: The application is stopping.
        """
        if topic in self._confirmed_topics:
            return
        if self._stop_event.is_set():
            raise EventTransportNotRunningError
        lookup = start_topic_lookup(
            self.admin,
            NewTopic(
                topic=topic,
                num_partitions=self.config.number_of_partitions,
                replication_factor=self.config.replication_factor,
            ),
            self.config.topic_creation_timeout,
        )
        if self._await_lookup(lookup):
            self._confirmed_topics.add(topic)

    def _await_lookup(self, lookup: ConcurrentFuture[bool]) -> bool:
        """Wait for a topic lookup until it ends or the application stops.

        Raises:
            EventTransportNotRunningError: The application is stopping.
        """
        while True:
            try:
                return lookup.result(timeout=_STOP_CHECK_INTERVAL)
            except FutureTimeoutError:
                if self._stop_event.is_set():
                    raise EventTransportNotRunningError from None

    def _flush_until_stopping(self, timeout: float) -> int:
        """Flush for at most `timeout` seconds, or until the application stops.

        Returns:
            The number of records still unacknowledged when the flush ended.

        Raises:
            EventTransportNotRunningError: The application is stopping, and the
                broker has not acknowledged every record yet.
        """
        deadline = monotonic() + timeout
        while True:
            remaining = deadline - monotonic()
            undelivered = self.producer.flush(
                max(0.0, min(_STOP_CHECK_INTERVAL, remaining))
            )
            if not undelivered or remaining <= _STOP_CHECK_INTERVAL:
                return undelivered
            if self._stop_event.is_set():
                raise EventTransportNotRunningError

    def _message_delivery_report(
        self,
        error: KafkaError | None,
        message: Message,
    ) -> None:
        if error is not None:
            logger.error(f"Message delivery failed: {error}")
            # confluent_kafka reports both record rejections and transport
            # failures here. Keep the KafkaError so flush() can preserve that
            # distinction instead of charging every failure to the record.
            self._delivery_errors.append(error)
        else:
            logger.info(
                f"Message delivered to {message.topic()} [{message.partition()}] at offset {message.offset()}"
            )

    @override
    def set_stop_event(self, stop_event: Event) -> None:
        """Keep the application shutdown signal.

        Once it is set, a flush or a topic lookup stops waiting on the broker,
        and send() does not start a new topic lookup.
        """
        self._stop_event = stop_event

    @override
    def start(self) -> None:
        """Open nothing: the producer is created together with the transport."""

    @override
    def stop(self) -> None:
        """Deliver records still queued in the producer before the process exits.

        The flush waits at most `producer_close_timeout` seconds, so an
        unreachable broker cannot block shutdown. Records still queued then are
        reported in an error log.
        """
        undelivered = self.producer.flush(self.config.producer_close_timeout)
        if undelivered:
            logger.error(
                f"Kafka event transport: {undelivered} records still unsent "
                f"after {self.config.producer_close_timeout}s of shutdown"
            )

    @override
    def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        """Hand a pre-serialized event payload to the Kafka producer queue.

        The payload is queued for the producer's own batching and is confirmed
        only by flush(), which the caller invokes at the end of its batch. The
        first send to a topic creates the topic when it is missing, waiting at
        most `topic_creation_timeout` for the broker. While the application
        stops, send() does not look up a topic it has not confirmed yet.

        Args:
            event_name: Topic name (typically the event class name).
            payload: Pre-serialized JSON bytes.
            headers: Metadata headers for trace propagation.
            partition_key: Key routing the message to one partition. None lets
                Kafka assign partitions round-robin.

        Raises:
            EventTransportNotRunningError: The application is stopping, and the
                topic is not confirmed yet. The record is not queued.
            EventDeliveryRejectedError: The producer rejected this record as too
                large.
            BufferError: The local producer queue is full.
            KafkaException: A different synchronous Kafka failure occurred, or
                the broker did not confirm the topic within
                `topic_creation_timeout`.
        """
        self._create_topic(topic=event_name)
        try:
            self.producer.produce(
                topic=event_name,
                value=payload,
                key=partition_key.encode() if partition_key is not None else None,
                headers=dict(headers),
                callback=self._message_delivery_report,
            )
        except KafkaException as error:
            rejected_records = [
                reason
                for reason in error.args
                if isinstance(reason, KafkaError)
                and reason.code() == KafkaError.MSG_SIZE_TOO_LARGE
            ]
            if not rejected_records:
                raise
            raise EventDeliveryRejectedError(
                [str(reason) for reason in rejected_records]
            ) from error
        self.producer.poll(0)

    @override
    def flush(self) -> None:
        """Block until the producer has sent every queued record.

        The flush waits at most `producer_delivery_timeout` seconds. When the
        broker has not acknowledged every queued record by then, the flush fails
        as a transport-wide `KafkaException` with code `_TIMED_OUT`. The records
        stay queued in the producer, so a later flush or the stop can still
        deliver them; a caller that sends them again delivers at least once.

        A message-size rejection collected by the delivery callback is raised as
        `EventDeliveryRejectedError`. Other callback errors remain transport-wide
        `KafkaException` failures, so callers do not charge them to a record.

        While the application stops, the flush stops waiting on the broker. The
        records stay queued, and the stop delivers what the broker still takes.

        Raises:
            EventTransportNotRunningError: The application is stopping, and the
                broker has not acknowledged every record yet.
            EventDeliveryRejectedError: The broker refused a record as too large.
            KafkaException: Delivery failed for a transport-wide Kafka error, or
                the broker did not acknowledge every record within
                `producer_delivery_timeout`.
        """
        try:
            undelivered = self._flush_until_stopping(
                self.config.producer_delivery_timeout
            )
        except EventTransportNotRunningError:
            self._delivery_errors = []
            raise
        delivery_errors = self._delivery_errors
        self._delivery_errors = []
        if undelivered:
            raise KafkaException(
                KafkaError(
                    KafkaError._TIMED_OUT,
                    f"{undelivered} records still unacknowledged after "
                    f"{self.config.producer_delivery_timeout}s of flush",
                )
            )
        if not delivery_errors:
            return
        transport_errors = [
            error
            for error in delivery_errors
            if error.code() != KafkaError.MSG_SIZE_TOO_LARGE
        ]
        if transport_errors:
            raise KafkaException(transport_errors[0])
        raise EventDeliveryRejectedError([str(error) for error in delivery_errors])


class _LoopBoundProducer(Immutable):
    """A running producer together with the event loop that owns it."""

    producer: AIOKafkaProducer
    """Producer opened at application start."""

    loop: AbstractEventLoop
    """Event loop the producer was created on and must be driven from."""


@Pod()
class AsyncKafkaEventTransport(IAsyncEventTransport, IAsyncService):
    """Asynchronous Kafka event transport using aiokafka AIOKafkaProducer.

    The producer lives as long as the application: it is opened when the
    application starts services and closed when the application stops them.
    A producer per publish would reopen the broker connection every time, defeat
    batching, and reset the idempotent producer sequence, which is bound to a
    producer instance lifetime.

    send() hands a record over without waiting for its broker acknowledgement, so
    consecutive publishes fill one batch; flush() sends the batch out and reports
    whichever record the broker rejected. A publisher only ever learns the outcome
    of the records it handed over itself, because concurrent publishers share this
    Pod and one publisher's flush must not swallow another's rejected record.

    aiokafka binds a producer to the event loop that created it, while the
    ApplicationContext runs its services on an internal event loop of its own.
    Publishers living on another loop (HTTP request handlers, tests) therefore
    have their producer calls routed back to the producer's own loop.
    """

    config: KafkaConnectionConfig
    admin: AdminClient
    _running: _LoopBoundProducer | None
    """Producer bound to its loop while the application runs, None outside it."""
    _confirmed_topics: set[str]
    """Topics the broker confirmed exist, so send() does not look them up again."""
    _stop_event: locks.Event
    """Application shutdown signal. Set while the application stops its services.

    Publishers on other event loops read it too, so the transport only checks
    whether it is set and never waits on it.
    """

    def __init__(self, config: KafkaConnectionConfig) -> None:
        """Initialize the async Kafka transport with connection config."""
        self.config = config
        self.admin = AdminClient(self.config.connection_configuration_dict)
        self._running = None
        self._confirmed_topics = set()
        self._stop_event = locks.Event()

    async def _create_topic(self, topic: str) -> None:
        """Create the topic once, waiting at most `topic_creation_timeout`.

        The admin client blocks its calling thread until the broker answers, so
        it runs on a worker thread and the event loop keeps running meanwhile.
        While the application stops, no new lookup starts, and a lookup that
        still waits on the broker is given up.

        Raises:
            EventTransportNotRunningError: The application is stopping.
        """
        if topic in self._confirmed_topics:
            return
        if self._stop_event.is_set():
            raise EventTransportNotRunningError
        lookup = wrap_future(
            start_topic_lookup(
                self.admin,
                NewTopic(
                    topic=topic,
                    num_partitions=self.config.number_of_partitions,
                    replication_factor=self.config.replication_factor,
                ),
                self.config.topic_creation_timeout,
            )
        )
        if await self._until_stopping(lookup):
            self._confirmed_topics.add(topic)

    async def _until_stopping[ResultT](
        self, waiting: Future[ResultT], timeout: float | None = None
    ) -> ResultT:
        """Await `waiting` until it ends, `timeout` passes, or the application stops.

        `waiting` is cancelled when the wait ends early.

        Raises:
            TimeoutError: `timeout` seconds passed first.
            EventTransportNotRunningError: The application is stopping.
        """
        deadline = None if timeout is None else monotonic() + timeout
        try:
            while not waiting.done():
                interval = _STOP_CHECK_INTERVAL
                if deadline is not None:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    interval = min(interval, remaining)
                await wait({waiting}, timeout=interval)
                if not waiting.done() and self._stop_event.is_set():
                    raise EventTransportNotRunningError
        finally:
            if not waiting.done():
                waiting.cancel()
                await wait({waiting})
        return waiting.result()

    @property
    def _running_producer(self) -> _LoopBoundProducer:
        """Return the running producer, refusing to publish into a closed one."""
        if self._running is None:
            raise EventTransportNotRunningError
        return self._running

    async def _on_producer_loop[ResultT](
        self,
        # Coroutine send and yield types are opaque asyncio internals.
        producer_call: Coroutine[Any, Any, ResultT],
        producer_loop: AbstractEventLoop,
    ) -> ResultT:
        """Await a producer call on the event loop that owns the producer."""
        if get_running_loop() is producer_loop:
            return await producer_call
        return await wrap_future(run_coroutine_threadsafe(producer_call, producer_loop))

    @staticmethod
    def _record_delivery(delivery: Future[RecordMetadata]) -> None:
        """Attribute a handed-over record to the publisher that sent it."""
        deliveries = _pending_deliveries.get()
        if deliveries is None:
            deliveries = []
            _pending_deliveries.set(deliveries)
        deliveries.append(delivery)

    @staticmethod
    def _claim_deliveries() -> list[Future[RecordMetadata]]:
        """Take the records this publisher handed over since its previous flush."""
        deliveries = _pending_deliveries.get()
        if deliveries is None:
            return []
        _pending_deliveries.set([])
        return deliveries

    async def _confirm_deliveries(
        self,
        producer: AIOKafkaProducer,
        deliveries: list[Future[RecordMetadata]],
    ) -> None:
        """Send buffered batches out and report what the broker refused.

        Only the claimed records are awaited. Records another publisher handed
        over stay with that publisher, so a rejection is reported to whoever sent
        the record rather than to whoever happened to flush first.

        A failure of the flush itself propagates as it comes: the client could
        not talk to the broker, which is no single record's fault. A delivery
        future's `MessageSizeTooLargeError` is attributable to its record and is
        raised as `EventDeliveryRejectedError`; every other future failure keeps
        its original type as a transport-wide failure.

        The flush waits at most `producer_delivery_timeout` seconds. When it runs
        out, the flush fails with `KafkaTimeoutError`, a transport-wide failure.
        The records stay with the producer, which can still deliver them later.
        While the application stops, the flush stops waiting on the broker, and
        the stop delivers what the broker still takes.

        Raises:
            EventTransportNotRunningError: The application is stopping, and the
                broker has not acknowledged every buffered record yet.
            EventDeliveryRejectedError: The broker refused at least one record
                as too large.
            aiokafka.errors.KafkaTimeoutError: The broker did not acknowledge
                every buffered record within `producer_delivery_timeout`.
        """
        timeout = self.config.producer_delivery_timeout
        try:
            await self._until_stopping(create_task(producer.flush()), timeout)
        except TimeoutError as error:
            for delivery in deliveries:
                delivery.add_done_callback(_retrieve_outcome)
            raise KafkaTimeoutError(
                f"Broker did not acknowledge buffered records within {timeout}s"
            ) from error
        except EventTransportNotRunningError:
            for delivery in deliveries:
                delivery.add_done_callback(_retrieve_outcome)
            raise
        await self._raise_failed_deliveries(deliveries)

    @staticmethod
    async def _raise_failed_deliveries(
        deliveries: list[Future[RecordMetadata]],
    ) -> None:
        """Raise what the broker refused among records the producer sent out.

        Raises:
            EventDeliveryRejectedError: The broker refused at least one record
                as too large.
        """
        outcomes = await gather(*deliveries, return_exceptions=True)
        # Every outcome is retrieved before raising, so a second rejected record
        # does not linger as an unretrieved exception.
        failures = [
            outcome for outcome in outcomes if isinstance(outcome, BaseException)
        ]
        if not failures:
            return
        transport_failures = [
            failure
            for failure in failures
            if not isinstance(failure, MessageSizeTooLargeError)
        ]
        if transport_failures:
            raise transport_failures[0]
        raise EventDeliveryRejectedError([str(failure) for failure in failures]) from (
            failures[0]
        )

    @override
    def set_stop_event(self, stop_event: locks.Event) -> None:
        """Keep the application shutdown signal.

        Once it is set, a flush or a topic lookup stops waiting on the broker,
        and send() does not start a new topic lookup.
        """
        self._stop_event = stop_event

    @override
    async def start_async(self) -> None:
        """Open the producer that serves every publish until the application stops."""
        producer = AIOKafkaProducer(**self.config.async_producer_configuration_dict)
        await producer.start()
        self._running = _LoopBoundProducer(producer=producer, loop=get_running_loop())

    @override
    async def stop_async(self) -> None:
        """Deliver what is still buffered, then close the producer.

        Each step waits at most `producer_close_timeout` seconds for the broker.

        The transport stops accepting publishes before the producer closes, so a
        service still running during shutdown is told the transport stopped
        instead of being handed a delivery failure.
        """
        running = self._running_producer
        self._running = None
        await self._on_producer_loop(
            self._close_producer(running.producer, self._claim_deliveries()),
            running.loop,
        )

    async def _close_producer(
        self,
        producer: AIOKafkaProducer,
        deliveries: list[Future[RecordMetadata]],
    ) -> None:
        """Deliver outstanding records, then close the producer regardless.

        The producer delivers whatever any publisher left buffered, bounded by
        `producer_close_timeout`, so an unreachable broker cannot block shutdown.
        Records still unacknowledged then are dropped with an error log. Only the
        records this context claimed can have their outcome inspected here.
        """
        await close_producer(
            producer,
            self.config.producer_close_timeout,
            owner="Kafka event transport",
        )
        try:
            await self._raise_failed_deliveries(deliveries)
        except Exception:
            logger.exception("Failed to deliver records buffered at shutdown")

    @override
    async def send(
        self,
        event_name: str,
        payload: bytes,
        headers: dict[str, str],
        partition_key: str | None = None,
    ) -> None:
        """Hand a pre-serialized event payload to the long-lived Kafka producer.

        The record joins the producer's current batch and is confirmed only by
        flush(), which the caller invokes at the end of its batch.

        Args:
            event_name: Topic name (typically the event class name).
            payload: Pre-serialized JSON bytes.
            headers: Metadata headers for trace propagation.
            partition_key: Key routing the message to one partition. None lets
                Kafka assign partitions round-robin.

        The first send to a topic creates the topic when it is missing, waiting
        at most `topic_creation_timeout` for the broker on a worker thread.
        While the application stops, send() does not look up a topic it has not
        confirmed yet. The
        producer then gets at most `producer_delivery_timeout` to take the
        record, which it spends only while it waits for the topic's metadata or
        for room in its buffer.

        Raises:
            EventTransportNotRunningError: When the application has not started
                the transport's producer, has already stopped it, or is stopping
                while the topic is not confirmed yet.
            EventDeliveryRejectedError: The producer rejected this record as too
                large.
            confluent_kafka.KafkaException: The broker did not confirm the topic
                within `topic_creation_timeout`.
            aiokafka.errors.KafkaTimeoutError: The producer did not take the
                record within `producer_delivery_timeout`.
            aiokafka.errors.KafkaError: Any producer failure not attributable to
                this record's size, propagated without conversion.
        """
        await self._create_topic(topic=event_name)
        running = self._running_producer
        try:
            delivery = await self._on_producer_loop(
                self._hand_over(
                    running.producer,
                    topic=event_name,
                    value=payload,
                    key=partition_key.encode() if partition_key is not None else None,
                    headers=[(k, v.encode()) for k, v in headers.items()],
                ),
                running.loop,
            )
        except MessageSizeTooLargeError as error:
            raise EventDeliveryRejectedError([str(error)]) from error
        self._record_delivery(delivery)

    async def _hand_over(
        self,
        producer: AIOKafkaProducer,
        *,
        topic: str,
        value: bytes,
        key: bytes | None,
        headers: list[tuple[str, bytes]],
    ) -> Future[RecordMetadata]:
        """Give one record to the producer within `producer_delivery_timeout`.

        Cancelling `AIOKafkaProducer.send()` before it returns keeps the record
        from being sent, so a timed-out record is never delivered later.

        Raises:
            aiokafka.errors.KafkaTimeoutError: The producer did not take the
                record in time.
        """
        timeout = self.config.producer_delivery_timeout
        try:
            async with within(timeout):
                return await producer.send(
                    topic=topic, value=value, key=key, headers=headers
                )
        except TimeoutError as error:
            raise KafkaTimeoutError(
                f"Producer did not take a record for {topic} within {timeout}s"
            ) from error

    @override
    async def flush(self) -> None:
        """Block until the producer sent every record this publisher handed over.

        Raises:
            EventTransportNotRunningError: When the application has not started
                the transport's producer, has already stopped it, or is stopping
                while the broker has not acknowledged every record yet.
            EventDeliveryRejectedError: When the broker rejected one or more of
                this publisher's records as too large. Any other delivery failure
                keeps its original exception type.
        """
        running = self._running_producer
        await self._on_producer_loop(
            self._confirm_deliveries(running.producer, self._claim_deliveries()),
            running.loop,
        )
