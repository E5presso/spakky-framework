"""Stage 4: follow calls from a starting method and collect the events they emit."""

import ast
from dataclasses import dataclass, field

from spakky.saga.eventflow.inference import Definition, Inference, Scope, TypeValue
from spakky.saga.eventflow.model import Emission
from spakky.saga.eventflow.rules import (
    AGGREGATE_EMIT_METHOD,
    EVENT_ROOTS,
    PUBLISH_METHODS,
    PUBLISHER_TYPES,
)
from spakky.saga.eventflow.symbols import SymbolTable

_CONSTRUCTOR_METHODS = ("__init__", "__post_init__")


@dataclass(slots=True)
class Reached:
    """What a starting method can emit, and the publish calls that could not be read."""

    emissions: set[Emission] = field(default_factory=set[Emission])
    unresolved: set[str] = field(default_factory=set[str])


class CallGraph:
    """Walks method bodies by the types of their call receivers."""

    def __init__(self, table: SymbolTable, inference: Inference) -> None:
        self._table = table
        self._inference = inference

    def is_event(self, qualname: str, seen: frozenset[str] = frozenset()) -> bool:
        """Tell whether a class derives from a framework event base."""
        if qualname in EVENT_ROOTS:
            return True
        symbol = self._table.get_class(qualname)
        if symbol is None or qualname in seen:
            return False
        return any(
            (base := self._table.resolve_expression(symbol.module, node)) is not None
            and self.is_event(base, seen | {qualname})
            for node in symbol.node.bases
        )

    def reach(self, start: Definition) -> Reached:
        """Return everything reachable from `start`."""
        reached = Reached()
        self._visit(start, set(), reached)
        return reached

    def _visit(
        self,
        definition: Definition,
        seen: set[tuple[str, TypeValue | None]],
        reached: Reached,
    ) -> None:
        key = (definition.function.qualname, definition.owner)
        if key in seen:
            return
        seen.add(key)
        scope = self._inference.scope(definition)
        for node in ast.walk(definition.function.node):
            if not isinstance(node, ast.Call):
                continue
            if self._record_emission(node, definition, scope, reached):
                continue
            for callee in self._callees(node, scope):
                self._visit(callee, seen, reached)

    def _record_emission(
        self, call: ast.Call, definition: Definition, scope: Scope, reached: Reached
    ) -> bool:
        """Record a publish call. Returns False when the call is an ordinary one."""
        match call.func:
            case ast.Attribute(value=receiver, attr=method) if (
                method == AGGREGATE_EMIT_METHOD or method in PUBLISH_METHODS
            ):
                pass
            case _:
                return False
        where = f"{definition.function.path}:{call.lineno}"
        argument = (
            self._inference.infer(call.args[0], scope) if call.args else frozenset()
        )
        events = [
            value.name
            for value in argument
            if not value.is_class and self.is_event(value.name)
        ]
        for event in events:
            reached.emissions.add(
                Emission(event=event.rsplit(".", 1)[-1], via=method, source=where)
            )
        if events:
            return True
        hands_to_publisher = method == AGGREGATE_EMIT_METHOD or any(
            value.name in PUBLISHER_TYPES
            for value in self._inference.infer(receiver, scope)
        )
        if hands_to_publisher:
            reached.unresolved.add(where)
        return hands_to_publisher

    def _callees(self, call: ast.Call, scope: Scope) -> list[Definition]:
        match call.func:
            case ast.Attribute(value=receiver, attr=method):
                return [
                    definition
                    for value in self._inference.infer(receiver, scope)
                    for definition in self._inference.definitions(value, method)
                ]
            case _:
                pass
        function = self._inference.function_named(call.func, scope)
        if function is not None:
            return [Definition(function, None)]
        return [
            definition
            for value in self._inference.infer(call.func, scope)
            if value.is_class
            for method in _CONSTRUCTOR_METHODS
            for definition in self._inference.definitions(value, method)
        ]
