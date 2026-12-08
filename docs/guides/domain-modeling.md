# 도메인 모델링

> Aggregate, Entity, ValueObject, DomainEvent를 Spakky domain 패키지로 모델링하는 방법을 설명합니다.

Spakky Domain은 DDD(Domain-Driven Design)의 빌딩 블록을 제공합니다.

---

## Value Object

**값으로 동등성을 판단**하는 불변 객체입니다. ID가 없고, 모든 속성이 같으면 같은 객체입니다.

```python
from spakky.domain.error import AbstractDomainValidationError
from spakky.domain.models.value_object import AbstractValueObject

class NegativeMoneyError(AbstractDomainValidationError):
    message = "금액은 0 이상이어야 합니다"

class Money(AbstractValueObject):
    amount: float
    currency: str

    def validate(self) -> None:
        if self.amount < 0:
            raise NegativeMoneyError()

# 값이 같으면 동일
price_a = Money(amount=1000, currency="KRW")
price_b = Money(amount=1000, currency="KRW")
assert price_a == price_b
assert hash(price_a) == hash(price_b)

# 복제
price_c = price_a.clone()
assert price_a == price_c
```

---

## Entity

**ID로 동등성을 판단**하는 가변 객체입니다. 속성이 달라도 ID가 같으면 같은 엔티티입니다.

```python
from typing import Self
from uuid import UUID, uuid4
from spakky.domain.error import AbstractDomainValidationError
from spakky.domain.models.entity import AbstractEntity

class EmptyUserNameError(AbstractDomainValidationError):
    message = "이름은 필수입니다"

class User(AbstractEntity[UUID]):
    name: str
    email: str

    def validate(self) -> None:
        if not self.name:
            raise EmptyUserNameError()

    @classmethod
    def next_id(cls) -> UUID:
        return uuid4()

    @classmethod
    def create(cls: type[Self], name: str, email: str) -> Self:
        return cls(uid=cls.next_id(), name=name, email=email)

# ID가 같으면 동일
user_id = UUID("12345678-1234-5678-1234-567812345678")
user_a = User(uid=user_id, name="John", email="john@example.com")
user_b = User(uid=user_id, name="Sarah", email="sarah@example.com")
assert user_a == user_b  # ID 기반 동등성

# 새 ID = 다른 엔티티
user_c = User.create(name="Peter", email="peter@example.com")
assert user_a != user_c
```

### version과 persisted_version

엔티티는 `uid` 외에 `version`(UUID v7), `created_at`, `updated_at` 필드를 가집니다. 생성 후 비즈니스 필드를 바꾸면
`validate()`를 다시 실행하고 `version`과 `updated_at`을 새로 만듭니다. `validate()`가 예외를 내면 값은 바뀌기 전으로 돌아갑니다.
선언하지 않은 속성을 대입하면 `CannotMonkeyPatchEntityError`가 납니다.

