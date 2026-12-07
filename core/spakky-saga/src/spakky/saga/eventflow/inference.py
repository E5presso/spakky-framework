"""Stage 3: the types of expressions, read from annotations and assignments.

A value is a set of possible types because the analysis does not follow
control flow: `A() if flag else B()` is both `A` and `B`. An empty set means
the code does not say.
"""

import ast
from dataclasses import dataclass, field

from spakky.saga.eventflow.rules import (
    CONTAINER_TYPE,
    ELEMENT_CONTAINERS,
    GENERIC_ELEMENT_RETURNS,
    GENERIC_RETURNS,
    TRANSPARENT_WRAPPERS,
)
from spakky.saga.eventflow.symbols import (
    ClassSymbol,
    FunctionNode,
    FunctionSymbol,
    SymbolTable,
    dotted_name,
)

_SELF_NAMES = frozenset({"self"})
_CLASS_NAMES = frozenset({"cls"})
_CONSTRUCTOR_METHODS = ("__init__", "__post_init__")
_PROPERTY_DECORATORS = frozenset({"property", "cached_property"})
_ENVIRONMENT_PASSES = 2


@dataclass(frozen=True, slots=True)
class TypeValue:
    """One possible type of an expression."""

    name: str
    """Qualified name of a project class, or the plain name of an outside one."""
    is_class: bool = False
    """The class object itself rather than an instance of it."""
    arguments: tuple[frozenset["TypeValue"], ...] = ()
    """Generic arguments, in declaration order."""

    def instance(self) -> "TypeValue":
        return TypeValue(self.name, False, self.arguments)


type TypeSet = frozenset[TypeValue]
type Bindings = dict[str, TypeSet]

_NOTHING: TypeSet = frozenset()


@dataclass(frozen=True, slots=True)
class Definition:
    """A method body together with the class and generic bindings it is seen through."""

    function: FunctionSymbol
    owner: TypeValue | None
    bindings: tuple[tuple[str, TypeSet], ...] = ()


@dataclass(slots=True)
class Scope:
    """Where an expression is evaluated."""

    module: str
    owner: TypeValue | None
    bindings: Bindings
    variables: dict[str, TypeSet] = field(default_factory=dict[str, TypeSet])


def _union(parts: list[TypeSet]) -> TypeSet:
    return frozenset(value for part in parts for value in part)


