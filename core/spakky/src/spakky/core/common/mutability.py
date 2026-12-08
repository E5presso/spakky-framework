"""Base classes that make their subclasses keyword-only data classes.

A class that inherits `Mutable` or `Immutable` gets its `__init__` and
`__repr__` from its annotated attributes, and so does every subclass of it,
without a decorator on each one.

    class Money(Immutable):
        amount: int

    class Price(Money):
        currency: str

    Price(amount=1, currency="KRW")

The field model is small on purpose: every field is keyword-only, equality is
left to the class, and a field is configured with `field()` from this module.
The standard `dataclasses` module is not involved. `__init_subclass__` gives each
class an `__init__` with one keyword-only parameter per field, built from `ast`
nodes rather than from source text.
"""

import ast
import sys
from abc import ABC
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from enum import Enum, auto
from keyword import iskeyword
from operator import attrgetter
from reprlib import recursive_repr
from types import CodeType, FunctionType, get_original_bases
from typing import (
    Any,
    ClassVar,
    Final,
    TypeVar,
    dataclass_transform,
    final,
    get_args,
    get_origin,
    get_type_hints,
    overload,
    override,
)

from spakky.core.common.error import AbstractSpakkyFrameworkError

_FIELDS: Final = "__spakky_fields__"
_REPR: Final = "__spakky_repr__"
_UNBINDABLE_IDENTIFIERS: Final = frozenset({"__debug__"})
"""Identifiers that are not keywords but that the compiler refuses to bind."""
_SCHEMAS_IN_PROGRESS: Final[ContextVar[frozenset[str]]] = ContextVar(
    "spakky_model_schemas_in_progress", default=frozenset()
)
"""References of the classes whose pydantic schema is being built right now."""


class _Missing(Enum):
    MISSING = auto()


MISSING: Final = _Missing.MISSING
"""Marks a field that has no default value or no default factory."""


class AbstractFieldError(AbstractSpakkyFrameworkError, ABC):
    """Base class of errors about one field of a `Mutable` or `Immutable` class."""

    field_name: str
    """Name of the field the error is about."""

    def __init__(self, field_name: str) -> None:
        self.field_name = field_name
        super().__init__(self.message)


class FrozenInstanceError(AbstractFieldError, AttributeError):
    """Raised when an attribute of an `Immutable` instance is set or deleted."""

    message = "Cannot change an attribute of an immutable instance."


class MutableFieldDefaultError(AbstractFieldError):
    """Raised when a field default is an unhashable value such as a list.

    Every instance would share that one value; use `default_factory`.
    """

    message = "A mutable field default must be given as a default factory."


class ForeignFieldError(AbstractFieldError):
    """Raised when a field is declared with `dataclasses.field()`.

    The standard `Field` object would become the field's default value; use
    `field()` from this module.
    """

    message = "A field must be declared with spakky.core.common.mutability.field."


class UnannotatedFieldError(AbstractFieldError):
    """Raised when `field()` is assigned to an attribute that has no annotation."""

    message = "A field must have a type annotation."


class InvalidFieldNameError(AbstractFieldError):
    """Raised when a field name cannot be a constructor parameter.

    The name is not an identifier, is a Python keyword, or is `__debug__`,
    which the compiler refuses to bind. Such a name can only come from a
    hand-built `__annotations__`, so the class is rejected when it is defined.
    """

    message = "A field name must be an identifier that can name a parameter."


class UnknownFieldError(AbstractFieldError):
    """Raised when `replace()` is given a name that is not an init field."""

    message = "The name is not a field that the constructor accepts."


class ConflictingFieldDefaultError(AbstractSpakkyFrameworkError):
    """Raised when `field()` receives both `default` and `default_factory`."""

    message = "A field cannot have both a default and a default factory."


class MixedMutabilityError(AbstractSpakkyFrameworkError):
    """Raised when a class inherits both `Mutable` and `Immutable`."""

    message = "A class cannot be both mutable and immutable."


