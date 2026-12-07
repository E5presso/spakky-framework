# ADR-0027: 사가를 이벤트의 Fault와 `@on_fault` 핸들러로 다시 만들고 오케스트레이터를 지운다

- **상태**: Accepted
- **날짜**: 2026-12-07
- **대체**: [ADR-0007](0007-spakky-saga-plan.md) (spakky-saga 분산 트랜잭션 오케스트레이션)

## 맥락 (Context)

v13까지 `spakky-saga`는 오케스트레이터였습니다. 사가 하나를 쓰려면 `AbstractSaga[SagaDataT]`를 상속하고, `AbstractSagaData`를 만들고, 단계마다 `@saga_step` 메서드를 쓰고, `flow()`에서 `>>`, `&`, `|` 연산자로 단계를 이었습니다. 유스케이스 3개를 차례로 부르는 일에 클래스 2개와 메서드 6개가 들었습니다.

이벤트로 이어지는 흐름(코리오그래피)에는 되돌리는 장치가 없었습니다. 구독자가 이벤트 처리에 끝내 실패하면 메시지는 그 구독자의 dead letter로 갈 뿐이고, 이벤트를 낸 쪽은 그 사실을 알지 못했습니다. 프로세스 안의 도메인 이벤트 핸들러가 실패하면 로그만 남았습니다.

오케스트레이터는 한 서비스가 다른 서비스의 호출 순서와 실패 처리를 모두 아는 구조입니다. 각 bounded context가 자기 일만 알고 이미 일어난 사건에 반응한다는 이벤트 기반 설계와 맞지 않아서, 이 프레임워크에서는 쓰지 않기로 했습니다. 오케스트레이터가 주던 것 가운데 남겨야 하는 것은 "흐름 전체를 한눈에 본다" 하나였고, 이것은 런타임 구조가 아니라 도구로 풉니다(아래 "흐름을 보는 방법").

## 결정 동인 (Decision Drivers)

- 유스케이스는 그대로 둔다. 되돌리는 유스케이스도 자기 커맨드를 받는 평범한 유스케이스다.
- 되돌리는 방법을 도메인 모델에 쓰지 않는다. 단계 선언이나 보상 목록 등록 같은 보일러플레이트를 두지 않는다.
- 성공을 받는 방법(`@on_event`)과 실패를 받는 방법이 같은 모양이어야 한다.
- 실패 이벤트는 브로커를 타고 다른 서비스로 갈 수 있어야 한다.
- 실패 이벤트를 만드는 일과 받는 일은 모두 `spakky-saga`가 가진다. `spakky-event`에는 사가의 개념이 들어가지 않는다.
- 이미 있는 전달 규약(구독자별 재시도, dead letter, `@idempotent`)을 다시 만들지 않는다.
- `spakky-outbox`와 함께 설치해도 동작해야 한다.

## 고려한 대안 (Considered Options)

### 오케스트레이터를 다듬어 남긴다

연산자 DSL, builder, 메서드 본문에 순서를 쓰는 모양을 차례로 검토했습니다. 어느 모양이든 요청의 결과가 비동기 이벤트로 돌아오면 사가의 진행 위치를 저장해야 하고, 한 서비스가 다른 서비스의 실패 처리를 알아야 했습니다. 채택하지 않았습니다.

### TCC (Try, Confirm, Cancel)

단계마다 요청, 확정, 취소 세 유스케이스가 필요합니다. 격리는 얻지만 유스케이스 수가 세 배가 됩니다. 채택하지 않았습니다.

### 실패만 알린다 (MassTransit의 `Fault<T>`)

