"""Tests for the undo order the analyzer derives for a failing handler."""

import json
from pathlib import Path

from spakky.saga.eventflow import (
    FlowNode,
    analyze,
    render_html,
    render_json,
    render_text,
)
from spakky.saga.eventflow.cli import app
from typer.testing import CliRunner

_TRIP = """
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event


def on_fault(event_type):
    return lambda method: method


class TripRequested(AbstractIntegrationEvent): ...


class SeatHeld(AbstractIntegrationEvent): ...


class RoomHeld(AbstractIntegrationEvent): ...


class TripConfirmed(AbstractIntegrationEvent): ...


@EventHandler()
class TripHandler:
    def __init__(self, bus: IAsyncEventBus) -> None:
        self.bus = bus

    @on_event(TripRequested)
    async def hold_seat(self, event: TripRequested) -> None:
        await self.bus.send(SeatHeld())

    @on_event(SeatHeld)
    async def hold_room(self, event: SeatHeld) -> None:
        await self.bus.send(RoomHeld())

    @on_event(RoomHeld)
    async def confirm(self, event: RoomHeld) -> None:
        await self.bus.send(TripConfirmed())

    @on_event(TripConfirmed)
    async def send_ticket(self, event: TripConfirmed) -> None: ...

    @on_event(TripConfirmed)
    async def again(self, event: TripConfirmed) -> None:
        await self.bus.send(TripRequested())

    @on_fault(TripRequested)
    async def cancel_trip(self, fault) -> None: ...

    @on_fault(SeatHeld)
    async def release_seat(self, fault) -> None: ...

    @on_fault(SeatHeld)
    async def refund_seat(self, fault) -> None: ...

    @on_fault(TripConfirmed)
    async def withdraw(self, fault) -> None: ...
"""


def _trip(root: Path) -> Path:
    (root / "trip.py").write_text(_TRIP, encoding="utf-8")
    return root


def _node(nodes: tuple[FlowNode, ...], name: str) -> FlowNode:
    return next(node for node in nodes if node.name == name)


def test_rollback_expect_faults_from_failed_event_back_to_start(
    tmp_path: Path,
) -> None:
    """실패한 handler가 받은 event부터 흐름의 처음까지 차례로 되돌린다."""
    model = analyze(_trip(tmp_path))

    steps = model.rollback(_node(model.nodes, "TripHandler.confirm"))

    assert [
        (step.event, [handler.name for handler in step.handlers]) for step in steps
    ] == [
        ("RoomHeld", []),
        ("SeatHeld", ["TripHandler.refund_seat", "TripHandler.release_seat"]),
        ("TripRequested", ["TripHandler.cancel_trip"]),
        ("TripConfirmed", ["TripHandler.withdraw"]),
    ]


def test_rollback_of_use_case_expect_no_steps(tmp_path: Path) -> None:
    """event를 받지 않는 노드는 되돌릴 것이 없다."""
    model = analyze(_trip(tmp_path))
    fault_handler = _node(model.nodes, "TripHandler.cancel_trip")

    assert (
        model.rollback(
            FlowNode(
                kind=fault_handler.kind,
                service=fault_handler.service,
                name=fault_handler.name,
                event=None,
                emissions=(),
                source=fault_handler.source,
            )
        )
        == ()
    )


def test_render_text_expect_numbered_undo_steps(tmp_path: Path) -> None:
    """텍스트 출력에 실패 지점마다 되돌리는 순서가 번호로 나온다."""
    lines = render_text(analyze(_trip(tmp_path))).splitlines()

    start = lines.index("(shared)  TripHandler.hold_room fails on SeatHeld")
    assert lines[start + 1 : start + 3] == [
        "  1. Fault[SeatHeld] -> (shared)  TripHandler.refund_seat, "
        "(shared)  TripHandler.release_seat",
        "  2. Fault[TripRequested] -> (shared)  TripHandler.cancel_trip",
    ]
    assert "  1. Fault[RoomHeld] -> (no @on_fault handler: not undone)" in lines


