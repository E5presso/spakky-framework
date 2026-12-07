# 코리오그래피 사가

> `spakky-saga`는 구독자가 이벤트 처리를 포기하면 `Fault[이벤트]`를 발행합니다. 그 이벤트를 낸 쪽이 `@on_fault` 핸들러로 받아 자기 일을 되돌립니다.

이 문서는 문서 등록 흐름에 첫 `@on_fault` 핸들러를 붙이는 과정을 처음부터 끝까지 따라갑니다. 원인 사슬, 멱등성, Outbox와 함께 쓰는 방법은 [사가 심화](saga-advanced.md)에 있습니다. events·outbox·saga가 함께 동작하는 전체 그림은 [이벤트 기반 아키텍처 통합 가이드](event-driven.md)를 참고하세요.

!!! warning "오케스트레이터 API 삭제"
    `AbstractSaga`, `@Saga`, `saga_step`, `SagaFlow`를 비롯한 13.x 오케스트레이터 API는 모두 삭제됐고 대체 API는 없습니다. 13.x의 사가는 이 문서의 방식대로 `@on_event`와 `@on_fault` 핸들러로 다시 씁니다. 결정의 배경은 [ADR-0027](../adr/0027-choreography-saga-with-event-faults.md)에 있습니다.

---

## 개념

### 해결하는 문제

문서 등록은 서비스 세 개를 지납니다.

1. 문서 서비스가 문서를 `SUBMITTED`로 저장하고 `DocumentSubmitted`를 냅니다.
2. 용량 서비스가 `DocumentSubmitted`를 받아 소유자의 용량을 예약하고 `QuotaReserved`를 냅니다.
3. 저장소 서비스가 `QuotaReserved`를 받아 임시 업로드를 영구 저장소로 옮깁니다.

저장소 서비스가 업로드를 5번 시도하고도 옮기지 못하면 `QuotaReserved` 메시지는 저장소 구독자의 dead letter로 갑니다. `spakky-saga`가 없으면 여기서 끝나고, 용량 서비스와 문서 서비스는 이 실패를 알지 못합니다. 예약된 용량과 `SUBMITTED` 문서가 그대로 남습니다.

### 동작 원리

1. 구독자가 이벤트를 포기하면(전달 시도가 `DeliveryDeadLettered`로 끝나면) `spakky-saga`가 `Fault[그 이벤트]`를 발행합니다.
2. `Fault[QuotaReserved]`는 `QuotaReserved.fault`라는 이름의 통합 이벤트입니다. `QuotaReserved`를 낸 용량 서비스가 `@on_fault(QuotaReserved)`로 받아 예약을 해제합니다.
3. 용량 서비스가 `QuotaReserved`를 낸 것은 `DocumentSubmitted`를 처리하던 중이었습니다. `spakky-saga`는 이 관계를 `x-spakky-saga-causes` 헤더에 실어 둡니다.
4. `@on_fault(QuotaReserved)` 핸들러가 끝나면 `spakky-saga`가 `Fault[DocumentSubmitted]`를 이어서 발행합니다. 문서 서비스가 `@on_fault(DocumentSubmitted)`로 받아 문서를 반려합니다.
5. `DocumentSubmitted`에는 원인이 없으므로 여기서 끝납니다.

성공은 따로 알리지 않습니다. 다음 이벤트가 나갔다는 것이 성공입니다.

### 실패했을 때의 흐름

```mermaid
sequenceDiagram
  participant Documents as 문서 서비스
  participant Quota as 용량 서비스
  participant Storage as 저장소 서비스

  Documents->>Quota: DocumentSubmitted
  Quota->>Storage: QuotaReserved
  Note over Storage: promote 5번 실패, dead letter
  Storage-->>Quota: Fault[QuotaReserved]
  Note over Quota: @on_fault(QuotaReserved) 예약 해제
  Quota-->>Documents: Fault[DocumentSubmitted]
  Note over Documents: @on_fault(DocumentSubmitted) 문서 반려
```

