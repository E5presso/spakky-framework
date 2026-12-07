# 이벤트 기반 아키텍처 통합 가이드

> 이벤트 시스템·Transactional Outbox·사가가 **하나의 분산 워크플로우**로 맞물려 동작하는 방식을 개념과 사용법으로 나누어 설명합니다.

이벤트 시스템(`spakky-event`), Outbox(`spakky-outbox`), 사가(`spakky-saga`)는 각각 독립된 가이드가 있지만, 실제 분산 워크플로우는 셋을 함께 씁니다. 이 문서는 세 컴포넌트를 **개념 → 사용법** 순서로 한 번에 연결해, "이벤트로 분산 워크플로우를 어떻게 구성하는가"를 끝까지 따라갈 수 있게 합니다.

개별 컴포넌트의 전체 API는 [이벤트 시스템](events.md) · [Transactional Outbox](outbox.md) · [코리오그래피 사가](saga.md)를 참고하세요.

---

## 개념

### 세 컴포넌트의 역할 분담

| 컴포넌트 | 책임 | 경계 |
| --- | --- | --- |
| 이벤트 시스템 | 상태 변경을 이벤트로 발행하고 핸들러로 처리 | 같은 프로세스 안(DomainEvent) + 외부 발행 진입점(IntegrationEvent) |
| Outbox | Integration Event를 DB 트랜잭션과 원자적으로 기록하고, 브로커가 수락 가능한 레코드를 확인될 때까지 재전송 | 발행 시점 ↔ 브로커 전송 시점 분리 |
| 사가 | 구독자가 이벤트 처리를 포기하면 `Fault`를 발행하고, 이벤트를 낸 쪽의 `@on_fault` 핸들러가 자기 일을 되돌림 | 여러 서비스에 걸친 이벤트 흐름의 실패 처리 |

이벤트 시스템은 "무엇이 일어났는가"를 알리고, Outbox는 그 알림을 비즈니스 데이터와 원자적으로 기록한 뒤 별도 Relay로 전송하며, 사가는 뒤 단계가 실패했다는 사실을 `Fault` 이벤트로 앞 단계에 알립니다. Outbox의 성공 전달 경로는 중복 가능한 at-least-once 의미를 갖지만, 영구적인 레코드 귀속 거부는 retry 소진 후 abandoned 처리되어 성공 전달이 0회일 수 있습니다.

### 발행에서 전송, 되돌리기까지의 전체 그림

아래는 문서 등록 흐름(문서 제출 → `DocumentSubmitted` → 용량 예약 → `QuotaReserved` → 업로드 확정)에서 세 컴포넌트가 어떻게 연결되는지를 보여 줍니다. 사용자 코드(UseCase·EventHandler)는 프레임워크 코어(이벤트·Outbox 코어)와 플러그인(SQLAlchemy·Kafka)을 거쳐 외부 시스템(DB·브로커)에 닿습니다.

```mermaid
graph TD
  subgraph App[애플리케이션 코드]
    UseCase["@UseCase + @Transactional"]:::app
    Handler["@EventHandler<br/>@on_event · @on_fault"]:::app
  end

  subgraph Framework[Spakky Framework]
    subgraph Core[코어]
      Publisher["IAsyncEventPublisher"]:::core
      Bus["IAsyncEventBus<br/>(OutboxEventBus @Primary)"]:::core
      Relay["OutboxRelayBackgroundService"]:::core
      Listener["FaultDeliveryListener (spakky-saga)"]:::core
      Direct["DirectEventBus"]:::core
    end
    subgraph Plugins[플러그인]
      Mediator["EventMediator (spakky-mediator)"]:::plugin
      Storage["SqlAlchemyOutboxStorage"]:::plugin
      Transport["KafkaEventTransport"]:::plugin
      Consumer["Kafka consumer"]:::plugin
    end
  end

  subgraph Outside[외부 시스템]
    DB[(Outbox 테이블)]:::external
    MQ[Kafka 브로커]:::external
  end

  Handler --> UseCase
  UseCase --> Publisher
  Publisher -->|"DomainEvent"| Mediator
  Mediator --> Handler
  Publisher -->|"IntegrationEvent"| Bus
  Bus --> Storage
  Storage --> DB
  Relay --> Storage
  Relay --> Transport
  Transport --> MQ
  MQ --> Consumer
  Consumer --> Handler
  Consumer -->|"구독자가 포기"| Listener
  Listener -->|"Fault"| Direct
  Direct --> Transport

  classDef app fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
  classDef core fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
  classDef plugin fill:#FFF3E0,stroke:#EF6C00,color:#E65100
  classDef external fill:#ECEFF1,stroke:#546E7A,color:#263238
```

