"""Tests that drive the language server over LSP, as an editor does."""

import asyncio
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from lsprotocol import types
from pygls.lsp.client import LanguageClient

from spakky.language_server.server import (
    FOCUS_REQUEST,
    PODS_REQUEST,
    SHOW_LOCATIONS_COMMAND,
)

from tests.library import line_of, write_library

_START = "from spakky.language_server.server import main; main()"
_TIMEOUT = 20


class Editor:
    """A client that remembers the diagnostics the server publishes."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.uri = (root / "lending.py").as_uri()
        self.client = LanguageClient("test-editor", "1")
        self.diagnostics: dict[str, list[types.Diagnostic]] = {}
        self.published = asyncio.Event()

        @self.client.feature(types.TEXT_DOCUMENT_PUBLISH_DIAGNOSTICS)
        def _(params: types.PublishDiagnosticsParams) -> None:
            self.diagnostics[params.uri] = list(params.diagnostics)
            self.published.set()

    def position(self, text: str, character: int = 8) -> types.Position:
        return types.Position(line=line_of(text) - 1, character=character)


@pytest.fixture
async def editor(tmp_path: Path) -> AsyncIterator[Editor]:
    """Start the server on the library project and wait for its first analysis."""
    root = write_library(tmp_path).resolve()
    editor = Editor(root)
    await editor.client.start_io(sys.executable, "-c", _START)
    await editor.client.initialize_async(
        types.InitializeParams(
            capabilities=types.ClientCapabilities(),
            root_uri=root.as_uri(),
        )
    )
    editor.client.initialized(types.InitializedParams())
    await asyncio.wait_for(editor.published.wait(), _TIMEOUT)
    yield editor
    await editor.client.shutdown_async(None)
    editor.client.exit(None)
    await editor.client.stop()


async def test_implementation_on_parameter_expect_pod_declarations(
    editor: Editor,
) -> None:
    """생성자 인자에서 Go to Implementations를 하면 후보 pod 선언이 온다."""
    locations = await editor.client.text_document_implementation_async(
        types.ImplementationParams(
            text_document=types.TextDocumentIdentifier(uri=editor.uri),
            position=editor.position("loans: ILoanRepository,"),
        )
    )

    assert isinstance(locations, list)
    assert [location.range.start.line + 1 for location in locations] == [  # type: ignore[union-attr] - the server returns Location objects
        line_of("class SqlLoanRepository"),
        line_of("class CachedLoanRepository"),
    ]


async def test_references_on_handler_expect_publish_calls(editor: Editor) -> None:
    """handler에서 Find References를 하면 그 event를 내는 줄이 온다."""
    locations = await editor.client.text_document_references_async(
        types.ReferenceParams(
            text_document=types.TextDocumentIdentifier(uri=editor.uri),
            position=editor.position("async def lend_again"),
            context=types.ReferenceContext(include_declaration=False),
        )
    )

    assert locations is not None
    assert [location.range.start.line + 1 for location in locations] == [
        line_of("await self.bus.send(ReminderSent())")
    ]


async def test_code_lens_expect_pod_and_event_lenses_with_targets(
    editor: Editor,
) -> None:
    """CodeLens에 pod과 event의 문구가 함께 오고, 누르면 열 위치가 들어 있다."""
    lenses = await editor.client.text_document_code_lens_async(
        types.CodeLensParams(text_document=types.TextDocumentIdentifier(uri=editor.uri))
    )

    assert lenses is not None
    commands = {lens.command.title: lens.command for lens in lenses if lens.command}
    assert "loans ← CachedLoanRepository" in commands
    assert "ReminderSent: received by 1 handler" in commands
    command = commands["loans ← CachedLoanRepository"]
    assert command.command == SHOW_LOCATIONS_COMMAND
    assert command.arguments is not None
    assert command.arguments[0] == editor.uri
    assert command.arguments[1] == line_of("loans: ILoanRepository,") - 1
    locations = command.arguments[2]
    assert isinstance(locations, list)
    assert len(locations) == 2


async def test_diagnostics_expect_pod_and_event_findings(editor: Editor) -> None:
    """분석이 끝나면 pod과 event의 문제를 한 파일의 진단으로 보낸다."""
    messages = {diagnostic.message for diagnostic in editor.diagnostics[editor.uri]}

    assert "No pod in this workspace provides IClock." in messages
    assert "Pod dependency cycle: Shelf -> Catalog -> Shelf." in messages
    assert any(message.startswith("Event cycle: ") for message in messages)
    assert all(d.source == "spakky" for d in editor.diagnostics[editor.uri])


async def test_save_after_fix_expect_diagnostics_replaced(editor: Editor) -> None:
    """파일을 고쳐 저장하면 다시 분석해서 진단을 바꾼다."""
    path = editor.root / "lending.py"
    path.write_text(
        path.read_text().replace(
            "class IClock(ABC): ...", "@Pod()\nclass IClock(ABC): ..."
        )
    )
    editor.published.clear()

    editor.client.text_document_did_save(
        types.DidSaveTextDocumentParams(
            text_document=types.TextDocumentIdentifier(uri=editor.uri)
        )
    )
    await asyncio.wait_for(editor.published.wait(), _TIMEOUT)

    messages = {diagnostic.message for diagnostic in editor.diagnostics[editor.uri]}
    assert "No pod in this workspace provides IClock." not in messages


async def test_save_with_syntax_error_expect_last_result_kept(editor: Editor) -> None:
    """저장한 파일이 파싱되지 않으면 이전 분석 결과로 계속 답한다."""
    (editor.root / "contracts.py").write_text("class (:")

    editor.client.text_document_did_save(
        types.DidSaveTextDocumentParams(
            text_document=types.TextDocumentIdentifier(uri=editor.uri)
        )
    )
    pods = await editor.client.protocol.send_request_async(PODS_REQUEST, {})

    assert len(pods.pods) == 9


async def test_custom_requests_expect_pod_tree_and_flow_focus(editor: Editor) -> None:
    """pod 목록 요청과 흐름 미리보기 요청에 답한다."""
    pods = await editor.client.protocol.send_request_async(PODS_REQUEST, {})
    focus = await editor.client.protocol.send_request_async(
        FOCUS_REQUEST,
        {"uri": editor.uri, "line": line_of("async def remind") - 1},
    )
    outside = await editor.client.protocol.send_request_async(
        FOCUS_REQUEST, {"uri": "file:///nowhere/else.py", "line": 0}
    )

    assert pods.root == editor.root.as_uri()
    assert {pod.name for pod in pods.pods} >= {"LendBookUseCase", "audit_log"}
    assert focus.node.name == "ReminderHandler.remind"
    assert focus.root == editor.root.as_uri()
    assert outside is None