### 한 트랜잭션으로 끝나는 일에는 쓰지 않는다

| 기준 | `@UseCase` + `@transactional` | `@on_event` + `@on_fault` |
|------|------------------------------|---------------------------|
| 범위 | DB 하나, Aggregate 하나 | 서비스나 bounded context 여러 개 |
| 실패했을 때 | DB rollback | 각 단계가 자기 일을 되돌리는 유스케이스를 실행 |
| 중간 상태 | 밖에서 보이지 않음 | 되돌려지기 전까지 밖에서 보임 |
| 예 | 문서 제목 변경 | 문서 등록(문서, 용량, 저장소) |

---

## 사용법

### 설치와 플러그인

```bash
pip install spakky-saga spakky-kafka
```

통합 이벤트를 전달하는 플러그인(`spakky-kafka` 또는 `spakky-rabbitmq`)과 함께 `spakky.saga.PLUGIN_NAME`을 로드합니다.

```python
import apps
import spakky.data
import spakky.event
import spakky.plugins.kafka
import spakky.plugins.sqlalchemy
import spakky.saga
import spakky.tracing
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins(
        include={
            spakky.data.PLUGIN_NAME,
            spakky.event.PLUGIN_NAME,
            spakky.saga.PLUGIN_NAME,
            spakky.tracing.PLUGIN_NAME,
            spakky.plugins.kafka.PLUGIN_NAME,
            spakky.plugins.sqlalchemy.PLUGIN_NAME,
        }
    )
    .scan(apps)
    .start()
)
```

`spakky-saga`를 로드한 애플리케이션만 Fault를 발행하고 원인 헤더를 싣습니다. 문서, 용량, 저장소 서비스 세 곳 모두에 로드합니다.

### 이벤트

```python
from uuid import UUID

from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractIntegrationEvent


@immutable
class DocumentSubmitted(AbstractIntegrationEvent):
    document_id: UUID
    owner_id: UUID
    size_bytes: int


@immutable
class QuotaReserved(AbstractIntegrationEvent):
    reservation_id: UUID
    document_id: UUID
```

되돌리는 핸들러는 `fault.event`에서 값을 읽습니다. 예약을 해제하려면 `reservation_id`가 필요하므로 `QuotaReserved`에 그 필드를 둡니다.

### 앞으로 가는 핸들러

용량 서비스의 핸들러는 `DocumentSubmitted`를 받아 `ReserveQuotaUseCase`를 부릅니다. 유스케이스는 예약을 저장하고 `IAsyncEventPublisher.publish()`로 `QuotaReserved`를 냅니다.

```python
from abc import ABC, abstractmethod
from typing import override
from uuid import UUID, uuid4

from spakky.core.stereotype.usecase import UseCase
from spakky.data.aspects.transactional import transactional
from spakky.domain.application.command import AbstractCommand, IAsyncCommandUseCase
from spakky.event.event_publisher import IAsyncEventPublisher
from spakky.event.stereotype.event_handler import EventHandler, on_event


@immutable
class ReserveQuotaCommand(AbstractCommand):
    document_id: UUID
    owner_id: UUID
    size_bytes: int


class IQuotaLedger(ABC):
    @abstractmethod
    async def reserve(
        self, reservation_id: UUID, owner_id: UUID, size_bytes: int
    ) -> None: ...

    @abstractmethod
    async def release(self, reservation_id: UUID) -> None: ...


@UseCase()
class ReserveQuotaUseCase(IAsyncCommandUseCase[ReserveQuotaCommand, UUID]):
    def __init__(self, ledger: IQuotaLedger, publisher: IAsyncEventPublisher) -> None:
        self._ledger = ledger
        self._publisher = publisher

    @transactional
    @override
    async def run(self, command: ReserveQuotaCommand) -> UUID:
        reservation_id = uuid4()
        await self._ledger.reserve(reservation_id, command.owner_id, command.size_bytes)
        await self._publisher.publish(
            QuotaReserved(
                reservation_id=reservation_id, document_id=command.document_id
            )
        )
        return reservation_id


@EventHandler(subscriber="quota")
class QuotaHandler:
    def __init__(self, reserve: ReserveQuotaUseCase) -> None:
        self._reserve = reserve

    @on_event(DocumentSubmitted)
    async def reserve(self, event: DocumentSubmitted) -> None:
        await self._reserve.run(
            ReserveQuotaCommand(
                document_id=event.document_id,
                owner_id=event.owner_id,
                size_bytes=event.size_bytes,
            )
        )
```

