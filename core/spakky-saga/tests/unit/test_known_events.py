"""`KnownEvents` rebuilds a cause into the event it was."""

import logging
from threading import Lock

import pytest
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractDomainEvent
from spakky.event.stereotype.event_handler import EventHandler, on_event

from spakky.saga.causation import Cause
from spakky.saga.error import UnserializableCauseEventError
from spakky.saga.fault import Fault
from spakky.saga.known_events import KnownEventPostProcessor, KnownEvents
from spakky.saga.routing import on_fault
from tests.unit.events import DocumentSubmitted, QuotaReserved, UploadPromoted


@EventHandler(subscriber="quota")
class QuotaHandler:
    """Reserves quota for a submitted document and releases it on a fault."""

    @on_event(DocumentSubmitted)
    async def reserve(self, event: DocumentSubmitted) -> None:
        raise NotImplementedError

    @on_fault(QuotaReserved)
    async def release(self, fault: Fault[QuotaReserved]) -> None:
        raise NotImplementedError


def test_known_events_restore_handled_event_expect_event_object() -> None:
    """이 애플리케이션이 받는 이벤트의 원인은 원래 이벤트 객체로 되살아난다."""
    events = KnownEvents()
    events.add(DocumentSubmitted)
    submitted = DocumentSubmitted(document_id="document-3")

    assert events.restore(Cause.of(submitted)) == submitted


def test_known_events_restore_unhandled_event_expect_none_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """받는 핸들러가 없는 이벤트의 원인은 되살리지 못하고, 그 사실을 경고로 남긴다."""
    events = KnownEvents()

    with caplog.at_level(logging.WARNING, logger="spakky.saga.known_events"):
        restored = events.restore(Cause.of(UploadPromoted(blob_key="documents/3")))

    assert restored is None
    assert "UploadPromoted" in caplog.text


def test_known_events_restore_payload_of_changed_class_expect_none_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """기록된 내용이 지금의 이벤트 클래스와 맞지 않으면 되살리지 않는다."""
    events = KnownEvents()
    events.add(DocumentSubmitted)
    cause = Cause(event_name="DocumentSubmitted", payload='{"title": "renamed"}')

    with caplog.at_level(logging.WARNING, logger="spakky.saga.known_events"):
        restored = events.restore(cause)

    assert restored is None
    assert "DocumentSubmitted" in caplog.text


def test_post_processor_on_event_handler_expect_handled_events_known() -> None:
    """`@EventHandler` 클래스의 `@on_event` 이벤트는 알려지고, `@on_fault`의 Fault는 빠진다."""
    events = KnownEvents()
    handler = QuotaHandler()

    returned = KnownEventPostProcessor(events).post_process(handler)

    assert returned is handler
    assert events.restore(Cause.of(DocumentSubmitted(document_id="d"))) is not None
    fault_cause = Cause(event_name="QuotaReserved.fault", payload="{}")
    assert events.restore(fault_cause) is None


def test_post_processor_on_other_pod_expect_untouched() -> None:
    """이벤트 핸들러가 아닌 Pod는 그대로 지나간다."""
    events = KnownEvents()
    pod = object()

    assert KnownEventPostProcessor(events).post_process(pod) is pod
    assert events.restore(Cause.of(DocumentSubmitted(document_id="d"))) is None


@immutable
class UploadLocked(AbstractDomainEvent):
    """An upload was locked; the lock object cannot be written as JSON."""

    lock: Lock


def test_known_events_add_unserializable_event_expect_error_naming_event() -> None:
    """JSON으로 쓸 수 없는 필드를 가진 이벤트는 등록할 때 그 이벤트 타입을 담은 오류가 난다."""
    events = KnownEvents()

    with pytest.raises(UnserializableCauseEventError) as raised:
        events.add(UploadLocked)

    assert raised.value.event_type is UploadLocked


def test_known_events_add_same_event_twice_expect_first_adapter_kept() -> None:
    """같은 이벤트 타입을 두 번 등록해도 처음 만든 변환기를 그대로 쓴다."""
    events = KnownEvents()
    events.add(DocumentSubmitted)
    events.add(DocumentSubmitted)
    submitted = DocumentSubmitted(document_id="document-3")

    assert events.restore(Cause.of(submitted)) == submitted
    assert Cause.of(submitted) == Cause.of(submitted)