핵심은 `OutboxEventBus`가 `@Primary`로 기본 `IAsyncEventBus`를 대체한다는 점입니다. 핸들러가 부른 UseCase가 `publisher.publish()`로 Integration Event를 발행하면, 이벤트가 브로커로 바로 나가지 않고 **같은 트랜잭션 안에서 Outbox 테이블에 저장**됩니다. 트랜잭션이 commit되어야 메시지도 함께 남고, rollback되면 비즈니스 데이터와 메시지가 함께 사라집니다. 실제 브로커 전송은 `OutboxRelayBackgroundService`가 commit 직후 깨어나거나 `polling_interval_seconds`마다 Outbox 테이블을 읽어 따로 수행합니다.

Fault는 이 경로를 타지 않습니다. `FaultDeliveryListener`는 소비자가 메시지를 처리하는 중에 Fault를 내고, 그 시점에는 Outbox 레코드를 함께 commit할 트랜잭션이 없으므로 `DirectEventBus`로 바로 브로커에 보냅니다.

### 왜 세 컴포넌트를 함께 쓰나

단일 Aggregate 내부 변경이라면 이벤트 시스템만으로 충분합니다. 외부로 Integration Event를 내보내는 순간 "DB는 commit됐는데 브로커 전송은 실패"하는 이중 쓰기 문제가 생기고, 이때 Outbox가 필요합니다. 여기에 더해 흐름이 여러 서비스를 가로지르고 뒤 단계가 실패했을 때 앞 단계를 되돌려야 하면 `spakky-saga`를 로드하고 `@on_fault` 핸들러를 둡니다. 즉, 세 컴포넌트는 **요구사항이 커질수록 차례로 추가**되는 계층이지, 항상 함께 켜야 하는 묶음이 아닙니다.

---

## 사용법

### 1단계 — 플러그인 로드

세 컴포넌트를 함께 쓰려면 이벤트·Outbox·사가 코어와 저장소·전송 플러그인을 함께 로드합니다. `spakky.saga.PLUGIN_NAME`을 로드해야 소비자가 Fault를 발행하고 이벤트 버스가 원인 헤더를 싣습니다.

이 예제는 로컬 Domain Event도 처리하므로 `spakky-mediator`를 별도로 설치하고 선택합니다. `spakky[event-driven]`에는 mediator가 포함되지 않습니다. 8.x 앱의 변경 사항은 [이벤트 9.0 마이그레이션](events-migration.md)을 참고하세요.

```bash
uv add 'spakky[event-driven,mediator,saga]>=9.0.0'
```

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
import spakky.data
import spakky.event
import spakky.outbox
import spakky.saga
import spakky.tracing
import spakky.plugins.sqlalchemy  # Outbox storage 제공
import spakky.plugins.kafka       # Transport 제공
import spakky.plugins.mediator    # 로컬 domain dispatch가 필요한 경우 명시 선택
import apps

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins(include={
        spakky.data.PLUGIN_NAME,
        spakky.event.PLUGIN_NAME,
        spakky.outbox.PLUGIN_NAME,
        spakky.saga.PLUGIN_NAME,
        spakky.tracing.PLUGIN_NAME,
        spakky.plugins.sqlalchemy.PLUGIN_NAME,
        spakky.plugins.kafka.PLUGIN_NAME,
        spakky.plugins.mediator.PLUGIN_NAME,
    })
    .scan(apps)
    .start()
)
```

### 2단계 — UseCase에서 트랜잭션 + 이벤트 발행

흐름의 각 단계는 `@UseCase()` + `@transactional` 메서드입니다. UseCase 안에서 상태를 저장하고 Integration Event를 발행하면, Outbox가 로드돼 있을 때 메시지가 같은 트랜잭션 안에서 Outbox 테이블에 저장됩니다.

```python
from typing import override
from uuid import UUID, uuid4

from spakky.core.stereotype.usecase import UseCase
from spakky.data.aspects.transactional import transactional
from spakky.domain.application.command import IAsyncCommandUseCase
from spakky.event.event_publisher import IAsyncEventPublisher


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
        # OutboxEventBus가 @Primary로 IAsyncEventBus를 대체 →
        # 이 발행은 브로커로 즉시 나가지 않고 같은 트랜잭션 안에서 Outbox 테이블에 저장된다.
        await self._publisher.publish(
            QuotaReserved(
                reservation_id=reservation_id, document_id=command.document_id
            )
        )
        return reservation_id
