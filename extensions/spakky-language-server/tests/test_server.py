"""Tests that drive the language server over LSP, as an editor does."""

import asyncio
import os
import shlex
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

from tests.library import FINES, PAYMENTS, line_of, write_library

_START = "from spakky.language_server.server import main; main()"
_TIMEOUT = 20
_SERVER_VARIABLE = "SPAKKY_TEST_SERVER"
"""Command line of another server to run these tests against, such as the Rust one."""


def _server_command() -> list[str]:
    """Return the command that starts the server under test.

    The Python server of this package, unless `SPAKKY_TEST_SERVER` names another.
    """
    other = os.environ.get(_SERVER_VARIABLE)
    return shlex.split(other) if other else [sys.executable, "-c", _START]


class Editor:
    """A client that remembers the diagnostics the server publishes."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.uri = (root / "lending.py").as_uri()
        self.client = LanguageClient("test-editor", "1")
        self.diagnostics: dict[str, list[types.Diagnostic]] = {}
        self.published = asyncio.Event()
        self.capabilities = types.ServerCapabilities()
        self.diagnosed = {
            (root / name).as_uri() for name in ("lending.py", "payments.py", "fines.py")
        }

        @self.client.feature(types.TEXT_DOCUMENT_PUBLISH_DIAGNOSTICS)
        def _(params: types.PublishDiagnosticsParams) -> None:
            self.diagnostics[params.uri] = list(params.diagnostics)
            self.published.set()

    async def analyzed(self) -> None:
        """Wait until the server has published diagnostics for every file that has some."""
        while not self.diagnosed <= set(self.diagnostics):
            self.published.clear()
            await asyncio.wait_for(self.published.wait(), _TIMEOUT)

    def position(self, text: str, character: int = 8) -> types.Position:
        return types.Position(line=line_of(text) - 1, character=character)


@pytest.fixture
async def editor(tmp_path: Path) -> AsyncIterator[Editor]:
    """Start the server on the library project and wait for its first analysis."""
    root = write_library(tmp_path).resolve()
    editor = Editor(root)
    await editor.client.start_io(*_server_command())
    editor.capabilities = (
        await editor.client.initialize_async(
            types.InitializeParams(
                capabilities=types.ClientCapabilities(),
                root_uri=root.as_uri(),
            )
        )
    ).capabilities
    editor.client.initialized(types.InitializedParams())
    await editor.analyzed()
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
    editor.diagnostics.clear()

    editor.client.text_document_did_save(
        types.DidSaveTextDocumentParams(
            text_document=types.TextDocumentIdentifier(uri=editor.uri)
        )
    )
    await editor.analyzed()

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

    assert len(pods.pods) == 19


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


async def test_hover_expect_markdown_about_the_parameter_and_the_pod(
    editor: Editor,
) -> None:
    """인자와 pod 선언에 Hover를 하면 Markdown 설명이 오고, 다른 줄에서는 아무것도 오지 않는다."""
    document = types.TextDocumentIdentifier(uri=editor.uri)

    on_parameter = await editor.client.text_document_hover_async(
        types.HoverParams(
            text_document=document, position=editor.position("loans: ILoanRepository,")
        )
    )
    on_pod = await editor.client.text_document_hover_async(
        types.HoverParams(
            text_document=document,
            position=editor.position("class CachedLoanRepository", 0),
        )
    )
    elsewhere = await editor.client.text_document_hover_async(
        types.HoverParams(
            text_document=document, position=editor.position("class IClock", 0)
        )
    )
    outside = await editor.client.text_document_hover_async(
        types.HoverParams(
            text_document=types.TextDocumentIdentifier(uri="file:///nowhere/else.py"),
            position=types.Position(line=0, character=0),
        )
    )

    assert on_parameter is not None
    assert isinstance(on_parameter.contents, types.MarkupContent)
    assert on_parameter.contents.kind == types.MarkupKind.Markdown
    assert on_parameter.contents.value.startswith(
        "**loans**: `ILoanRepository`\n\nInjects **CachedLoanRepository** "
        f"(`lending.py:{line_of('class CachedLoanRepository')}`, primary): "
        "it is the only `@Primary` among the 2 pods"
    )
    assert on_pod is not None
    assert isinstance(on_pod.contents, types.MarkupContent)
    assert on_pod.contents.value.startswith(
        "**CachedLoanRepository**: `Repository` pod, primary"
    )
    assert "Injected into 2 places:" in on_pod.contents.value
    assert elsewhere is None
    assert outside is None


async def test_workspace_symbol_expect_pods_matching_the_query(editor: Editor) -> None:
    """Workspace Symbol 검색에 이름이 맞는 pod이 종류, 위치, 서비스·스테레오타입과 함께 온다."""
    matching = await editor.client.workspace_symbol_async(
        types.WorkspaceSymbolParams(query="gateway")
    )
    functions = await editor.client.workspace_symbol_async(
        types.WorkspaceSymbolParams(query="AUDIT")
    )
    everything = await editor.client.workspace_symbol_async(
        types.WorkspaceSymbolParams(query="")
    )

    assert matching is not None and functions is not None and everything is not None
    found = {symbol.name: symbol for symbol in matching}
    assert set(found) == {"CardGateway", "BankGateway"}
    card = found["CardGateway"]
    assert card.kind == types.SymbolKind.Class
    assert card.container_name == "(shared) · PaymentGateway"
    assert isinstance(card.location, types.Location)
    assert card.location.uri == (editor.root / "payments.py").as_uri()
    assert card.location.range.start.line == line_of("class CardGateway", PAYMENTS) - 1
    assert [(symbol.name, symbol.kind) for symbol in functions] == [
        ("audit_log", types.SymbolKind.Function)
    ]
    assert len(everything) == 19


async def test_code_action_on_ambiguous_parameter_expect_primary_edit_per_candidate(
    editor: Editor,
) -> None:
    """고를 수 없는 인자의 진단에 Code Action을 요청하면 후보마다 @Primary를 붙이는 수정이 온다."""
    uri = (editor.root / "fines.py").as_uri()
    line = line_of("table: IFineTable", FINES) - 1
    diagnostic = next(
        d for d in editor.diagnostics[uri] if d.message.startswith("2 pods provide")
    )
    unrelated = types.Diagnostic(
        range=diagnostic.range, message="reported by another tool", source="other"
    )

    actions = await editor.client.text_document_code_action_async(
        types.CodeActionParams(
            text_document=types.TextDocumentIdentifier(uri=uri),
            range=diagnostic.range,
            context=types.CodeActionContext(diagnostics=[unrelated, diagnostic]),
        )
    )

    assert diagnostic.range.start.line == line
    assert actions is not None
    assert [action.title for action in actions] == [
        "Mark LocalFineTable as @Primary",
        "Mark RemoteFineTable as @Primary",
    ]
    action = actions[0]
    assert isinstance(action, types.CodeAction)
    assert action.kind == types.CodeActionKind.QuickFix
    assert action.diagnostics is not None
    assert [d.message for d in action.diagnostics] == [diagnostic.message]
    assert action.edit is not None and action.edit.changes is not None
    edits = [
        (edit.range.start.line, edit.range.start.character, edit.new_text)
        for edit in action.edit.changes[uri]
    ]
    assert all(edit.range.start == edit.range.end for edit in action.edit.changes[uri])
    assert edits == [
        (
            line_of("from stereotypes import Gateway", FINES),
            0,
            "from spakky.core.pod.annotations.primary import Primary\n",
        ),
        (line_of("class LocalFineTable", FINES) - 2, 0, "@Primary()\n"),
    ]


async def test_code_action_on_shared_line_expect_only_the_diagnosed_parameter(
    editor: Editor,
) -> None:
    """한 줄에 고를 수 없는 인자가 여럿이어도 그 진단의 인자에 대한 수정만 온다."""
    uri = (editor.root / "payments.py").as_uri()
    by_type = {
        d.message.split(" (")[0]: d
        for d in editor.diagnostics[uri]
        if d.message.startswith("2 pods provide")
    }

    titles = {}
    for requested, diagnostic in by_type.items():
        actions = await editor.client.text_document_code_action_async(
            types.CodeActionParams(
                text_document=types.TextDocumentIdentifier(uri=uri),
                range=diagnostic.range,
                context=types.CodeActionContext(diagnostics=[diagnostic]),
            )
        )
        titles[requested] = [action.title for action in actions or []]

    assert titles == {
        "2 pods provide IPaymentGateway": [
            "Mark CardGateway as @Primary",
            "Mark BankGateway as @Primary",
        ],
        "2 pods provide Receipt": [],
        "2 pods provide ILedger": [],
    }


async def test_initialize_expect_hover_symbol_and_code_action_announced(
    editor: Editor,
) -> None:
    """서버는 Hover, Workspace Symbol, Code Action을 지원한다고 에디터에 알린다."""
    assert editor.capabilities.hover_provider
    assert editor.capabilities.workspace_symbol_provider
    assert editor.capabilities.code_action_provider