`persisted_version`은 저장소에 있다고 알고 있는 version입니다. 생성자에 넘긴 `version`이 그대로 `persisted_version`이 되고,
저장소 구현이 쓰기에 성공한 뒤 `mark_persisted()`를 호출하면 현재 `version`으로 옮겨집니다. 낙관적 lock 비교는
[spakky-sqlalchemy](sqlalchemy.md#lock) 같은 저장소 구현이 이 값으로 수행합니다.

```python
user = User(uid=uid, version=stored_version, name="John", email="john@example.com")
user.name = "Jane"

user.version            # 새 UUID
user.persisted_version  # stored_version
user.mark_persisted()   # 저장소가 쓰기 성공 후 호출
user.persisted_version  # user.version과 같음
```

---

## Aggregate Root

Entity를 확장하여 **도메인 이벤트 발행** 기능을 갖춘 루트 엔티티입니다.

```python
from typing import Self
from uuid import UUID, uuid4

from spakky.domain.error import AbstractDomainValidationError
from spakky.domain.models.aggregate_root import AbstractAggregateRoot
from spakky.domain.models.event import AbstractDomainEvent

class NonPositiveOrderAmountError(AbstractDomainValidationError):
    message = "주문 금액은 0보다 커야 합니다"

class Order(AbstractAggregateRoot[UUID]):
    customer_name: str
    total_amount: float
    items: list[str]

    def validate(self) -> None:
        if self.total_amount <= 0:
            raise NonPositiveOrderAmountError()

    # 내부 도메인 이벤트 정의
    class Created(AbstractDomainEvent):
        order_id: UUID
        total_amount: float

    class ItemAdded(AbstractDomainEvent):
        order_id: UUID
        item_name: str

    @classmethod
    def next_id(cls) -> UUID:
        return uuid4()

    @classmethod
    def create(cls, customer_name: str, total_amount: float) -> Self:
        order = cls(
            uid=cls.next_id(),
            customer_name=customer_name,
            total_amount=total_amount,
            items=[],
        )
        # 이벤트 발행
        order.add_event(Order.Created(
            order_id=order.uid,
            total_amount=total_amount,
        ))
        return order

    def add_item(self, item_name: str) -> None:
        self.items.append(item_name)
        self.add_event(Order.ItemAdded(
            order_id=self.uid,
            item_name=item_name,
        ))

# 사용
order = Order.create(customer_name="김철수", total_amount=50000)
order.add_item("노트북")
order.add_item("마우스")

assert len(order.events) == 3  # Created + ItemAdded x2
order.clear_events()  # 처리 후 초기화
```

---

## Domain Event와 Integration Event

| 구분        | Domain Event                | Integration Event             |
| ----------- | --------------------------- | ----------------------------- |
| 범위        | 같은 바운디드 컨텍스트 내부 | 바운디드 컨텍스트 간 통신     |
| 전달        | 인메모리 EventMediator      | EventBus (RabbitMQ, Kafka 등) |
| 기반 클래스 | `AbstractDomainEvent`       | `AbstractIntegrationEvent`    |

```python
from spakky.domain.models.event import AbstractDomainEvent, AbstractIntegrationEvent

# 내부용 — 같은 서비스 내 핸들러가 처리
class OrderCreated(AbstractDomainEvent):
    order_id: UUID

# 외부용 — 메시지 브로커를 통해 다른 서비스에 전달
class OrderConfirmed(AbstractIntegrationEvent):
    order_id: str
    total_amount: int
```

모든 이벤트는 `event_id`(UUID)와 `timestamp`(UTC) 필드를 기본으로 가지며, `event_name`은 클래스 이름을 돌려줍니다.

`AbstractIntegrationEvent`에는 `partition_key` 프로퍼티가 있습니다. 기본값은 `None`이고, 이때 브로커는 이벤트를
라운드로빈으로 분산합니다. 같은 Aggregate의 이벤트를 한 파티션에 모아 발행 순서를 유지하려면 Aggregate ID처럼
변하지 않는 값을 돌려주도록 재정의합니다.

```python
class OrderShipped(AbstractIntegrationEvent):
    order_id: str

    @property
    def partition_key(self) -> str | None:
        return self.order_id
```

---

## CQRS 패턴

Command(명령)와 Query(조회)를 분리합니다.

```python
from spakky.core.stereotype.usecase import UseCase
from spakky.data.persistency.repository import IGenericRepository
from spakky.domain.application.command import AbstractCommand, ICommandUseCase
from spakky.domain.application.query import AbstractQuery, IQueryUseCase

# Command — 상태 변경
class CreateOrderCommand(AbstractCommand):
    customer_name: str
    total_amount: float

@UseCase()
class CreateOrderUseCase(ICommandUseCase[CreateOrderCommand, Order]):
    def run(self, command: CreateOrderCommand) -> Order:
        return Order.create(
            customer_name=command.customer_name,
            total_amount=command.total_amount,
        )

# Query — 상태 조회
class GetOrderQuery(AbstractQuery):
    order_id: UUID

@UseCase()
class GetOrderUseCase(IQueryUseCase[GetOrderQuery, Order]):
    def __init__(self, repo: IGenericRepository[Order, UUID]) -> None:
        self._repo = repo

    def run(self, query: GetOrderQuery) -> Order:
        return self._repo.get(query.order_id)
```

비동기 UseCase는 같은 모듈의 `IAsyncCommandUseCase`, `IAsyncQueryUseCase`를 상속하고 `async def run`으로 구현합니다.

```python
from spakky.domain.application.command import IAsyncCommandUseCase

@UseCase()
class CreateOrderAsyncUseCase(IAsyncCommandUseCase[CreateOrderCommand, Order]):
    async def run(self, command: CreateOrderCommand) -> Order:
        return Order.create(
            customer_name=command.customer_name,
            total_amount=command.total_amount,
        )
```

---

## 필드 선언과 상속

`AbstractValueObject`, `AbstractEvent`, `AbstractCommand`, `AbstractQuery`는 `Immutable`을, `AbstractEntity`와 `AbstractAggregateRoot`는 `Mutable`을 상속합니다(`spakky.core.common.mutability`). 이 클래스들을 상속하면 어노테이션이 붙은 속성이 키워드 전용 생성자의 인자가 되고, 하위 클래스는 데코레이터 없이 필드를 더합니다.

```python
from spakky.core.common.mutability import field, fields, replace
from spakky.domain.models.value_object import AbstractValueObject

class Money(AbstractValueObject):
    amount: int
    currency: str = "KRW"

class Price(Money):
    tags: tuple[str, ...] = field(default_factory=tuple)

price = Price(amount=1000, tags=("sale",))
[item.name for item in fields(price)]   # ["amount", "currency", "tags"]
replace(price, amount=2000)             # 새 Price. price는 그대로입니다
```

- 필드 설정은 `spakky.core.common.mutability.field()`로 합니다. `default`, `default_factory`, `init`, `repr`을 받습니다. `dataclasses.field()`를 쓰면 클래스를 정의할 때 `ForeignFieldError`가 납니다.
- 필드 이름은 생성자의 인자 이름이 될 수 있어야 합니다. 파이썬 식별자가 아닌 이름, 키워드, 그리고 파이썬이 대입을 막는 `__debug__`는 쓸 수 없습니다. `type()`으로 클래스를 만들면서 `__annotations__`에 `"a%s"`, `"class"`, `"__debug__"` 같은 이름을 넣으면 클래스를 정의할 때 `InvalidFieldNameError`가 납니다. `match`, `type` 같은 soft keyword와 `self`는 필드 이름으로 쓸 수 있습니다.
- `Immutable` 인스턴스의 필드에 대입하면 `FrozenInstanceError`가 납니다. `AttributeError`의 하위 클래스입니다.
- 표준 `dataclasses` 모듈을 쓰지 않으므로 `dataclasses.fields()`, `dataclasses.replace()`, `dataclasses.asdict()`는 동작하지 않습니다. `fields()`와 `replace()`는 위 모듈의 것을 씁니다.
- 하위 클래스가 부모의 필드를 기본값 없이 다시 선언하면(`currency: str`) 그 필드는 필수 인자가 됩니다. 타입 검사기가 보는 생성자와 같습니다.
- 클래스에 `__init__`을 직접 쓰면 그 클래스에서는 그것을 씁니다. 그 하위 클래스는 필드로 만든 생성자를 다시 받습니다.
- 도메인 모델이 아닌 클래스도 `Mutable`이나 `Immutable`을 직접 상속하면 같은 방식으로 동작합니다.
- pydantic의 `TypeAdapter`와 `BaseModel` 필드로 그대로 쓸 수 있습니다. pydantic이 필드를 검증해 인스턴스를 채운 뒤 `__post_init__`을 부르므로 `validate()`가 실행됩니다. 클래스에 직접 쓴 `__init__`은 이 경로에서 불리지 않습니다. 직렬화와 JSON 스키마에는 생성자가 받는 필드만 들어갑니다.
- `spakky-fastapi`의 `@ApiController` 핸들러는 인자의 타입이 `Mutable`이나 `Immutable`의 하위 클래스이면 요청 본문에서 읽습니다(`command: PlaceOrder`). `Annotated[PlaceOrder, Body()]`를 직접 쓸 필요가 없습니다. `spakky-fastapi`를 거치지 않고 FastAPI에 직접 등록한 핸들러에서는 `Annotated[PlaceOrder, Body()]`로 씁니다. FastAPI 자체는 `BaseModel`과 표준 dataclass만 본문으로 추론하기 때문입니다. v16.0.0까지 `command: PlaceOrder | None = None`처럼 두어 쿼리 인자로 쓰던 핸들러는 이제 그 인자를 본문에서 읽습니다. 달라지는 요청 형태와 이전처럼 두는 방법(`Annotated[PlaceOrder | None, Query()]`)은 [FastAPI 가이드](fastapi.md)에 있습니다.
