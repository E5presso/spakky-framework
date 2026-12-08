from typing import Optional, Union

import warnings
from collections.abc import Callable
from functools import (
    cached_property,
    lru_cache,
    partial,
    partialmethod,
    singledispatchmethod,
)
from inspect import getmembers_static
from types import MethodType

import pytest
from pydantic import BaseModel, computed_field

from spakky.core.common.types import get_callable_methods, is_optional, remove_none


class InstanceBoundMethod:
    """클래스에서 읽으면 자기 자신을, 인스턴스에서 읽으면 bound method를 돌려주는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            return self
        return MethodType(self.function, instance)


class ClassAccessRefusingMethod:
    """클래스에서 읽으면 AttributeError를 내는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            raise AttributeError("instance only")
        return MethodType(self.function, instance)


class ClassAccessFailingMethod:
    """클래스에서 읽으면 AttributeError가 아닌 예외를 내는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            raise RuntimeError("instance only")
        return MethodType(self.function, instance)


class MemberKindsMeta(type):
    def meta_method(cls) -> str:
        return cls.__name__


class MemberKinds(metaclass=MemberKindsMeta):
    """get_callable_methods가 만나는 멤버 종류를 한 클래스에 모은 것."""

    __slots__ = ("__dict__", "slot_callback", "slot_plain", "slot_unset")

    plain: int = 3
    overridden_default: Callable[[], str] | None = None
    partial_attribute = partial(int, "7")

    def __init__(self) -> None:
        self.slot_callback = lambda: "slot"
        self.slot_plain = "plain"
        self.instance_callback = lambda: "instance"
        self.overridden_default = lambda: "overridden"
        self.instance_plain = 5

    def method(self) -> str:
        return "method"

    @property
    def prop(self) -> str:
        raise RuntimeError("Property getter should not be called!")

    @cached_property
    def cached_plain(self) -> int:
        return 1

    @cached_property
    def cached_callable(self) -> Callable[[], str]:
        return lambda: "cached"

    @classmethod
    def class_method(cls) -> str:
        return cls.__name__

    @staticmethod
    def static_method() -> str:
        return "static"

    partial_method = partialmethod(method)

    @singledispatchmethod
    def dispatch_method(self, value: object) -> object:
        return value

    @lru_cache
    def cached_method(self) -> str:
        return "cached"

    @InstanceBoundMethod
    def instance_bound(self) -> str:
        return "bound"

    @ClassAccessRefusingMethod
    def class_refusing(self) -> str:
        return "bound"

    @ClassAccessFailingMethod
    def class_failing(self) -> str:
        return "bound"

    def __getattr__(self, name: str) -> Callable[[], str]:
        if name == "dynamic_method":
            return lambda: name
        raise AttributeError(name)

    def __dir__(self) -> list[str]:
        return [*super().__dir__(), "dynamic_method"]


class MemberKindsModel(BaseModel):
    """pydantic 모델의 멤버(필드, computed field, 메서드, classmethod)."""

    host: str = "localhost"

    @computed_field
    @property
    def address(self) -> str:
        return f"{self.host}:80"

    @cached_property
    def cached_plain(self) -> int:
        return 1

    def describe(self) -> str:
        return self.host

    @classmethod
    def create(cls) -> "MemberKindsModel":
        return cls()


def names_by_reading_every_member(target: object) -> set[str]:
    """property만 빼고 모든 멤버를 대상에서 직접 읽어 호출 가능한 이름을 고른다.

    get_callable_methods가 클래스 쪽 값을 먼저 보기 전의 구현이다.
    """
    names: set[str] = set()
    for name, value in getmembers_static(target):
        if isinstance(value, property):
            continue
        try:
            actual = getattr(target, name)
        except Exception:  # noqa: BLE001 - 읽을 수 없는 멤버는 대상이 아니다
            continue
        if callable(actual):
            names.add(name)
    return names


def test_is_optional() -> None:
    """타입이 Optional인지 여부를 정확히 판별함을 검증한다."""
    assert is_optional(str | None) is True
    assert is_optional(Optional[str]) is True  # noqa: UP045 - legacy typing input contract
    assert is_optional(str) is False

    assert is_optional(str | int | None) is True
    assert is_optional(Optional[str | int]) is True  # noqa: UP045 - legacy typing input contract
    assert is_optional(Union[str, int]) is False  # noqa: UP007 - legacy typing input contract


def test_remove_none() -> None:
    """Union 타입에서 None을 제거한 타입을 올바르게 반환함을 검증한다."""
    # Remove None from Union types
    assert remove_none(str | None) is str
    assert remove_none(Optional[str]) is str  # noqa: UP045 - legacy typing input contract
    assert remove_none(str | int | None) == Union[str, int]  # noqa: UP007 - legacy typing output contract

    # Non-optional types should remain unchanged
    assert remove_none(str) is str
    assert remove_none(int) is int

    # Union of only None should return None type
    assert remove_none(type(None)) is type(None)


def test_get_callable_methods_includes_regular_methods() -> None:
    """일반 메서드가 get_callable_methods 결과에 포함됨을 검증한다."""

    class Sample:
        def method(self) -> str:
            return "value"

    obj = Sample()
    methods = get_callable_methods(obj)
    method_names = [name for name, _ in methods]

    assert "method" in method_names


def test_get_callable_methods_excludes_properties() -> None:
    """프로퍼티가 get_callable_methods 결과에서 제외됨을 검증한다."""

    class Sample:
        @property
        def prop(self) -> str:
            raise RuntimeError("Property getter should not be called!")

        def method(self) -> str:
            return "value"

    obj = Sample()
    methods = get_callable_methods(obj)
    method_names = [name for name, _ in methods]

    assert "prop" not in method_names
    assert "method" in method_names


def test_get_callable_methods_skips_on_getattr_exception() -> None:
    """getattr 시 예외를 발생시키는 멤버가 건너뛰어짐을 검증한다."""

    class ProblematicDescriptor:
        """Descriptor that raises an exception on access."""

        def __get__(self, obj: object, objtype: type | None = None) -> str:
            raise AttributeError("Cannot access this attribute")

    class Sample:
        problematic = ProblematicDescriptor()

        def method(self) -> str:
            return "value"

    obj = Sample()
    methods = get_callable_methods(obj)
    method_names = [name for name, _ in methods]

    assert "problematic" not in method_names
    assert "method" in method_names


def test_get_callable_methods_descriptor_raising_runtime_error_expect_skipped() -> None:
    """접근할 때 AttributeError가 아닌 예외를 내는 descriptor도 건너뛴다."""

    class UnreadyDescriptor:
        def __get__(self, obj: object, objtype: type | None = None) -> str:
            raise RuntimeError("not ready")

    class Sample:
        unready = UnreadyDescriptor()

        def method(self) -> str:
            return "value"

    method_names = [name for name, _ in get_callable_methods(Sample())]

    assert "unready" not in method_names
    assert "method" in method_names


def test_get_callable_methods_excludes_non_callable_attributes() -> None:
    """호출 불가능한 속성이 get_callable_methods 결과에서 제외됨을 검증한다."""

    class Sample:
        data: str = "not callable"

        def method(self) -> str:
            return "value"

    obj = Sample()
    methods = get_callable_methods(obj)
    method_names = [name for name, _ in methods]

    assert "data" not in method_names
    assert "method" in method_names


def test_get_callable_methods_returns_bound_methods() -> None:
    """반환된 메서드가 객체에 바인딩되어 있음을 검증한다."""

    class Sample:
        def method(self) -> str:
            return "bound"

    obj = Sample()
    methods = get_callable_methods(obj)
    method_dict = dict(methods)

    assert "method" in method_dict
    assert method_dict["method"]() == "bound"


def test_remove_none_with_no_non_none_args() -> None:
    """None만 포함하는 Union에 대해 remove_none이 정상 동작함을 검증한다."""
    # This is a theoretical case - Union[None] or None itself
    result = remove_none(type(None))
    assert result is type(None)


def test_remove_none_with_union_of_none() -> None:
    """다양한 Union 타입에서 remove_none이 정상 동작함을 검증한다."""
    # Test Union[int, str, None] -> Union[int, str]
    result = remove_none(Union[int, str, None])  # noqa: UP007 - legacy typing input contract
    # Union comparison needs ==, not is
    assert result == Union[int, str]  # noqa: E721, UP007 - legacy typing output contract

    # Test Union[int, None] -> int
    result = remove_none(Union[int, None])  # noqa: UP007 - legacy typing input contract
    assert result is int


def test_get_callable_methods_pydantic_model_instance_expect_no_deprecation_warning() -> (
    None
):
    """pydantic 모델 인스턴스를 훑어도 인스턴스 접근 금지 속성의 경고가 나지 않는다."""

    class Settings(BaseModel):
        host: str = "localhost"

        def describe(self) -> str:
            return self.host

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        methods = dict(get_callable_methods(Settings()))

    assert methods["describe"]() == "localhost"
    assert "model_fields" not in methods
    assert "model_computed_fields" not in methods


def test_get_callable_methods_classmethod_and_staticmethod_expect_included() -> None:
    """classmethod와 staticmethod는 호출 가능한 멤버로 돌려준다."""

    class Sample:
        @classmethod
        def create(cls) -> str:
            return cls.__name__

        @staticmethod
        def helper() -> str:
            return "helped"

    methods = dict(get_callable_methods(Sample()))

    assert methods["create"]() == "Sample"
    assert methods["helper"]() == "helped"


def test_get_callable_methods_callable_stored_on_instance_expect_included() -> None:
    """클래스 기본값이 None이어도 인스턴스에 담은 호출 가능한 값은 돌려준다."""

    class Sample:
        callback: Callable[[], str] | None = None

        def __init__(self) -> None:
            self.callback = lambda: "called"

    methods = dict(get_callable_methods(Sample()))

    assert methods["callback"]() == "called"


def test_get_callable_methods_callable_stored_in_slot_expect_included() -> None:
    """__slots__에 담은 호출 가능한 값은 인스턴스에서 읽어 돌려준다."""

    class Sample:
        __slots__ = ("callback", "label")

        def __init__(self) -> None:
            self.callback = lambda: "called"
            self.label = "plain"

    methods = dict(get_callable_methods(Sample()))

    assert methods["callback"]() == "called"
    assert "label" not in methods


def test_get_callable_methods_cached_property_returning_callable_expect_included() -> (
    None
):
    """클래스에서 읽으면 자기 자신인 cached_property는 인스턴스에서 읽어, 호출 가능한 값이면 돌려준다."""

    class Sample:
        @cached_property
        def loader(self) -> Callable[[], str]:
            return lambda: "value"

        @cached_property
        def label(self) -> str:
            return "plain"

    methods = dict(get_callable_methods(Sample()))

    assert methods["loader"]() == "value"
    assert "label" not in methods


def test_get_callable_methods_descriptor_binding_only_on_instance_expect_included() -> (
    None
):
    """클래스에서 읽으면 자기 자신을 돌려주는 호출 불가 descriptor를 인스턴스에서 읽어 돌려준다."""

    class Sample:
        @InstanceBoundMethod
        def run(self) -> str:
            return "ran"

    methods = dict(get_callable_methods(Sample()))

    assert methods["run"]() == "ran"


def test_get_callable_methods_descriptor_raising_attribute_error_on_class_expect_included() -> (
    None
):
    """클래스에서 읽으면 AttributeError를 내는 descriptor를 인스턴스에서 읽어 돌려준다."""

    class Sample:
        @ClassAccessRefusingMethod
        def run(self) -> str:
            return "ran"

    methods = dict(get_callable_methods(Sample()))

    assert methods["run"]() == "ran"


def test_get_callable_methods_descriptor_raising_runtime_error_on_class_expect_included() -> (
    None
):
    """클래스에서 읽으면 AttributeError가 아닌 예외를 내는 descriptor도 인스턴스에서 읽어 돌려준다."""

    class Sample:
        @ClassAccessFailingMethod
        def run(self) -> str:
            return "ran"

    methods = dict(get_callable_methods(Sample()))

    assert methods["run"]() == "ran"


def test_get_callable_methods_descriptor_yielding_other_non_callable_on_class_expect_not_read_from_instance() -> (
    None
):
    """클래스에서 읽으면 다른 호출 불가 값을 주는 descriptor는 인스턴스에서 읽지 않는다."""
    instance_reads: list[str] = []

    class ClassLevelMapping:
        def __get__(self, instance: object, owner: type | None = None) -> object:
            if instance is None:
                return {"host": "field"}
            instance_reads.append("read")
            return lambda: "bound"

    class Sample:
        fields = ClassLevelMapping()

    methods = dict(get_callable_methods(Sample()))

    assert "fields" not in methods
    assert instance_reads == []


@pytest.mark.parametrize(
    "target",
    [
        pytest.param(MemberKinds(), id="instance"),
        pytest.param(MemberKinds, id="class"),
        pytest.param(MemberKindsModel(), id="pydantic-instance"),
        pytest.param(MemberKindsModel, id="pydantic-class"),
    ],
)
def test_get_callable_methods_every_member_kind_expect_same_names_as_reading_every_member(
    target: object,
) -> None:
    """모든 멤버를 대상에서 직접 읽어 고른 결과와 이름 집합이 같다."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        expected = names_by_reading_every_member(target)

    with warnings.catch_warnings():
        # Python 3.13은 클래스 속성인 partial을 읽을 때 FutureWarning을 내므로 폐기 경고만 오류로 본다.
        warnings.simplefilter("ignore")
        warnings.simplefilter("error", DeprecationWarning)
        actual = {name for name, _ in get_callable_methods(target)}

    assert actual == expected


