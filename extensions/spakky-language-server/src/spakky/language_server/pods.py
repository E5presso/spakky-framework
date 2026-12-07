"""Finds the pods of a workspace and which pod each constructor parameter receives."""

import ast
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from spakky.saga.eventflow.source import load_modules
from spakky.saga.eventflow.symbols import ClassSymbol, FunctionNode, SymbolTable

from spakky.language_server.places import Finding, FindingSeverity, Lens, Place

POD_DECORATORS = frozenset(
    {
        "pod",
        "controller",
        "usecase",
        "configuration",
        "repository",
        "eventhandler",
        "taskhandler",
        "aspect",
        "asyncaspect",
        "saga",
        "agent",
        "apicontroller",
        "grpccontroller",
        "clicontroller",
    }
)
"""Decorators that register a pod, lower-cased with underscores removed."""
_PRIMARY_DECORATOR = "primary"
_ANNOTATED = "Annotated"
_OPTIONAL = "Optional"
_QUALIFIER = "Qualifier"
_NAME_KEYWORD = "name"
_CONSTRUCTOR = "__init__"
_SINGLE_ELEMENT_COLLECTIONS = frozenset(
    {"list", "tuple", "set", "frozenset", "Sequence"}
)
_KEYED_COLLECTIONS = frozenset({"dict", "Mapping"})
_SELF_AND_CLS = 1


class DependencyState(StrEnum):
    """What the container would do with one constructor parameter."""

    RESOLVED = "resolved"
    """Exactly one pod is chosen."""
    COLLECTION = "collection"
    """Every matching pod is injected as a list, tuple, or dict."""
    QUALIFIED = "qualified"
    """A `Qualifier` picks among the candidates at runtime."""
    AMBIGUOUS = "ambiguous"
    """Several pods match and none is chosen by `@Primary` or by name."""
    MISSING = "missing"
    """The type is declared in this workspace and no pod provides it."""
    EXTERNAL = "external"
    """The type is declared outside this workspace, so its pod is too."""


@dataclass(frozen=True, slots=True)
class Dependency:
    """One constructor parameter of a pod."""

    name: str
    type_name: str
    """Name of the requested type as written, without `Annotated` or `| None`."""
    place: Place
    column: int
    end_column: int
    candidates: tuple[str, ...]
    """Identifiers of the pods that provide the requested type."""
    chosen: tuple[str, ...]
    """Identifiers of the pods injected: one when resolved, all for a collection."""
    state: DependencyState


@dataclass(frozen=True, slots=True)
class PodInfo:
    """One class or function registered as a pod."""

    identifier: str
    """Qualified name of the class or function."""
    name: str
    stereotype: str
    """Decorator that registered it, as written (`UseCase`, `use_case`, `Pod`)."""
    service: str
    place: Place
    primary: bool
    pod_name: str
    """`name=` given to the decorator; empty when none was given."""
    provides: tuple[str, ...]
    """The pod's own type and every base type it can be injected as."""
    dependencies: tuple[Dependency, ...]


@dataclass(frozen=True, slots=True)
class _Request:
    """A dependency annotation with its wrappers removed."""

    target: ast.expr
    optional: bool
    collection: bool
    qualified: bool


