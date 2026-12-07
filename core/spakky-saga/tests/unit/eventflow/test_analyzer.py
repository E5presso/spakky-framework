"""Unit tests for the static event-flow analyzer."""

from pathlib import Path

import pytest
from spakky.saga.eventflow.analyzer import analyze
from spakky.saga.eventflow.error import EventFlowSourceNotFoundError
from spakky.saga.eventflow.model import (
    Emission,
    EventFlowModel,
    EventKind,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

from tests.unit.eventflow.sources import write_shop


@pytest.fixture(name="model")
def model_fixture(tmp_path: Path) -> EventFlowModel:
    return analyze(write_shop(tmp_path))


def _node(model: EventFlowModel, name: str) -> FlowNode:
    return next(node for node in model.nodes if node.name == name)


def test_analyze_generic_repository_and_property_expect_aggregate_event(
    model: EventFlowModel,
) -> None:
    """주입된 유스케이스, 프레임워크 제네릭 저장소의 반환 타입, 프로퍼티를 따라가 애그리거트가 올린 이벤트를 찾는지 검증한다."""
    pay = _node(model, "OrderHandler.pay")

    assert pay.kind is FlowNodeKind.ON_EVENT
    assert pay.event == "OrderPlaced"
    assert pay.service == "order"
    assert pay.source == "order/service.py:54"
    assert pay.emissions == (
        Emission(event="OrderPaid", via="add_event", source="order/domain.py:29"),
    )


def test_analyze_interface_dependency_expect_implementation_emission(
    model: EventFlowModel,
) -> None:
    """인터페이스 타입의 의존성에서 구현 클래스의 발행을 찾는지 검증한다."""
    ship = _node(model, "ShippingHandler.ship")

    assert ship.emissions == (
        Emission(event="OrderShipped", via="send", source="shipping/service.py:19"),
    )


def test_analyze_class_chosen_at_runtime_expect_every_candidate(
    model: EventFlowModel,
) -> None:
    """조건식으로 고른 이벤트 클래스는 후보를 모두 발행으로 기록하고, 다시 내보낸 별칭도 원래 이름으로 찾는지 검증한다."""
    assert _node(model, "ShippingHandler.receipt").emits == ("Heartbeat", "ReceiptSent")


def test_analyze_loop_generic_class_and_super_call_expect_base_emission(
    model: EventFlowModel,
) -> None:
    """for 반복, 프로젝트 제네릭 클래스, super() 호출을 따라가 부모 클래스의 발행을 찾는지 검증한다."""
    cancel = _node(model, "OrderHandler.cancel")

    assert cancel.kind is FlowNodeKind.ON_FAULT
    assert cancel.event == "OrderPlaced"
    assert cancel.emits == ("OrderCancelled",)


def test_analyze_use_case_calling_module_function_expect_entry_node(
    model: EventFlowModel,
) -> None:
    """핸들러가 내지 않는 이벤트를 모듈 함수를 거쳐 내는 유스케이스만 흐름의 시작으로 기록되는지 검증한다."""
    entries = [node for node in model.nodes if node.kind is FlowNodeKind.ENTRY]

    assert [(entry.name, entry.emits) for entry in entries] == [
        ("PlaceOrderUseCase.run", ("OrderPlaced",))
    ]
    assert model.roots() == ("OrderPlaced",)


def test_analyze_handler_decorators_expect_only_event_class_arguments(
    model: EventFlowModel,
) -> None:
    """별칭으로 import한 데코레이터를 알아보고, 이벤트 클래스를 인자로 받지 않은 데코레이터는 건너뛰는지 검증한다."""
    assert sorted(node.name for node in model.nodes) == [
        "OrderHandler.cancel",
        "OrderHandler.pay",
        "PlaceOrderUseCase.run",
        "ShippingHandler.receipt",
        "ShippingHandler.ship",
    ]


def test_analyze_unreadable_publish_argument_expect_unresolved_issue(
    model: EventFlowModel,
) -> None:
    """타입을 알 수 없는 인자와 인자 없는 발행을 추측하지 않고 위치로 보고하는지 검증한다."""
    unresolved = [
        issue.subject
        for issue in model.issues
        if issue.kind is FlowIssueKind.UNRESOLVED_EMISSION
    ]

    assert unresolved == ["shipping/service.py:49", "shipping/service.py:50"]


def test_analyze_reports_events_without_subscriber_or_fault_handler(
    model: EventFlowModel,
) -> None:
    """받는 핸들러가 없는 이벤트와 `@on_fault`가 없는 이벤트를 보고하는지 검증한다."""
    by_kind = {
        kind: [issue.subject for issue in model.issues if issue.kind is kind]
        for kind in FlowIssueKind
    }

    assert by_kind[FlowIssueKind.NO_SUBSCRIBER] == [
        "Heartbeat",
        "OrderCancelled",
        "ReceiptSent",
    ]
    assert by_kind[FlowIssueKind.NO_FAULT_HANDLER] == ["OrderPaid", "OrderShipped"]


def test_analyze_events_expect_kind_and_declaring_service(
    model: EventFlowModel,
) -> None:
    """이벤트마다 도메인·통합 구분과 선언한 서비스를 기록하는지 검증한다."""
    kinds = {event.name: (event.kind, event.service) for event in model.events}

    assert kinds == {
        "Heartbeat": (EventKind.UNKNOWN, "contracts"),
        "OrderCancelled": (EventKind.DOMAIN, "order"),
        "OrderPaid": (EventKind.INTEGRATION, "contracts"),
        "OrderPlaced": (EventKind.DOMAIN, "order"),
        "OrderShipped": (EventKind.INTEGRATION, "contracts"),
        "ReceiptSent": (EventKind.INTEGRATION, "contracts"),
    }


def test_analyze_with_service_override_expect_single_service(tmp_path: Path) -> None:
    """`service`를 주면 모든 파일이 그 서비스로 기록되는지 검증한다."""
    model = analyze(write_shop(tmp_path), service="shop")

    assert {node.service for node in model.nodes} == {"shop"}


def test_analyze_event_declared_outside_expect_unknown_kind(tmp_path: Path) -> None:
    """분석 대상 밖에서 선언한 이벤트를 받는 루트 파일의 핸들러가 공유 서비스와 미상 종류로 기록되는지 검증한다."""
    (tmp_path / "handlers.py").write_text(
        "from elsewhere import Ping\n"
        "from spakky.event.stereotype.event_handler import EventHandler, on_event\n"
        "@EventHandler()\n"
        "class PingHandler:\n"
        "    @on_event(Ping)\n"
        "    def on_ping(self, event: Ping) -> None:\n"
        "        return None\n",
        encoding="utf-8",
    )

    model = analyze(tmp_path)

    assert model.nodes[0].service == "(shared)"
    assert model.roots() == ("Ping",)
    assert model.receivers("Ping") == (model.nodes[0],)
    assert (model.events[0].kind, model.events[0].service) == (EventKind.UNKNOWN, None)


def test_analyze_missing_directory_expect_error(tmp_path: Path) -> None:
    """없는 디렉터리를 주면 EventFlowSourceNotFoundError가 발생하는지 검증한다."""
    with pytest.raises(EventFlowSourceNotFoundError):
        analyze(tmp_path / "missing")
