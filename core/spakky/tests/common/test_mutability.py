import builtins
import copy
import dataclasses
import datetime
import inspect
from keyword import iskeyword, softkwlist
import pickle
import sys
import typing
from typing import Annotated, ClassVar, Literal, override

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic import Field as PydanticField

from spakky.core.pod.annotations.pod import Pod
from spakky.core.common.mutability import (
    MISSING,
    ConflictingFieldDefaultError,
    ForeignFieldError,
    FrozenInstanceError,
    Immutable,
    InvalidFieldNameError,
    MixedMutabilityError,
    Mutable,
    MutableFieldDefaultError,
    UnannotatedFieldError,
    UnknownFieldError,
    field,
    fields,
    replace,
)


class Money(Immutable):
    amount: int
    currency: str = "KRW"


class Price(Money):
    tags: list[str] = field(default_factory=list)


class Account(Mutable):
    owner: str
    balance: int = 0


class Envelope[ItemT](Immutable):
    item: ItemT
    note: str = ""


class MoneyEnvelope(Envelope[Money]):
    sealed: bool = False


class Shelf[ItemT](Immutable):
    items: list[ItemT]


class TreeNode(Immutable):
    name: str
    children: tuple["TreeNode", ...] = ()


class CardPayment(Immutable):
    kind: Literal["card"] = "card"
    number: str = ""


class CashPayment(Immutable):
    kind: Literal["cash"] = "cash"


class Recursive(Mutable):
    inner: "Recursive | None" = None


def test_immutable_subclass_without_decorator_expect_own_and_inherited_fields() -> None:
    """Immutable을 상속한 클래스의 하위 클래스는 데코레이터 없이 부모와 자신의 필드를 받는다."""
    price = Price(amount=1, currency="USD", tags=["sale"])

    assert (price.amount, price.currency, price.tags) == (1, "USD", ["sale"])
    assert [item.name for item in fields(Price)] == ["amount", "currency", "tags"]


def test_mutable_subclass_without_decorator_expect_own_and_inherited_fields() -> None:
    """Mutable을 상속한 클래스의 하위 클래스도 데코레이터 없이 필드를 더한다."""

    class SavingsAccount(Account):
        rate: float

    account = SavingsAccount(owner="kim", rate=0.5)

    assert (account.owner, account.balance, account.rate) == ("kim", 0, 0.5)


def test_constructor_positional_argument_expect_type_error() -> None:
    """생성자는 키워드 인자만 받는다."""
    with pytest.raises(TypeError):
        Money(1)  # type: ignore[misc] - 위치 인자를 거부하는지 확인한다


def test_constructor_missing_required_field_expect_type_error() -> None:
    """기본값이 없는 필드를 빼면 생성자가 거부한다."""
    with pytest.raises(TypeError):
        Price(currency="USD")  # type: ignore[call-arg] - 필수 인자 누락을 확인한다


def test_default_factory_expect_new_value_per_instance() -> None:
    """default_factory는 인스턴스마다 새 값을 만든다."""
    first = Price(amount=1)
    second = Price(amount=1)

    assert first.tags == []
    assert first.tags is not second.tags


def test_immutable_set_attribute_expect_frozen_instance_error() -> None:
    """Immutable 인스턴스의 필드는 다시 대입할 수 없다."""
    money = Money(amount=1)

    with pytest.raises(FrozenInstanceError) as raised:
        money.amount = 2  # type: ignore[misc] - 불변 필드 대입을 확인한다

    assert raised.value.field_name == "amount"
    assert isinstance(raised.value, AttributeError)
    assert money.amount == 1


def test_immutable_delete_attribute_expect_frozen_instance_error() -> None:
    """Immutable 인스턴스의 필드는 지울 수 없다."""
    money = Money(amount=1)

    with pytest.raises(FrozenInstanceError):
        del money.amount  # type: ignore[misc] - 불변 필드 삭제를 확인한다


def test_mutable_set_attribute_expect_changed() -> None:
    """Mutable 인스턴스의 필드는 다시 대입할 수 있다."""
    account = Account(owner="kim")

    account.balance = 10

    assert account.balance == 10


