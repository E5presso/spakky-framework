"""Bounded close of an `aiokafka` producer.

An idempotent `AIOKafkaProducer` never expires a batch it already handed to a
partition leader: `Sender._can_retry` retries it until the broker answers, so
`flush()` and `stop()` never return while the broker is unreachable. `aiokafka`
offers no delivery timeout and no timeout on `stop()`, so the close is bounded
here instead.
"""

from asyncio import CancelledError, Task, create_task, wait
from asyncio import timeout as within
from logging import getLogger
from time import monotonic

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaTimeoutError

logger = getLogger(__name__)

_STOP_AFTER_CANCEL_TIMEOUT = 1.0
"""Seconds `stop()` gets to return after its records were failed and its sender cancelled.

`stop()` then waits on no broker, only on the producer's own tasks, which end
right after the cancellation. The time is short and fixed, so it does not add
another `timeout` to the close.
"""


def _drop_buffered_records(
    producer: AIOKafkaProducer, timeout: float, owner: str
) -> None:
    """Fail every record the producer still holds and log how many there were.

    The record futures resolve with `KafkaTimeoutError`, so a publisher still
    awaiting one is told the record was not delivered. With no batch left to
    wait for, `stop()` no longer blocks on the accumulator.

    `aiokafka` has no public call for this. `MessageAccumulator.fail_all` is what
    its own sender runs when the sender task dies. The private names read here
    (`AIOKafkaProducer._message_accumulator`, `MessageAccumulator._batches`,
    `MessageAccumulator._pending_batches`, `MessageAccumulator.fail_all`,
    `MessageBatch._msg_futures`) exist in aiokafka 0.13.0, 0.14.0 and 0.15.0.
    When a later version changes them, or failing the records raises any other
    error, the error is logged instead, and the close goes on to stop the
    producer and close its connections. Cancellation is not caught.
    """
    try:
        accumulator = producer._message_accumulator
        batches = [
            *(batch for queue in accumulator._batches.values() for batch in queue),
            *accumulator._pending_batches,
        ]
        dropped = sum(len(batch._msg_futures) for batch in batches)
        accumulator.fail_all(KafkaTimeoutError())
    except Exception:
        logger.exception(f"{owner}: cannot fail the records the producer still holds")
        return
    logger.error(
        f"{owner}: dropped {dropped} records the broker did not acknowledge "
        f"within {timeout}s of shutdown"
    )


def _cancel_sender(producer: AIOKafkaProducer, owner: str) -> None:
    """Cancel the task that sends the producer's batches to the brokers.

    `stop()` waits on the sender task through `asyncio.wait`, and cancelling a
    task blocked in `asyncio.wait` does not cancel the tasks it waits on. So the
    sender task is cancelled here. `stop()` itself cancels it once more, which
    also cancels the request the sender still waits for. `Sender.sender_task` is
    public, but the producer keeps the sender in the private `_sender`, which
    exists in aiokafka 0.13.0, 0.14.0 and 0.15.0. When a later version changes
    it, the error is logged instead.
    """
    try:
        sender_task = producer._sender.sender_task
    except AttributeError:
        logger.exception(
            f"{owner}: cannot cancel the producer's sender task; "
            "the aiokafka internals this close reads have changed"
        )
        return
    if sender_task is not None:
        sender_task.cancel()


async def _finished_within(task: Task[None], timeout: float) -> bool:
    """Wait up to `timeout` seconds for `task` without cancelling it."""
    done, _ = await wait({task}, timeout=timeout)
    return task in done


async def close_producer(
    producer: AIOKafkaProducer, timeout: float, *, owner: str
) -> None:
    """Deliver what the producer buffered, then close it, all within `timeout`.

    1. `flush()` and `stop()` share one deadline, `timeout` seconds from the
       call. When the broker does not acknowledge every buffered record before
       the deadline, the remaining records are failed and an error log reports
       how many were dropped. `stop()` gets what is left of the deadline.
    2. When `stop()` does not finish by the deadline, the records it still waits
       for are failed and the sender task is cancelled. Cancelling `stop()`
       instead would leave the sender task and the task that closes the
       accumulator running, because `stop()` waits on them through
       `asyncio.wait`. With no record left and the sender cancelled, `stop()`
       waits on no broker and returns, leaving no task behind. It gets
       `_STOP_AFTER_CANCEL_TIMEOUT` seconds for this. When it still does not
       finish, it is cancelled and an error log reports that tasks of the
       producer may still run. Then the connections are closed directly.

    Closing therefore takes at most `timeout` plus `_STOP_AFTER_CANCEL_TIMEOUT`,
    plus the time to close the connections, while the broker does not answer.
    While the broker answers, closing takes only as long as the broker needs.

    When the caller is cancelled during any step, the remaining records are
    failed and the sender task is cancelled. `stop()` then gets
    `_STOP_AFTER_CANCEL_TIMEOUT` seconds to return, is started first when the
    flush was cancelled, and is cancelled and awaited when it does not return.
    When `stop()` did not return normally, the connections are closed directly.
    Then the cancellation is raised again.

    Args:
        producer: The started producer to close.
        timeout: Seconds the flush and the stop together wait for the broker.
        owner: Who owns the producer, named in the logs.
    """
    deadline = monotonic() + timeout
    stopping: Task[None] | None = None
    stopped = False
    try:
        try:
            async with within(timeout):
                await producer.flush()
        except TimeoutError:
            _drop_buffered_records(producer, timeout, owner)
        stopping = create_task(producer.stop())
        if await _finished_within(stopping, max(0.0, deadline - monotonic())):
            stopping.result()
            stopped = True
            return
        logger.error(
            f"{owner}: producer did not close within {timeout}s; "
            "dropping its records and cancelling its sender"
        )
        _drop_buffered_records(producer, timeout, owner)
        _cancel_sender(producer, owner)
        if not await _finished_within(stopping, _STOP_AFTER_CANCEL_TIMEOUT):
            stopping.cancel()
            await wait({stopping})
            logger.error(
                f"{owner}: producer did not finish closing within "
                f"{_STOP_AFTER_CANCEL_TIMEOUT}s after its sender was cancelled; "
                "tasks of the producer may still run"
            )
        elif not stopping.cancelled() and (failure := stopping.exception()) is not None:
            logger.error(f"{owner}: producer failed to close", exc_info=failure)
    except CancelledError:
        logger.error(
            f"{owner}: closing the producer was cancelled; "
            "dropping its records and cancelling its sender"
        )
        _drop_buffered_records(producer, timeout, owner)
        _cancel_sender(producer, owner)
        if stopping is None:
            stopping = create_task(producer.stop())
        if (
            await _finished_within(stopping, _STOP_AFTER_CANCEL_TIMEOUT)
            and not stopping.cancelled()
        ):
            if (failure := stopping.exception()) is None:
                stopped = True
            else:
                logger.error(f"{owner}: producer failed to close", exc_info=failure)
        raise
    finally:
        if stopping is not None and not stopping.done():
            stopping.cancel()
            await wait({stopping})
        if not stopped:
            await producer.client.close()
