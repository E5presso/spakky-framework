"""Reads service source code without importing it and finds its event flow.

The analysis starts at every `@on_event` and `@on_fault` method and follows
calls by type: constructor-injected dependencies, local variables, class
methods, and return annotations. A publish call counts when its argument is an
event class the code names directly. Anything else is reported as unresolved
instead of guessed.
"""

import ast
from dataclasses import dataclass, field
from pathlib import Path

from spakky.saga.eventflow.error import EventFlowSourceNotFoundError
from spakky.saga.eventflow.model import (
    EventFlowModel,
    FlowIssue,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

_EVENT_ROOTS = frozenset(
    {"AbstractEvent", "AbstractDomainEvent", "AbstractIntegrationEvent"}
)
_PUBLISHERS = frozenset(
    {"IEventBus", "IAsyncEventBus", "IEventPublisher", "IAsyncEventPublisher"}
)
_PUBLISH_METHODS = frozenset({"send", "publish"})
_AGGREGATE_EMIT_METHOD = "add_event"
_HANDLER_DECORATORS = frozenset({"EventHandler", "event_handler"})
_USE_CASE_DECORATORS = frozenset({"UseCase", "use_case"})
_START_DECORATORS = {
    "on_event": FlowNodeKind.ON_EVENT,
    "on_fault": FlowNodeKind.ON_FAULT,
}
_USE_CASE_METHOD = "run"
_SHARED_SERVICE = "(shared)"

type _Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass
class _ClassInfo:
    qualname: str
    name: str
    module: str
    service: str
    path: str
    node: ast.ClassDef
    bases: list[str] = field(default_factory=list)
    methods: dict[str, _Function] = field(default_factory=dict)
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class _Reached:
    emits: set[str] = field(default_factory=set)
    unresolved: set[str] = field(default_factory=set)


def _parse_annotation(text: str) -> ast.expr | None:
    """Parse a quoted annotation such as `"Order | None"`."""
    try:
        return ast.parse(text, mode="eval").body
    except SyntaxError:
        return None


def _simple_name(node: ast.expr | None) -> str | None:
    """Return the class name a type expression or call target refers to."""
    match node:
        case ast.Name(id=name):
            return name
        case ast.Attribute(attr=name):
            return name
        case ast.Subscript(value=value):
            return _simple_name(value)
        case ast.Constant(value=str(text)):
            return _simple_name(_parse_annotation(text))
        case ast.BinOp(left=left, right=right):
            name = _simple_name(left)
            return _simple_name(right) if name == "None" else name
        case ast.Call(func=func):
            return _simple_name(func)
        case _:
            return None


class _Project:
    """Classes of the analyzed source tree, addressed by `module.Class`."""

    def __init__(self, root: Path, service: str | None) -> None:
        self._classes: dict[str, _ClassInfo] = {}
        self._imports: dict[str, dict[str, str]] = {}
        self._implementations: dict[str, list[str]] = {}
        for path in sorted(root.rglob("*.py")):
            self._load(root, path, service)
        for info in self._classes.values():
            info.bases = [
                self.resolve(info.module, base)
                for node in info.node.bases
                if (base := _simple_name(node)) is not None
            ]
            self._read_attributes(info)
        for info in self._classes.values():
            for base in info.bases:
                self._implementations.setdefault(base, []).append(info.qualname)

    def _load(self, root: Path, path: Path, service: str | None) -> None:
        relative = path.relative_to(root)
        module = ".".join(relative.with_suffix("").parts)
        own_service = service or (
            relative.parts[0] if len(relative.parts) > 1 else _SHARED_SERVICE
        )
        imports: dict[str, str] = {}
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                for alias in node.names:
                    imports[alias.asname or alias.name] = f"{node.module}.{alias.name}"
            elif isinstance(node, ast.ClassDef):
                info = _ClassInfo(
                    qualname=f"{module}.{node.name}",
                    name=node.name,
                    module=module,
                    service=own_service,
                    path=relative.as_posix(),
                    node=node,
                )
                for item in node.body:
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                        info.methods[item.name] = item
                self._classes[info.qualname] = info
        self._imports[module] = imports

    def _read_attributes(self, info: _ClassInfo) -> None:
        """Record `self._x = parameter` assignments of `__init__` by parameter type."""
        init = info.methods.get("__init__")
        if init is None:
            return
        parameters = {
            argument.arg: name
            for argument in init.args.args + init.args.kwonlyargs
            if (name := _simple_name(argument.annotation)) is not None
        }
        for statement in ast.walk(init):
            match statement:
                case ast.Assign(
                    targets=[ast.Attribute(value=ast.Name(id="self"), attr=attribute)],
                    value=ast.Name(id=parameter),
                ) if parameter in parameters:
                    info.attributes[attribute] = self.resolve(
                        info.module, parameters[parameter]
                    )
                case _:
                    continue

    def resolve(self, module: str, name: str) -> str:
        """Return `module.Class` for a project class, or `name` for an outside one."""
        local = f"{module}.{name}"
        if local in self._classes:
            return local
        imported = self._imports.get(module, {}).get(name)
        if imported is None:
            return name
        for qualname in self._classes:
            if qualname == imported or qualname.endswith(f".{imported}"):
                return qualname
        for qualname in self._classes:
            if imported.endswith(f".{qualname}"):
                return qualname
        return name

    def get(self, qualname: str) -> _ClassInfo | None:
        return self._classes.get(qualname)

    def classes(self) -> list[_ClassInfo]:
        return list(self._classes.values())

    def candidates(self, type_name: str) -> list[str]:
        """Return the type and every project class that derives from it."""
        found = [type_name]
        for implementation in self._implementations.get(type_name, []):
            found.extend(self.candidates(implementation))
        return found

    def is_event(self, type_name: str, seen: frozenset[str] = frozenset()) -> bool:
        if type_name in _EVENT_ROOTS:
            return True
        info = self._classes.get(type_name)
        if info is None or type_name in seen:
            return False
        return any(self.is_event(base, seen | {type_name}) for base in info.bases)

    def method(self, type_name: str, name: str) -> tuple[_ClassInfo, _Function] | None:
        """Find `name` on the class or the nearest project base that defines it."""
        info = self._classes.get(type_name)
        if info is None:
            return None
        if name in info.methods:
            return info, info.methods[name]
        for base in info.bases:
            found = self.method(base, name)
            if found is not None:
                return found
        return None


class _Walker:
    """Follows calls from one starting method and collects emitted events."""

    def __init__(self, project: _Project) -> None:
        self._project = project

    def reach(self, type_name: str, method: str) -> _Reached:
        reached = _Reached()
        self._visit(type_name, method, set(), reached)
        return reached

    def _return_type(self, type_name: str, method: str) -> str | None:
        found = self._project.method(type_name, method)
        if found is None:
            return None
        owner, function = found
        name = _simple_name(function.returns)
        if name is None or name == "None":
            return None
        return (
            type_name if name == "Self" else self._project.resolve(owner.module, name)
        )

    def _type_of(
        self, expression: ast.expr, owner: _ClassInfo, variables: dict[str, str]
    ) -> str | None:
        """Return the type name of an expression, or None when the code does not say."""
        match expression:
            case ast.Await(value=value):
                return self._type_of(value, owner, variables)
            case ast.Name(id="self" | "cls"):
                return owner.qualname
            case ast.Name(id=name):
                if name in variables:
                    return variables[name]
                resolved = self._project.resolve(owner.module, name)
                return resolved if self._project.get(resolved) is not None else None
            case ast.Attribute(value=ast.Name(id="self"), attr=attribute):
                return owner.attributes.get(attribute)
            case ast.Call(func=ast.Name(id="cls")):
                return owner.qualname
            case ast.Call(func=ast.Name(id=name)):
                resolved = self._project.resolve(owner.module, name)
                return resolved if self._project.get(resolved) is not None else None
            case ast.Call(func=ast.Attribute(value=receiver, attr=method)):
                receiver_type = self._type_of(receiver, owner, variables)
                if receiver_type is None:
                    return None
                for candidate in self._project.candidates(receiver_type):
                    returned = self._return_type(candidate, method)
                    if returned is not None:
                        return returned
                return None
            case _:
                return None

    def _variables(self, owner: _ClassInfo, function: _Function) -> dict[str, str]:
        variables = {
            argument.arg: self._project.resolve(owner.module, name)
            for argument in function.args.args + function.args.kwonlyargs
            if (name := _simple_name(argument.annotation)) is not None
        }
        for node in ast.walk(function):
            match node:
                case ast.Assign(targets=[ast.Name(id=target)], value=value):
                    assigned = self._type_of(value, owner, variables)
                    if assigned is not None:
                        variables[target] = assigned
                case _:
                    continue
        return variables

    def _visit(
        self,
        type_name: str,
        method: str,
        seen: set[tuple[str, str]],
        reached: _Reached,
    ) -> None:
        found = self._project.method(type_name, method)
        if found is None:
            return
        owner, function = found
        if (owner.qualname, method) in seen:
            return
        seen.add((owner.qualname, method))
        variables = self._variables(owner, function)
        for node in ast.walk(function):
            match node:
                case ast.Call(func=ast.Attribute(value=receiver, attr=called)):
                    receiver_type = self._type_of(receiver, owner, variables)
                    if self._is_publish(receiver_type, called):
                        self._record(node, owner, variables, reached)
                        continue
                    if receiver_type is None:
                        continue
                    for candidate in self._project.candidates(receiver_type):
                        self._visit(candidate, called, seen, reached)
                case _:
                    continue

    def _is_publish(self, receiver_type: str | None, called: str) -> bool:
        if called == _AGGREGATE_EMIT_METHOD:
            return True
        return called in _PUBLISH_METHODS and receiver_type in _PUBLISHERS

    def _record(
        self,
        call: ast.Call,
        owner: _ClassInfo,
        variables: dict[str, str],
        reached: _Reached,
    ) -> None:
        emitted = self._type_of(call.args[0], owner, variables) if call.args else None
        if emitted is not None and self._project.is_event(emitted):
            reached.emits.add(emitted.rsplit(".", 1)[-1])
            return
        reached.unresolved.add(f"{owner.path}:{call.lineno}")


def _decorated(node: ast.ClassDef | _Function, names: frozenset[str]) -> bool:
    return any(_simple_name(decorator) in names for decorator in node.decorator_list)


def _start_nodes(project: _Project, walker: _Walker) -> tuple[list[FlowNode], set[str]]:
    nodes: list[FlowNode] = []
    unresolved: set[str] = set()
    for info in project.classes():
        if not _decorated(info.node, _HANDLER_DECORATORS):
            continue
        for name, function in info.methods.items():
            for decorator in function.decorator_list:
                kind = _START_DECORATORS.get(_simple_name(decorator) or "")
                if kind is None or not isinstance(decorator, ast.Call):
                    continue
                reached = walker.reach(info.qualname, name)
                unresolved |= reached.unresolved
                nodes.append(
                    FlowNode(
                        kind=kind,
                        service=info.service,
                        name=f"{info.name}.{name}",
                        event=_simple_name(decorator.args[0])
                        if decorator.args
                        else None,
                        emits=tuple(sorted(reached.emits)),
                        source=f"{info.path}:{function.lineno}",
                    )
                )
    return nodes, unresolved


def _entry_nodes(
    project: _Project, walker: _Walker, already_emitted: set[str]
) -> tuple[list[FlowNode], set[str]]:
    """Use cases that emit an event no handler emits: where a flow begins."""
    nodes: list[FlowNode] = []
    unresolved: set[str] = set()
    for info in project.classes():
        function = info.methods.get(_USE_CASE_METHOD)
        if function is None or not _decorated(info.node, _USE_CASE_DECORATORS):
            continue
        reached = walker.reach(info.qualname, _USE_CASE_METHOD)
        emits = reached.emits - already_emitted
        if not emits:
            continue
        unresolved |= reached.unresolved
        nodes.append(
            FlowNode(
                kind=FlowNodeKind.ENTRY,
                service=info.service,
                name=f"{info.name}.{_USE_CASE_METHOD}",
                event=None,
                emits=tuple(sorted(emits)),
                source=f"{info.path}:{function.lineno}",
            )
        )
    return nodes, unresolved


def _issues(nodes: list[FlowNode], unresolved: set[str]) -> tuple[FlowIssue, ...]:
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
        for where in sorted(unresolved)
    ]
    found += [
        FlowIssue(kind=FlowIssueKind.NO_SUBSCRIBER, subject=event)
        for event in sorted(emitted - received)
    ]
    found += [
        FlowIssue(kind=FlowIssueKind.NO_FAULT_HANDLER, subject=event)
        for event in sorted(received - undone)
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
    project = _Project(root, service)
    walker = _Walker(project)
    nodes, unresolved = _start_nodes(project, walker)
    handler_emits = {event for node in nodes for event in node.emits}
    entries, entry_unresolved = _entry_nodes(project, walker, handler_emits)
    nodes += entries
    nodes.sort(key=lambda node: (node.service, node.name, node.kind.value))
    return EventFlowModel(
        nodes=tuple(nodes),
        issues=_issues(nodes, unresolved | entry_unresolved),
    )