def test_equality_without_eq_expect_identity() -> None:
    """__eq__를 정의하지 않으면 값이 같아도 다른 인스턴스는 같지 않다."""
    assert Money(amount=1) != Money(amount=1)


def test_repr_expect_class_name_and_shown_fields() -> None:
    """repr은 클래스 이름과 repr=True인 필드를 선언 순서로 보여준다."""

    class Secret(Immutable):
        name: str
        token: str = field(repr=False, default="t")

    assert repr(Secret(name="a")) == (
        "test_repr_expect_class_name_and_shown_fields.<locals>.Secret(name='a')"
    )


def test_repr_self_reference_expect_ellipsis() -> None:
    """자기 자신을 가리키는 인스턴스의 repr은 끝없이 돌지 않는다."""
    node = Recursive()
    node.inner = node

    assert repr(node) == "Recursive(inner=...)"


def test_init_false_field_expect_default_and_not_accepted() -> None:
    """init=False 필드는 생성자가 받지 않고 기본값이나 factory 값으로 채운다."""

    class Counter(Mutable):
        name: str
        hits: int = field(init=False, default=0)
        log: list[str] = field(init=False, default_factory=list)
        cache: dict[str, int] = field(init=False)

    counter = Counter(name="a")

    assert (counter.hits, counter.log) == (0, [])
    assert not hasattr(counter, "cache")
    with pytest.raises(TypeError):
        Counter(name="a", hits=1)  # type: ignore[call-arg] - init=False 인자를 거부하는지 확인한다


def test_private_field_expect_mangled_name() -> None:
    """이름이 밑줄 두 개로 시작하는 필드는 클래스 이름이 붙은 이름으로 저장된다."""

    class Tracked(Mutable):
        __seen: bool = field(init=False, default=False)

        def mark(self) -> None:
            self.__seen = True

        @property
        def seen(self) -> bool:
            return self.__seen

    tracked = Tracked()
    tracked.mark()

    assert tracked.seen is True
    assert [item.name for item in fields(tracked)] == ["_Tracked__seen"]


def test_class_var_expect_not_a_field() -> None:
    """ClassVar로 적은 속성은 필드가 아니다."""

    class Limits(Immutable):
        MAX: ClassVar[int] = 3
        BARE: ClassVar = 4
        value: int

    assert [item.name for item in fields(Limits)] == ["value"]
    assert (Limits.MAX, Limits.BARE) == (3, 4)


def test_class_var_string_annotation_expect_not_a_field() -> None:
    """문자열로 적은 ClassVar 어노테이션도 필드에서 뺀다."""

    class Limits(Immutable):
        MAX: "ClassVar[int]" = 3
        QUALIFIED: "typing.ClassVar[int]" = 4  # noqa: F821 - 평가하지 않는 문자열 어노테이션
        value: "int"

    assert [item.name for item in fields(Limits)] == ["value"]


def test_unresolved_annotation_expect_field_collected() -> None:
    """아직 정의되지 않은 이름을 어노테이션으로 써도 필드로 모은다."""

    class Node(Immutable):
        LIMIT: ClassVar[int] = 1
        parent: "Later | None" = None  # noqa: F821 - 뒤에 정의되는 이름
        child: Later | None = None  # type: ignore[name-defined]  # noqa: F821 - 3.14 이상에서 지연 평가되는 이름

    assert [item.name for item in fields(Node)] == ["parent", "child"]


if sys.version_info < (3, 14):
    # 3.13 이하에서는 클래스 본문의 어노테이션이 바로 평가되므로 이름을 미리 둔다.
    Later = int


def test_post_init_expect_called_after_fields_are_set() -> None:
    """__post_init__은 모든 필드가 채워진 뒤에 불린다."""

    class Positive(Immutable):
        value: int
        seen: list[int] = field(default_factory=list)

        def __post_init__(self) -> None:
            self.seen.append(self.value)

    assert Positive(value=3).seen == [3]


def test_explicit_init_expect_kept() -> None:
    """클래스가 직접 쓴 __init__은 덮어쓰지 않는다."""

    class Custom(Mutable):
        value: int

        def __init__(self, raw: str) -> None:
            self.value = int(raw)

    assert Custom("7").value == 7


