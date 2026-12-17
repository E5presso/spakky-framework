"""Unit tests for the bounded topic check and creation of event transports."""

import logging
from concurrent.futures import Future as ThreadFuture
from unittest.mock import MagicMock, patch

import pytest
from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import NewTopic

from spakky.plugins.kafka.event.topics import (
    _resolve_lookup,
    ensure_topic,
    start_topic_lookup,
)

TIMEOUT = 5.0
"""Seconds `ensure_topic` gets in these tests."""


def _admin(existing: set[str], creation: ThreadFuture[None] | None = None) -> MagicMock:
    """Return an admin client that lists `existing` and creates with `creation`."""
    admin = MagicMock()
    admin.list_topics.return_value.topics.keys.return_value = existing
    if creation is not None:
        admin.create_topics.return_value = {"Created": creation}
    return admin


def _created() -> ThreadFuture[None]:
    """Return the future the admin client resolves when the broker created it."""
    future: ThreadFuture[None] = ThreadFuture()
    future.set_result(None)
    return future


def _failed(code: int) -> ThreadFuture[None]:
    """Return the future the admin client fails with a broker error `code`."""
    future: ThreadFuture[None] = ThreadFuture()
    future.set_exception(KafkaException(KafkaError(code)))
    return future


def test_ensure_topic_existing_expect_lookup_bounded_and_no_creation() -> None:
    """이미 있는 토픽은 제한 시간을 준 조회만 하고 만들지 않는다."""
    admin = _admin({"Created"})

    assert ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT) is True

    admin.list_topics.assert_called_once_with(timeout=TIMEOUT)
    admin.create_topics.assert_not_called()


def test_ensure_topic_missing_expect_created_within_remaining_time() -> None:
    """없는 토픽은 남은 시간 안에서 만들고 broker의 답을 기다린다."""
    admin = _admin(set(), _created())

    assert ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT) is True

    _, kwargs = admin.create_topics.call_args
    assert 0 < kwargs["operation_timeout"] <= TIMEOUT
    assert 0 < kwargs["request_timeout"] <= TIMEOUT


def test_ensure_topic_created_concurrently_expect_existing() -> None:
    """다른 client가 같은 때에 만든 토픽은 있는 토픽으로 본다."""
    admin = _admin(set(), _failed(KafkaError.TOPIC_ALREADY_EXISTS))

    assert ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT) is True


def test_ensure_topic_creation_unanswered_expect_timed_out() -> None:
    """broker가 생성에 답하지 않으면 _TIMED_OUT KafkaException으로 끝난다."""
    unanswered: ThreadFuture[None] = ThreadFuture()
    admin = _admin(set(), unanswered)

    with pytest.raises(KafkaException) as raised:
        ensure_topic(admin, NewTopic("Created", 1, 1), 0.01)

    assert raised.value.args[0].code() == KafkaError._TIMED_OUT


@pytest.mark.parametrize(
    "code", [KafkaError.REQUEST_TIMED_OUT, KafkaError._TIMED_OUT, KafkaError._TRANSPORT]
)
def test_ensure_topic_creation_not_answered_expect_error_raised(code: int) -> None:
    """broker가 답하지 않았거나 연결이 끊긴 생성 실패는 그대로 올린다."""
    admin = _admin(set(), _failed(code))

    with pytest.raises(KafkaException) as raised:
        ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT)

    assert raised.value.args[0].code() == code


def test_ensure_topic_creation_refused_expect_logged_and_unconfirmed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """broker가 생성을 거부하면 오류 로그를 남기고 토픽을 확인하지 않은 것으로 돌려준다."""
    admin = _admin(set(), _failed(KafkaError.TOPIC_AUTHORIZATION_FAILED))

    with caplog.at_level(logging.ERROR):
        confirmed = ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT)

    assert confirmed is False
    assert "Broker refused to create topic Created" in caplog.text


def test_ensure_topic_creation_failed_without_kafka_error_expect_raised() -> None:
    """KafkaError가 없는 생성 실패는 그대로 올린다."""
    future: ThreadFuture[None] = ThreadFuture()
    failure = KafkaException("unexpected")
    future.set_exception(failure)
    admin = _admin(set(), future)

    with pytest.raises(KafkaException) as raised:
        ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT)

    assert raised.value is failure


def test_ensure_topic_lookup_used_whole_time_expect_timed_out_without_creation() -> (
    None
):
    """조회가 제한 시간을 다 쓰면 생성을 요청하지 않고 _TIMED_OUT으로 끝난다."""
    admin = _admin(set(), _created())

    with (
        patch(
            "spakky.plugins.kafka.event.topics.monotonic",
            side_effect=[0.0, TIMEOUT],
        ),
        pytest.raises(KafkaException) as raised,
    ):
        ensure_topic(admin, NewTopic("Created", 1, 1), TIMEOUT)

    assert raised.value.args[0].code() == KafkaError._TIMED_OUT
    admin.create_topics.assert_not_called()


def test_start_topic_lookup_existing_topic_expect_true_on_future() -> None:
    """다른 스레드에서 돈 토픽 조회의 결과가 돌려받은 future에 담긴다."""
    lookup = start_topic_lookup(_admin({"Created"}), NewTopic("Created", 1, 1), TIMEOUT)

    assert lookup.result(timeout=TIMEOUT) is True


def test_start_topic_lookup_unanswered_expect_error_on_future() -> None:
    """다른 스레드에서 돈 토픽 조회가 실패하면 그 예외가 돌려받은 future에 담긴다."""
    admin = MagicMock()
    admin.list_topics.side_effect = KafkaException(KafkaError(KafkaError._TIMED_OUT))

    lookup = start_topic_lookup(admin, NewTopic("Created", 1, 1), TIMEOUT)

    with pytest.raises(KafkaException):
        lookup.result(timeout=TIMEOUT)


def test_resolve_lookup_cancelled_before_start_expect_no_lookup() -> None:
    """조회가 시작되기 전에 취소된 future면 브로커에 묻지 않는다."""
    admin = _admin({"Created"})
    lookup: ThreadFuture[bool] = ThreadFuture()
    lookup.cancel()

    _resolve_lookup(lookup, admin, NewTopic("Created", 1, 1), TIMEOUT)

    admin.list_topics.assert_not_called()
