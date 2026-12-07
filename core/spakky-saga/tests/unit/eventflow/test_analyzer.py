"""Unit tests for the static event-flow analyzer."""

from pathlib import Path

import pytest
from spakky.saga.eventflow.analyzer import analyze
from spakky.saga.eventflow.error import EventFlowSourceNotFoundError
from spakky.saga.eventflow.model import (
    EventFlowModel,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

from tests.unit.eventflow.sources import write_shop


def _node(model: EventFlowModel, name: str) -> FlowNode:
    return next(node for node in model.nodes if node.name == name)


def test_analyze_follows_injected_use_case_to_aggregate_expect_emitted_event(
    tmp_path: Path,
) -> None:
    """핸들러에서 주입된 유스케이스와 저장소 반환 타입을 따라가 애그리거트가 올린 이벤트를 찾는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    pay = _node(model, "OrderHandler.pay")

    assert pay.kind is FlowNodeKind.ON_EVENT
    assert pay.event == "OrderPlaced"
    assert pay.emits == ("OrderPaid",)
    assert pay.service == "order"
    assert pay.source == "order/service.py:72"


def test_analyze_follows_interface_to_implementation_expect_emitted_event(
    tmp_path: Path,
) -> None:
    """인터페이스 타입의 의존성에서 구현 클래스의 발행을 찾는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    assert _node(model, "ShippingHandler.ship").emits == ("OrderShipped",)


def test_analyze_fault_handler_expect_on_fault_node(tmp_path: Path) -> None:
    """`@on_fault` 메서드가 되돌리는 핸들러로 기록되는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    cancel = _node(model, "OrderHandler.cancel")

    assert cancel.kind is FlowNodeKind.ON_FAULT
    assert cancel.event == "OrderPlaced"
    assert cancel.emits == ()


def test_analyze_use_case_emitting_unhandled_origin_expect_entry_node(
    tmp_path: Path,
) -> None:
    """핸들러가 내지 않는 이벤트를 내는 유스케이스만 흐름의 시작으로 기록되는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    entries = [node for node in model.nodes if node.kind is FlowNodeKind.ENTRY]

    assert [(entry.name, entry.emits) for entry in entries] == [
        ("PlaceOrderUseCase.run", ("OrderPlaced",))
    ]
    assert model.roots() == ("OrderPlaced",)


def test_analyze_dynamic_event_type_expect_unresolved_issue(tmp_path: Path) -> None:
    """실행 중에 고른 이벤트 타입과 인자 없는 발행을 추측하지 않고 위치로 보고하는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    unresolved = [
        issue.subject
        for issue in model.issues
        if issue.kind is FlowIssueKind.UNRESOLVED_EMISSION
    ]

    assert unresolved == ["shipping/service.py:41", "shipping/service.py:42"]
    assert _node(model, "ShippingHandler.receipt").emits == ()


def test_analyze_reports_events_without_subscriber_or_fault_handler(
    tmp_path: Path,
) -> None:
    """받는 핸들러가 없는 이벤트와 `@on_fault`가 없는 이벤트를 보고하는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    by_kind = {
        kind: [issue.subject for issue in model.issues if issue.kind is kind]
        for kind in FlowIssueKind
    }

    assert by_kind[FlowIssueKind.NO_SUBSCRIBER] == []
    assert by_kind[FlowIssueKind.NO_FAULT_HANDLER] == ["OrderPaid", "OrderShipped"]


def test_analyze_with_service_override_expect_single_service(tmp_path: Path) -> None:
    """`service`를 주면 모든 파일이 그 서비스로 기록되는지 검증한다."""
    model = analyze(write_shop(tmp_path), service="shop")

    assert {node.service for node in model.nodes} == {"shop"}


def test_analyze_file_at_root_expect_shared_service(tmp_path: Path) -> None:
    """루트 바로 아래 파일의 핸들러는 공유 서비스로 기록되는지 검증한다."""
    (tmp_path / "handlers.py").write_text(
        "from spakky.domain.models.event import AbstractDomainEvent\n"
        "class Ping(AbstractDomainEvent): ...\n"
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


def test_analyze_missing_directory_expect_error(tmp_path: Path) -> None:
    """없는 디렉터리를 주면 EventFlowSourceNotFoundError가 발생하는지 검증한다."""
    with pytest.raises(EventFlowSourceNotFoundError):
        analyze(tmp_path / "missing")