def test_get_callable_methods_every_member_kind_expect_known_members_classified() -> (
    None
):
    """멤버 종류별로 호출 가능한 것만 돌려주고, 호출 불가 값과 property는 뺀다."""
    names = {name for name, _ in get_callable_methods(MemberKinds())}

    assert {
        "method",
        "class_method",
        "static_method",
        "partial_method",
        "dispatch_method",
        "cached_method",
        "partial_attribute",
        "instance_bound",
        "class_refusing",
        "class_failing",
        "cached_callable",
        "slot_callback",
        "instance_callback",
        "overridden_default",
    } <= names
    assert names.isdisjoint(
        {
            "plain",
            "instance_plain",
            "slot_plain",
            "slot_unset",
            "prop",
            "cached_plain",
            "meta_method",
            "dynamic_method",
        }
    )


def test_get_callable_methods_class_object_expect_class_level_callables() -> None:
    """클래스 자체를 넘기면 그 클래스에서 호출 가능한 멤버를 돌려준다."""

    class Sample:
        limit: int = 3

        def method(self) -> str:
            return "result"

        @classmethod
        def create(cls) -> str:
            return cls.__name__

    methods = dict(get_callable_methods(Sample))

    assert methods["method"] is Sample.method
    assert methods["create"]() == "Sample"
    assert "limit" not in methods