@final
class Field:
    """One field of a `Mutable` or `Immutable` class."""

    __slots__ = ("name", "default", "default_factory", "init", "repr")

    name: str
    """Attribute name; a private name is stored in its mangled form."""
    default: object
    """Default value, or `MISSING`."""
    default_factory: Callable[[], object] | _Missing
    """Callable that builds the default value, or `MISSING`."""
    init: bool
    """Whether the constructor accepts this field as a keyword argument."""
    repr: bool
    """Whether `repr()` shows this field."""

    def __init__(
        self,
        *,
        name: str,
        default: object,
        default_factory: Callable[[], object] | _Missing,
        init: bool,
        repr: bool,
    ) -> None:
        self.name = name
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr


@final
class _FieldSpec:
    """What `field()` leaves on the class body until the class is built."""

    __slots__ = ("default", "default_factory", "init", "repr")

    def __init__(
        self,
        default: object,
        default_factory: Callable[[], object] | _Missing,
        init: bool,
        repr: bool,
    ) -> None:
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr


@overload
def field[T](*, default: T, init: bool = True, repr: bool = True) -> T: ...


@overload
def field[T](
    *, default_factory: Callable[[], T], init: bool = True, repr: bool = True
) -> T: ...


@overload
def field(
    *, init: bool = True, repr: bool = True
) -> Any: ...  # Any: 기본값이 없는 필드는 어떤 타입의 속성에도 대입된다


def field(
    *,
    default: object = MISSING,
    default_factory: Callable[[], object] | _Missing = MISSING,
    init: bool = True,
    repr: bool = True,
) -> Any:  # Any: 타입 검사기에는 필드 타입의 값으로 보여야 한다 (dataclass_transform의 field specifier 규약)
    """Configure one field of a `Mutable` or `Immutable` class.

    Args:
        default: Value used when the constructor is not given this field.
        default_factory: Callable that builds that value for each instance.
        init: Whether the constructor accepts this field.
        repr: Whether `repr()` shows this field.

    Raises:
        ConflictingFieldDefaultError: If both defaults are given.
    """
    if default is not MISSING and default_factory is not MISSING:
        raise ConflictingFieldDefaultError
    return _FieldSpec(default, default_factory, init, repr)