`QuotaHandler.reserve`가 도는 동안 나간 `QuotaReserved`에는 `x-spakky-saga-causes` 헤더가 붙고, 그 안에 `DocumentSubmitted`의 이름과 본문이 들어갑니다. 유스케이스 코드에는 이 헤더를 다루는 줄이 없습니다.

저장소 서비스의 핸들러도 같은 모양입니다.

```python
@EventHandler(subscriber="storage")
class StorageHandler:
    def __init__(self, promote: PromoteUploadUseCase) -> None:
        self._promote = promote

    @on_event(QuotaReserved)
    async def promote(self, event: QuotaReserved) -> None:
        await self._promote.run(PromoteUploadCommand(document_id=event.document_id))
```

### 되돌리는 핸들러

되돌리는 일은 자기 커맨드를 받는 유스케이스로 씁니다. `ReleaseQuotaUseCase`는 사가를 모르고, 관리자 화면에서 예약을 수동으로 해제할 때도 같은 유스케이스를 부릅니다.

```python
@immutable
class ReleaseQuotaCommand(AbstractCommand):
    reservation_id: UUID


@UseCase()
class ReleaseQuotaUseCase(IAsyncCommandUseCase[ReleaseQuotaCommand, None]):
    def __init__(self, ledger: IQuotaLedger) -> None:
        self._ledger = ledger

    @transactional
    @override
    async def run(self, command: ReleaseQuotaCommand) -> None:
        await self._ledger.release(command.reservation_id)
```

`QuotaHandler`에 `@on_fault(QuotaReserved)` 메서드를 더합니다. `@on_event` 메서드와 같은 클래스에 있으므로 구독자 `quota`와 그 재시도 정책을 함께 씁니다.

```python
from spakky.event.idempotency import idempotent
from spakky.saga import Fault, on_fault


@EventHandler(subscriber="quota")
class QuotaHandler:
    def __init__(
        self, reserve: ReserveQuotaUseCase, release: ReleaseQuotaUseCase
    ) -> None:
        self._reserve = reserve
        self._release = release

    @on_event(DocumentSubmitted)
    async def reserve(self, event: DocumentSubmitted) -> None:
        await self._reserve.run(
            ReserveQuotaCommand(
                document_id=event.document_id,
                owner_id=event.owner_id,
                size_bytes=event.size_bytes,
            )
        )

    @on_fault(QuotaReserved)
    @transactional
    @idempotent
    async def release(self, fault: Fault[QuotaReserved]) -> None:
        await self._release.run(
            ReleaseQuotaCommand(reservation_id=fault.event.reservation_id)
        )
```

문서 서비스에는 `@on_fault(DocumentSubmitted)` 핸들러를 둡니다.

```python
@EventHandler(subscriber="documents")
class DocumentHandler:
    def __init__(self, reject: RejectDocumentUseCase) -> None:
        self._reject = reject

    @on_fault(DocumentSubmitted)
    @transactional
    @idempotent
    async def reject(self, fault: Fault[DocumentSubmitted]) -> None:
        await self._reject.run(
            RejectDocumentCommand(
                document_id=fault.event.document_id, reason=fault.error
            )
        )
```