def test_no_fields_expect_constructor_without_arguments() -> None:
    """필드가 없는 클래스는 인자 없이 만든다."""

    class Marker(Immutable): ...

    assert repr(Marker()).endswith("Marker()")


def test_field_default_and_factory_expect_conflicting_field_default_error() -> None:
    """default와 default_factory를 함께 주면 거부한다."""
    with pytest.raises(ConflictingFieldDefaultError):
        field(default=1, default_factory=int)  # type: ignore[call-overload] - 두 기본값을 함께 주는 호출을 확인한다


def test_mutable_default_value_expect_mutable_field_default_error() -> None:
    """list 같은 값을 기본값으로 직접 주면 거부한다."""
    with pytest.raises(MutableFieldDefaultError) as raised:

        class Basket(Mutable):
            items: list[str] = []

    assert raised.value.field_name == "items"


def test_field_without_annotation_expect_unannotated_field_error() -> None:
    """어노테이션 없는 속성에 field()를 대입하면 거부한다."""
    with pytest.raises(UnannotatedFieldError) as raised:

        class Broken(Mutable):
            count = field(default=0)  # type: ignore[bad-class-definition] - 어노테이션 없는 필드를 확인한다

    assert raised.value.field_name == "count"


@pytest.mark.parametrize("base", [Mutable, Immutable])
@pytest.mark.parametrize(
    "name", ["a%s", "total amount", "1st", "", "class", "None", "__debug__"]
)
def test_field_name_not_identifier_expect_invalid_field_name_error(
    base: type, name: str
) -> None:
    """식별자가 아니거나, 키워드이거나, 컴파일러가 대입을 막는 __debug__인 필드 이름은 클래스 정의 시점에 거부한다."""
    with pytest.raises(InvalidFieldNameError) as raised:
        type("Broken", (base,), {"__annotations__": {name: int}})
    assert raised.value.field_name == name


@pytest.mark.parametrize("base", [Mutable, Immutable])
@pytest.mark.parametrize(
    "name",
    [
        *softkwlist,
        "self",
        "cls",
        "__private",
        "__name__",
        "__init__",
        "print",
        "한글",
        "_spakky_missing",
    ],
)
def test_field_name_identifier_not_keyword_expect_constructor_accepts_it(
    base: type, name: str
) -> None:
    """soft keyword, dunder, 유니코드, 빌트인과 같은 이름, self는 필드 이름으로 쓸 수 있다."""
    model = type("Named", (base,), {"__annotations__": {name: int}})

    instance = model(**{name: 1})

    assert [declared.name for declared in fields(model)] == [name]
    assert vars(instance) == {name: 1}
    assert repr(instance) == f"Named({name}=1)"


@pytest.mark.parametrize("base", [Mutable, Immutable])
def test_every_builtin_and_soft_keyword_name_expect_only_debug_rejected(
    base: type,
) -> None:
    """빌트인 이름과 soft keyword 가운데 생성자 인자가 될 수 없는 것은 __debug__뿐이다."""
    candidates = sorted(
        name
        for name in {*dir(builtins), *softkwlist}
        if name.isidentifier() and not iskeyword(name)
    )
    rejected: list[str] = []
    for name in candidates:
        try:
            model = type("Named", (base,), {"__annotations__": {name: int}})
        except InvalidFieldNameError:
            rejected.append(name)
            continue
        assert vars(model(**{name: 1})) == {name: 1}

    assert rejected == ["__debug__"]


def test_class_var_name_not_identifier_expect_class_defined() -> None:
    """ClassVar 어노테이션은 필드가 아니므로 이름을 검사하지 않는다."""
    model = type(
        "Tagged",
        (Mutable,),
        {"__annotations__": {"a%s": "ClassVar[int]", "count": int}},
    )
    assert [declared.name for declared in fields(model)] == ["count"]
    assert repr(model(count=1)) == "Tagged(count=1)"