@final
class _ModelBuilder:
    """Turns the annotated attributes of a class into fields and a constructor."""

    @staticmethod
    def own_annotations(cls: type) -> Mapping[str, object]:
        """Return the annotations written in the body of `cls` itself."""
        if sys.version_info >= (3, 14):  # pragma: no cover - 3.14 이상에서만 실행된다
            import annotationlib

            try:
                return cls.__annotations__
            except NameError:
                # A name that is not defined yet. Only field names and the
                # ClassVar marker are needed, so such a name stays as its text.
                lenient = annotationlib.get_annotations(
                    cls, format=annotationlib.Format.FORWARDREF
                )
                return {
                    name: annotation.__forward_arg__
                    if isinstance(annotation, annotationlib.ForwardRef)
                    else annotation
                    for name, annotation in lenient.items()
                }
        return cls.__dict__.get(  # pragma: no cover - 3.13 이하에서만 실행된다
            "__annotations__", {}
        )

    @staticmethod
    def is_class_var(annotation: object) -> bool:
        """Tell whether an annotation, evaluated or still text, is a `ClassVar`."""
        if isinstance(annotation, str):
            return annotation.split("[", 1)[0].rsplit(".", 1)[-1].strip() == "ClassVar"
        if annotation is ClassVar:
            return True
        return get_origin(annotation) is ClassVar

    @staticmethod
    def is_standard_field(value: object) -> bool:
        """Tell whether `value` is what `dataclasses.field()` returns."""
        kind = type(value)
        return kind.__name__ == "Field" and kind.__module__ == "dataclasses"

    @staticmethod
    def collect_fields(cls: type) -> dict[str, Field]:
        collected: dict[str, Field] = {}
        for base in cls.__mro__[-1:0:-1]:
            inherited: dict[str, Field] | None = base.__dict__.get(_FIELDS)
            if inherited is not None:
                collected.update(inherited)
        namespace = cls.__dict__
        annotated: set[str] = set()
        for name, annotation in _ModelBuilder.own_annotations(cls).items():
            if _ModelBuilder.is_class_var(annotation):
                continue
            if (
                not name.isidentifier()
                or iskeyword(name)
                or name in _UNBINDABLE_IDENTIFIERS
            ):
                raise InvalidFieldNameError(name)
            annotated.add(name)
            value: object = namespace.get(name, MISSING)
            if isinstance(value, _FieldSpec):
                declared = Field(
                    name=name,
                    default=value.default,
                    default_factory=value.default_factory,
                    init=value.init,
                    repr=value.repr,
                )
            else:
                declared = Field(
                    name=name,
                    default=value,
                    default_factory=MISSING,
                    init=True,
                    repr=True,
                )
            if _ModelBuilder.is_standard_field(declared.default):
                raise ForeignFieldError(name)
            if declared.default is MISSING:
                if value is not MISSING:
                    delattr(cls, name)
            else:
                if type(declared.default).__hash__ is None:
                    raise MutableFieldDefaultError(name)
                if value is not declared.default:
                    setattr(cls, name, declared.default)  # field()를 기본값으로 바꾼다
            collected[name] = declared
        for name, value in namespace.items():
            if isinstance(value, _FieldSpec) and name not in annotated:
                raise UnannotatedFieldError(name)
        return collected

    @staticmethod
    def constructor_of(
        cls: type, fields: dict[str, Field], frozen: bool
    ) -> Callable[..., None]:
        """Build the `__init__` of one class from syntax tree nodes.

        The function has one keyword-only parameter per field, so the
        interpreter binds, defaults and rejects arguments itself. The tree is
        assembled from `ast` nodes and compiled; no source text is involved.
        """
        # 함수가 전역으로 읽는 이름. 필드 이름(인자 이름)과 겹치지 않는 접두사를 고른다.
        prefix = "_spakky_"
        while any(name.startswith(prefix) for name in fields):
            prefix += "_"
        missing, assign = f"{prefix}missing", f"{prefix}set"
        # 필드 이름이 self이면 인스턴스를 받는 첫 인자의 이름을 바꿔 겹치지 않게 한다.
        receiver = f"{prefix}self" if "self" in fields else "self"
        scope: dict[str, object] = {missing: MISSING, assign: object.__setattr__}
        defaults: dict[str, object] = {}
        parameters: list[ast.arg] = []
        placeholders: list[ast.expr | None] = []
        body: list[ast.stmt] = []
        this = ast.Name(id=receiver, ctx=ast.Load())
        for index, item in enumerate(fields.values()):
            given = ast.Name(id=item.name, ctx=ast.Load())
            produced = ast.Call(
                func=ast.Name(id=f"{prefix}factory_{index}", ctx=ast.Load()),
                args=[],
                keywords=[],
            )
            value: ast.expr
            if item.default_factory is not MISSING:
                scope[f"{prefix}factory_{index}"] = item.default_factory
                value = produced
                if item.init:
                    # 인자를 주지 않았을 때만 팩토리를 부른다.
                    defaults[item.name] = MISSING
                    value = ast.IfExp(
                        test=ast.Compare(
                            left=given,
                            ops=[ast.Is()],
                            comparators=[ast.Name(id=missing, ctx=ast.Load())],
                        ),
                        body=produced,
                        orelse=given,
                    )
            elif item.default is not MISSING:
                value = given
                if item.init:
                    defaults[item.name] = item.default
                else:
                    scope[f"{prefix}default_{index}"] = item.default
                    value = ast.Name(id=f"{prefix}default_{index}", ctx=ast.Load())
            elif item.init:
                value = given
            else:
                # 기본값이 없고 생성자가 받지도 않는 필드는 클래스가 직접 채운다.
                continue
            if item.init:
                parameters.append(ast.arg(arg=item.name))
                # 기본값 객체는 아래에서 __kwdefaults__로 넣는다. 여기는 자리만 잡는다.
                placeholders.append(
                    ast.Constant(value=None) if item.name in defaults else None
                )
            if frozen:
                # Immutable.__setattr__은 항상 실패하므로 그것을 거치지 않고 쓴다.
                body.append(
                    ast.Expr(
                        value=ast.Call(
                            func=ast.Name(id=assign, ctx=ast.Load()),
                            args=[this, ast.Constant(value=item.name), value],
                            keywords=[],
                        )
                    )
                )
            else:
                # 일반 대입이다. 클래스가 재정의한 __setattr__을 거친다.
                body.append(
                    ast.Assign(
                        targets=[
                            ast.Attribute(value=this, attr=item.name, ctx=ast.Store())
                        ],
                        value=value,
                    )
                )
        base = Immutable if frozen else Mutable
        overridden = next(
            vars(parent)["__post_init__"]
            for parent in cls.__mro__
            if "__post_init__" in vars(parent)
        )
        if overridden is not vars(base)["__post_init__"]:
            body.append(
                ast.Expr(
                    value=ast.Call(
                        func=ast.Attribute(
                            value=this, attr="__post_init__", ctx=ast.Load()
                        ),
                        args=[],
                        keywords=[],
                    )
                )
            )
        definition = ast.FunctionDef(
            name="__init__",
            args=ast.arguments(
                posonlyargs=[ast.arg(arg=receiver)],
                args=[],
                kwonlyargs=parameters,
                kw_defaults=placeholders,
                defaults=[],
            ),
            body=body or [ast.Pass()],
            decorator_list=[],
            type_params=[],
        )
        module = ast.fix_missing_locations(
            ast.Module(body=[definition], type_ignores=[])
        )
        compiled = compile(
            module, f"<{cls.__module__}.{cls.__qualname__}.__init__>", "exec"
        )
        # 모듈 코드를 실행하지 않고, 그 안에 든 함수의 코드 객체로 함수를 만든다.
        code = next(
            constant
            for constant in compiled.co_consts
            if isinstance(constant, CodeType)
        )
        init = FunctionType(code, scope, "__init__")
        init.__kwdefaults__ = defaults or None
        init.__qualname__ = f"{cls.__qualname__}.__init__"
        init.__module__ = cls.__module__
        return init

    @staticmethod
    def build(cls: type, frozen: bool) -> None:
        if issubclass(cls, Mutable) and issubclass(cls, Immutable):
            raise MixedMutabilityError
        fields = _ModelBuilder.collect_fields(cls)
        shown = tuple(item.name for item in fields.values() if item.repr)
        setattr(cls, _FIELDS, fields)  # 클래스마다 필드 표를 따로 둔다
        # __repr__이 쓸 서식과, 클래스 이름과 필드 값을 한 번에 읽는 함수를 미리 만든다.
        # 필드가 없으면 함수는 이름 하나만 돌려주고, 서식의 %s 하나가 그것을 받는다.
        layout = "%s(" + ", ".join(f"{name}=%r" for name in shown) + ")"
        setattr(
            cls, _REPR, (layout, attrgetter("__class__.__qualname__", *shown))
        )  # 클래스별 서식
        if "__init__" in vars(cls):
            return
        # A class that inherits a hand-written constructor still gets its own:
        # it takes its fields as keyword arguments, as type checkers assume.
        init = _ModelBuilder.constructor_of(cls, fields, frozen)
        setattr(cls, "__init__", init)  # 이 클래스의 필드 표를 잡은 생성자를 단다

    @staticmethod
    def type_arguments(
        source: Any,  # Any: 클래스이거나 Fault[OrderPlaced] 같은 타입 별칭
    ) -> dict[object, object]:
        """Map every type parameter reachable from `source` to its argument.

        `Fault[OrderPlaced]` maps `EventT` to `OrderPlaced`, and so does a
        class that inherits `Fault[OrderPlaced]`.
        """
        origin = get_origin(source) or source
        arguments: dict[object, object] = dict(
            zip(
                getattr(origin, "__parameters__", ()),  # 제네릭이 아니면 없다
                get_args(source),
            )
        )
        for base in get_original_bases(origin):
            for parameter, argument in _ModelBuilder.type_arguments(base).items():
                arguments.setdefault(
                    parameter, _ModelBuilder.substitute(argument, arguments)
                )
        return arguments

    @staticmethod
    def substitute(annotation: object, arguments: dict[object, object]) -> object:
        """Replace the type parameters in `annotation` with their arguments."""
        if isinstance(annotation, TypeVar):
            return arguments.get(annotation, annotation)
        parameters: tuple[object, ...] = getattr(  # list[EventT]에 남은 타입 파라미터
            annotation, "__parameters__", ()
        )
        if not parameters or get_origin(annotation) is None:
            return annotation
        generic: Any = annotation  # Any: 타입 별칭 객체의 첨자 연산은 타입 스텁에 없다
        return generic[
            tuple(arguments.get(parameter, parameter) for parameter in parameters)
        ]

    @staticmethod
    def pydantic_schema(
        source: Any,  # Any: 클래스이거나 Fault[OrderPlaced] 같은 타입 별칭
        handler: Any,  # Any: pydantic.GetCoreSchemaHandler. 코어는 pydantic에 의존하지 않는다
    ) -> Any:  # Any: pydantic_core.CoreSchema
        """Describe the class to pydantic by its fields.

        pydantic validates each field, fills the instance and calls
        `__post_init__`; it does not call `__init__`. An instance of the
        class passes through as is. Serialization and the JSON schema hold
        the fields the constructor accepts.
        """
        # pydantic이 이 훅을 부를 때만 실행되므로 그때 import한다.
        from pydantic_core import core_schema

        origin: type[Mutable] | type[Immutable] = get_origin(source) or source
        reference = (
            f"{origin.__module__}.{origin.__qualname__}:{id(origin)}"
            f"{get_args(source)!r}"
        )
        building = _SCHEMAS_IN_PROGRESS.get()
        if reference in building:
            # A field refers back to the class being described (a tree node).
            return core_schema.definition_reference_schema(reference)
        token = _SCHEMAS_IN_PROGRESS.set(building | {reference})
        try:
            arguments = _ModelBuilder.type_arguments(source)
            hints = get_type_hints(origin, include_extras=True)
            arguments_fields: list[Any] = []  # Any: pydantic_core의 DataclassField
            items: dict[str, Any] = {}  # Any: pydantic_core의 TypedDictField
            for item in origin.__spakky_fields__.values():
                inner = handler.generate_schema(
                    _ModelBuilder.substitute(hints[item.name], arguments)
                )
                required = True
                if item.default_factory is not MISSING:
                    required = False
                    inner = core_schema.with_default_schema(
                        inner, default_factory=item.default_factory
                    )
                elif item.default is not MISSING:
                    required = False
                    inner = core_schema.with_default_schema(inner, default=item.default)
                arguments_fields.append(
                    core_schema.dataclass_field(
                        item.name, inner, kw_only=True, init=item.init
                    )
                )
                if item.init:
                    items[item.name] = core_schema.typed_dict_field(
                        inner, required=required
                    )
        finally:
            _SCHEMAS_IN_PROGRESS.reset(token)
        names = tuple(items)

        def dump(
            instance: object,
            serialize: Callable[[dict[str, object]], object],
        ) -> object:
            # The inner serializer applies include/exclude to the field dict.
            return serialize(
                {
                    name: getattr(instance, name)  # 필드를 이름으로 읽는다
                    for name in names
                }
            )

        hidden = tuple(
            item.name for item in origin.__spakky_fields__.values() if not item.init
        )

        def describe(
            schema: Any,  # Any: pydantic_core.CoreSchema
            describe_inner: Any,  # Any: pydantic.GetJsonSchemaHandler
        ) -> dict[str, Any]:  # Any: JSON 스키마의 값
            # 생성자가 받지 않는 필드는 입력으로 줄 수 없으므로 JSON 스키마에서 뺀다.
            described: dict[str, Any] = describe_inner(schema)
            resolved: dict[str, Any] = describe_inner.resolve_ref_schema(described)
            properties: dict[str, Any] = resolved.get("properties", {})
            for name in hidden:
                properties.pop(name, None)
            required = [
                name for name in resolved.get("required", ()) if name not in hidden
            ]
            if required:
                resolved["required"] = required
            else:
                resolved.pop("required", None)
            return described

        return core_schema.dataclass_schema(
            origin,
            core_schema.dataclass_args_schema(origin.__name__, arguments_fields),
            [item.name for item in origin.__spakky_fields__.values()],
            cls_name=origin.__name__,
            post_init=True,
            # 값을 __dict__에 넣지 않고 필드마다 대입하게 한다. __slots__를 선언한
            # 클래스에서는 __dict__에 넣은 값이 슬롯에 가려 읽히지 않는다.
            slots=True,
            ref=reference,
            metadata={"pydantic_js_functions": [describe]},
            serialization=core_schema.wrap_serializer_function_ser_schema(
                dump,
                schema=core_schema.typed_dict_schema(items, cls_name=origin.__name__),
            ),
        )


