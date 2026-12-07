"""Stage 2: declarations of the source tree and the names that refer to them."""

import ast
from dataclasses import dataclass, field

from spakky.saga.eventflow.source import SourceModule

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef

_REEXPORT_DEPTH = 8


@dataclass(slots=True)
class FunctionSymbol:
    """A module-level function or a method."""

    qualname: str
    name: str
    module: str
    path: str
    node: FunctionNode
    owner: str | None = None
    """Qualified name of the class a method belongs to."""


@dataclass(slots=True)
class ClassSymbol:
    """A class declared at module level."""

    qualname: str
    name: str
    module: str
    service: str
    path: str
    node: ast.ClassDef
    type_parameters: tuple[str, ...] = ()
    methods: dict[str, FunctionSymbol] = field(
        default_factory=dict[str, FunctionSymbol]
    )
    annotations: dict[str, ast.expr] = field(default_factory=dict[str, ast.expr])
    """Class-level `name: Type` declarations."""


class SymbolTable:
    """Classes, functions, and imports of every module, with name resolution."""

    def __init__(self, modules: dict[str, SourceModule]) -> None:
        self._modules = modules
        self._classes: dict[str, ClassSymbol] = {}
        self._functions: dict[str, FunctionSymbol] = {}
        self._imports: dict[str, dict[str, str]] = {}
        self._subclasses: dict[str, list[str]] = {}
        for module in modules.values():
            self._declare(module)
        for symbol in self._classes.values():
            for base in symbol.node.bases:
                target = self.resolve_expression(symbol.module, base)
                if target is not None:
                    self._subclasses.setdefault(target, []).append(symbol.qualname)

    def _declare(self, module: SourceModule) -> None:
        imports: dict[str, str] = {}
        for node in module.tree.body:
            match node:
                case ast.ImportFrom():
                    origin = self._import_origin(module, node)
                    for alias in node.names:
                        imports[alias.asname or alias.name] = f"{origin}.{alias.name}"
                case ast.Import():
                    for alias in node.names:
                        local = alias.asname or alias.name.split(".", 1)[0]
                        imports[local] = alias.name if alias.asname else local
                case ast.ClassDef():
                    self._declare_class(module, node)
                case ast.FunctionDef() | ast.AsyncFunctionDef():
                    qualname = f"{module.name}.{node.name}"
                    self._functions[qualname] = FunctionSymbol(
                        qualname=qualname,
                        name=node.name,
                        module=module.name,
                        path=module.path,
                        node=node,
                    )
                case _:
                    continue
        self._imports[module.name] = imports

    def _import_origin(self, module: SourceModule, node: ast.ImportFrom) -> str:
        if node.level == 0:
            return node.module or ""
        parts = module.package.split(".") if module.package else []
        base = parts[: len(parts) - (node.level - 1)]
        return ".".join([*base, *([node.module] if node.module else [])])

    def _declare_class(self, module: SourceModule, node: ast.ClassDef) -> None:
        symbol = ClassSymbol(
            qualname=f"{module.name}.{node.name}",
            name=node.name,
            module=module.name,
            service=module.service,
            path=module.path,
            node=node,
            type_parameters=tuple(
                parameter.name
                for parameter in node.type_params
                if isinstance(parameter, ast.TypeVar)
            ),
        )
        for item in node.body:
            match item:
                case ast.FunctionDef() | ast.AsyncFunctionDef():
                    symbol.methods[item.name] = FunctionSymbol(
                        qualname=f"{symbol.qualname}.{item.name}",
                        name=item.name,
                        module=module.name,
                        path=module.path,
                        node=item,
                        owner=symbol.qualname,
                    )
                case ast.AnnAssign(target=ast.Name(id=name), annotation=annotation):
                    symbol.annotations[name] = annotation
                case _:
                    continue
        self._classes[symbol.qualname] = symbol

    def modules(self) -> list[SourceModule]:
        """Return every parsed module."""
        return list(self._modules.values())

    def classes(self) -> list[ClassSymbol]:
        return list(self._classes.values())

    def get_class(self, qualname: str) -> ClassSymbol | None:
        return self._classes.get(qualname)

    def get_function(self, qualname: str) -> FunctionSymbol | None:
        return self._functions.get(qualname)

    def subclasses(self, qualname: str) -> list[str]:
        """Return every project class deriving from `qualname`, directly or not."""
        found: list[str] = []
        for child in self._subclasses.get(qualname, []):
            if child not in found:
                found.append(child)
                found.extend(
                    name for name in self.subclasses(child) if name not in found
                )
        return found

    def resolve(self, module: str, dotted: str) -> str:
        """Return what `dotted` names when written in `module`.

        The result is the qualified name of a project class or function when one
        is found, and otherwise the last segment of the name it was imported as,
        so outside names compare by their original name rather than a local alias.
        """
        head, _, rest = dotted.partition(".")
        target = self._lookup(module, head, _REEXPORT_DEPTH)
        if rest:
            target = f"{target}.{rest}"
        declared = self._declared(target)
        return declared if declared is not None else target.rsplit(".", 1)[-1]

    def _lookup(self, module: str, name: str, depth: int) -> str:
        local = f"{module}.{name}" if module else name
        if local in self._classes or local in self._functions:
            return local
        imported = self._imports.get(module, {}).get(name)
        if imported is None or depth == 0:
            return imported or name
        origin, _, original = imported.rpartition(".")
        owner = self._module_named(origin)
        if owner is None:
            return imported
        return self._lookup(owner, original, depth - 1)

    def _module_named(self, dotted: str) -> str | None:
        """Find a project module by name, tolerating a root above or below the import root."""
        if dotted in self._modules:
            return dotted
        for name in self._modules:
            if name and (dotted.endswith(f".{name}") or name.endswith(f".{dotted}")):
                return name
        return None

    def _declared(self, target: str) -> str | None:
        if target in self._classes or target in self._functions:
            return target
        origin, _, name = target.rpartition(".")
        owner = self._module_named(origin) if origin else None
        if owner is None:
            return None
        candidate = self._lookup(owner, name, _REEXPORT_DEPTH)
        if candidate in self._classes or candidate in self._functions:
            return candidate
        return None

    def resolve_expression(self, module: str, node: ast.expr) -> str | None:
        """Resolve a `Name`, dotted `Attribute`, or subscripted/called form of one."""
        dotted = dotted_name(node)
        return self.resolve(module, dotted) if dotted is not None else None


def dotted_name(node: ast.expr) -> str | None:
    """Return `a.b.c` for a name, attribute chain, `X[...]`, or `X(...)`."""
    match node:
        case ast.Name(id=name):
            return name
        case ast.Attribute(value=value, attr=attribute):
            prefix = dotted_name(value)
            return f"{prefix}.{attribute}" if prefix is not None else None
        case ast.Subscript(value=value) | ast.Call(func=value):
            return dotted_name(value)
        case _:
            return None