def test_standard_dataclass_field_expect_foreign_field_error() -> None:
    """dataclasses.field()로 선언한 필드는 거부한다."""
    with pytest.raises(ForeignFieldError) as raised:

        class Broken(Mutable):
            items: list[str] = dataclasses.field(default_factory=list)

    assert raised.value.field_name == "items"


def test_mutable_and_immutable_bases_expect_mixed_mutability_error() -> None:
    """Mutable과 Immutable을 함께 상속하면 거부한다."""
    with pytest.raises(MixedMutabilityError):

        class Both(Account, Money): ...  # type: ignore[misc] - 가변과 불변을 섞는 상속을 확인한다


def test_field_override_in_subclass_expect_new_default_and_same_position() -> None:
    """하위 클래스가 같은 이름의 필드를 다시 선언하면 기본값만 바뀌고 순서는 유지된다."""

    class Dollar(Money):
        currency: str = "USD"

    assert Dollar(amount=1).currency == "USD"
    assert [item.name for item in fields(Dollar)] == ["amount", "currency"]


def test_fields_expect_declared_settings() -> None:
    """fields()는 필드마다 기본값과 init, repr 설정을 돌려준다."""
    amount, currency, tags = fields(Price(amount=1))

    assert (amount.default, amount.default_factory) == (MISSING, MISSING)
    assert (currency.default, currency.init, currency.repr) == ("KRW", True, True)
    assert tags.default_factory is list


def test_replace_expect_new_instance_with_changes() -> None:
    """replace()는 바꾼 필드만 다른 새 인스턴스를 만든다."""
    money = Money(amount=1)

    changed = replace(money, amount=2)

    assert (changed.amount, changed.currency) == (2, "KRW")
    assert money.amount == 1
    assert type(changed) is Money


def test_replace_unknown_or_non_init_field_expect_unknown_field_error() -> None:
    """생성자가 받지 않는 이름을 replace()에 주면 거부한다."""

    class Counter(Mutable):
        hits: int = field(init=False, default=0)

    with pytest.raises(UnknownFieldError) as raised:
        replace(Money(amount=1), nope=1)
    assert raised.value.field_name == "nope"
    with pytest.raises(UnknownFieldError):
        replace(Counter(), hits=1)


@pytest.mark.skipif(sys.version_info < (3, 13), reason="copy.replace는 3.13에 추가됐다")
def test_copy_replace_expect_same_result_as_replace() -> None:
    """copy.replace()도 같은 결과를 낸다."""
    assert copy.replace(Money(amount=1), amount=5).amount == 5  # type: ignore[attr-defined] - 3.13 이상에만 있다
    assert copy.replace(Account(owner="a"), balance=5).balance == 5  # type: ignore[attr-defined] - 3.13 이상에만 있다


def test_replace_protocol_method_expect_new_instance() -> None:
    """__replace__는 모든 지원 버전에서 replace()와 같다."""
    assert Money(amount=1).__replace__(amount=5).amount == 5
    assert Account(owner="a").__replace__(balance=5).balance == 5


def test_immutable_copy_and_pickle_expect_equal_fields() -> None:
    """불변 인스턴스도 복사와 pickle이 된다."""
    money = Money(amount=1)

    copied = copy.deepcopy(money)
    restored = pickle.loads(pickle.dumps(money))

    assert (copied.amount, restored.amount) == (1, 1)


def test_generic_instantiation_expect_fields_set() -> None:
    """타입 인자를 준 제네릭 클래스도 그대로 생성된다."""
    envelope = Envelope[int](item=1)

    assert envelope.item == 1


def test_constructor_missing_field_expect_type_error() -> None:
    """필수 필드를 빼고 만들면 그 필드 이름을 담은 TypeError가 난다."""

    class Money(Immutable):
        amount: int
        currency: str

    with pytest.raises(TypeError, match="currency"):
        Money(amount=1)  # type: ignore[call-arg] - 필수 인자를 빼는 것을 시험한다


def test_constructor_unknown_keyword_expect_type_error() -> None:
    """필드가 아닌 키워드를 주면 그 이름을 담은 TypeError가 난다."""

    class Money(Mutable):
        amount: int

    with pytest.raises(TypeError, match="curency"):
        Money(amount=1, curency="KRW")  # type: ignore[call-arg] - 없는 인자를 시험한다


