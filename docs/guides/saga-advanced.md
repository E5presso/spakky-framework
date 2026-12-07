# 사가 심화

> `spakky-saga`의 원인 사슬, Fault 핸들러의 멱등성, Outbox와 함께 쓰는 방법, 도메인 이벤트의 Fault, 운영에서 만나는 한계를 다룹니다.

이 문서는 [코리오그래피 사가](saga.md)를 읽은 뒤 보는 심화 가이드입니다. 예제는 기본 문서의 문서 등록 흐름(`DocumentSubmitted` → 용량 예약 → `QuotaReserved` → 업로드 확정)을 그대로 씁니다.

## 원인 사슬

### 헤더에 실리는 값

`QuotaHandler.reserve`가 `DocumentSubmitted`를 처리하다가 `QuotaReserved`를 내면, `QuotaReserved` 메시지에 `x-spakky-saga-causes` 헤더가 붙습니다. 값은 `Cause`의 JSON 배열이고, 가까운 원인이 앞에 옵니다.

```json
[
  {
    "event_name": "DocumentSubmitted",
    "payload": "{\"event_id\":\"a908a83c-47fb-43d4-bb79-b4b3e5c2bad9\",\"timestamp\":\"2026-03-02T09:30:00Z\",\"document_id\":\"d29d7501-c44f-4bdc-9582-a9e050b7392d\",\"owner_id\":\"5f0c1c1e-52c6-4f0b-9d0e-6a1c3b7f2a10\",\"size_bytes\":4096}"
  }
]
```

- `event_name`은 원인 이벤트가 발행된 이름이고, `payload`는 그 이벤트를 JSON으로 직렬화한 문자열입니다.
- 저장소 서비스가 `QuotaReserved`를 처리하다가 `UploadPromoted`를 내면, 그 헤더에는 `QuotaReserved`, `DocumentSubmitted` 순서로 두 항목이 들어갑니다.
- 가까운 원인부터 16개(`spakky.saga.MAX_CAUSES`)까지만 싣습니다. 17번째부터는 버려지므로, 단계가 17개를 넘는 흐름에서는 Fault가 처음 이벤트까지 올라가지 못합니다.
- 핸들러 밖에서 낸 이벤트(예: HTTP 요청을 받은 유스케이스가 낸 `DocumentSubmitted`)에는 헤더가 붙지 않습니다.

### 프로세스 안에서

도메인 이벤트는 헤더가 없습니다. 통합 이벤트 핸들러가 부른 유스케이스가 도메인 이벤트를 내면, `spakky-saga`는 `ContextVar`에 든 원인 사슬을 그 도메인 이벤트의 원인으로 씁니다. `QuotaHandler.reserve`가 부른 유스케이스의 Aggregate가 도메인 이벤트 `QuotaLedgerUpdated`를 내면 그 원인은 `DocumentSubmitted`입니다.

### Fault가 올라가는 순서

1. 저장소 구독자가 `QuotaReserved`를 포기합니다. `Fault[QuotaReserved]`가 나가고, `QuotaReserved`가 들고 있던 원인 헤더(`DocumentSubmitted`)가 그 Fault 메시지에 그대로 실립니다.
2. 용량 서비스의 `@on_fault(QuotaReserved)` 핸들러가 모두 성공합니다(`DeliveryCompleted`).
3. `spakky-saga`가 헤더의 첫 항목 `DocumentSubmitted`를 이벤트 객체로 되돌리고 `Fault[DocumentSubmitted]`를 발행합니다. 이 Fault에는 나머지 원인(여기서는 없음)이 실립니다.
4. 원인이 남아 있으면 `Fault[DocumentSubmitted]`의 처리가 끝난 뒤 같은 일이 반복됩니다.

### 올라가다 멈추는 경우