class Inference:
    """Evaluates annotations and expressions against the symbol table."""

    def __init__(self, table: SymbolTable) -> None:
        self._table = table
        self._attributes: dict[str, dict[str, TypeSet]] = {}
        self._in_progress: set[str] = set()

    # annotations ---------------------------------------------------------

    def evaluate(
        self,
        annotation: ast.expr | None,
        module: str,
        bindings: Bindings,
        owner: TypeValue | None,
    ) -> TypeSet:
        """Return the types an annotation names."""
        match annotation:
            case None | ast.Constant(value=None):
                return _NOTHING
            case ast.Constant(value=str(text)):
                return self.evaluate(_parse(text), module, bindings, owner)
            case ast.Name(id="None"):
                return _NOTHING
            case ast.Name(id="Self"):
                return frozenset({owner.instance()}) if owner is not None else _NOTHING
            case ast.Name(id=name) if name in bindings:
                return bindings[name]
            case ast.Name() | ast.Attribute():
                return self._named(annotation, module)
            case ast.BinOp(left=left, op=ast.BitOr(), right=right):
                return self.evaluate(left, module, bindings, owner) | self.evaluate(
                    right, module, bindings, owner
                )
            case ast.Subscript(value=value, slice=index):
                arguments = index.elts if isinstance(index, ast.Tuple) else [index]
                return self._subscripted(value, arguments, module, bindings, owner)
            case _:
                return _NOTHING

    def _named(self, node: ast.expr, module: str) -> TypeSet:
        resolved = self._table.resolve_expression(module, node)
        return frozenset({TypeValue(resolved)}) if resolved is not None else _NOTHING

    def _subscripted(
        self,
        value: ast.expr,
        arguments: list[ast.expr],
        module: str,
        bindings: Bindings,
        owner: TypeValue | None,
    ) -> TypeSet:
        base = self._table.resolve_expression(module, value)
        if base is None:
            return _NOTHING
        evaluated = [self.evaluate(a, module, bindings, owner) for a in arguments]
        if base == "type":
            return frozenset(TypeValue(v.name, True, v.arguments) for v in evaluated[0])
        if base == "Coroutine":
            return evaluated[-1]
        if base in TRANSPARENT_WRAPPERS:
            return evaluated[0]
        if base in ELEMENT_CONTAINERS:
            return frozenset({TypeValue(CONTAINER_TYPE, False, (evaluated[0],))})
        return frozenset({TypeValue(base, False, tuple(evaluated))})

    # classes -------------------------------------------------------------

    def _bindings_of(self, symbol: ClassSymbol, value: TypeValue) -> Bindings:
        return dict(zip(symbol.type_parameters, value.arguments, strict=False))

    def _bases(self, symbol: ClassSymbol, bindings: Bindings) -> list[TypeValue]:
        """Return the bases of a class with their generic arguments evaluated."""
        owner = TypeValue(symbol.qualname)
        bases: list[TypeValue] = []
        for node in symbol.node.bases:
            bases.extend(self.evaluate(node, symbol.module, bindings, owner))
        return bases

    def _ancestry(
        self, value: TypeValue, seen: frozenset[str] = frozenset()
    ) -> list[tuple[TypeValue, ClassSymbol | None, Bindings]]:
        """Return the class and its bases, nearest first, each with its bindings."""
        symbol = self._table.get_class(value.name)
        if symbol is None or value.name in seen:
            return [(value, None, {})]
        bindings = self._bindings_of(symbol, value)
        chain: list[tuple[TypeValue, ClassSymbol | None, Bindings]] = [
            (value, symbol, bindings)
        ]
        for base in self._bases(symbol, bindings):
            chain.extend(self._ancestry(base, seen | {value.name}))
        return chain

    def definitions(self, value: TypeValue, method: str) -> list[Definition]:
        """Return every body a call of `method` on `value` can run.

        That is the nearest definition up the bases, and the overrides of every
        project subclass, because the object behind an interface type is one of
        its implementations.
        """
        receiver = value.instance()
        found: list[Definition] = []
        for _, symbol, bindings in self._ancestry(receiver):
            if symbol is not None and method in symbol.methods:
                found.append(
                    Definition(
                        symbol.methods[method], receiver, tuple(bindings.items())
                    )
                )
                break
        for qualname in self._table.subclasses(receiver.name):
            symbol = self._table.get_class(qualname)
            if symbol is not None and method in symbol.methods:
                found.append(Definition(symbol.methods[method], TypeValue(qualname)))
        return found

    def method_returns(self, value: TypeValue, method: str) -> TypeSet:
        """Return what calling `method` on `value` gives back."""
        returned: list[TypeSet] = []
        for definition in self.definitions(value, method):
            returned.append(
                self.evaluate(
                    definition.function.node.returns,
                    definition.function.module,
                    dict(definition.bindings),
                    definition.owner,
                )
            )
        result = _union(returned)
        return result if result else self._framework_returns(value.instance(), method)

    def _framework_returns(self, value: TypeValue, method: str) -> TypeSet:
        """Use the recorded signatures of framework generic ports."""
        for base, symbol, _ in self._ancestry(value):
            if symbol is not None:
                continue
            index = GENERIC_RETURNS.get((base.name, method))
            if index is not None and index < len(base.arguments):
                return base.arguments[index]
            index = GENERIC_ELEMENT_RETURNS.get((base.name, method))
            if index is not None and index < len(base.arguments):
                return frozenset(
                    {TypeValue(CONTAINER_TYPE, False, (base.arguments[index],))}
                )
        return _NOTHING

    def attribute(self, value: TypeValue, name: str) -> TypeSet:
        """Return the type of `value.name`: a declared field, an `__init__` assignment, or a property."""
        for current, symbol, bindings in self._ancestry(value.instance()):
            if symbol is None:
                continue
            if name in symbol.annotations:
                return self.evaluate(
                    symbol.annotations[name], symbol.module, bindings, current
                )
            assigned = self._constructor_attributes(symbol, current, bindings).get(name)
            if assigned:
                return assigned
            method = symbol.methods.get(name)
            if method is not None and self._is_property(symbol, method):
                return self.evaluate(
                    method.node.returns, symbol.module, bindings, current
                )
        return _NOTHING

    def _is_property(self, symbol: ClassSymbol, method: FunctionSymbol) -> bool:
        return any(
            self._table.resolve_expression(symbol.module, decorator)
            in _PROPERTY_DECORATORS
            for decorator in method.node.decorator_list
        )

    def _constructor_attributes(
        self, symbol: ClassSymbol, owner: TypeValue, bindings: Bindings
    ) -> dict[str, TypeSet]:
        """Read `self.x = ...` assignments of `__init__` and `__post_init__`."""
        key = f"{symbol.qualname}{owner.arguments}"
        if key in self._attributes:
            return self._attributes[key]
        if key in self._in_progress:
            return {}
        self._in_progress.add(key)
        attributes: dict[str, TypeSet] = {}
        for name in _CONSTRUCTOR_METHODS:
            method = symbol.methods.get(name)
            if method is None:
                continue
            scope = self.scope(Definition(method, owner, tuple(bindings.items())))
            for node in ast.walk(method.node):
                match node:
                    case ast.Assign(
                        targets=[ast.Attribute(value=ast.Name(id="self"), attr=target)],
                        value=assigned,
                    ):
                        attributes[target] = attributes.get(
                            target, _NOTHING
                        ) | self.infer(assigned, scope)
                    case ast.AnnAssign(
                        target=ast.Attribute(value=ast.Name(id="self"), attr=target),
                        annotation=annotation,
                    ):
                        attributes[target] = self.evaluate(
                            annotation, symbol.module, bindings, owner
                        )
                    case _:
                        continue
        self._in_progress.discard(key)
        self._attributes[key] = attributes
        return attributes

    # expressions ---------------------------------------------------------

    def scope(self, definition: Definition) -> Scope:
        """Build the scope of a function body: parameters, then assignments."""
        function = definition.function
        scope = Scope(function.module, definition.owner, dict(definition.bindings))
        arguments = function.node.args
        for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs:
            types = self.evaluate(
                argument.annotation, scope.module, scope.bindings, scope.owner
            )
            if types:
                scope.variables[argument.arg] = types
        for _ in range(_ENVIRONMENT_PASSES):
            self._read_assignments(function.node, scope)
        return scope

    def _read_assignments(self, function: FunctionNode, scope: Scope) -> None:
        for node in ast.walk(function):
            match node:
                case ast.AnnAssign(target=ast.Name(id=name), annotation=annotation):
                    declared = self.evaluate(
                        annotation, scope.module, scope.bindings, scope.owner
                    )
                    if declared:
                        scope.variables[name] = declared
                    elif node.value is not None:
                        self._bind(scope, name, self.infer(node.value, scope))
                case ast.Assign(targets=[ast.Name(id=name)], value=value):
                    self._bind(scope, name, self.infer(value, scope))
                case ast.NamedExpr(target=ast.Name(id=name), value=value):
                    self._bind(scope, name, self.infer(value, scope))
                case (
                    ast.For(target=ast.Name(id=name), iter=iterable)
                    | ast.AsyncFor(target=ast.Name(id=name), iter=iterable)
                    | ast.comprehension(target=ast.Name(id=name), iter=iterable)
                ):
                    self._bind(scope, name, self._elements(self.infer(iterable, scope)))
                case ast.withitem(
                    context_expr=context, optional_vars=ast.Name(id=name)
                ):
                    self._bind(scope, name, self.infer(context, scope))
                case _:
                    continue

    def _bind(self, scope: Scope, name: str, types: TypeSet) -> None:
        if types:
            scope.variables[name] = scope.variables.get(name, _NOTHING) | types

    def _elements(self, types: TypeSet) -> TypeSet:
        return _union(
            [value.arguments[0] for value in types if value.name == CONTAINER_TYPE]
        )

    def infer(self, expression: ast.expr, scope: Scope) -> TypeSet:
        """Return the possible types of an expression."""
        match expression:
            case ast.Await(value=value) | ast.NamedExpr(value=value):
                return self.infer(value, scope)
            case ast.IfExp(body=body, orelse=orelse):
                return self.infer(body, scope) | self.infer(orelse, scope)
            case ast.BoolOp(values=values):
                return _union([self.infer(value, scope) for value in values])
            case ast.Name(id=name):
                return self._name(name, scope)
            case ast.Attribute(value=value, attr=name):
                return self._attribute(expression, value, name, scope)
            case ast.Subscript(value=value):
                return self._elements(self.infer(value, scope))
            case ast.Call(func=function):
                return self._call(function, scope)
            case _:
                return _NOTHING

    def _name(self, name: str, scope: Scope) -> TypeSet:
        if scope.owner is not None and name in _SELF_NAMES:
            return frozenset({scope.owner.instance()})
        if scope.owner is not None and name in _CLASS_NAMES:
            return frozenset({TypeValue(scope.owner.name, True, scope.owner.arguments)})
        if name in scope.variables:
            return scope.variables[name]
        resolved = self._table.resolve(scope.module, name)
        if self._table.get_class(resolved) is not None:
            return frozenset({TypeValue(resolved, True)})
        return _NOTHING

    def _attribute(
        self, expression: ast.expr, value: ast.expr, name: str, scope: Scope
    ) -> TypeSet:
        found = _union(
            [
                self.attribute(receiver, name)
                for receiver in self.infer(value, scope)
                if not receiver.is_class
            ]
        )
        if found:
            return found
        resolved = self._table.resolve_expression(scope.module, expression)
        if resolved is not None and self._table.get_class(resolved) is not None:
            return frozenset({TypeValue(resolved, True)})
        return _NOTHING

    def _call(self, function: ast.expr, scope: Scope) -> TypeSet:
        match function:
            case ast.Name(id="super") if scope.owner is not None:
                return self.super_types(scope.owner)
            case ast.Attribute(value=value, attr=method):
                return _union(
                    [
                        self.method_returns(receiver, method)
                        for receiver in self.infer(value, scope)
                    ]
                )
            case _:
                pass
        constructed = frozenset(
            value.instance() for value in self.infer(function, scope) if value.is_class
        )
        if constructed:
            return constructed
        symbol = self.function_named(function, scope)
        if symbol is None:
            return _NOTHING
        return self.evaluate(symbol.node.returns, symbol.module, {}, None)

    def super_types(self, owner: TypeValue) -> TypeSet:
        """Return instances of the direct bases of `owner`."""
        symbol = self._table.get_class(owner.name)
        if symbol is None:
            return _NOTHING
        return frozenset(self._bases(symbol, self._bindings_of(symbol, owner)))

    def function_named(self, function: ast.expr, scope: Scope) -> FunctionSymbol | None:
        """Return the module-level function a call target names."""
        dotted = dotted_name(function)
        if dotted is None:
            return None
        return self._table.get_function(self._table.resolve(scope.module, dotted))


def _parse(text: str) -> ast.expr | None:
    """Parse a quoted annotation such as `"Order | None"`."""
    try:
        return ast.parse(text, mode="eval").body
    except SyntaxError:
        return None