def test_constructor_init_false_keyword_expect_type_error() -> None:
    """init=False 필드를 키워드로 주면 TypeError가 난다."""

    class Counter(Mutable):
        name: str
        hits: int = field(init=False, default=0)

    with pytest.raises(TypeError):
        Counter(name="a", hits=3)  # type: ignore[call-arg] - 받지 않는 인자를 시험한다


def test_inspect_signature_expect_keyword_only_fields_with_defaults() -> None:
    """inspect.signature가 생성자가 받는 필드를 키워드 전용 인자로 보여 준다."""

    class Price(Immutable):
        amount: int
        currency: str = "KRW"
        tags: list[str] = field(default_factory=list)
        hits: int = field(init=False, default=0)

    parameters = inspect.signature(Price).parameters

    assert list(parameters) == ["amount", "currency", "tags"]
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        for parameter in parameters.values()
    )
    assert parameters["amount"].default is inspect.Parameter.empty
    assert parameters["currency"].default == "KRW"
    assert parameters["tags"].default is MISSING


def test_field_named_values_expect_accepted() -> None:
    """생성자가 키워드를 모으는 인자 이름과 같은 values라는 필드도 쓸 수 있다."""

    class Frame(Mutable):
        values: int

    assert Frame(values=2).values == 2


def test_own_init_calling_super_without_arguments_expect_fields_untouched() -> None:
    """직접 쓴 __init__이 super().__init__()을 인자 없이 불러도 실패하지 않는다."""

    class Label(Mutable):
        text: str

        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    assert Label("a").text == "a"


def test_own_init_calling_parent_constructor_expect_only_parent_fields_set() -> None:
    """직접 쓴 __init__이 부모 생성자를 부르면 부모의 필드만 채워진다."""

    class Parent(Mutable):
        a: int
        b: int = 0

    class Child(Parent):
        c: int = 10

        def __init__(self, c: int) -> None:
            self.c = c
            super().__init__(a=1)

    child = Child(5)

    assert (child.a, child.b, child.c) == (1, 0, 5)


def test_inspect_signature_of_callable_instance_expect_call_signature() -> None:
    """__call__이 있는 인스턴스의 시그니처는 생성자가 아니라 __call__의 것이다."""

    class Handler(Immutable):
        name: str

        def __call__(self, request: int) -> str:
            return f"{self.name}:{request}"

    assert list(inspect.signature(Handler(name="x")).parameters) == ["request"]


def test_inspect_signature_of_own_init_subclass_expect_own_parameters() -> None:
    """__init__을 직접 쓴 하위 클래스의 시그니처는 부모의 필드가 아니라 그 __init__의 것이다."""

    class Parent(Mutable):
        a: int

    class Child(Parent):
        def __init__(self, raw: str) -> None:
            self.a = int(raw)

    assert list(inspect.signature(Child).parameters) == ["raw"]


def test_constructor_called_with_signature_defaults_expect_factory_called() -> None:
    """inspect.signature의 기본값을 그대로 넘기면 팩토리 필드는 팩토리로 채워진다."""

    class Basket(Mutable):
        owner: str
        items: list[str] = field(default_factory=list)

    bound = inspect.signature(Basket).bind(owner="a")
    bound.apply_defaults()

    assert Basket(**bound.arguments).items == []


def test_constructor_rejected_keywords_expect_nothing_assigned() -> None:
    """모르는 키워드나 빠진 필드가 있으면 어떤 필드도 대입하지 않고 실패한다."""
    assigned: list[str] = []

    class Tracked(Mutable):
        a: int
        b: int

        @override
        def __setattr__(self, name: str, value: object) -> None:
            assigned.append(name)
            super().__setattr__(name, value)

    with pytest.raises(TypeError):
        Tracked(a=1, b=2, c=3)  # type: ignore[call-arg] - 없는 인자를 시험한다
    with pytest.raises(TypeError):
        Tracked(a=1)  # type: ignore[call-arg] - 필수 인자를 빼는 것을 시험한다

    assert assigned == []


