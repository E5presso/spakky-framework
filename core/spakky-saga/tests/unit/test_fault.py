"""`Fault` wraps the event a subscriber gave up on."""

import pytest
from pydantic import TypeAdapter
from spakky.domain.models.event import AbstractDomainEvent, AbstractIntegrationEvent
from spakky.event.delivery import EventRouting

from spakky.saga.error import UnsupportedFaultEventTypeError
from spakky.saga.fault import Fault
from tests.unit.events import (
    DocumentSubmitted,
    Heartbeat,
    QuotaReserved,
    dead_letter,
)


def test_fault_of_integration_event_expect_integration_event_named_after_it() -> None:
    """통합 이벤트의 Fault는 통합 이벤트이고, 원래 이름에 `.fault`가 붙은 이름으로 나간다."""
    fault_type = Fault.of_type(QuotaReserved)

    assert issubclass(fault_type, AbstractIntegrationEvent)
    assert EventRouting.name_of(fault_type) == "QuotaReserved.fault"
    assert fault_type.__name__ == "Fault[QuotaReserved]"


def test_fault_of_domain_event_expect_domain_event() -> None:
    """도메인 이벤트의 Fault는 도메인 이벤트라서 프로세스 안에서 전달된다."""
    fault_type = Fault.of_type(DocumentSubmitted)

    assert issubclass(fault_type, AbstractDomainEvent)
    assert not issubclass(fault_type, AbstractIntegrationEvent)
    assert EventRouting.name_of(fault_type) == "DocumentSubmitted.fault"


def test_fault_type_requested_twice_expect_same_class() -> None:
    """같은 이벤트의 Fault 클래스는 하나라서 구독 등록과 발행이 같은 타입을 쓴다."""
    assert Fault.of_type(QuotaReserved) is Fault.of_type(QuotaReserved)


def test_fault_of_plain_event_expect_unsupported_error() -> None:
    """도메인 이벤트도 통합 이벤트도 아닌 타입에는 Fault를 만들 수 없다."""
    with pytest.raises(UnsupportedFaultEventTypeError) as raised:
        Fault.of_type(Heartbeat)

    assert raised.value.event_type is Heartbeat


def test_fault_of_fault_expect_unsupported_error() -> None:
    """Fault의 Fault는 없다."""
    with pytest.raises(UnsupportedFaultEventTypeError):
        Fault.of_type(Fault.of_type(QuotaReserved))


def test_fault_built_from_dead_letter_expect_event_and_failure_details() -> None:
    """Fault는 원래 이벤트와, 포기한 구독자가 남긴 실패 내용을 담는다."""
    event = QuotaReserved(reservation_id="reservation-7")

    fault = Fault.of(event, dead_letter())

    assert isinstance(fault, Fault.of_type(QuotaReserved))
    assert fault.event == event
    assert fault.subscriber == "storage"
    assert fault.attempts == 5
    assert fault.error == (
        "StorageHandler.promote: BlobStoreUnavailableError: bucket is read-only"
    )
    assert fault.event_name == "QuotaReserved.fault"


def test_fault_of_integration_event_expect_partition_key_of_event() -> None:
    """Fault는 원래 이벤트와 같은 파티션 키로 나간다."""
    fault = Fault.of(QuotaReserved(reservation_id="reservation-7"), dead_letter())

    assert isinstance(fault, AbstractIntegrationEvent)
    assert fault.partition_key == "reservation-7"


def test_fault_built_twice_for_same_give_up_expect_same_id() -> None:
    """같은 구독자의 같은 포기가 두 번 보고돼도 Fault의 id가 같다."""
    event = QuotaReserved(reservation_id="reservation-7")

    first = Fault.of(event, dead_letter())
    second = Fault.of(event, dead_letter())
    other_subscriber = Fault.of(event, dead_letter(subscriber="search"))

    assert first.event_id == second.event_id
    assert first.event_id != other_subscriber.event_id


def test_fault_serialized_expect_round_trip_with_typed_event() -> None:
    """Fault는 브로커를 지나도 원래 이벤트의 타입과 값이 그대로다."""
    adapter = TypeAdapter(Fault.of_type(QuotaReserved))
    fault = Fault.of(QuotaReserved(reservation_id="reservation-7"), dead_letter())

    restored = adapter.validate_json(adapter.dump_json(fault))

    assert restored == fault
    assert isinstance(restored.event, QuotaReserved)
    assert restored.event.reservation_id == "reservation-7"
    assert restored.failures == fault.failures


def test_fault_passed_to_parent_expect_parent_fault_with_same_failure() -> None:
    """위로 넘긴 Fault는 원인 이벤트를 담고, 실패 내용은 처음 포기한 구독자의 것이다."""
    fault = Fault.of(QuotaReserved(reservation_id="reservation-7"), dead_letter())
    parent = DocumentSubmitted(document_id="document-3")

    passed = fault.passed_to(parent)

    assert isinstance(passed, Fault.of_type(DocumentSubmitted))
    assert passed.event == parent
    assert passed.subscriber == "storage"
    assert passed.failures == fault.failures
    assert passed.event_id == fault.passed_to(parent).event_id
    assert passed.event_id != fault.event_id
