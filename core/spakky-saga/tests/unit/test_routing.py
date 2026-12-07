"""`@on_fault` registers a method for the fault class of an event."""

import pytest
from spakky.event.stereotype.event_handler import EventHandler, EventRoute

from spakky.saga.error import UnsupportedFaultEventTypeError
from spakky.saga.fault import Fault
from spakky.saga.routing import on_fault
from tests.unit.events import Heartbeat, QuotaReserved


def test_on_fault_expect_route_for_fault_class_of_event() -> None:
    """`@on_fault(QuotaReserved)` 메서드는 `Fault[QuotaReserved]`의 핸들러로 등록된다."""

    @EventHandler(subscriber="quota")
    class QuotaHandler:
        @on_fault(QuotaReserved)
        async def release(self, fault: Fault[QuotaReserved]) -> None:
            raise NotImplementedError

    routes = EventHandler.get(QuotaHandler).routes()

    assert [declared.route.event_type for declared in routes] == [
        Fault.of_type(QuotaReserved)
    ]
    assert routes[0].handler_name.endswith("QuotaHandler.release")
    assert routes[0].asynchronous


def test_on_fault_with_name_expect_explicit_handler_name() -> None:
    """`name`을 주면 메서드 이름이 바뀌어도 핸들러 이름이 유지된다."""

    class QuotaHandler:
        @on_fault(QuotaReserved, name="quota.release")
        def release(self, fault: Fault[QuotaReserved]) -> None:
            raise NotImplementedError

    route = EventRoute.get(QuotaHandler.release)

    assert route.handler_name(QuotaHandler, "release") == "quota.release"


def test_on_fault_of_plain_event_expect_unsupported_error() -> None:
    """Fault를 만들 수 없는 타입에 `@on_fault`를 쓰면 선언하는 자리에서 실패한다."""
    with pytest.raises(UnsupportedFaultEventTypeError):
        on_fault(Heartbeat)