def test_constructor_qualname_expect_class_name() -> None:
    """생성자의 __qualname__이 그 클래스의 이름을 담아 traceback에서 구분된다."""

    class Money(Immutable):
        amount: int

    assert Money.__init__.__qualname__.endswith("Money.__init__")


def test_pod_on_model_without_fields_expect_registered() -> None:
    """필드가 없는 Mutable 하위 클래스는 인자 없는 생성자를 가져 Pod로 등록된다."""

    @Pod()
    class Registry(Mutable):
        pass

    assert Pod.exists(Registry)
    assert list(inspect.signature(Registry).parameters) == []


def test_post_init_on_all_required_fields_expect_called_after_fields_set() -> None:
    """모든 필드가 필수인 클래스도 필드를 채운 뒤 __post_init__을 부른다."""

    class Range(Immutable):
        low: int
        high: int

        def __post_init__(self) -> None:
            object.__setattr__(self, "low", min(self.low, self.high))

    assert Range(low=5, high=3).low == 3


def test_pydantic_round_trip_expect_same_fields() -> None:
    """pydantic TypeAdapter로 직렬화한 뒤 다시 읽으면 같은 필드 값이 나온다."""
    adapter = TypeAdapter(Price)
    price = Price(amount=1, tags=["sale"])

    payload = adapter.dump_json(price)
    restored = adapter.validate_json(payload)

    assert payload == b'{"amount":1,"currency":"KRW","tags":["sale"]}'
    assert (restored.amount, restored.currency, restored.tags) == (1, "KRW", ["sale"])
    assert type(restored) is Price


def test_pydantic_validate_instance_expect_same_object() -> None:
    """이미 만들어진 인스턴스는 검증에서 그대로 통과한다."""
    money = Money(amount=1)

    assert TypeAdapter(Money).validate_python(money) is money


def test_pydantic_invalid_or_missing_field_expect_validation_error() -> None:
    """타입이 틀리거나 필수 필드가 없으면 pydantic이 거부한다."""
    adapter = TypeAdapter(Money)

    with pytest.raises(ValidationError):
        adapter.validate_python({"amount": "many"})
    with pytest.raises(ValidationError):
        adapter.validate_python({"currency": "USD"})


def test_pydantic_defaults_expect_applied() -> None:
    """입력에 없는 필드는 기본값과 default_factory 값으로 채운다."""
    price = TypeAdapter(Price).validate_python({"amount": 1})

    assert (price.currency, price.tags) == ("KRW", [])


def test_pydantic_init_false_field_expect_left_out() -> None:
    """생성자가 받지 않는 필드는 직렬화에 넣지 않는다."""

    class Counter(Mutable):
        name: str
        hits: int = field(init=False, default=0)

    adapter = TypeAdapter(Counter)

    assert adapter.dump_python(Counter(name="a")) == {"name": "a"}
    assert adapter.validate_python({"name": "a"}).hits == 0


def test_pydantic_init_false_field_expect_left_out_of_json_schema() -> None:
    """생성자가 받지 않는 필드는 JSON 스키마의 properties에 없다."""

    class Counter(Mutable):
        name: str
        hits: int = field(init=False, default=0)

    schema = TypeAdapter(Counter).json_schema()

    assert list(schema["properties"]) == ["name"]
    assert schema["title"] == "Counter"


def test_pydantic_init_false_field_without_default_expect_not_required() -> None:
    """기본값 없는 init=False 필드는 JSON 스키마의 required에도 없다."""

    class Summary(Immutable):
        text: str
        length: int = field(init=False)

        def __post_init__(self) -> None:
            object.__setattr__(self, "length", len(self.text))

    adapter = TypeAdapter(Summary)
    schema = adapter.json_schema()

    assert schema["required"] == ["text"]
    assert list(schema["properties"]) == ["text"]
    assert adapter.validate_python({"text": "abc"}).length == 3


def test_pydantic_only_init_false_fields_expect_no_required_key() -> None:
    """필드가 모두 init=False이면 JSON 스키마에 required가 없다."""

    class Stamp(Mutable):
        value: int = field(init=False)

        def __post_init__(self) -> None:
            self.value = 1

    assert "required" not in TypeAdapter(Stamp).json_schema()


