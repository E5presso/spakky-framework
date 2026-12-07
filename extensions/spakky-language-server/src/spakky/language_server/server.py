"""Language server that shows the pods and the event flow of a workspace inside an editor."""

from collections.abc import Callable
from pathlib import Path

from lsprotocol import types
from pygls import uris
from pygls.lsp.server import LanguageServer

from spakky.saga.eventflow.analyzer import analyze
from spakky.saga.eventflow.error import EventFlowSourceNotFoundError

from spakky.language_server.events import FlowIndex
from spakky.language_server.places import Finding, FindingSeverity, Lens, Place
from spakky.language_server.pods import PodAnalyzer, PodGraph, PodInfo, PodKind

SERVER_NAME = "spakky"
SERVER_VERSION = "0.1.0"
SHOW_LOCATIONS_COMMAND = "spakky.showLocations"
"""Editor-side command a code lens runs: `(uri, line, locations)`."""
FOCUS_REQUEST = "spakky/eventflow/focus"
"""Request for the flow around a line: `{uri, line}` with a 0-based line."""
PODS_REQUEST = "spakky/pods"
"""Request for every pod with what it needs and where it is injected."""
_SEVERITIES = {
    FindingSeverity.ERROR: types.DiagnosticSeverity.Error,
    FindingSeverity.WARNING: types.DiagnosticSeverity.Warning,
    FindingSeverity.INFORMATION: types.DiagnosticSeverity.Information,
}
_SYMBOL_KINDS = {
    PodKind.CLASS: types.SymbolKind.Class,
    PodKind.FUNCTION: types.SymbolKind.Function,
}
_CONTAINER = "{service} · {stereotype}"
"""Text an editor shows beside a pod in its symbol search."""
_MARK_PRIMARY = "Mark {name} as @Primary"
_DATA_POD = "pod"
_DATA_PARAMETER = "parameter"
"""Keys of `Diagnostic.data` that name the parameter a diagnostic is about."""
_LINE_END = 10_000
"""Column past the end of any line, so a range covers the whole line."""


