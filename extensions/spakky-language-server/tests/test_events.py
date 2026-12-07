"""Tests for what an editor shows about the event flow at a file and line."""

from pathlib import Path

from spakky.language_server.events import FlowIndex
from spakky.language_server.places import FindingSeverity, Place
from spakky.saga.eventflow import analyze

from tests.library import line_of, write_library

_FILE = "lending.py"


def _index(root: Path) -> FlowIndex:
    return FlowIndex(analyze(write_library(root)))


def test_targets_on_publish_call_expect_receiving_handlers(tmp_path: Path) -> None:
    """발행 줄에서 그 event를 받는 handler로 간다."""
    index = _index(tmp_path)

    targets = index.targets(_FILE, line_of("await self.bus.send(ReminderSent())"))

    assert targets == (Place(_FILE, line_of("async def lend_again")),)


def test_targets_on_handler_expect_publish_calls(tmp_path: Path) -> None:
    """handler에서 그 handler가 받는 event를 내는 줄로 간다."""
    index = _index(tmp_path)

    targets = index.targets(_FILE, line_of("async def remind"))

    assert targets == (
        Place(_FILE, line_of("await self.bus.send(ReminderSent())") + 4),
    )
    assert index.targets(_FILE, 1) == ()


def test_lenses_expect_receivers_emitters_and_undo_count(tmp_path: Path) -> None:
    """발행 줄 위에는 받는 handler 수가, handler 위에는 발행 줄 수가 나온다."""
    titles = {(lens.place.line, lens.title) for lens in _index(tmp_path).lenses(_FILE)}

    assert (
        line_of("await self.bus.send(ReminderSent())"),
        "ReminderSent: received by 1 handler",
    ) in titles
    assert (
        line_of("async def remind"),
        "BookLent: emitted at 1 place",
    ) in titles
    assert (
        line_of("async def remind"),
        "if this fails: 0 handlers undo earlier steps",
    ) in titles


def test_findings_expect_cycle_on_each_closing_publish_call(tmp_path: Path) -> None:
    """순환을 만드는 발행 줄마다 오류를 붙인다."""
    errors = [
        finding
        for finding in _index(tmp_path).findings()
        if finding.severity is FindingSeverity.ERROR
    ]

    closing = [
        number
        for number, text in enumerate(
            (tmp_path / _FILE).read_text().splitlines(), start=1
        )
        if "await self.bus.send(" in text and number > line_of("class ReminderHandler")
    ]
    assert sorted(finding.place.line for finding in errors) == closing
    assert all(finding.message.startswith("Event cycle: ") for finding in errors)


def test_focus_expect_flow_before_and_after_the_handler(tmp_path: Path) -> None:
    """handler 안의 줄에서 앞뒤 흐름과 되돌리는 순서를 돌려준다."""
    index = _index(tmp_path)

    focus = index.focus(_FILE, line_of("await self.bus.send(ReminderSent())"))

    assert focus is not None
    assert focus["node"] == {
        "kind": "on_event",
        "service": "(shared)",
        "name": "ReminderHandler.remind",
        "receives": "BookLent",
        "emits": ["ReminderSent"],
        "place": {"path": _FILE, "line": line_of("async def remind")},
    }
    assert [[node["name"] for node in hop] for hop in focus["after"]] == [  # type: ignore[union-attr] - focus JSON is a plain dict
        ["ReminderHandler.lend_again"]
    ]
    assert focus["rollback"] == [
        {"event": "BookLent", "handlers": []},
        {"event": "ReminderSent", "handlers": []},
    ]
    assert focus["cycles"] == ["ReminderSent -> BookLent -> ReminderSent"]
    assert index.focus("contracts.py", 3) is None
