"""Bounded check and creation of the topic an event transport sends to.

`AdminClient.list_topics()` waits forever when it gets no timeout, and the
futures of `AdminClient.create_topics()` resolve only when the broker answers.
So both calls get one shared deadline here, and a broker that does not answer
turns into a `KafkaException` instead of a call that never returns.
"""

from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeoutError
from logging import getLogger
from threading import Thread
from time import monotonic

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

logger = getLogger(__name__)

_UNANSWERED_CODES = frozenset({KafkaError._TIMED_OUT, KafkaError.REQUEST_TIMED_OUT})
"""Error codes that mean the broker did not answer, not that it refused."""


def _timed_out(topic: str, timeout: float) -> KafkaException:
    """Build the failure raised when the broker did not answer in time."""
    return KafkaException(
        KafkaError(
            KafkaError._TIMED_OUT,
            f"Broker did not confirm topic {topic} within {timeout}s",
        )
    )


def ensure_topic(admin: AdminClient, new_topic: NewTopic, timeout: float) -> bool:
    """Create `new_topic` when it does not exist, within `timeout` seconds in all.

    Listing the topics and creating the missing one share the one deadline.
    A topic another client created at the same time counts as existing.

    Args:
        admin: Admin client of the transport.
        new_topic: Topic to look up, with the settings to create it with.
        timeout: Seconds the lookup and the creation together wait for the broker.

    Returns:
        True when the topic exists. False when the broker refused to create it.
        The refusal is logged, and the caller sends anyway, as it did before
        topic creation was awaited: a broker that creates topics on first use
        can still accept the record.

    Raises:
        KafkaException: The broker did not answer within `timeout`, or the
            client failed before the broker could answer.
    """
    deadline = monotonic() + timeout
    existing_topics: set[str] = set(admin.list_topics(timeout=timeout).topics.keys())
    if new_topic.topic in existing_topics:
        return True
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _timed_out(new_topic.topic, timeout)
    futures = admin.create_topics(
        [new_topic], operation_timeout=remaining, request_timeout=remaining
    )
    try:
        futures[new_topic.topic].result(timeout=remaining)
    except FutureTimeoutError as error:
        raise _timed_out(new_topic.topic, timeout) from error
    except KafkaException as error:
        reason = error.args[0]
        if not isinstance(reason, KafkaError):
            raise
        if reason.code() == KafkaError.TOPIC_ALREADY_EXISTS:
            return True
        # A negative code is a local client failure such as a lost connection.
        if reason.code() in _UNANSWERED_CODES or reason.code() < 0:
            raise
        logger.error(f"Broker refused to create topic {new_topic.topic}: {reason}")
        return False
    return True


def _resolve_lookup(
    lookup: Future[bool], admin: AdminClient, new_topic: NewTopic, timeout: float
) -> None:
    """Run `ensure_topic` and put its outcome on `lookup`."""
    if not lookup.set_running_or_notify_cancel():
        return
    try:
        lookup.set_result(ensure_topic(admin, new_topic, timeout))
    except BaseException as error:
        lookup.set_exception(error)


def start_topic_lookup(
    admin: AdminClient, new_topic: NewTopic, timeout: float
) -> Future[bool]:
    """Run `ensure_topic` on a daemon thread and return its pending outcome.

    The admin client blocks its calling thread until the broker answers, and
    the call cannot be interrupted. A caller that waits on the returned future
    can therefore stop waiting when the application stops, and leave the thread
    to end on its own deadline. The thread is a daemon, so it does not keep the
    process alive after the application stopped.

    Args:
        admin: Admin client of the transport.
        new_topic: Topic to look up, with the settings to create it with.
        timeout: Seconds the lookup and the creation together wait for the broker.

    Returns:
        A future with the result of `ensure_topic`, or the error it raised.
    """
    lookup: Future[bool] = Future()
    Thread(
        target=_resolve_lookup,
        args=(lookup, admin, new_topic, timeout),
        name=f"kafka-topic-lookup-{new_topic.topic}",
        daemon=True,
    ).start()
    return lookup