def test_render_json_expect_rollbacks_per_on_event_handler(tmp_path: Path) -> None:
    """JSON 출력에 @on_event handler마다 되돌리는 순서가 들어간다."""
    payload = json.loads(render_json(analyze(_trip(tmp_path))))

    rollback = next(
        item for item in payload["rollbacks"] if item["name"] == "TripHandler.hold_seat"
    )
    assert payload["schema_version"] == 4
    assert len(payload["rollbacks"]) == 5
    assert rollback["steps"][0] == {
        "event": "TripRequested",
        "handlers": [{"service": "(shared)", "name": "TripHandler.cancel_trip"}],
    }


def test_render_html_expect_undo_arrows_and_unhandled_event_marked(
    tmp_path: Path,
) -> None:
    """그래프에 되돌리는 방향의 화살표와 되돌리지 않는 event 표시가 있다."""
    html = render_html(analyze(_trip(tmp_path)))

    assert html.count('class="edge undo"') == 5
    assert (
        'data-from="on_fault:(shared):TripHandler.release_seat" '
        'data-to="on_fault:(shared):TripHandler.cancel_trip"' in html
    )
    assert 'class="node event integration notundone" data-id="event:RoomHeld"' in html
    assert "<dt>if this fails</dt>" in html


def test_render_html_with_two_separate_flows_expect_one_band_each(
    tmp_path: Path,
) -> None:
    """서로 이어지지 않은 흐름은 그래프에서 각자의 띠에 그려진다."""
    (tmp_path / "ping.py").write_text(
        """
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.event.stereotype.event_handler import EventHandler, on_event


class Pinged(AbstractIntegrationEvent): ...


@EventHandler()
class PingHandler:
    @on_event(Pinged)
    async def record(self, event: Pinged) -> None: ...
""",
        encoding="utf-8",
    )

    html = render_html(analyze(_trip(tmp_path)))

    assert "2 flows, " in html
    assert ">flow 1 of 2: Pinged</text>" in html
    assert ">flow 2 of 2: " in html


def test_cycles_expect_loop_of_handlers_reported_once(tmp_path: Path) -> None:
    """event가 handler를 거쳐 처음 event로 돌아오면 순환 하나로 보고한다."""
    model = analyze(_trip(tmp_path))

    assert [[node.name for node in cycle] for cycle in model.cycles()] == [
        [
            "TripHandler.again",
            "TripHandler.hold_seat",
            "TripHandler.hold_room",
            "TripHandler.confirm",
        ]
    ]
    assert [
        issue.subject for issue in model.issues if issue.kind.value == "event_cycle"
    ] == ["TripConfirmed -> TripRequested -> SeatHeld -> RoomHeld -> TripConfirmed"]


def test_render_text_and_json_expect_cycle_with_emitting_lines(
    tmp_path: Path,
) -> None:
    """순환마다 어느 handler가 어느 줄에서 다음 event를 내는지 나온다."""
    model = analyze(_trip(tmp_path))
    lines = render_text(model).splitlines()

    start = lines.index("== cycles ==")
    assert lines[start + 1] == (
        "TripConfirmed -> TripRequested -> SeatHeld -> RoomHeld -> TripConfirmed"
    )
    assert lines[start + 2] == (
        "  (shared)  TripHandler.again receives TripConfirmed, "
        "emits TripRequested at trip.py:45"
    )
    payload = json.loads(render_json(model))
    assert [step["name"] for step in payload["cycles"][0]] == [
        "TripHandler.again",
        "TripHandler.hold_seat",
        "TripHandler.hold_room",
        "TripHandler.confirm",
    ]


def test_cli_strict_with_cycle_expect_exit_one(tmp_path: Path) -> None:
    """--strict는 순환이 있으면 exit 1로 끝난다."""
    result = CliRunner().invoke(app, ["analyze", str(_trip(tmp_path)), "--strict"])

    assert result.exit_code == 1