def test_pydantic_slotted_class_expect_fields_readable() -> None:
    """__slots__를 선언한 클래스도 pydantic이 만든 인스턴스에서 필드가 읽힌다."""

    class Slotted(Immutable):
        __slots__ = ("x", "y")
        x: int
        y: int

    slotted = TypeAdapter(Slotted).validate_python({"x": 1, "y": 2})

    assert (slotted.x, slotted.y) == (1, 2)


def test_pydantic_strict_json_expect_json_types_converted() -> None:
    """strict JSON 검증에서도 문자열 datetime과 배열 tuple을 받는다."""

    class Shipped(Immutable):
        at: datetime.datetime
        route: tuple[str, str]

    shipped = TypeAdapter(Shipped).validate_json(
        '{"at": "2026-01-02T03:04:05Z", "route": ["ICN", "NRT"]}', strict=True
    )

    assert shipped.at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    assert shipped.route == ("ICN", "NRT")


def test_pydantic_strict_python_expect_instance_accepted_and_dict_rejected() -> None:
    """strict 파이썬 검증은 인스턴스를 그대로 받고 dict는 거부한다."""

    class Point(Immutable):
        x: int

    adapter = TypeAdapter(Point)
    point = Point(x=1)

    assert adapter.validate_python(point, strict=True) is point
    with pytest.raises(ValidationError):
        adapter.validate_python({"x": 1}, strict=True)


def test_pydantic_validated_immutable_expect_still_frozen() -> None:
    """pydantic이 만든 불변 인스턴스도 필드를 바꿀 수 없다."""

    class Point(Immutable):
        x: int

    point = TypeAdapter(Point).validate_python({"x": 1})

    with pytest.raises(FrozenInstanceError):
        point.x = 2  # type: ignore[misc] - 불변 필드에 쓰는 것을 시험한다


def test_pydantic_post_init_expect_called_on_validation() -> None:
    """pydantic이 만든 인스턴스에도 __post_init__이 불린다."""
    seen: list[int] = []

    class Positive(Immutable):
        value: int

        def __post_init__(self) -> None:
            seen.append(self.value)

    TypeAdapter(Positive).validate_python({"value": 3})

    assert seen == [3]


def test_pydantic_generic_alias_expect_type_argument_applied() -> None:
    """Envelope[Money]의 item은 Money로 검증한다."""
    adapter = TypeAdapter(Envelope[Money])

    envelope = adapter.validate_python({"item": {"amount": 1}})

    assert isinstance(envelope.item, Money)
    assert adapter.dump_python(envelope) == {
        "item": {"amount": 1, "currency": "KRW"},
        "note": "",
    }


def test_pydantic_subclass_of_generic_alias_expect_type_argument_applied() -> None:
    """Envelope[Money]를 상속한 클래스도 item을 Money로 검증한다."""
    envelope = TypeAdapter(MoneyEnvelope).validate_python({"item": {"amount": 1}})

    assert isinstance(envelope.item, Money)
    assert envelope.sealed is False


def test_pydantic_nested_type_parameter_expect_type_argument_applied() -> None:
    """list[ItemT]처럼 안에 든 타입 파라미터도 인자로 바꿔 검증한다."""
    shelf = TypeAdapter(Shelf[Money]).validate_python({"items": [{"amount": 1}]})

    assert isinstance(shelf.items[0], Money)


def test_pydantic_unbound_generic_expect_any_value_accepted() -> None:
    """타입 인자를 주지 않은 제네릭 클래스는 그 필드에 어떤 값이든 받는다."""
    envelope = TypeAdapter(Envelope).validate_python({"item": "anything"})

    assert envelope.item == "anything"


def test_pydantic_model_field_expect_nested_validation() -> None:
    """pydantic BaseModel의 필드로 쓰면 dict에서 인스턴스를 만든다."""

    class Order(BaseModel):
        price: Money

    order = Order.model_validate({"price": {"amount": 2}})

    assert order.price.amount == 2
    assert order.model_dump() == {"price": {"amount": 2, "currency": "KRW"}}