class PodGraph:
    """The pods of a workspace and the injections between them."""

    _pods: dict[str, PodInfo]

    def __init__(self, pods: tuple[PodInfo, ...]) -> None:
        self._pods = {pod.identifier: pod for pod in pods}

    @property
    def pods(self) -> tuple[PodInfo, ...]:
        """Every pod, in the order of its file path and line."""
        return tuple(sorted(self._pods.values(), key=lambda pod: pod.place))

    def injections(self, identifier: str) -> tuple[tuple[PodInfo, Dependency], ...]:
        """Return the constructor parameters the pod is injected into."""
        return tuple(
            (pod, dependency)
            for pod in self.pods
            for dependency in pod.dependencies
            if identifier in dependency.chosen
        )

    def cycles(self) -> tuple[tuple[PodInfo, ...], ...]:
        """Return every loop of pods that are injected into one another."""
        order = [pod.identifier for pod in self.pods]
        found: list[tuple[PodInfo, ...]] = []

        def walk(path: tuple[int, ...]) -> None:
            for dependency in self._pods[order[path[-1]]].dependencies:
                for chosen in dependency.chosen:
                    index = order.index(chosen)
                    if index == path[0]:
                        found.append(tuple(self._pods[order[step]] for step in path))
                    elif index > path[0] and index not in path:
                        walk((*path, index))

        for start in range(len(order)):
            walk((start,))
        return tuple(found)

    def targets(self, path: str, line: int, column: int) -> tuple[Place, ...]:
        """Return where the pod at this position comes from or goes to.

        On a constructor parameter: the pods that can be injected into it. On
        the line that declares a pod: the parameters it is injected into.
        """
        found: set[Place] = set()
        for pod in self.pods:
            on_line = [d for d in pod.dependencies if d.place == Place(path, line)]
            under_cursor = [
                d for d in on_line if d.column <= column <= d.end_column
            ] or on_line
            for dependency in under_cursor:
                found.update(
                    self._pods[candidate].place for candidate in dependency.candidates
                )
            if pod.place == Place(path, line):
                found.update(
                    dependency.place
                    for _, dependency in self.injections(pod.identifier)
                )
        return tuple(sorted(found))

    def lenses(self, path: str) -> tuple[Lens, ...]:
        """Return the lines of text to show above the pods and parameters of a file."""
        found: list[Lens] = []
        for pod in self.pods:
            if pod.place.path != path:
                continue
            injected = tuple(
                dependency.place for _, dependency in self.injections(pod.identifier)
            )
            found.append(
                Lens(
                    pod.place,
                    f"pod: injected into {len(injected)} "
                    f"{'place' if len(injected) == 1 else 'places'}",
                    injected,
                )
            )
            found += [
                Lens(
                    dependency.place,
                    f"{dependency.name} ← {self._summary(dependency)}",
                    tuple(self._pods[c].place for c in dependency.candidates),
                )
                for dependency in pod.dependencies
            ]
        return tuple(found)

    def findings(self) -> tuple[Finding, ...]:
        """Return the injections the container would refuse, each on its parameter."""
        found: list[Finding] = []
        for pod in self.pods:
            for dependency in pod.dependencies:
                names = ", ".join(self._pods[c].name for c in dependency.candidates)
                if dependency.state is DependencyState.AMBIGUOUS:
                    found.append(
                        Finding(
                            dependency.place,
                            FindingSeverity.ERROR,
                            f"{len(dependency.candidates)} pods provide "
                            f"{dependency.type_name} ({names}). Mark one with "
                            "@Primary, or select one with a Qualifier.",
                        )
                    )
                if dependency.state is DependencyState.MISSING:
                    found.append(
                        Finding(
                            dependency.place,
                            FindingSeverity.WARNING,
                            f"No pod in this workspace provides {dependency.type_name}.",
                        )
                    )
        for cycle in self.cycles():
            loop = " -> ".join(pod.name for pod in (*cycle, cycle[0]))
            for pod, following in zip(cycle, (*cycle[1:], cycle[0])):
                found += [
                    Finding(
                        dependency.place,
                        FindingSeverity.ERROR,
                        f"Pod dependency cycle: {loop}.",
                    )
                    for dependency in pod.dependencies
                    if following.identifier in dependency.chosen
                ]
        return tuple(found)

    def tree(self) -> list[dict[str, object]]:
        """Return every pod with what it needs and where it is used, for a tree view."""
        return [
            {
                "id": pod.identifier,
                "name": pod.name,
                "stereotype": pod.stereotype,
                "service": pod.service,
                "primary": pod.primary,
                "place": pod.place.to_dict(),
                "dependencies": [
                    {
                        "name": dependency.name,
                        "type": dependency.type_name,
                        "state": dependency.state.value,
                        "place": dependency.place.to_dict(),
                        "pods": [
                            {
                                "id": candidate,
                                "name": self._pods[candidate].name,
                                "place": self._pods[candidate].place.to_dict(),
                            }
                            for candidate in (
                                dependency.chosen or dependency.candidates
                            )
                        ],
                    }
                    for dependency in pod.dependencies
                ],
                "injectedInto": [
                    {
                        "id": user.identifier,
                        "name": user.name,
                        "parameter": dependency.name,
                        "place": dependency.place.to_dict(),
                    }
                    for user, dependency in self.injections(pod.identifier)
                ],
            }
            for pod in self.pods
        ]

    def _summary(self, dependency: Dependency) -> str:
        names = ", ".join(self._pods[c].name for c in dependency.chosen)
        match dependency.state:
            case DependencyState.RESOLVED:
                return names
            case DependencyState.COLLECTION:
                return f"all {len(dependency.chosen)} pods of {dependency.type_name}"
            case DependencyState.QUALIFIED:
                return (
                    f"one of {len(dependency.candidates)} pods, chosen by its Qualifier"
                )
            case DependencyState.AMBIGUOUS:
                return f"{len(dependency.candidates)} pods, none chosen"
            case DependencyState.MISSING:
                return "no pod"
            case DependencyState.EXTERNAL:
                return f"{dependency.type_name}, provided outside this workspace"