| 상황 | 일어나는 일 |
|------|-------------|
| `Fault[QuotaReserved]`를 받는 `@on_fault` 핸들러가 없습니다 | 처리가 끝났다는 신호가 없어서 `Fault[DocumentSubmitted]`가 나가지 않습니다 |
| `@on_fault(QuotaReserved)` 핸들러가 재시도를 다 쓰고 실패했습니다 | `Fault[QuotaReserved]` 메시지가 그 구독자의 dead letter로 남습니다. Fault의 Fault는 없습니다 |
| `Fault[QuotaReserved]`를 처리한 애플리케이션에 `@on_event(DocumentSubmitted)` 핸들러가 없습니다 | `Cannot pass a fault on to DocumentSubmitted: no handler of this application receives that event` 경고 로그가 남고 멈춥니다 |
| `DocumentSubmitted` 클래스의 필드가 바뀌어 헤더의 `payload`를 읽을 수 없습니다 | `Cannot pass a fault on to DocumentSubmitted` 경고 로그가 남고 멈춥니다 |
| `x-spakky-saga-causes` 헤더 자체를 읽을 수 없습니다 | `Ignoring unreadable x-spakky-saga-causes header` 경고 로그가 남습니다. 이벤트는 정상 전달되고, 그 이벤트의 Fault는 이 서비스에서 멈춥니다 |

원인 이벤트를 객체로 되돌릴 때 쓰는 클래스 목록은 `KnownEvents`입니다. `KnownEventPostProcessor`가 `@EventHandler` 클래스의 `@on_event` 이벤트 타입을 모아 둡니다. `Fault[QuotaReserved]`는 `QuotaReserved`를 낸 서비스가 받고, 그 서비스는 `DocumentSubmitted`를 받아서 `QuotaReserved`를 냈으므로 `DocumentSubmitted`는 이 목록에 있습니다.

### Fault 핸들러가 내는 이벤트

`@on_fault` 핸들러가 도는 동안 나간 이벤트에는 원인 헤더가 붙지 않습니다. `ReleaseQuotaUseCase`가 `QuotaReleased`를 내고 그 구독자가 포기하면 `Fault[QuotaReleased]`가 나가지만, `DocumentSubmitted`로는 올라가지 않습니다. 되돌리기를 다시 되돌리지 않기 위한 규칙입니다.

## Fault 핸들러의 멱등성

### Fault의 `event_id`

| Fault | `event_id` |
|-------|-----------|
| 구독자가 포기해서 처음 나간 Fault | `uuid5(NAMESPACE_OID, "<원래 이벤트의 event_id>:<구독자 이름>")` |
| 위로 올라간 Fault | `uuid5(NAMESPACE_OID, "<원인 이벤트의 event_id>:<아래 Fault의 event_id>")` |

같은 구독자의 같은 포기에서 나온 Fault는 몇 번 발행돼도 `event_id`가 같습니다. Fault가 두 번 나가는 경우는 다음과 같습니다.

- Fault를 브로커로 보낸 뒤 원래 메시지의 확인(ack, offset commit)이 실패해 메시지가 다시 전달된 경우
- `Fault[QuotaReserved]`를 구독자 둘(`quota`, `audit`)이 처리한 경우. 두 구독자의 처리가 각각 끝날 때마다 `Fault[DocumentSubmitted]`가 한 번씩, 모두 두 번 나갑니다.

`@on_fault` 핸들러에 `@transactional`과 `@idempotent`를 함께 붙이면 `(구독자, 핸들러, event_id)`가 기록되어 두 번째 전달에서 본문을 건너뜁니다.

```python
@on_fault(QuotaReserved)
@transactional
@idempotent
async def release(self, fault: Fault[QuotaReserved]) -> None:
    await self._release.run(
        ReleaseQuotaCommand(reservation_id=fault.event.reservation_id)
    )
```

### `@idempotent`가 걸러 주지 않는 경우

- `QuotaReserved`를 구독자 둘(`storage`, `search-index`)이 받고 둘 다 포기하면 `Fault[QuotaReserved]`가 두 개 나가고, 구독자 이름이 달라서 `event_id`도 다릅니다. `QuotaHandler.release`가 두 번 실행됩니다.
- `@idempotent`는 통합 이벤트 소비자(Kafka, RabbitMQ, 메모리 구현체)가 부른 핸들러에서만 동작합니다. mediator가 부르는 도메인 이벤트의 Fault 핸들러에 붙이면 `EventDeliveryContextUnavailableError`가 납니다.

