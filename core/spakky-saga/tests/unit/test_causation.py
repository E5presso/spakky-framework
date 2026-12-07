"""Causes follow an event through handlers and headers."""

import logging
from threading import Lock
from typing import Any

import pytest
from pydantic import TypeAdapter
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractDomainEvent

from spakky.saga.causation import (
    CAUSES_HEADER,
    MAX_CAUSES,
    Causation,
    CausationContextCarrier,
    Cause,
)
from spakky.saga.fault import Fault
from tests.unit.events import DocumentSubmitted, QuotaReserved, dead_letter


def test_causation_outside_handler_expect_empty() -> None:
    """핸들러 밖에서는 원인이 없다."""
    assert Causation.current() == Causation()


def test_carrier_scope_of_dispatched_event_expect_event_as_cause_of_emitted() -> None:
    """프로세스 안에서 전달된 이벤트를 처리하는 동안 내보내는 이벤트의 원인은 그 이벤트다."""
    carrier = CausationContextCarrier()
    submitted = DocumentSubmitted(document_id="document-3")

    with carrier.scope(submitted, {}):
        current = Causation.current()

    assert current.ancestors == ()
    assert current.emitting == (Cause.of(submitted),)
    assert Causation.current() == Causation()


def test_carrier_inject_inside_scope_expect_causes_header() -> None:
    """핸들러 안에서 통합 이벤트를 보내면 원인이 헤더에 실린다."""
    carrier = CausationContextCarrier()
    submitted = DocumentSubmitted(document_id="document-3")
    headers: dict[str, str] = {}

    with carrier.scope(submitted, {}):
        carrier.inject(headers)

    assert Causation.decode(headers[CAUSES_HEADER]) == (Cause.of(submitted),)


def test_carrier_inject_outside_handler_expect_no_header() -> None:
    """원인이 없는 이벤트에는 헤더를 붙이지 않는다."""
    headers: dict[str, str] = {}

    CausationContextCarrier().inject(headers)

    assert headers == {}


def test_carrier_scope_with_header_expect_causes_restored_and_extended() -> None:
    """브로커로 받은 이벤트는 헤더의 원인을 되살리고, 내보내는 이벤트에는 자신을 앞에 더한다."""
    carrier = CausationContextCarrier()
    submitted = Cause.of(DocumentSubmitted(document_id="document-3"))
    reserved = QuotaReserved(reservation_id="reservation-7")

    with carrier.scope(reserved, {CAUSES_HEADER: Causation.encode((submitted,))}):
        current = Causation.current()

    assert current.ancestors == (submitted,)
    assert current.emitting == (Cause.of(reserved), submitted)


def test_carrier_scope_nested_dispatch_expect_chain_of_both_events() -> None:
    """통합 이벤트 핸들러가 부른 유스케이스의 도메인 이벤트는 통합 이벤트를 원인으로 가진다."""
    carrier = CausationContextCarrier()
    reserved = QuotaReserved(reservation_id="reservation-7")
    submitted = DocumentSubmitted(document_id="document-3")

    with carrier.scope(reserved, {}), carrier.scope(submitted, {}):
        current = Causation.current()

    assert current.ancestors == (Cause.of(reserved),)
    assert current.emitting == (Cause.of(submitted), Cause.of(reserved))


def test_carrier_scope_of_fault_expect_emitted_events_start_new_chain() -> None:
    """Fault 핸들러가 내보내는 이벤트는 원인을 이어받지 않는다."""
    carrier = CausationContextCarrier()
    submitted = Cause.of(DocumentSubmitted(document_id="document-3"))
    fault = Fault.of(QuotaReserved(reservation_id="reservation-7"), dead_letter())

    with carrier.scope(fault, {CAUSES_HEADER: Causation.encode((submitted,))}):
        current = Causation.current()

    assert current.ancestors == (submitted,)
    assert current.emitting == ()


def test_carrier_scope_when_handler_raises_expect_causation_restored() -> None:
    """핸들러가 실패해도 그 뒤의 코드는 이전 원인으로 돌아간다."""
    carrier = CausationContextCarrier()

    with pytest.raises(RuntimeError):
        with carrier.scope(DocumentSubmitted(document_id="document-3"), {}):
            raise RuntimeError("handler failed")

    assert Causation.current() == Causation()


def test_carrier_scope_with_unreadable_header_expect_no_causes_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """읽을 수 없는 헤더는 원인 없음으로 다루고 경고를 남긴다. 전달은 막지 않는다."""
    carrier = CausationContextCarrier()

    with caplog.at_level(logging.WARNING, logger="spakky.saga.causation"):
        with carrier.scope(
            QuotaReserved(reservation_id="reservation-7"), {CAUSES_HEADER: "not json"}
        ):
            current = Causation.current()

    assert current.ancestors == ()
    assert CAUSES_HEADER in caplog.text


def test_causation_handling_long_chain_expect_oldest_causes_dropped() -> None:
    """원인은 가까운 것부터 `MAX_CAUSES`개까지만 싣는다."""
    causes = tuple(
        Cause.of(DocumentSubmitted(document_id=f"document-{index}"))
        for index in range(MAX_CAUSES)
    )
    reserved = QuotaReserved(reservation_id="reservation-7")

    emitting = Causation.handling(reserved, causes).emitting

    assert len(emitting) == MAX_CAUSES
    assert emitting[0] == Cause.of(reserved)
    assert emitting[1:] == causes[:-1]


def test_cause_of_event_expect_name_and_payload_that_restores_event() -> None:
    """원인은 이벤트의 이름과, 같은 이벤트로 되살릴 수 있는 JSON을 담는다."""
    reserved = QuotaReserved(reservation_id="reservation-7")

    cause = Cause.of(reserved)

    assert cause.event_name == "QuotaReserved"
    assert TypeAdapter(QuotaReserved).validate_json(cause.payload) == reserved


@immutable
class UploadAttached(AbstractDomainEvent):
    """An upload was attached; `handle` may hold a value JSON cannot express."""

    handle: Any  # 스키마는 만들어지지만 값에 따라 JSON으로 쓰지 못하는 필드를 재현한다.


def test_carrier_scope_of_event_with_unserializable_value_expect_no_causes_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """값을 JSON으로 쓸 수 없는 이벤트는 핸들러를 막지 않고, 내보내는 이벤트에 원인을 싣지 않는다."""
    carrier = CausationContextCarrier()
    attached = UploadAttached(handle=Lock())

    with caplog.at_level(logging.WARNING, logger="spakky.saga.causation"):
        with carrier.scope(attached, {}):
            current = Causation.current()

    assert current.emitting == ()
    assert "UploadAttached" in caplog.text