class PodAnalyzer:
    """Reads pod declarations and constructor parameters from source, without importing."""

    _table: SymbolTable

    def __init__(self, table: SymbolTable) -> None:
        self._table = table

    @classmethod
    def analyze(cls, root: Path) -> PodGraph:
        """Find the pods under `root` and resolve what each one is given."""
        analyzer = cls(SymbolTable(load_modules(root, None)))
        declared = analyzer._declared()
        providers: dict[str, list[PodInfo]] = {}
        for pod in declared:
            for provided in pod.provides:
                providers.setdefault(provided, []).append(pod)
        return PodGraph(
            tuple(
                PodInfo(
                    identifier=pod.identifier,
                    name=pod.name,
                    stereotype=pod.stereotype,
                    service=pod.service,
                    place=pod.place,
                    primary=pod.primary,
                    pod_name=pod.pod_name,
                    provides=pod.provides,
                    dependencies=tuple(
                        analyzer._resolved(dependency, providers)
                        for dependency in pod.dependencies
                    ),
                )
                for pod in declared
            )
        )

    def _declared(self) -> list[PodInfo]:
        """Return every pod with its parameters still unresolved."""
        pods: list[PodInfo] = []
        for symbol in self._table.classes():
            decorator = self._pod_decorator(symbol.module, symbol.node.decorator_list)
            if decorator is None:
                continue
            constructor = self._constructor(symbol, frozenset())
            pods.append(
                PodInfo(
                    identifier=symbol.qualname,
                    name=symbol.name,
                    stereotype=self._written(decorator),
                    service=symbol.service,
                    place=Place(symbol.path, symbol.node.lineno),
                    primary=self._is_primary(symbol.module, symbol.node.decorator_list),
                    pod_name=self._pod_name(decorator),
                    provides=tuple(
                        sorted(self._ancestry(symbol.qualname, frozenset()))
                    ),
                    dependencies=self._parameters(constructor, _SELF_AND_CLS)
                    if constructor is not None
                    else (),
                )
            )
        for module in self._table.modules():
            for node in module.tree.body:
                if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                decorator = self._pod_decorator(module.name, node.decorator_list)
                if decorator is None or node.returns is None:
                    continue
                returned = self._table.resolve_expression(module.name, node.returns)
                pods.append(
                    PodInfo(
                        identifier=f"{module.name}.{node.name}",
                        name=node.name,
                        stereotype=self._written(decorator),
                        service=module.service,
                        place=Place(module.path, node.lineno),
                        primary=self._is_primary(module.name, node.decorator_list),
                        pod_name=self._pod_name(decorator),
                        provides=tuple(
                            sorted(self._ancestry(returned, frozenset()))
                            if returned is not None
                            else ()
                        ),
                        dependencies=self._parameters(
                            (module.name, module.path, node), 0
                        ),
                    )
                )
        return pods

    def _pod_decorator(
        self, module: str, decorators: list[ast.expr]
    ) -> ast.expr | None:
        for decorator in decorators:
            if self._decorator_key(module, decorator) in POD_DECORATORS:
                return decorator
        return None

    def _is_primary(self, module: str, decorators: list[ast.expr]) -> bool:
        return any(
            self._decorator_key(module, decorator) == _PRIMARY_DECORATOR
            for decorator in decorators
        )

    def _decorator_key(self, module: str, decorator: ast.expr) -> str | None:
        """Return the decorator's original name, lower-cased with underscores removed."""
        resolved = self._table.resolve_expression(module, decorator)
        if resolved is None:
            return None
        return resolved.rsplit(".", 1)[-1].replace("_", "").lower()

    def _written(self, decorator: ast.expr) -> str:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        return ast.unparse(target)

    def _pod_name(self, decorator: ast.expr) -> str:
        if not isinstance(decorator, ast.Call):
            return ""
        for keyword in decorator.keywords:
            if keyword.arg == _NAME_KEYWORD and isinstance(keyword.value, ast.Constant):
                return str(keyword.value.value)
        return ""

    def _ancestry(self, qualname: str, seen: frozenset[str]) -> set[str]:
        """Return the type and every base it derives from, inside or outside the workspace."""
        found = {qualname}
        symbol = self._table.get_class(qualname)
        if symbol is None or qualname in seen:
            return found
        for base in symbol.node.bases:
            resolved = self._table.resolve_expression(symbol.module, base)
            if resolved is not None:
                found |= self._ancestry(resolved, seen | {qualname})
        return found

    def _constructor(
        self, symbol: ClassSymbol, seen: frozenset[str]
    ) -> tuple[str, str, FunctionNode] | None:
        """Find the `__init__` the class runs: its own, or the nearest base's."""
        own = symbol.methods.get(_CONSTRUCTOR)
        if own is not None:
            return symbol.module, symbol.path, own.node
        for base in symbol.node.bases:
            resolved = self._table.resolve_expression(symbol.module, base)
            parent = self._table.get_class(resolved) if resolved is not None else None
            if parent is None or parent.qualname in seen:
                continue
            inherited = self._constructor(parent, seen | {symbol.qualname})
            if inherited is not None:
                return inherited
        return None

    def _parameters(
        self, function: tuple[str, str, FunctionNode], skipped: int
    ) -> tuple[Dependency, ...]:
        module, path, node = function
        arguments = [*node.args.args[skipped:], *node.args.kwonlyargs]
        return tuple(
            Dependency(
                name=argument.arg,
                type_name=ast.unparse(request.target),
                place=Place(path, argument.lineno),
                column=argument.col_offset,
                end_column=argument.end_col_offset or argument.col_offset,
                candidates=(
                    self._table.resolve_expression(module, request.target) or "",
                ),
                chosen=(),
                state=self._initial_state(request),
            )
            for argument in arguments
            if argument.annotation is not None
            for request in [self._request(argument.annotation)]
        )

    def _initial_state(self, request: _Request) -> DependencyState:
        if request.collection:
            return DependencyState.COLLECTION
        if request.qualified:
            return DependencyState.QUALIFIED
        return (
            DependencyState.EXTERNAL if request.optional else DependencyState.RESOLVED
        )

    def _request(self, annotation: ast.expr) -> _Request:
        """Strip `Annotated[...]`, `| None`, `Optional[...]`, and collection wrappers."""
        optional = collection = qualified = False
        target = annotation
        while True:
            match target:
                case ast.Constant(value=str(text)):
                    target = ast.parse(text, mode="eval").body
                case ast.BinOp(op=ast.BitOr(), left=left, right=right):
                    optional = True
                    target = (
                        right
                        if isinstance(left, ast.Constant) and left.value is None
                        else left
                    )
                case ast.Subscript(value=wrapper, slice=inner):
                    name = ast.unparse(wrapper).rsplit(".", 1)[-1]
                    elements = inner.elts if isinstance(inner, ast.Tuple) else [inner]
                    if name == _ANNOTATED:
                        qualified = qualified or any(
                            isinstance(extra, ast.Call)
                            and ast.unparse(extra.func).endswith(_QUALIFIER)
                            for extra in elements[1:]
                        )
                        target = elements[0]
                    elif name == _OPTIONAL:
                        optional = True
                        target = elements[0]
                    elif name in _SINGLE_ELEMENT_COLLECTIONS:
                        collection = True
                        target = elements[0]
                    elif name in _KEYED_COLLECTIONS:
                        collection = True
                        target = elements[-1]
                    else:
                        break
                case _:
                    break
        return _Request(target, optional, collection, qualified)

    def _resolved(
        self, dependency: Dependency, providers: dict[str, list[PodInfo]]
    ) -> Dependency:
        """Choose among the pods that provide the requested type, as the container does."""
        requested = dependency.candidates[0]
        candidates = providers.get(requested, [])
        identifiers = tuple(pod.identifier for pod in candidates)
        chosen: tuple[str, ...] = ()
        state = dependency.state
        if state is DependencyState.COLLECTION:
            chosen = identifiers
        elif not candidates:
            optional = state is DependencyState.EXTERNAL
            declared_here = self._table.get_class(requested) is not None
            state = (
                DependencyState.MISSING
                if declared_here and not optional
                else DependencyState.EXTERNAL
            )
        elif state is not DependencyState.QUALIFIED:
            picked = self._pick(dependency.name, candidates)
            chosen = (picked.identifier,) if picked is not None else ()
            state = (
                DependencyState.RESOLVED
                if picked is not None
                else DependencyState.AMBIGUOUS
            )
        return Dependency(
            name=dependency.name,
            type_name=dependency.type_name,
            place=dependency.place,
            column=dependency.column,
            end_column=dependency.end_column,
            candidates=identifiers,
            chosen=chosen,
            state=state,
        )

    def _pick(self, parameter: str, candidates: list[PodInfo]) -> PodInfo | None:
        """Pick the only candidate, else the only `@Primary`, else the one named like the parameter."""
        if len(candidates) == 1:
            return candidates[0]
        primary = [pod for pod in candidates if pod.primary]
        if primary:
            return primary[0] if len(primary) == 1 else None
        named = [pod for pod in candidates if pod.pod_name == parameter]
        return named[0] if len(named) == 1 else None