@dataclass_transform(
    eq_default=False,
    kw_only_default=True,
    frozen_default=False,
    field_specifiers=(field,),
)
class Mutable:
    """Base class of data classes whose fields can be reassigned.

    Fields are keyword-only constructor arguments. Equality stays identity
    based unless the class defines `__eq__`.
    """

    __spakky_fields__: ClassVar[dict[str, Field]] = {}
    # Any: attrgetter는 이름 하나면 값 하나를, 여럿이면 튜플을 돌려준다
    __spakky_repr__: ClassVar[tuple[str, Callable[[object], Any]]] = (
        "%s()",
        attrgetter("__class__.__qualname__"),
    )

    @override
    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        _ModelBuilder.build(cls, frozen=False)

    def __post_init__(self) -> None:
        """Run after the constructor has set every field."""

    @override
    @recursive_repr()
    def __repr__(self) -> str:
        layout, read = self.__spakky_repr__
        return layout % read(self)

    def __replace__(self, **changes: object) -> "Mutable":
        return replace(self, **changes)

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        source: Any,  # Any: pydantic이 넘기는 클래스나 타입 별칭
        handler: Any,  # Any: pydantic.GetCoreSchemaHandler
    ) -> Any:  # Any: pydantic_core.CoreSchema
        """Let pydantic validate and serialize this class by its fields."""
        return _ModelBuilder.pydantic_schema(source, handler)