MassTransit은 소비자가 메시지 `T`를 끝내 처리하지 못하면 원래 메시지를 담은 `Fault<T>`를 발행하고, 누구든 그것을 구독해 되돌립니다(https://masstransit.massient.com/documentation/concepts/exceptions). 성공은 따로 알리지 않습니다. 다음 이벤트가 나갔다는 것이 성공입니다. 이 안을 채택했습니다.

### Fault를 만드는 자리: `@on_event` 메서드를 감싸는 Aspect

핸들러 메서드를 감싸는 Aspect가 예외를 보고 Fault를 낼 수도 있습니다. 그러나 구독자가 메시지를 포기하는지는 그 구독자의 핸들러를 모두 돌린 뒤에 정해집니다. 예를 들어 마지막 시도에서 한 핸들러가 실패했더라도 같은 구독자의 다른 핸들러가 `EventDeferredError`를 내면 그 전달은 포기가 아니라 대기가 되고, 실패한 핸들러는 다시 돕니다. Aspect는 이 판정을 볼 수 없어서 아직 포기하지 않은 이벤트의 Fault를 낼 수 있습니다. 채택하지 않았습니다.

## 결정 (Decision)

### 1. 개발자가 쓰는 것

새 이름은 `Fault`와 `on_fault` 둘이고, 둘 다 `spakky.saga`에 있습니다.

```python
@EventHandler(subscriber="quota")
class QuotaHandler:
    def __init__(self, reserve: ReserveQuotaUseCase, release: ReleaseQuotaUseCase) -> None:
        self._reserve = reserve
        self._release = release

    @on_event(DocumentSubmitted)
    async def reserve(self, event: DocumentSubmitted) -> None:
        await self._reserve.run(ReserveQuotaCommand(document_id=event.document_id))

    @on_fault(QuotaReserved)
    async def release(self, fault: Fault[QuotaReserved]) -> None:
        await self._release.run(
            ReleaseQuotaCommand(reservation_id=fault.event.reservation_id)
        )
```

`Fault[QuotaReserved]`는 **`QuotaReserved`를 받은 구독자가 그 이벤트를 포기했다**는 뜻입니다. `QuotaReserved`를 낸 쪽이 `@on_fault(QuotaReserved)`로 받아 자기 일을 되돌립니다. 어떤 모듈이 일을 마치고 이벤트를 냈는데 그 뒤가 무너지면, 그 모듈에 자기가 낸 이벤트의 Fault가 돌아옵니다.

`Fault`에는 원래 이벤트(`event`), 포기한 구독자(`subscriber`), 실패한 핸들러와 오류(`failures`, 한 줄 요약은 `error`), 시도 횟수(`attempts`), 마지막 시도 시각(`failed_at`)이 들어 있습니다.

`@on_fault` 메서드는 `@on_event` 메서드와 같은 `@EventHandler` 클래스에 두고, 구독자 이름, 재시도 정책, `@idempotent`, `@transactional`을 똑같이 씁니다. `@idempotent`는 통합 이벤트 소비자가 부른 핸들러와 `spakky-mediator`가 프로세스 안에서 부르는 도메인 이벤트 핸들러에서 모두 동작합니다(mediator의 post-processor가 핸들러 호출마다 `EventDeliveryContext`를 잡습니다). `@on_event`와 `@on_fault`에 똑같이 적용됩니다.

### 2. `Fault[E]`는 이벤트 타입마다 하나씩 있는 실제 이벤트 클래스다

`Fault.of_type(QuotaReserved)`는 `QuotaReserved`용 Fault 클래스를 처음 한 번 만들고 그 뒤로는 같은 클래스를 돌려줍니다. `@on_fault(QuotaReserved)`는 그 클래스로 `EventRoute`를 붙입니다. 그래서 Kafka, RabbitMQ, 메모리 소비자와 mediator는 Fault를 다른 이벤트와 똑같이 등록하고 역직렬화합니다. 소비자 코드에는 Fault를 위한 분기가 없습니다.

- `QuotaReserved`가 통합 이벤트면 그 Fault도 통합 이벤트입니다. `QuotaReserved.fault`라는 이름(Kafka topic, RabbitMQ routing key)으로 브로커를 지나고, 파티션 키는 원래 이벤트의 것을 씁니다.
- 도메인 이벤트의 Fault는 도메인 이벤트이고 프로세스 안에서 전달됩니다.
- Fault의 Fault는 없습니다. `@on_fault` 핸들러까지 실패하면 그 Fault는 dead letter로 남습니다.
- 같은 구독자의 같은 포기에서 나온 Fault는 `event_id`가 같습니다(원래 이벤트의 id와 구독자 이름에서 만든 UUIDv5). 메시지가 다시 전달되어 Fault가 두 번 나가도 `@idempotent` 핸들러는 한 번만 실행됩니다.

### 3. Fault를 내는 자리: 구독자가 포기한 순간

구독자의 핸들러를 모두 돌린 뒤 `DeliveryAttempt.settle()`이 `DeliveryDeadLettered`를 내면 그 구독자는 그 이벤트를 포기한 것입니다. 재시도 횟수를 다 썼거나, 재시도해도 소용없는 오류(`AbstractNonRetryableEventError`)가 난 경우입니다. `spakky-saga`는 이 순간에 `Fault`를 발행합니다. 재시도(`DeliveryRetry`)나 대기(`DeliveryDeferred`)로 끝난 시도에는 내지 않습니다.

mediator는 도메인 이벤트를 재시도 없이 한 번 부르므로, 핸들러가 한 번 실패하면 바로 Fault가 나갑니다.

Fault를 브로커로 보내는 데 실패하면 예외가 `deliver()` 밖으로 나가고, 소비자는 그 메시지를 확인(ack, offset commit)하지 않습니다. 메시지가 다시 전달되고 Fault도 다시 나갑니다.

### 4. `spakky-event`에 두는 것: 사가를 모르는 확장 지점 세 개

`spakky-outbox`가 `IEventBus`의 구현체를 등록해 발행 동작을 바꾸듯이, `spakky-saga`도 `spakky-event`가 정의한 인터페이스의 구현체를 Pod로 등록해 전달 동작을 바꿉니다. `spakky-event`는 `spakky-saga`를 import하지 않습니다.

| `spakky.event.delivery`의 이름 | 하는 일 | `spakky-saga`의 구현체 |
|---|---|---|
| `IDeliveryListener`, `IAsyncDeliveryListener` | 전달 시도 하나가 무엇으로 끝났는지(`DeliveryOutcome`) 듣는다 | `FaultDeliveryListener`, `AsyncFaultDeliveryListener` |
| `IEventContextCarrier` | 발행할 때 헤더를 더하고(`inject`), 핸들러가 도는 동안 문맥을 잡는다(`scope`) | `CausationContextCarrier` |
| `EventDeliveryInstruments` | 위 구현체와 `IEventTelemetry`를 선택 주입으로 모아 소비자와 mediator에 넘기는 Pod | — |

`IEventBus`를 `@Primary`로 바꿔 끼우는 방식은 쓰지 않았습니다. `OutboxEventBus`가 이미 `@Primary`라서 둘을 함께 설치하면 후보가 둘이 되기 때문입니다. `DirectEventBus`와 `OutboxEventBus`가 둘 다 `IEventContextCarrier`를 선택 주입으로 받아 `inject`를 부르므로, outbox가 있든 없든 원인 헤더가 실립니다.

버스는 `EventDeliveryInstruments`가 아니라 `IEventContextCarrier`와 `IEventTelemetry`를 따로 받습니다. `EventDeliveryInstruments`는 listener를 담고, spakky-saga의 listener는 Fault를 보내려고 `DirectEventBus`를 주입받습니다. 버스가 `EventDeliveryInstruments`를 받으면 버스 → instruments → listener → 버스로 생성 순서가 돌아 컨테이너가 `CircularDependencyGraphDetectedError`로 시작을 거부합니다. 같은 이유로 spakky-saga의 listener는 도메인 이벤트 dispatcher를 생성자로 받지 않고 `IContainerAware`로 받은 컨테이너에서 Fault를 낼 때 찾습니다. mediator가 `EventDeliveryInstruments`를 주입받기 때문입니다.

### 5. Fault는 위로 올라간다

핸들러가 이벤트 A를 처리하다가 이벤트 B를 내면 A는 B의 원인입니다. `spakky-saga`는 이 원인 사슬을 기억합니다.

- 통합 이벤트에는 `x-spakky-saga-causes` 헤더로 싣습니다. 값은 원인 이벤트의 이름과 JSON 본문의 목록이고, 가까운 원인이 앞에 옵니다.
- 프로세스 안에서는 `ContextVar`로 들고 있습니다.
- 사슬은 가까운 것부터 16개(`MAX_CAUSES`)까지만 싣습니다.

`Fault[B]`를 받은 구독자가 처리를 마치면(`DeliveryCompleted`), `spakky-saga`는 B의 원인이던 A의 Fault를 이어서 발행합니다. `Fault[A]`가 처리되면 A의 원인으로 올라가고, 원인이 없으면 끝납니다.

문서 등록을 예로 들면 이렇습니다. 문서 제출 → `DocumentSubmitted` → 용량 예약 → `QuotaReserved` → 업로드 확정 순서에서 업로드 확정이 5번 실패합니다.

1. `Fault[QuotaReserved]`가 나갑니다. 용량 모듈의 `@on_fault(QuotaReserved)`가 예약을 해제합니다.
2. 그 처리가 끝나면 `Fault[DocumentSubmitted]`가 나갑니다. 문서 모듈의 `@on_fault(DocumentSubmitted)`가 문서를 반려합니다.

지켜야 하는 조건이 둘 있습니다.

- **Fault는 `@on_fault` 핸들러가 있는 곳까지만 올라갑니다.** `Fault[B]`를 받는 핸들러가 없으면 그 처리가 끝났다는 신호도 없어서 `Fault[A]`가 나가지 않습니다. 되돌릴 일이 없는 단계라도 위쪽에 되돌릴 일이 있으면 `@on_fault`를 둡니다. `spakky-analyzer`가 이런 자리를 "No @on_fault handler undoes …" 진단으로 알려 줍니다.
- **Fault 핸들러가 내는 이벤트는 새 흐름입니다.** 되돌리는 유스케이스가 낸 이벤트는 원인 사슬을 이어받지 않습니다. 되돌리기를 다시 되돌리지 않기 위해서입니다.

원인 이벤트를 다시 객체로 만들려면 그 클래스를 알아야 합니다. `spakky-saga`는 `@EventHandler` 클래스의 `@on_event` 이벤트 타입을 모아 둡니다(`KnownEvents`). 원인은 그 애플리케이션의 핸들러가 받은 이벤트이므로 보통 이 목록에 있습니다. 헤더에 실린 원인의 이름이 목록에 없거나 payload가 그 클래스로 읽히지 않으면 경고 로그를 남기고 거기서 멈춥니다.

### 6. `spakky-outbox`와 함께 쓸 때

- 유스케이스가 내는 통합 이벤트는 지금처럼 outbox 테이블에 들어가고, 원인 헤더도 함께 저장됩니다. relay가 나중에 보낼 때 그 헤더가 그대로 나갑니다.
- **Fault는 outbox를 거치지 않고 `DirectEventBus`로 바로 브로커에 보냅니다.** Fault는 메시지를 소비하는 중에 나가는데, 그 시점에는 핸들러의 트랜잭션이 이미 롤백됐고 커밋할 비즈니스 트랜잭션이 없습니다. outbox 저장은 트랜잭션의 커밋에 실려야 남으므로, 여기서 쓰면 Fault가 저장되지 않습니다. 전송 보장은 3절의 "보내지 못하면 메시지를 확인하지 않는다"로 얻습니다.

### 7. 지우는 것

`AbstractSaga`, `saga_step`, `SagaFlow`와 연산자, `saga_flow`, `step`, `parallel`, `Transaction`, `ErrorStrategy`(`Compensate`, `Skip`, `Retry`), `SagaResult`, `SagaStatus`, `StepStatus`, `AbstractSagaData`, `@Saga`, 사가 전용 인가 경계(`SAGA_AUTH_BOUNDARY`, `SagaAuthExecutionContext`), 오케스트레이터 오류 클래스 5개를 지웁니다. `spakky-saga`의 의존은 `spakky`, `spakky-domain`, `spakky-event`가 됩니다. `.agents/rules/monorepo.md`의 의존 방향 표에서 `spakky-saga`의 "event 의존 금지"를 지웁니다.

### 흐름을 보는 방법

흩어진 핸들러의 흐름은 실행 구조가 아니라 도구로 봅니다.

- 정적 분석: `spakky-analyzer`가 소스를 읽어 이벤트 흐름, 이벤트 순환, 핸들러가 실패했을 때 되돌려지는 순서를 계산합니다. 에디터 확장이 그 결과를 보여 주고, `spakky-analyzer events <폴더>`가 같은 내용을 JSON으로 냅니다.
- 런타임: `spakky-opentelemetry`가 이벤트 발행과 처리를 스팬으로 기록합니다.

## 결과 (Consequences)

### 좋은 점

- 사가를 쓰려고 배우는 것이 `Fault`와 `@on_fault` 둘입니다. 유스케이스와 도메인 모델은 바뀌지 않습니다.
- `spakky-saga`를 설치하지 않으면 지금과 똑같이 dead letter로 끝납니다. 설치하면 같은 소비자가 Fault를 냅니다.
- 한 서비스 안의 도메인 이벤트 흐름과 서비스 사이의 통합 이벤트 흐름을 같은 핸들러 모양으로 씁니다.

### 나쁜 점과 한계

- **호환성이 깨집니다.** 오케스트레이터 API가 모두 없어집니다. 대체 API는 없고, 흐름을 이벤트 핸들러로 다시 써야 합니다.
- TCC의 격리가 없습니다. 일이 커밋된 뒤부터 되돌려지기 전까지 다른 요청이 그 값을 봅니다. 막아야 하는 자리에서는 도메인에 `PENDING` 같은 상태를 둡니다.
- 서비스 사이에서 되돌리는 순서는 보장되지 않습니다. Fault는 한 단계씩 올라가지만, 한 Fault를 받는 구독자가 여럿이면 그들 사이의 순서는 없습니다. 같은 Fault를 두 구독자가 처리하면 원인의 Fault도 두 번 나갑니다(id가 같아서 `@idempotent`로 걸러집니다). 한 이벤트를 구독자 둘이 각각 포기한 경우는 다릅니다. Fault의 id에 구독자 이름이 들어가므로 id가 다른 Fault 두 개가 나가고, 되돌리는 핸들러가 두 번 실행됩니다. 되돌리는 핸들러는 같은 대상을 두 번 되돌려도 결과가 같게 써야 합니다.
- 원인 헤더에는 원인 이벤트의 본문이 들어가므로 흐름이 길수록 메시지가 커집니다. 브로커의 메시지 크기 한도(Kafka 기본 1MB) 안에서 써야 합니다.
- dead letter를 다시 넣어(redrive) 성공시켜도 이미 나간 Fault와 그 되돌리기는 취소되지 않습니다. 다시 넣은 것이 또 실패하면 같은 id의 Fault가 한 번 더 나갑니다.
- `@on_event`가 받는 이벤트는 JSON으로 쓸 수 있어야 합니다. 필드 타입의 스키마를 만들 수 없으면 시작할 때 `UnserializableCauseEventError`가 납니다. 값만 JSON으로 쓸 수 없는 경우(`Any` 필드)는 경고를 남기고, 그 핸들러가 내는 이벤트에 원인을 싣지 않습니다.
- sync 소비자가 낸 도메인 이벤트의 Fault는 sync `@on_fault` 핸들러에만, async 소비자가 낸 것은 async 핸들러에만 전달됩니다. `IEventDispatcher`와 `IAsyncEventDispatcher`가 나뉘어 있는 기존 구조를 따릅니다.
- 역직렬화할 수 없는 메시지(poison message)는 이벤트 객체가 없어서 Fault를 내지 못하고 dead letter로만 남습니다.

## 참고 (References)

- MassTransit, Exceptions — Faults: https://masstransit.massient.com/documentation/concepts/exceptions
- Chris Richardson, Saga pattern: https://microservices.io/patterns/data/saga.html
- [ADR-0024](0024-subscriber-delivery-contract.md) 구독자별 전달 계약
- [ADR-0022](0022-optional-domain-event-mediator-provider.md) 로컬 domain event mediator