같은 Fault가 두 번 전달될 수 있으므로 `@idempotent`를 붙입니다. `@idempotent`는 `@transactional`과 함께 쓰고, 처리 기록 저장소(`spakky-sqlalchemy[event]`의 `spakky_event_inbox` 테이블)가 필요합니다. 자세한 규칙은 [이벤트 시스템](events.md#idempotent-consumption)의 멱등 소비 절에 있습니다.

### Fault에서 읽을 수 있는 값

저장소 구독자가 `QuotaReserved`를 5번 시도하고 포기했을 때 `DocumentHandler.reject`가 받는 `fault`의 값입니다.

| 필드 | 값 |
|------|----|
| `fault.event` | 문서 서비스가 낸 `DocumentSubmitted` |
| `fault.subscriber` | `"storage"` |
| `fault.attempts` | `5` |
| `fault.failed_at` | 저장소 구독자의 마지막 시도가 끝난 시각 |
| `fault.failures` | `HandlerFailure(handler="StorageHandler.promote", exception_type="BlobStoreUnavailableError", exception_message="bucket is read-only", retryable=True)` 하나 |
| `fault.error` | `"StorageHandler.promote: BlobStoreUnavailableError: bucket is read-only"` |

`subscriber`, `attempts`, `failed_at`, `failures`는 위로 올라가도 처음 포기한 구독자의 값 그대로입니다.

### 브로커 없이 확인하기

`spakky-event`의 메모리 구현체는 Kafka·RabbitMQ와 같은 전달 계약을 따르므로, 테스트에서 Fault가 올라가는 순서를 확인할 수 있습니다.

```python
from spakky.event.event_publisher import IAsyncEventPublisher
from spakky.event.memory.broker import InMemoryEventBroker
from spakky.event.memory.main import initialize as initialize_memory_broker

app = SpakkyApplication(ApplicationContext()).load_plugins(include={...})
initialize_memory_broker(app)
app.add(QuotaHandler).add(StorageHandler).add(DocumentHandler)
app.start()

broker = app.container.get(InMemoryEventBroker)
await app.container.get(IAsyncEventPublisher).publish(
    DocumentSubmitted(document_id=document_id, owner_id=owner_id, size_bytes=4096)
)
await broker.drain_async()

assert [message.event_name for message in broker.published] == [
    "DocumentSubmitted",
    "QuotaReserved",
    "QuotaReserved.fault",
    "DocumentSubmitted.fault",
]
assert len(broker.dead_letters("QuotaReserved", "storage")) == 1
```

`include`에는 `spakky.saga.PLUGIN_NAME`을 넣습니다. 시도 횟수는 `SPAKKY_EVENT_MEMORY__RETRY__MAX_ATTEMPTS`로 정합니다.

### 지켜야 하는 조건

- **Fault는 `@on_fault` 핸들러가 있는 곳까지만 올라갑니다.** 용량 서비스에 `@on_fault(QuotaReserved)` 핸들러가 없으면 `Fault[QuotaReserved]`의 처리가 끝났다는 신호가 없어서 `Fault[DocumentSubmitted]`가 나가지 않고, 문서는 `SUBMITTED`로 남습니다. 되돌릴 일이 없는 단계에도 위쪽에 되돌릴 일이 있으면 `@on_fault` 핸들러를 둡니다.
- **Fault 핸들러가 내는 이벤트는 새 흐름입니다.** `ReleaseQuotaUseCase`가 `QuotaReleased`를 내더라도 그 이벤트에는 원인 헤더가 붙지 않습니다. `QuotaReleased`의 구독자가 포기하면 `Fault[QuotaReleased]`만 나가고 `DocumentSubmitted`까지 올라가지 않습니다.

---

## 다음 단계

- [사가 심화](saga-advanced.md) — 원인 사슬, Fault 핸들러의 멱등성, Outbox와 함께 쓰기, 한계
- [이벤트 시스템](events.md) — 구독자, 재시도, dead letter, 멱등 소비
- [Transactional Outbox](outbox.md) — 통합 이벤트를 트랜잭션과 함께 저장하기
- [spakky-saga API Reference](../api/core/spakky-saga.md) — 클래스와 함수 시그니처