두 경우 모두 되돌리는 유스케이스가 같은 커맨드를 두 번 받아도 결과가 같아야 합니다. `ReleaseQuotaUseCase`는 이미 해제된 예약을 그대로 두고, `RejectDocumentUseCase`는 이미 `REJECTED`인 문서를 그대로 둡니다.

## 여러 구독자와 순서

- Fault는 한 단계씩 올라갑니다. `Fault[DocumentSubmitted]`는 `Fault[QuotaReserved]`의 처리가 끝난 뒤에 나갑니다.
- 한 Fault를 받는 구독자가 여럿이면 그들 사이의 순서는 없습니다. `Fault[QuotaReserved]`를 `quota`와 `audit`이 받으면, `audit`의 처리가 끝난 시점에 `quota`의 예약 해제가 끝났는지는 알 수 없습니다.
- 통합 이벤트의 Fault는 원래 이벤트의 `partition_key`를 씁니다. Kafka에서 `QuotaReserved`의 파티션 키가 `reservation_id`면 `QuotaReserved.fault` topic에서도 같은 키로 파티션이 정해집니다.

## 격리

일이 커밋된 뒤부터 되돌려지기 전까지 다른 요청이 그 값을 봅니다. 저장소 서비스가 재시도하는 동안 용량 조회에는 예약된 용량이 사용 중으로 잡히고, 문서는 `SUBMITTED`로 조회됩니다.

막아야 하는 자리에서는 도메인에 중간 상태를 둡니다. 문서를 `SUBMITTED`(등록 중), `REGISTERED`(업로드 확정까지 끝남), `REJECTED`(되돌려짐)로 나누고, 공개 목록 조회는 `REGISTERED`만 돌려줍니다.

## `spakky-outbox`와 함께 쓸 때

`spakky-outbox`를 로드하면 `OutboxEventBus`가 `@Primary` `IEventBus`가 됩니다. `spakky-saga`는 `IEventBus`를 바꾸지 않으므로 두 패키지를 함께 로드해도 `IEventBus` 후보가 겹치지 않습니다.

| 이벤트 | 나가는 길 |
|--------|-----------|
| 유스케이스가 내는 통합 이벤트(`QuotaReserved`) | `OutboxEventBus`가 outbox 테이블에 저장합니다. `x-spakky-saga-causes` 헤더도 같은 레코드에 저장되고, relay가 보낼 때 그대로 나갑니다 |
| Fault(`QuotaReserved.fault`) | outbox를 거치지 않고 `DirectEventBus`(async는 `AsyncDirectEventBus`)가 바로 브로커에 보냅니다 |

Fault가 outbox를 거치지 않는 이유는 발행 시점에 있습니다. Fault는 소비자가 메시지를 처리하는 중에 나갑니다. 그 시점에는 실패한 핸들러의 트랜잭션이 이미 롤백됐고, outbox 레코드를 함께 커밋할 비즈니스 트랜잭션이 없습니다.

전송 보장은 소비자의 확인 규칙으로 얻습니다. Fault를 브로커로 보내지 못하면 예외가 `deliver()` 밖으로 나가고, 소비자는 원래 메시지를 확인하지 않습니다. 메시지가 다시 전달되면 Fault도 다시 나갑니다.

`@on_fault` 핸들러가 부른 유스케이스가 내는 통합 이벤트(`QuotaReleased`)는 다른 유스케이스의 이벤트와 똑같이 outbox 테이블에 저장됩니다.

## 도메인 이벤트의 Fault와 통합 이벤트의 Fault

`Fault.of_type(E)`가 돌려주는 클래스는 `E`의 종류를 따릅니다.