```

`DocumentSubmitted`, `QuotaReserved`, `ReserveQuotaCommand`, `IQuotaLedger`의 정의는 [코리오그래피 사가](saga.md)의 "이벤트"와 "앞으로 가는 핸들러"에 있습니다.

### 3단계 — 핸들러로 흐름을 잇고 `@on_fault`로 되돌리기

`@on_event` 핸들러가 앞 단계의 이벤트를 받아 UseCase를 부르고, `@on_fault` 핸들러가 자기가 낸 이벤트의 Fault를 받아 되돌리는 UseCase를 부릅니다.

```python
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
```

`QuotaHandler.reserve`가 도는 동안 Outbox 테이블에 저장되는 `QuotaReserved` 레코드에는 `x-spakky-saga-causes` 헤더가 함께 저장됩니다. 값은 원인 이벤트 `DocumentSubmitted`의 이름과 본문입니다. Relay가 보낼 때 이 헤더가 그대로 나갑니다.

### 되돌리는 흐름

저장소 서비스의 구독자 `storage`가 `QuotaReserved`를 재시도 횟수만큼 시도하고 포기하면, 메시지는 dead letter로 가고 `Fault[QuotaReserved]`가 발행됩니다. 각 되돌리기는 "rollback SQL"이 아니라 예약 해제, 문서 반려 같은 도메인 상태 전이를 수행하는 새 트랜잭션입니다.

```mermaid
sequenceDiagram
  participant Documents as 문서 서비스
  participant Quota as 용량 서비스
  participant Broker as Kafka 브로커
  participant Storage as 저장소 서비스

  Documents->>Broker: DocumentSubmitted (Outbox Relay)
  Broker->>Quota: DocumentSubmitted
  Quota->>Broker: QuotaReserved (Outbox Relay, causes 헤더)
  Broker->>Storage: QuotaReserved
  Note over Storage: 업로드 확정 실패, dead letter
  Storage->>Broker: QuotaReserved.fault (DirectEventBus)
  Broker->>Quota: Fault[QuotaReserved]
  Note over Quota: 예약 해제 commit
  Quota->>Broker: DocumentSubmitted.fault (DirectEventBus)
  Broker->>Documents: Fault[DocumentSubmitted]
  Note over Documents: 문서 반려 commit
```

`Fault[DocumentSubmitted]`는 `Fault[QuotaReserved]`의 처리가 끝난 뒤에 나갑니다. `@on_fault` 핸들러까지 실패하면 그 Fault 메시지는 구독자의 dead letter로 남고, Fault의 Fault는 나가지 않습니다. 원인 사슬이 멈추는 조건과 Fault 핸들러의 멱등성은 [사가 심화](saga-advanced.md)에서 다룹니다.

### Outbox 전송 시점

UseCase가 발행한 Integration Event는 트랜잭션 commit 시점에 Outbox 테이블에 남고, 실제 브로커 전송은 `OutboxRelayBackgroundService`가 commit 직후 깨어나 따로 처리합니다. 브로커가 수락 가능한 레코드는 확인될 때까지 재전송되므로 성공 전달 경로는 중복 가능한 at-least-once 의미를 갖습니다. 영구적인 레코드 귀속 거부만 retry/abandon 예산을 쓰며, 연결·timeout·queue·그 밖의 transport 장애는 원래 예외 타입을 유지하고 예산을 소모하지 않습니다. 폴링 주기·배치 크기·재시도 설정과 전송 상태 전이 도식은 [Transactional Outbox](outbox.md)의 "commit → 전송 흐름"과 "설정"에서 다룹니다.

---

## 다음 단계

- [이벤트 시스템](events.md) — DomainEvent/IntegrationEvent 발행과 핸들러 등록
- [Transactional Outbox](outbox.md) — 원자적 기록, 성공 전달 경로의 at-least-once 의미, Relay retry/abandon 경계
- [코리오그래피 사가](saga.md) — `Fault`와 `@on_fault`로 되돌리는 기본 흐름
- [사가 심화](saga-advanced.md) — 원인 사슬, Fault 핸들러의 멱등성, Outbox와 함께 쓰기
