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
    assert "publish call with an unreadable event type: shipping/service.py:41" in text


def test_render_text_roots_expect_nested_receivers(tmp_path: Path) -> None:
    """시작 이벤트 아래에 받는 핸들러와 그다음 이벤트의 핸들러가 들여쓰기로 이어지는지 검증한다."""
    shop = write_shop(tmp_path)
    (shop / "order" / "service.py").write_text(
        (shop / "order" / "service.py")
        .read_text()
        .replace("Order.place()", "return None"),
        encoding="utf-8",
    )

    lines = render_text(analyze(shop)).splitlines()

    assert lines[1:5] == [
        "OrderPlaced",
        "  └─ order  OrderHandler.pay -> OrderPaid",
        "    └─ shipping  ShippingHandler.ship -> OrderShipped",
        "      └─ shipping  ShippingHandler.receipt",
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


def test_render_html_expect_model_embedded_in_page(tmp_path: Path) -> None:
    """HTML 출력이 자리표시자 대신 모델 JSON을 담는지 검증한다."""
    html = render_html(analyze(write_shop(tmp_path)))

    assert "__EVENT_FLOW_MODEL__" not in html
    assert '"name": "OrderHandler.pay"' in html
    assert html.startswith("<!DOCTYPE html>")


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
