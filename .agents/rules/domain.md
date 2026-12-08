---
paths:
  - "**/domain/**/*.py"
---

# 도메인 레이어 규칙

## 핵심 빌딩 블록

| 클래스 | Import Path | 용도 |
|--------|------------|------|
| `AbstractEntity[UID]` | `spakky.domain.models.entity` | 식별자를 가진 도메인 객체 |
| `AbstractAggregateRoot[UID]` | `spakky.domain.models.aggregate_root` | 일관성 경계의 루트 엔티티 |
| `AbstractValueObject` | `spakky.domain.models.value_object` | 속성으로만 비교되는 불변 객체 |
| `AbstractDomainEvent` | `spakky.domain.models.event` | 도메인 내부 상태 변화 이벤트 |
| `AbstractIntegrationEvent` | `spakky.domain.models.event` | 경계 컨텍스트 간 통신 이벤트 |

## Entity / AggregateRoot

- `next_id()` 클래스 메서드 필수 구현
- 이벤트: `add_event(event)` 로 등록 (루트에서만)

- 데코레이터 없이 기반 클래스만 상속한다. 필드 설정은 `spakky.core.common.mutability.field`

```python
class Order(AbstractAggregateRoot[UUID]):
    customer_id: UUID

    @classmethod
    def next_id(cls) -> UUID:
        return uuid7()

    def place(self) -> None:
        self.add_event(OrderPlacedEvent(order_id=self.uid))
```

## ValueObject

- `validate()` 필수 구현 (`__post_init__` 자동 호출)
- 모든 필드는 hashable (mutable 컨테이너 금지 — `tuple` 사용)

## Event

- `Immutable` 상속 (`AbstractEvent`가 이미 상속) — 이벤트는 변경 불가. 하위 클래스에 데코레이터를 붙이지 않는다
- **DomainEvent**: 과거분사형, 접미사 없음 (`OrderPlaced` ✅ / `OrderPlacedEvent` ❌)
- **IntegrationEvent**: `IntegrationEvent` 접미사 사용

## 금지 사항

- 인프라 의존성 import 금지. 예: `sqlalchemy`, `httpx`, `aiokafka`, `aio_pika`, `kafka`, `fastapi`, `typer`, `celery`, `opentelemetry`, `grpc`, `redis`
- 도메인 객체에서 I/O 수행 금지
