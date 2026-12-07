# spakky-saga

> [Spakky Framework](https://github.com/E5presso/spakky-framework)의 코리오그래피 사가 패키지입니다.
> 구독자가 이벤트 처리를 포기하면 `Fault[이벤트]`를 발행하고, 그 이벤트를 낸 쪽이 `@on_fault` 핸들러로 받아 자기 일을 되돌립니다.

## 설치

```bash
pip install spakky-saga
```

`spakky-saga`는 `spakky`, `spakky-domain`, `spakky-event`에 의존합니다. 이벤트를 실제로 전달하는 패키지는 따로 설치합니다.

| 이벤트 | 전달하는 패키지 |
|--------|-----------------|
| 통합 이벤트(`AbstractIntegrationEvent`)와 그 Fault | `spakky-kafka`, `spakky-rabbitmq`, 또는 `spakky-event`의 메모리 구현체 |
| 도메인 이벤트(`AbstractDomainEvent`)와 그 Fault | `spakky-mediator` |

## 하는 일

문서 등록을 예로 듭니다. 문서 서비스의 제출 유스케이스가 `DocumentSubmitted`를 내면 용량 서비스가 용량을 예약하고 `QuotaReserved`를 냅니다. 저장소 서비스가 `QuotaReserved`를 받아 임시 업로드를 영구 저장소로 옮깁니다.

저장소 서비스가 업로드를 5번 시도하고도 옮기지 못하면, `spakky-saga`가 없는 애플리케이션에서는 `QuotaReserved` 메시지가 저장소 구독자의 dead letter로 가고 끝납니다. 예약된 용량과 제출된 문서는 그대로 남습니다.

`spakky-saga`를 로드하면 같은 순간에 `Fault[QuotaReserved]`가 발행됩니다. 용량 서비스의 `@on_fault(QuotaReserved)` 핸들러가 예약을 해제하고, 그 처리가 끝나면 `Fault[DocumentSubmitted]`가 이어서 발행되어 문서 서비스의 `@on_fault(DocumentSubmitted)` 핸들러가 문서를 반려합니다.

- 개발자가 쓰는 이름은 `Fault`와 `on_fault` 둘입니다.
- 되돌리는 일은 자기 커맨드를 받는 평범한 유스케이스입니다. 유스케이스와 도메인 모델에 사가용 코드를 넣지 않습니다.
- `@on_fault` 메서드는 `@on_event` 메서드와 같은 `@EventHandler` 클래스에 두고, 구독자 이름과 재시도 정책을 그대로 씁니다.

## 사용법

### 1. 플러그인 로드

```python
import apps
import spakky.data
import spakky.event
import spakky.plugins.kafka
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
        }
    )
    .scan(apps)
    .start()
)
```

### 2. 이벤트와 유스케이스

`DocumentSubmitted`는 문서 서비스가 내고 용량 서비스가 받는 통합 이벤트이고, `QuotaReserved`는 용량 서비스가 내고 저장소 서비스가 받는 통합 이벤트입니다.

```python
from abc import ABC, abstractmethod
from typing import override
from uuid import UUID, uuid4

from spakky.core.common.mutability import immutable
from spakky.core.stereotype.usecase import UseCase
from spakky.data.aspects.transactional import transactional
from spakky.domain.application.command import AbstractCommand, IAsyncCommandUseCase
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.event.event_publisher import IAsyncEventPublisher


@immutable
class DocumentSubmitted(AbstractIntegrationEvent):
    document_id: UUID
    owner_id: UUID
    size_bytes: int


@immutable
class QuotaReserved(AbstractIntegrationEvent):
    reservation_id: UUID
    document_id: UUID


@immutable
class ReserveQuotaCommand(AbstractCommand):
    document_id: UUID
    owner_id: UUID
    size_bytes: int


@immutable
class ReleaseQuotaCommand(AbstractCommand):
    reservation_id: UUID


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


@UseCase()
class ReleaseQuotaUseCase(IAsyncCommandUseCase[ReleaseQuotaCommand, None]):
    def __init__(self, ledger: IQuotaLedger) -> None:
        self._ledger = ledger

    @transactional
    @override
    async def run(self, command: ReleaseQuotaCommand) -> None:
        await self._ledger.release(command.reservation_id)
```

`RejectDocumentUseCase`(`RejectDocumentCommand`를 받아 문서를 `REJECTED`로 바꿉니다)와 `PromoteUploadUseCase`(`PromoteUploadCommand`를 받아 임시 업로드를 영구 저장소로 옮깁니다)도 같은 모양의 `IAsyncCommandUseCase` 구현체입니다.

### 3. 핸들러

```python
from spakky.data.aspects.transactional import transactional
from spakky.event.idempotency import idempotent
from spakky.event.stereotype.event_handler import EventHandler, on_event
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


@EventHandler(subscriber="storage")
class StorageHandler:
    def __init__(self, promote: PromoteUploadUseCase) -> None:
        self._promote = promote

    @on_event(QuotaReserved)
    async def promote(self, event: QuotaReserved) -> None:
        await self._promote.run(PromoteUploadCommand(document_id=event.document_id))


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

`StorageHandler.promote`가 끝내 실패하면 다음 순서로 진행됩니다.

1. 저장소 구독자가 `QuotaReserved`를 포기하고, `Fault[QuotaReserved]`가 `QuotaReserved.fault`라는 이름으로 브로커에 나갑니다.
2. `QuotaHandler.release`가 `fault.event.reservation_id`로 예약을 해제합니다.
3. `QuotaHandler.release`가 끝나면 `Fault[DocumentSubmitted]`가 `DocumentSubmitted.fault`라는 이름으로 브로커에 나갑니다.
4. `DocumentHandler.reject`가 문서를 반려합니다. `fault.error`에는 `StorageHandler.promote: BlobStoreUnavailableError: bucket is read-only` 같은 한 줄이 들어 있습니다.

## `Fault`에 들어 있는 것

`Fault[QuotaReserved]`는 `QuotaReserved`를 받은 구독자가 그 이벤트를 포기했다는 뜻의 이벤트입니다.

| 필드 | 타입 | 내용 |
|------|------|------|
| `event` | `QuotaReserved` | 구독자가 포기한 원래 이벤트 |
| `subscriber` | `str \| None` | 포기한 구독자 이름. 이름 없는 구독자는 `None` |
| `failures` | `tuple[HandlerFailure, ...]` | 성공하지 못한 핸들러마다 `handler`, `exception_type`, `exception_message`, `retryable` |
| `error` | `str` | `failures`를 `핸들러: 예외 종류: 메시지` 형식으로 이어 붙인 한 줄 |
| `attempts` | `int` | 포기하기까지 시도한 횟수 |
| `failed_at` | `datetime` | 마지막 시도가 끝난 시각 |
| `event_id` | `UUID` | 원래 이벤트의 `event_id`와 구독자 이름에서 만든 UUIDv5 |

- `Fault.of_type(QuotaReserved)`는 `QuotaReserved`용 Fault 클래스를 처음 한 번 만들고, 그 뒤로는 같은 클래스를 돌려줍니다. `@on_fault(QuotaReserved)`는 이 클래스로 `EventRoute`를 붙이므로, Kafka·RabbitMQ·메모리 소비자와 mediator가 Fault 핸들러를 다른 이벤트 핸들러와 똑같이 등록합니다.
- 통합 이벤트의 Fault는 `IntegrationFault`이고 통합 이벤트입니다. 원래 이벤트 이름에 `.fault`(`FAULT_EVENT_NAME_SUFFIX`)를 붙인 이름으로 브로커에 나가고, `partition_key`는 원래 이벤트의 값을 씁니다.
- 도메인 이벤트의 Fault는 `DomainFault`이고 도메인 이벤트입니다. 프로세스 안에서 `IEventDispatcher`(async는 `IAsyncEventDispatcher`)로 전달됩니다.
- 도메인 이벤트도 통합 이벤트도 아닌 타입, 또는 Fault 클래스를 `Fault.of_type()`이나 `@on_fault`에 주면 `UnsupportedFaultEventTypeError`가 납니다.

## Fault가 나가는 때

구독자의 핸들러를 모두 돌린 뒤 전달 시도가 `DeliveryDeadLettered`로 끝나면 Fault가 나갑니다.

- 재시도 횟수(`RetryPolicy.max_attempts`)를 다 쓴 경우
- 핸들러가 `AbstractNonRetryableEventError`를 상속한 예외를 낸 경우
- mediator가 전달한 도메인 이벤트의 핸들러가 한 번 실패한 경우. mediator는 재시도하지 않습니다.

재시도(`DeliveryRetry`)나 대기(`DeliveryDeferred`)로 끝난 시도에는 Fault가 나가지 않습니다.

Fault를 브로커로 보내는 데 실패하면 예외가 `deliver()` 밖으로 나가고, 소비자는 그 메시지를 확인(ack, offset commit)하지 않습니다. 메시지가 다시 전달되고 Fault도 다시 나갑니다. 두 번 나간 Fault는 `event_id`가 같으므로 `@idempotent`를 붙인 핸들러는 한 번만 실행됩니다.

도메인 이벤트의 Fault를 전달할 dispatcher가 없으면(`spakky-mediator`를 로드하지 않은 경우) `FaultDispatcherUnavailableError`가 납니다.

## Fault는 원인 사슬을 따라 올라간다

핸들러가 `DocumentSubmitted`를 처리하다가 `QuotaReserved`를 내면 `DocumentSubmitted`는 `QuotaReserved`의 원인입니다. `spakky-saga`는 이 원인 사슬을 이벤트와 함께 들고 다닙니다.

- 통합 이벤트에는 `x-spakky-saga-causes` 헤더(`CAUSES_HEADER`)로 싣습니다. 값은 원인 이벤트의 이름과 JSON 본문의 목록이고, 가까운 원인이 앞에 옵니다.
- 프로세스 안에서는 `ContextVar`로 들고 있습니다.
- 가까운 원인부터 16개(`MAX_CAUSES`)까지만 싣습니다.

`Fault[QuotaReserved]`를 받은 구독자가 처리를 마치면(`DeliveryCompleted`), `spakky-saga`가 `QuotaReserved`의 원인이던 `DocumentSubmitted`의 Fault를 이어서 발행합니다. 원인이 더 없으면 거기서 끝납니다. 위로 올라간 Fault의 `subscriber`, `failures`, `attempts`, `failed_at`은 처음 포기한 구독자의 값 그대로입니다.

지켜야 하는 조건이 둘 있습니다.

- **Fault는 `@on_fault` 핸들러가 있는 곳까지만 올라갑니다.** `Fault[QuotaReserved]`를 받는 핸들러가 없으면 처리가 끝났다는 신호도 없어서 `Fault[DocumentSubmitted]`가 나가지 않습니다. 용량 서비스에 되돌릴 일이 없더라도 문서 서비스에 되돌릴 일이 있으면 `@on_fault(QuotaReserved)` 핸들러를 둡니다.
- **Fault 핸들러가 내는 이벤트는 새 흐름입니다.** `ReleaseQuotaUseCase`가 `QuotaReleased` 같은 이벤트를 내더라도 그 이벤트는 원인 사슬을 이어받지 않습니다. `QuotaReleased`의 구독자가 포기해도 `Fault[QuotaReleased]`에서 끝나고 `DocumentSubmitted`까지 올라가지 않습니다.

원인 이벤트를 다시 객체로 만들 때는 `@EventHandler` 클래스의 `@on_event`가 받는 이벤트 타입 목록(`KnownEvents`)을 씁니다. `Fault[QuotaReserved]`를 처리한 애플리케이션에 `@on_event(DocumentSubmitted)` 핸들러가 없으면 `Cannot pass a fault on to DocumentSubmitted` 경고 로그가 남고 거기서 멈춥니다.

## `spakky-outbox`와 함께 쓸 때

- 유스케이스가 내는 통합 이벤트는 outbox 테이블에 들어가고, `x-spakky-saga-causes` 헤더도 함께 저장됩니다. relay가 나중에 보낼 때 그 헤더가 그대로 나갑니다.
- Fault는 outbox를 거치지 않고 `DirectEventBus`(async는 `AsyncDirectEventBus`)로 바로 브로커에 나갑니다. Fault는 메시지를 소비하는 중에 나가는데, 그 시점에는 핸들러의 트랜잭션이 이미 롤백됐고 outbox 레코드를 함께 커밋할 트랜잭션이 없기 때문입니다.

## 한계

- 일이 커밋된 뒤부터 되돌려지기 전까지 다른 요청이 그 값을 봅니다. 예약이 해제되기 전의 용량이 조회에 잡힙니다. 막아야 하는 자리에서는 도메인에 `PENDING` 같은 상태를 둡니다.
- 한 Fault를 받는 구독자가 여럿이면 그들 사이의 순서는 없습니다. 같은 Fault를 두 구독자가 처리하면 원인의 Fault도 두 번 나가고, 두 Fault의 `event_id`는 같습니다.
- 한 이벤트를 구독자 둘이 각각 포기하면 Fault도 둘이 나갑니다. `QuotaReserved`를 `storage`와 `audit`이 모두 포기하면 `event_id`가 다른 `Fault[QuotaReserved]` 두 개가 나가고 `release`가 두 번 실행됩니다. `@idempotent`는 `event_id`가 달라서 걸러 주지 않으므로, 되돌리는 유스케이스는 `reservation_id` 같은 업무 키로 이미 되돌렸는지 확인합니다.
- `@on_fault` 핸들러까지 실패하면 그 Fault는 dead letter로 남습니다. Fault의 Fault는 없습니다.
- dead letter를 다시 넣어(redrive) 성공시켜도 이미 나간 Fault와 그 되돌리기는 취소되지 않습니다. 다시 넣은 것이 또 실패해 dead letter가 되면 같은 `event_id`의 Fault가 한 번 더 나갑니다.
- `@on_event`가 받는 이벤트는 JSON으로 쓸 수 있어야 합니다. 원인이 헤더에 JSON으로 실리기 때문입니다. 필드 타입이 `threading.Lock`처럼 pydantic이 스키마를 만들 수 없는 타입이면 애플리케이션이 시작할 때 `UnserializableCauseEventError`가 납니다. 필드 타입이 `Any`이고 값만 JSON으로 쓸 수 없는 경우는 시작할 때 알 수 없습니다. 그 이벤트의 핸들러는 그대로 실행되고, 경고 로그가 남으며, 그 핸들러가 내는 이벤트에는 원인이 실리지 않아 Fault가 거기서 멈춥니다.
- 원인 헤더에는 원인 이벤트의 본문이 들어가므로 흐름이 길수록 메시지가 커집니다. 브로커의 메시지 크기 한도(Kafka 기본 1MB) 안에서 씁니다.
- sync 소비자가 낸 도메인 이벤트의 Fault는 sync `@on_fault` 핸들러에만, async 소비자가 낸 것은 async 핸들러에만 전달됩니다.
- 역직렬화할 수 없는 메시지는 이벤트 객체가 없어서 Fault 없이 dead letter로만 남습니다.
- `@idempotent`는 통합 이벤트 소비자(Kafka, RabbitMQ, 메모리 구현체)가 부른 핸들러에서만 동작합니다. mediator가 부르는 도메인 이벤트의 Fault 핸들러에 붙이면 `EventDeliveryContextUnavailableError`가 납니다. 그 핸들러가 부르는 유스케이스는 같은 커맨드를 두 번 받아도 결과가 같게 만듭니다. 예: 이미 `REJECTED`인 문서를 반려하는 커맨드는 아무것도 바꾸지 않습니다.

## API

| 이름 | import 경로 | 설명 |
|------|-------------|------|
| `Fault` | `spakky.saga` (`spakky.saga.fault`) | 구독자가 이벤트를 포기했다는 이벤트. `Fault.of_type(E)`가 `E`용 클래스를 돌려줍니다 |
| `IntegrationFault`, `DomainFault` | `spakky.saga` (`spakky.saga.fault`) | 통합 이벤트, 도메인 이벤트의 Fault 기반 클래스 |
| `FaultTypes` | `spakky.saga` (`spakky.saga.fault`) | 이벤트 타입마다 Fault 클래스 하나를 만들어 기억합니다 |
| `FAULT_EVENT_NAME_SUFFIX` | `spakky.saga` (`spakky.saga.fault`) | `".fault"` |
| `on_fault` | `spakky.saga` (`spakky.saga.routing`) | `on_fault(event_type, *, name=None)`. `@EventHandler` 클래스의 메서드를 Fault 핸들러로 표시합니다 |
| `FaultHandlerMethod` | `spakky.saga` (`spakky.saga.routing`) | `@on_fault`가 받는 메서드의 타입 |
| `Causation`, `Cause` | `spakky.saga` (`spakky.saga.causation`) | 지금 실행 중인 코드의 원인 사슬과 그 항목 |
| `CausationContextCarrier` | `spakky.saga` (`spakky.saga.causation`) | `IEventContextCarrier` 구현체. 발행할 때 원인 헤더를 싣고 핸들러가 도는 동안 원인을 잡습니다 |
| `CAUSES_HEADER`, `MAX_CAUSES` | `spakky.saga` (`spakky.saga.causation`) | `"x-spakky-saga-causes"`, `16` |
| `FaultDeliveryListener`, `AsyncFaultDeliveryListener` | `spakky.saga` (`spakky.saga.listener`) | `IDeliveryListener`, `IAsyncDeliveryListener` 구현체. Fault를 발행합니다 |
| `KnownEvents`, `KnownEventPostProcessor` | `spakky.saga` (`spakky.saga.known_events`) | `@on_event`가 받는 이벤트 타입 목록과 그것을 모으는 post-processor |
| `AbstractSpakkySagaError` | `spakky.saga` (`spakky.saga.error`) | `spakky-saga` 오류의 기반 클래스 |
| `UnsupportedFaultEventTypeError` | `spakky.saga` (`spakky.saga.error`) | Fault를 만들 수 없는 타입을 받았습니다 |
| `FaultDispatcherUnavailableError` | `spakky.saga` (`spakky.saga.error`) | 도메인 이벤트의 Fault를 전달할 dispatcher가 없습니다 |
| `UnserializableCauseEventError` | `spakky.saga` (`spakky.saga.error`) | `@on_event`가 받는 이벤트를 JSON으로 쓸 수 없습니다 |
| `PLUGIN_NAME` | `spakky.saga` | `load_plugins(include=...)`에 넣는 플러그인 이름 |

`spakky.saga.main.initialize`는 `KnownEvents`, `KnownEventPostProcessor`, `CausationContextCarrier`, `FaultDeliveryListener`, `AsyncFaultDeliveryListener`를 Pod로 등록합니다. `spakky-event`의 `EventDeliveryInstruments`가 `CausationContextCarrier`와 두 listener를 선택 주입으로 받아 소비자와 mediator에 넘깁니다. `DirectEventBus`와 `OutboxEventBus`는 `IEventContextCarrier`를 직접 선택 주입으로 받습니다.

## 13.x 오케스트레이터에서 옮기기

13.x의 오케스트레이터 API는 모두 삭제됐고, 같은 일을 하는 대체 API는 없습니다. 삭제된 이름은 `AbstractSaga`, `@Saga`, `saga_step`, `SagaFlow`와 `>>`·`&`·`|` 연산자, `saga_flow`, `step`, `parallel`, `Transaction`, `ErrorStrategy`(`Compensate`, `Skip`, `Retry`), `SagaResult`, `SagaStatus`, `StepStatus`, `AbstractSagaData`, `SAGA_AUTH_BOUNDARY`, `SagaAuthExecutionContext`, 오케스트레이터 오류 클래스 5개, `spakky.saga.eventflow` 모듈과 `spakky-eventflow` 명령입니다.

흐름을 이벤트 핸들러로 다시 씁니다.

| 13.x | 지금 |
|------|------|
| `@saga_step` 메서드가 유스케이스를 부릅니다 | 앞 단계의 이벤트를 받는 `@on_event` 핸들러가 유스케이스를 부릅니다 |
| `action >> compensate`로 보상을 잇습니다 | 그 단계가 낸 이벤트의 `@on_fault` 핸들러가 되돌리는 유스케이스를 부릅니다 |
| `AbstractSagaData`가 단계 사이에 값을 나릅니다 | 이벤트 필드가 다음 단계에 필요한 값을 나릅니다 |
| `SagaResult.status`로 결과를 봅니다 | 흐름을 시작한 Aggregate의 상태(`REGISTERED`, `REJECTED`)로 결과를 봅니다 |
| `Retry(max_attempts=...)` | `@EventHandler(retry=RetryPolicy(max_attempts=...))` |
| `AbstractSagaData.auth_context_snapshot` | `spakky-event`가 통합 이벤트 헤더로 전파하는 `AuthContextSnapshot` |

결정의 배경은 [ADR-0027](../../docs/adr/0027-choreography-saga-with-event-faults.md)에 있습니다.

## 흐름 보기

핸들러가 여러 클래스에 흩어져 있으므로 흐름은 도구로 봅니다. [개발 도구 가이드](../../docs/guides/developer-tools.md)의 `spakky-analyzer events`와 VS Code 확장이 이벤트 흐름, 이벤트 순환, 실패했을 때 되돌려지는 순서를 보여 줍니다.

## 라이선스

MIT License