| | 통합 이벤트의 Fault | 도메인 이벤트의 Fault |
|---|---|---|
| 기반 클래스 | `IntegrationFault` (`AbstractIntegrationEvent`) | `DomainFault` (`AbstractDomainEvent`) |
| 전달 | 브로커. 이름은 `<원래 이벤트 이름>.fault` | 프로세스 안. `IEventDispatcher`, `IAsyncEventDispatcher` |
| 포기 시점 | `RetryPolicy.max_attempts`를 다 썼거나 `AbstractNonRetryableEventError`가 났을 때 | 핸들러가 한 번 실패했을 때. mediator는 재시도하지 않습니다 |
| `fault.subscriber` | 포기한 구독자 이름 | `None` |
| `fault.attempts` | 시도한 횟수 | `1` |
| `@idempotent` | 쓸 수 있습니다 | 쓸 수 없습니다 |

- `FaultDeliveryListener`는 도메인 이벤트의 Fault를 낼 때 컨테이너에서 `IEventDispatcher`(async는 `IAsyncEventDispatcher`)를 찾습니다. 없으면 `FaultDispatcherUnavailableError`가 납니다. 도메인 이벤트에 `@on_fault`를 쓰는 애플리케이션은 `spakky-mediator`를 로드합니다.
- 도메인 이벤트도 통합 이벤트도 아닌 `AbstractEvent` 하위 클래스, 또는 Fault 클래스를 `@on_fault`에 주면 클래스를 import하는 시점에 `UnsupportedFaultEventTypeError`가 납니다.

## sync와 async

- sync 소비자가 낸 도메인 이벤트의 Fault는 `IEventDispatcher`로 나가므로 sync `@on_fault` 핸들러만 받습니다. async 소비자가 낸 것은 `IAsyncEventDispatcher`로 나가므로 async 핸들러만 받습니다.
- 통합 이벤트의 Fault는 브로커를 지나므로 이 제한이 없습니다. 다만 한 구독자가 같은 Fault를 받는 핸들러는 모두 sync이거나 모두 async여야 합니다. 섞으면 `@on_event`와 같이 `MixedSubscriptionModeError`가 납니다.

## 다시 넣기 (redrive)

- `QuotaReserved`의 dead letter를 `IAsyncEventRedriver.redrive(QuotaReserved, subscriber="storage")`로 다시 넣어 성공시켜도, 이미 나간 `Fault[QuotaReserved]`와 그 되돌리기는 취소되지 않습니다. 예약은 해제됐고 문서는 반려된 상태에서 업로드만 확정됩니다. Fault 핸들러가 있는 이벤트의 dead letter를 다시 넣기 전에 되돌려진 상태를 먼저 확인합니다.
- 다시 넣은 `QuotaReserved`가 또 실패해 dead letter가 되면 `Fault[QuotaReserved]`가 한 번 더 나갑니다. Fault의 `event_id`는 원래 이벤트의 `event_id`와 구독자 이름으로 정해지므로 처음 나간 Fault와 같고, `@idempotent`가 붙은 Fault 핸들러는 두 번째 것을 건너뜁니다.
- `@on_fault` 핸들러가 실패해 남은 Fault의 dead letter(`QuotaReserved.fault`, 구독자 `quota`)는 다시 넣을 수 있습니다. `Fault.of_type(QuotaReserved)`를 이벤트 타입으로 줍니다.

```python
from spakky.event.redrive import IAsyncEventRedriver
from spakky.saga import Fault


async def retry_release(redriver: IAsyncEventRedriver) -> None:
    await redriver.redrive(Fault.of_type(QuotaReserved), subscriber="quota")
```

## 메시지 크기

원인 헤더에는 원인 이벤트의 본문이 들어갑니다. 5단계 흐름의 마지막 이벤트는 앞선 이벤트 4개의 본문을 헤더에 싣습니다. Fault 메시지는 여기에 원래 이벤트와 `failures`를 본문으로 더 싣습니다.

브로커의 메시지 크기 한도(Kafka 기본 1MB) 안에서 씁니다. 이벤트에는 식별자와 되돌리는 데 필요한 값만 넣고, 파일 내용 같은 큰 값은 넣지 않습니다.

역직렬화할 수 없는 메시지는 이벤트 객체가 없어서 Fault 없이 dead letter로만 남습니다.

