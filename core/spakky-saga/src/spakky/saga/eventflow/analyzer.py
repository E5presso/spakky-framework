"""Reads service source code without importing it and finds its event flow.

The analysis runs in stages, each in its own module:

1. `source`: parse every file under the root.
2. `symbols`: collect classes, functions, and imports, and resolve names.
3. `inference`: read the types of expressions from annotations and assignments.
4. `callgraph`: follow calls from each starting method and collect emissions.
5. this module: apply the Spakky rules in `rules` and build the model.

A publish call counts when the type of its argument is an event class. A call
that hands something to a publisher without a readable event type is reported
as unresolved instead of guessed.
"""

import ast
from pathlib import Path

from spakky.saga.eventflow.callgraph import CallGraph, Reached
from spakky.saga.eventflow.error import EventFlowSourceNotFoundError
from spakky.saga.eventflow.inference import Definition, Inference, TypeValue
from spakky.saga.eventflow.model import (
    EventFlowModel,
    EventInfo,
    EventKind,
    FlowIssue,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)
from spakky.saga.eventflow.rules import (
    EVENT_ROOTS,
    HANDLER_DECORATORS,
    START_DECORATORS,
    USE_CASE_DECORATORS,
    USE_CASE_METHOD,
)
from spakky.saga.eventflow.source import load_modules
from spakky.saga.eventflow.symbols import ClassSymbol, SymbolTable