@dataclass_transform(
    eq_default=False,
    kw_only_default=True,
    frozen_default=True,
    field_specifiers=(field,),
)
class Immutable:
    """Base class of data classes whose fields cannot be reassigned.

    Fields are keyword-only constructor arguments. Equality stays identity
    based unless the class defines `__eq__`.
    """

    __spakky_fields__: ClassVar[dict[str, Field]] = {}
    # Any: attrgetter는 이름 하나면 값 하나를, 여럿이면 튜플을 돌려준다
    __spakky_repr__: ClassVar[tuple[str, Callable[[object], Any]]] = (
        "%s()",
        attrgetter("__class__.__qualname__"),
    )

    @override
    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        _ModelBuilder.build(cls, frozen=True)

    def __post_init__(self) -> None:
        """Run after the constructor has set every field."""

    @override
    def __setattr__(self, name: str, value: object) -> None:
        raise FrozenInstanceError(name)

    @override
    def __delattr__(self, name: str) -> None:
        raise FrozenInstanceError(name)

    @override
    @recursive_repr()
    def __repr__(self) -> str:
        layout, read = self.__spakky_repr__
        return layout % read(self)

    def __replace__(self, **changes: object) -> "Immutable":
        return replace(self, **changes)

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        source: Any,  # Any: pydantic이 넘기는 클래스나 타입 별칭
        handler: Any,  # Any: pydantic.GetCoreSchemaHandler
    ) -> Any:  # Any: pydantic_core.CoreSchema
        """Let pydantic validate and serialize this class by its fields."""
        return _ModelBuilder.pydantic_schema(source, handler)


def fields(
    model: Mutable | Immutable | type[Mutable] | type[Immutable],
) -> tuple[Field, ...]:
    """Return the fields of a `Mutable` or `Immutable` class or instance.

    The order is declaration order, base classes first.
    """
    if isinstance(model, (Mutable, Immutable)):
        return tuple(type(model).__spakky_fields__.values())
    return tuple(model.__spakky_fields__.values())


def replace[ModelT: Mutable | Immutable](instance: ModelT, **changes: object) -> ModelT:
    """Build a new instance of the same class with some fields changed.

    Fields the constructor does not accept are not copied; the new instance
    gets their defaults.

    Raises:
        UnknownFieldError: If a name is not a field the constructor accepts.
    """
    owner = type(instance)
    declared = instance.__spakky_fields__
    for name in changes:
        item = declared.get(name)
        if item is None or not item.init:
            raise UnknownFieldError(name)
    values: dict[str, object] = {
        item.name: getattr(instance, item.name)  # 필드를 이름으로 읽는다
        for item in declared.values()
        if item.init and item.name not in changes
    }
    return owner(**values, **changes)