def test_redeclared_field_without_value_expect_required() -> None:
    """하위 클래스가 기본값 없이 어노테이션만 다시 쓰면 그 필드는 필수 인자가 된다.

    타입 검사기가 보는 생성자와 같다.
    """

    class Dollar(Money):
        currency: str

    with pytest.raises(TypeError):
        Dollar(amount=1)  # type: ignore[call-arg] - 필수가 된 인자 누락을 확인한다
    assert Dollar(amount=1, currency="USD").currency == "USD"


def test_explicit_init_in_parent_expect_subclass_gets_generated_init() -> None:
    """부모가 직접 쓴 __init__은 그 클래스에만 남고, 하위 클래스는 필드로 만든 생성자를 받는다.

    타입 검사기가 보는 생성자와 같다.
    """

    class Parsed(Mutable):
        value: int

        def __init__(self, raw: str) -> None:
            self.value = int(raw)

    class Child(Parsed): ...

    assert Parsed("7").value == 7
    assert Child(value=7).value == 7


def test_field_named_like_generated_helper_expect_no_clash() -> None:
    """필드 이름이 생성자 안의 이름과 비슷해도 기본값 처리가 그대로다."""

    class Odd(Immutable):
        _set: int = 1
        _MISSING: list[int] = field(default_factory=list)

    odd = Odd()

    assert (odd._set, odd._MISSING) == (1, [])


def test_field_named_with_generated_helper_prefix_expect_no_clash() -> None:
    """필드 이름이 생성자가 전역으로 쓰는 이름의 접두사로 시작해도 값이 그대로다."""

    class Odd(Immutable):
        _spakky_missing: int = 1
        _spakky_set: list[int] = field(default_factory=list)
        _spakky_factory_1: int = field(default=3, init=False)

    odd = Odd(_spakky_missing=2)

    assert (odd._spakky_missing, odd._spakky_set, odd._spakky_factory_1) == (2, [], 3)


def test_pydantic_self_referencing_type_expect_nested_instances() -> None:
    """자기 자신을 필드 타입으로 쓰는 클래스도 검증하고 직렬화한다."""
    adapter = TypeAdapter(TreeNode)

    tree = adapter.validate_python({"name": "a", "children": [{"name": "b"}]})

    assert tree.children[0].name == "b"
    assert adapter.dump_json(tree) == (
        b'{"name":"a","children":[{"name":"b","children":[]}]}'
    )


def test_pydantic_include_and_exclude_expect_applied() -> None:
    """직렬화의 include와 exclude가 필드에, 그리고 중첩된 필드에 적용된다."""

    class Order(Immutable):
        price: Money
        memo: str = ""

    money = TypeAdapter(Money)
    order = TypeAdapter(Order)

    assert money.dump_python(Money(amount=1), exclude={"currency"}) == {"amount": 1}
    assert money.dump_python(Money(amount=1), include={"currency"}) == {
        "currency": "KRW"
    }
    assert order.dump_python(
        Order(price=Money(amount=1)), exclude={"price": {"currency"}}
    ) == {"price": {"amount": 1}, "memo": ""}


def test_pydantic_exclude_defaults_expect_default_fields_left_out() -> None:
    """exclude_defaults는 기본값과 같은 필드를 뺀다."""
    assert TypeAdapter(Money).dump_python(Money(amount=1), exclude_defaults=True) == {
        "amount": 1
    }


def test_pydantic_discriminated_union_expect_variant_chosen_by_tag() -> None:
    """구분자 필드가 있는 유니온에서 태그에 맞는 클래스로 만든다."""
    adapter = TypeAdapter(
        Annotated[CardPayment | CashPayment, PydanticField(discriminator="kind")]
    )

    assert isinstance(adapter.validate_python({"kind": "cash"}), CashPayment)
    assert isinstance(
        adapter.validate_json(b'{"kind":"card","number":"1"}'), CardPayment
    )


def test_pydantic_validation_error_expect_class_name_in_title() -> None:
    """검증 오류의 제목에 클래스 이름이 들어간다."""
    with pytest.raises(ValidationError) as raised:
        TypeAdapter(Money).validate_python({"amount": "many"})

    assert "Money" in raised.value.title