class _Analysis:
    def __init__(self, table: SymbolTable) -> None:
        self._table = table
        self._graph = CallGraph(table, Inference(table))
        self._unresolved: set[str] = set()

    def _decorator_names(
        self, symbol: ClassSymbol, decorators: list[ast.expr]
    ) -> set[str]:
        """Return the original names of decorators, whatever alias they were imported as."""
        return {
            name
            for decorator in decorators
            if (name := self._decorator_name(symbol, decorator)) is not None
        }

    def _decorator_name(self, symbol: ClassSymbol, decorator: ast.expr) -> str | None:
        resolved = self._table.resolve_expression(symbol.module, decorator)
        return resolved.rsplit(".", 1)[-1] if resolved is not None else None

    def _event_kind(
        self, qualname: str, seen: frozenset[str] = frozenset()
    ) -> EventKind:
        if qualname in EVENT_ROOTS:
            return EVENT_ROOTS[qualname]
        symbol = self._table.get_class(qualname)
        if symbol is None or qualname in seen:
            return EventKind.UNKNOWN
        for node in symbol.node.bases:
            base = self._table.resolve_expression(symbol.module, node)
            if base is not None and self._graph.is_event(base, seen | {qualname}):
                return self._event_kind(base, seen | {qualname})
        return EventKind.UNKNOWN

    def _reach(self, symbol: ClassSymbol, method: str) -> Reached:
        return self._graph.reach(
            Definition(symbol.methods[method], TypeValue(symbol.qualname))
        )

    def _node(
        self,
        kind: FlowNodeKind,
        symbol: ClassSymbol,
        method: str,
        event: str | None,
        reached: Reached,
    ) -> FlowNode:
        self._unresolved |= reached.unresolved
        return FlowNode(
            kind=kind,
            service=symbol.service,
            name=f"{symbol.name}.{method}",
            event=event,
            emissions=tuple(
                sorted(reached.emissions, key=lambda e: (e.event, e.source, e.via))
            ),
            source=f"{symbol.path}:{symbol.methods[method].node.lineno}",
        )

    def handler_nodes(self) -> list[FlowNode]:
        nodes: list[FlowNode] = []
        for symbol in self._table.classes():
            if (
                not self._decorator_names(symbol, symbol.node.decorator_list)
                & HANDLER_DECORATORS
            ):
                continue
            for name, method in symbol.methods.items():
                for decorator in method.node.decorator_list:
                    if not isinstance(decorator, ast.Call) or not decorator.args:
                        continue
                    if not isinstance(decorator.args[0], ast.Name | ast.Attribute):
                        continue
                    kind = START_DECORATORS.get(
                        self._decorator_name(symbol, decorator) or ""
                    )
                    event = self._table.resolve_expression(
                        symbol.module, decorator.args[0]
                    )
                    if kind is None or event is None:
                        continue
                    nodes.append(
                        self._node(
                            kind,
                            symbol,
                            name,
                            event.rsplit(".", 1)[-1],
                            self._reach(symbol, name),
                        )
                    )
        return nodes

    def entry_nodes(self, emitted_by_handlers: set[str]) -> list[FlowNode]:
        """Use cases that emit an event no handler emits: where a flow begins."""
        nodes: list[FlowNode] = []
        for symbol in self._table.classes():
            if USE_CASE_METHOD not in symbol.methods:
                continue
            if (
                not self._decorator_names(symbol, symbol.node.decorator_list)
                & USE_CASE_DECORATORS
            ):
                continue
            reached = self._reach(symbol, USE_CASE_METHOD)
            reached.emissions = {
                emission
                for emission in reached.emissions
                if emission.event not in emitted_by_handlers
            }
            if reached.emissions:
                nodes.append(
                    self._node(
                        FlowNodeKind.ENTRY, symbol, USE_CASE_METHOD, None, reached
                    )
                )
        return nodes

    def events(self, nodes: list[FlowNode]) -> tuple[EventInfo, ...]:
        mentioned = {event for node in nodes for event in node.emits} | {
            node.event for node in nodes if node.event is not None
        }
        declared = {
            symbol.name: symbol
            for symbol in self._table.classes()
            if self._graph.is_event(symbol.qualname)
        }
        infos: list[EventInfo] = []
        for name in sorted(mentioned):
            symbol = declared.get(name)
            infos.append(
                EventInfo(
                    name=name,
                    kind=self._event_kind(symbol.qualname)
                    if symbol is not None
                    else EventKind.UNKNOWN,
                    service=symbol.service if symbol is not None else None,
                    source=f"{symbol.path}:{symbol.node.lineno}"
                    if symbol is not None
                    else None,
                )
            )
        return tuple(infos)

    def issues(self, nodes: list[FlowNode]) -> tuple[FlowIssue, ...]:
        emitted = {event for node in nodes for event in node.emits}
        received = {
            node.event
            for node in nodes
            if node.kind is FlowNodeKind.ON_EVENT and node.event is not None
        }
        undone = {
            node.event
            for node in nodes
            if node.kind is FlowNodeKind.ON_FAULT and node.event is not None
        }
        found = [
            FlowIssue(kind=FlowIssueKind.UNRESOLVED_EMISSION, subject=where)
            for where in sorted(self._unresolved)
        ]
        found += [
            FlowIssue(kind=FlowIssueKind.NO_SUBSCRIBER, subject=event)
            for event in sorted(emitted - received)
        ]
        found += [
            FlowIssue(kind=FlowIssueKind.NO_FAULT_HANDLER, subject=event)
            for event in sorted(received - undone)
        ]
        found += [
            FlowIssue(
                kind=FlowIssueKind.EVENT_CYCLE,
                subject=" -> ".join(str(node.event) for node in (*cycle, cycle[0])),
            )
            for cycle in EventFlowModel(
                events=(), nodes=tuple(nodes), issues=()
            ).cycles()
        ]
        return tuple(found)


def analyze(root: Path, *, service: str | None = None) -> EventFlowModel:
    """Analyze the Python sources under `root`.

    Args:
        root: Directory whose `*.py` files are read. A file's service is the
            first directory below `root`.
        service: Service name for every file, for a repository that holds one
            service.

    Raises:
        EventFlowSourceNotFoundError: `root` is not an existing directory.
    """
    if not root.is_dir():
        raise EventFlowSourceNotFoundError()
    analysis = _Analysis(SymbolTable(load_modules(root, service)))
    nodes = analysis.handler_nodes()
    nodes += analysis.entry_nodes({event for node in nodes for event in node.emits})
    nodes.sort(key=lambda node: (node.service, node.name, node.kind.value))
    return EventFlowModel(
        events=analysis.events(nodes),
        nodes=tuple(nodes),
        issues=analysis.issues(nodes),
    )
