"""Bounded close of an `aiokafka` producer.

An idempotent `AIOKafkaProducer` never expires a batch it already handed to a
partition leader: `Sender._can_retry` retries it until the broker answers, so
`flush()` and `stop()` never return while the broker is unreachable. `aiokafka`
offers no delivery timeout and no timeout on `stop()`, so the close is bounded
here instead.
"""

from asyncio import timeout as within
from logging import getLogger

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaTimeoutError

logger = getLogger(__name__)


def _drop_buffered_records(producer: AIOKafkaProducer) -> int:
    """Fail every record the producer still holds and return how many there were.

    The record futures resolve with `KafkaTimeoutError`, so a publisher still
    awaiting one is told the record was not delivered. With no batch left to
    wait for, `stop()` no longer blocks on the accumulator.

    `aiokafka` has no public call for this. `MessageAccumulator.fail_all` is what
    its own sender runs when the sender task dies.
    """
    accumulator = producer._message_accumulator
    batches = [
        *(batch for queue in accumulator._batches.values() for batch in queue),
        *accumulator._pending_batches,
    ]
    dropped = sum(len(batch._msg_futures) for batch in batches)
    accumulator.fail_all(KafkaTimeoutError())
    return dropped


async def close_producer(
    producer: AIOKafkaProducer, timeout: float, *, owner: str
) -> None:
    """Deliver what the producer buffered, then close it, each step within `timeout`.

    1. `flush()` gets `timeout` seconds. When the broker does not acknowledge
       every buffered record in time, the remaining records are failed and an
       error log reports how many were dropped.
    2. `stop()` gets `timeout` seconds more. When it does not finish, it is
       cancelled, which also cancels the sender task, and the connections are
       closed directly.

    Closing therefore takes at most twice `timeout` while the broker does not
    answer, and only as long as the broker needs while it does.

    Args:
        producer: The started producer to close.
        timeout: Seconds each step waits for the broker.
        owner: Who owns the producer, named in the logs.
    """
    try:
        async with within(timeout):
            await producer.flush()
    except TimeoutError:
        dropped = _drop_buffered_records(producer)
        logger.error(
            f"{owner}: dropped {dropped} records the broker did not acknowledge "
            f"within {timeout}s of shutdown"
        )
    try:
        async with within(timeout):
            await producer.stop()
    except TimeoutError:
        logger.error(
            f"{owner}: producer did not close within {timeout}s; "
            "closing its connections"
        )
        await producer.client.close()