class SpakkyLanguageServer(LanguageServer):
    """Analyzes the workspace on start and on every save, and answers from the result."""

    _root: Path | None
    """Directory being analyzed; None until the editor names its workspace."""
    _index: FlowIndex | None
    """Result of the last analysis that succeeded; None before the first one."""
    _pods: PodGraph | None
    """Pods found by the last analysis that succeeded; None before the first one."""
    _marked: set[str]
    """Paths that currently carry diagnostics, so stale ones can be cleared."""

    def __init__(self) -> None:
        super().__init__(SERVER_NAME, SERVER_VERSION)
        self._root = None
        self._index = None
        self._pods = None
        self._marked = set()
        self._register(types.INITIALIZED, self._on_initialized)
        self._register(types.TEXT_DOCUMENT_DID_SAVE, self._on_saved)
        self._register(types.TEXT_DOCUMENT_IMPLEMENTATION, self._on_implementation)
        self._register(types.TEXT_DOCUMENT_REFERENCES, self._on_references)
        self._register(types.TEXT_DOCUMENT_CODE_LENS, self._on_code_lens)
        self._register(types.TEXT_DOCUMENT_HOVER, self._on_hover)
        self._register(types.WORKSPACE_SYMBOL, self._on_workspace_symbol)
        self._register(types.TEXT_DOCUMENT_CODE_ACTION, self._on_code_action)
        self._register(FOCUS_REQUEST, self._on_focus)
        self._register(PODS_REQUEST, self._on_pods)

    def _register[ParamsT, ResultT](
        self, method: str, handler: Callable[[ParamsT], ResultT]
    ) -> None:
        """Register a bound method; pygls stores attributes on the function it is given."""

        def call(params: ParamsT) -> ResultT:
            return handler(params)

        self.feature(method)(call)

    def _on_initialized(self, params: types.InitializedParams) -> None:
        root = self.workspace.root_path
        if root is None:
            return
        self._root = Path(root)
        self._analyze()

    def _on_saved(self, params: types.DidSaveTextDocumentParams) -> None:
        self._analyze()
        if self._index is not None:
            self.workspace_code_lens_refresh(None)

    def _on_implementation(
        self, params: types.ImplementationParams
    ) -> list[types.Location]:
        return self._targets(params.text_document.uri, params.position)

    def _on_references(self, params: types.ReferenceParams) -> list[types.Location]:
        return self._targets(params.text_document.uri, params.position)

    def _on_code_lens(self, params: types.CodeLensParams) -> list[types.CodeLens]:
        path = self._relative(params.text_document.uri)
        if self._index is None or self._pods is None or path is None:
            return []
        lenses: tuple[Lens, ...] = (*self._pods.lenses(path), *self._index.lenses(path))
        return [
            types.CodeLens(
                range=self._range(lens.place),
                command=types.Command(
                    title=lens.title,
                    command=SHOW_LOCATIONS_COMMAND,
                    arguments=[
                        params.text_document.uri,
                        lens.place.line - 1,
                        [self._location(target) for target in lens.targets],
                    ],
                ),
            )
            for lens in lenses
        ]

    def _on_hover(self, params: types.HoverParams) -> types.Hover | None:
        path = self._relative(params.text_document.uri)
        if self._pods is None or path is None:
            return None
        position = params.position
        text = self._pods.hover(path, position.line + 1, position.character)
        if text is None:
            return None
        return types.Hover(
            contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=text)
        )

    def _on_workspace_symbol(
        self, params: types.WorkspaceSymbolParams
    ) -> list[types.SymbolInformation]:
        if self._pods is None:
            return []
        return [
            types.SymbolInformation(
                name=pod.name,
                kind=_SYMBOL_KINDS[pod.kind],
                location=self._location(pod.place),
                container_name=_CONTAINER.format(
                    service=pod.service, stereotype=pod.stereotype
                ),
            )
            for pod in self._pods.symbols(params.query)
        ]

    def _on_code_action(self, params: types.CodeActionParams) -> list[types.CodeAction]:
        if self._pods is None:
            return []
        return [
            types.CodeAction(
                title=_MARK_PRIMARY.format(name=candidate.name),
                kind=types.CodeActionKind.QuickFix,
                diagnostics=[diagnostic],
                edit=self._mark_primary(candidate),
            )
            for diagnostic in params.context.diagnostics
            for candidate in self._pods.primary_fixes(*self._parameter(diagnostic))
        ]

    def _parameter(self, diagnostic: types.Diagnostic) -> tuple[str, str]:
        """Read the pod and parameter a diagnostic of this server is about.

        Two empty strings, which name no parameter, when it carries none.
        """
        data = diagnostic.data
        if not isinstance(data, dict):
            return "", ""
        return str(data.get(_DATA_POD, "")), str(data.get(_DATA_PARAMETER, ""))

    def _mark_primary(self, pod: PodInfo) -> types.WorkspaceEdit:
        root = self._root if self._root is not None else Path()
        return types.WorkspaceEdit(
            changes={
                (root / pod.place.path).as_uri(): [
                    types.TextEdit(
                        range=types.Range(
                            start=types.Position(insertion.place.line - 1, 0),
                            end=types.Position(insertion.place.line - 1, 0),
                        ),
                        new_text=insertion.text,
                    )
                    for insertion in pod.mark_primary
                ]
            }
        )

    def _on_focus(self, params: object) -> dict[str, object] | None:
        # getattr: pygls hands the params of a custom request as a generated tuple type.
        uri, line = getattr(params, "uri", None), getattr(params, "line", None)
        if not isinstance(uri, str) or not isinstance(line, int):
            return None
        path = self._relative(uri)
        if self._index is None or path is None or self._root is None:
            return None
        focus = self._index.focus(path, line + 1)
        if focus is not None:
            focus["root"] = self._root.as_uri()
        return focus

    def _on_pods(self, params: object) -> dict[str, object] | None:
        if self._pods is None or self._root is None:
            return None
        return {"root": self._root.as_uri(), "pods": self._pods.tree()}

    def _analyze(self) -> None:
        """Analyze the workspace again and replace the diagnostics of every file."""
        if self._root is None:
            return
        try:
            index = FlowIndex(analyze(self._root))
            pods = PodAnalyzer.analyze(self._root)
        except (SyntaxError, EventFlowSourceNotFoundError) as error:
            # A file that does not parse while it is being edited keeps the last result.
            self.window_log_message(
                types.LogMessageParams(
                    type=types.MessageType.Warning,
                    message=f"Event flow analysis skipped: {error}",
                )
            )
            return
        self._index, self._pods = index, pods
        by_path: dict[str, list[Finding]] = {}
        for finding in (*pods.findings(), *index.findings()):
            by_path.setdefault(finding.place.path, []).append(finding)
        for path in self._marked | set(by_path):
            self.text_document_publish_diagnostics(
                types.PublishDiagnosticsParams(
                    uri=(self._root / path).as_uri(),
                    diagnostics=[
                        types.Diagnostic(
                            range=self._range(finding.place),
                            severity=_SEVERITIES[finding.severity],
                            source=SERVER_NAME,
                            message=finding.message,
                            data={
                                _DATA_POD: finding.parameter[0],
                                _DATA_PARAMETER: finding.parameter[1],
                            }
                            if finding.parameter is not None
                            else None,
                        )
                        for finding in by_path.get(path, [])
                    ],
                )
            )
        self._marked = set(by_path)

    def _targets(self, uri: str, position: types.Position) -> list[types.Location]:
        path = self._relative(uri)
        if self._index is None or self._pods is None or path is None:
            return []
        line = position.line + 1
        places = {
            *self._index.targets(path, line),
            *self._pods.targets(path, line, position.character),
        }
        return [self._location(place) for place in sorted(places)]

    def _relative(self, uri: str) -> str | None:
        """Return the path of a document relative to the analyzed root.

        None when the document is outside it, or has no file path.
        """
        path = uris.to_fs_path(uri)
        if path is None or self._root is None:
            return None
        resolved = Path(path).resolve()
        root = self._root.resolve()
        if not resolved.is_relative_to(root):
            return None
        return resolved.relative_to(root).as_posix()

    def _location(self, place: Place) -> types.Location:
        root = self._root if self._root is not None else Path()
        return types.Location(
            uri=(root / place.path).as_uri(), range=self._range(place)
        )

    def _range(self, place: Place) -> types.Range:
        return types.Range(
            start=types.Position(line=place.line - 1, character=0),
            end=types.Position(line=place.line - 1, character=_LINE_END),
        )


def main() -> None:
    """Serve the language server over standard input and output."""
    SpakkyLanguageServer().start_io()
