"""Unit tests for event-flow output formats and the `spakky-eventflow` command."""

import json
from pathlib import Path

from spakky.saga.eventflow import (
    analyze,
    render_html,
    render_json,
    render_mermaid,
    render_text,
)
from spakky.saga.eventflow.cli import app, main
from typer.testing import CliRunner

from tests.unit.eventflow.sources import write_shop

runner = CliRunner()


def test_render_text_expect_tree_fault_and_issue_sections(tmp_path: Path) -> None:
    """텍스트 출력이 흐름 트리, 실패 시 핸들러, 점검 결과를 담는지 검증한다."""
    text = render_text(analyze(write_shop(tmp_path)))

    assert "order  PlaceOrderUseCase.run -> OrderPlaced" in text
    assert "Fault[OrderPlaced] -> order  OrderHandler.cancel" in text
    assert "publish call with an unreadable event type: shipping/service.py:49" in text


def test_render_text_roots_expect_nested_receivers(tmp_path: Path) -> None:
    """시작 이벤트 아래에 받는 핸들러와 그다음 이벤트의 핸들러가 들여쓰기로 이어지는지 검증한다."""
    lines = render_text(analyze(write_shop(tmp_path))).splitlines()

    assert lines[1:6] == [
        "order  PlaceOrderUseCase.run -> OrderPlaced",
        "OrderPlaced",
        "  └─ order  OrderHandler.pay -> OrderPaid",
        "    └─ shipping  ShippingHandler.ship -> OrderShipped",
        "      └─ shipping  ShippingHandler.receipt -> Heartbeat, ReceiptSent",
    ]


def test_render_json_expect_round_trip_of_nodes_and_issues(tmp_path: Path) -> None:
    """JSON 출력이 노드와 점검 결과를 그대로 담는지 검증한다."""
    model = analyze(write_shop(tmp_path))

    assert json.loads(render_json(model)) == model.to_dict()


def test_render_mermaid_expect_solid_and_fault_edges(tmp_path: Path) -> None:
    """Mermaid 출력이 수신·발행 간선과 Fault 점선을 그리는지 검증한다."""
    mermaid = render_mermaid(analyze(write_shop(tmp_path)))

    assert mermaid.startswith("flowchart LR")
    assert (
        'OrderPlaced([OrderPlaced]) --> order_OrderHandler_pay["order<br/>OrderHandler.pay"]'
        in mermaid
    )
    assert "order_OrderHandler_pay --> OrderPaid([OrderPaid])" in mermaid
    assert (
        "OrderPlaced([OrderPlaced]) -. Fault .-> order_OrderHandler_cancel" in mermaid
    )
    assert '  order_PlaceOrderUseCase_run["order<br/>PlaceOrderUseCase.run"]' in mermaid


def test_render_html_expect_graph_drawn_without_scripts(tmp_path: Path) -> None:
    """HTML 출력이 스크립트 실행 없이도 보이는 SVG 그래프, 노드 상세, 점검 결과를 담는지 검증한다."""
    html = render_html(analyze(write_shop(tmp_path)))
    body = html.split("<script>")[0]

    assert html.startswith("<!DOCTYPE html>")
    assert "__EVENT_FLOW_" not in html
    assert '<g class="node event domain" data-id="event:OrderPlaced"' in body
    assert 'data-id="on_event:order:OrderHandler.pay"' in body
    assert 'class="edge fault" data-from="event:OrderPlaced"' in body
    assert "OrderPaid via add_event at order/domain.py:29" in body
    assert "2 services, 6 events, 5 handlers and use cases" in body
    assert '<div class="issue unresolved_emission">shipping/service.py:49' in body


def test_render_html_without_issues_expect_none_text(tmp_path: Path) -> None:
    """점검 결과가 없으면 None을 표시하고, 분석 대상 밖에서 선언한 이벤트를 그렇게 적는지 검증한다."""
    (tmp_path / "handlers.py").write_text(
        "from elsewhere import Ping\n"
        "from spakky.event.stereotype.event_handler import EventHandler, on_event\n"
        "from saga import on_fault\n"
        "@EventHandler()\n"
        "class PingHandler:\n"
        "    @on_event(Ping)\n"
        "    def on_ping(self, event: Ping) -> None:\n"
        "        return None\n"
        "    @on_fault(Ping)\n"
        "    def undo(self, fault: object) -> None:\n"
        "        return None\n",
        encoding="utf-8",
    )

    html = render_html(analyze(tmp_path))

    assert "<p>None.</p>" in html
    assert "outside the analyzed code" in html


def test_cli_analyze_expect_text_on_stdout(tmp_path: Path) -> None:
    """`analyze`가 기본으로 텍스트를 표준 출력에 쓰고 0으로 끝나는지 검증한다."""
    result = runner.invoke(app, ["analyze", str(write_shop(tmp_path))])

    assert result.exit_code == 0
    assert "== flow ==" in result.stdout


def test_cli_analyze_with_output_expect_file_written(tmp_path: Path) -> None:
    """`--output`을 주면 선택한 형식으로 파일에 쓰는지 검증한다."""
    target = tmp_path / "flow.json"

    result = runner.invoke(
        app, ["analyze", str(write_shop(tmp_path)), "-f", "json", "-o", str(target)]
    )

    assert result.exit_code == 0
    assert "nodes" in json.loads(target.read_text(encoding="utf-8"))


def test_cli_analyze_strict_with_unresolved_emission_expect_exit_one(
    tmp_path: Path,
) -> None:
    """`--strict`에서 읽을 수 없는 발행이 있으면 1로 끝나는지 검증한다."""
    result = runner.invoke(app, ["analyze", str(write_shop(tmp_path)), "--strict"])

    assert result.exit_code == 1


def test_cli_analyze_missing_directory_expect_exit_two(tmp_path: Path) -> None:
    """없는 디렉터리를 주면 2로 끝나는지 검증한다."""
    result = runner.invoke(app, ["analyze", str(tmp_path / "missing")])

    assert result.exit_code == 2


def test_cli_main_without_arguments_expect_help(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def] - pytest fixtures
    """인자 없이 실행하면 도움말을 보이는지 검증한다."""
    monkeypatch.setattr("sys.argv", ["spakky-eventflow"])

    try:
        main()
    except SystemExit:
        pass

    assert "analyze" in capsys.readouterr().out