## 흐름을 보는 방법

핸들러가 여러 클래스와 서비스에 흩어져 있으므로 흐름은 도구로 봅니다.

- **정적 분석**: `spakky-analyzer`가 소스를 읽어 이벤트 흐름, 이벤트 순환, 핸들러가 실패했을 때 되돌려지는 순서를 계산합니다. 에디터 확장이 그 결과를 보여 주고, `spakky-analyzer events <폴더>`가 같은 내용을 JSON으로 냅니다. 설치와 화면은 [개발 도구 가이드](developer-tools.md)에 있습니다. 위쪽에 되돌릴 일이 있는데 `@on_fault` 핸들러가 없는 이벤트는 `No @on_fault handler undoes …` 진단으로 알려 줍니다.
- **런타임**: `spakky-opentelemetry`가 이벤트 발행과 처리를 스팬으로 기록합니다. 설정은 [OpenTelemetry 가이드](opentelemetry.md)에 있습니다.

## `spakky-event`의 확장 지점

`spakky-saga`는 `spakky-event`가 `spakky.event.delivery`에 정의한 인터페이스의 구현체를 Pod로 등록합니다. `spakky-event`는 `spakky-saga`를 import하지 않습니다.

| `spakky.event.delivery` | 하는 일 | `spakky-saga`의 구현체 |
|---|---|---|
| `IDeliveryListener`, `IAsyncDeliveryListener` | 전달 시도 하나가 무엇으로 끝났는지(`DeliveryOutcome`) `settled(event, outcome)`으로 받습니다 | `FaultDeliveryListener`, `AsyncFaultDeliveryListener` |
| `IEventContextCarrier` | 발행할 때 `inject(headers)`로 헤더를 더하고, 핸들러가 도는 동안 `scope(event, headers)`로 문맥을 잡습니다 | `CausationContextCarrier` |
| `EventDeliveryInstruments` | 위 구현체와 `IEventTelemetry`를 선택 주입으로 모아 소비자와 mediator에 넘기는 Pod | — |

이벤트 버스(`DirectEventBus`, `AsyncDirectEventBus`, `OutboxEventBus`, `AsyncOutboxEventBus`)는 `EventDeliveryInstruments`를 받지 않고 `IEventContextCarrier`를 생성자의 `carrier` 인자로 직접 선택 주입받아 `inject`를 부릅니다.

`spakky-saga`를 로드하지 않으면 `EventDeliveryInstruments`의 `carrier`, `listener`, `async_listener`가 모두 `None`이고, 포기한 메시지는 dead letter로만 남습니다.

## 에러

```mermaid
graph TD
  Base["AbstractSpakkySagaError"]:::base
  Unsupported["UnsupportedFaultEventTypeError<br/>Fault를 만들 수 없는 타입"]:::error
  Dispatcher["FaultDispatcherUnavailableError<br/>도메인 이벤트의 Fault를 전달할 dispatcher 없음"]:::error
  Unserializable["UnserializableCauseEventError<br/>@on_event가 받는 이벤트를 JSON으로 쓸 수 없음"]:::error

  Base --> Unsupported
  Base --> Dispatcher
  Base --> Unserializable

  classDef base fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
  classDef error fill:#FFEBEE,stroke:#C62828,color:#B71C1C
```

## 더 볼 곳

- [코리오그래피 사가](saga.md): 첫 `@on_fault` 핸들러를 붙이는 기본 흐름입니다.
- [이벤트 시스템](events.md): 구독자, 재시도, dead letter, 다시 넣기, 멱등 소비의 규칙입니다.
- [Transactional Outbox](outbox.md): 통합 이벤트를 트랜잭션과 함께 저장하고 relay로 보내는 방법입니다.
- [ADR-0027](../adr/0027-choreography-saga-with-event-faults.md): 오케스트레이터를 지우고 Fault로 다시 만든 결정입니다.
- [spakky-saga API Reference](../api/core/spakky-saga.md): 클래스와 함수 시그니처입니다.
