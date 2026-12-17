# Transactional Outbox

> `spakky-outbox`로 transaction 이후 Integration Event를 확인 전까지 재전송하는 at-least-once 흐름과, 영구 거부된 레코드를 발행 포기하는 경계를 설명합니다.

`spakky-outbox`는 Transactional Outbox 패턴으로 비즈니스 변경과 Integration Event 기록을 원자적으로 묶습니다. 브로커가 수락 가능한 레코드는 확인될 때까지 재전송하므로 성공 전달 경로는 중복 가능한 at-least-once 의미를 갖지만, 영구적인 레코드 귀속 거부는 retry 예산을 소진하면 abandoned 처리되어 성공 전달이 0회일 수 있습니다. events·outbox·saga가 함께 동작하는 전체 그림은 [이벤트 기반 아키텍처 통합 가이드](event-driven.md)를 참고하세요.

---

## 개념

### 해결하는 문제 — 이중 쓰기

DB 트랜잭션을 commit한 뒤 별도로 브로커에 이벤트를 전송하면, 트랜잭션은 성공했는데 브로커 전송만 실패하는 순간 이벤트가 영구히 유실됩니다. 반대로 브로커 먼저 보내면 트랜잭션 rollback 시 "일어나지 않은 일"이 외부에 알려집니다. 두 저장소(DB·브로커)를 하나의 원자적 연산으로 묶을 수 없는 것이 이중 쓰기 문제입니다.

Outbox는 이벤트를 **비즈니스 데이터와 같은 DB 트랜잭션 안에서 Outbox 테이블에 저장**하고, 브로커 전송은 별도 릴레이로 분리해 이 문제를 해결합니다. DB commit 하나에 비즈니스 변경과 이벤트가 함께 남으므로 유실 구간이 사라집니다.

### 동작 원리

1. `OutboxEventBus`가 `@Primary`로 기본 `IEventBus`를 대체합니다.
2. Integration Event 발행 시 메시지 브로커 대신 Outbox 테이블에 저장합니다 (트랜잭션 내).
3. 그 트랜잭션이 실제로 commit되면 `OutboxRelayBackgroundService`가 바로 깨어나 Outbox 테이블을 읽습니다. rollback되었거나 commit하지 않은 트랜잭션(rollback-only, `autocommit=False`)은 릴레이를 깨우지 않습니다. `Propagation.JOIN`으로 합쳐진 안쪽 호출은 가장 바깥 commit 뒤에, `SEPARATE` 안쪽 호출은 자기 commit 직후에 깨웁니다.
4. 릴레이는 그와 별도로 `polling_interval_seconds`마다 테이블을 읽습니다. 이 주기 읽기는 앞선 읽기에서 보내지 못한 메시지, `@Transactional` 밖에서 저장된 메시지, 다른 인스턴스에서 commit된 메시지를 복구하는 경로입니다.
5. 미전송 메시지를 `IEventTransport`(Kafka/RabbitMQ)를 통해 실제 전송합니다.
6. 전송 성공 시 메시지를 published 처리합니다. Transport가 영구적이고 특정 레코드에 귀속 가능한 거부를 `EventDeliveryRejectedError`로 확정한 경우에만 그 메시지의 retry count를 증가시키고, `max_retry_count`를 소진하면 발행 포기(abandoned) 처리합니다. 연결 끊김·타임아웃·queue 포화·그 밖의 transport 장애는 원래 예외 타입을 유지하며, Relay는 그 예외 때문에 retry/abandon 예산을 쓰지 않습니다. 배치 `flush()` 실패는 1건씩 재확인하고, 최초 `send()`나 1건 재확인의 transport 장애는 미확정 메시지를 그대로 남깁니다.
7. 한 번의 읽기에서 발행하지도 포기하지도 않은 메시지(거부되어 retry 예산이 남은 메시지, 파티션 키 보류로 건너뛴 메시지, transport 장애로 못 보낸 메시지)는 `release_claim()`으로 claim을 바로 풉니다. 이 메시지는 `claim_timeout_seconds`를 기다리지 않고 다음 읽기에서 다시 나갑니다.
8. 읽기 도중 DB 오류 같은 예외가 나도 릴레이는 끝나지 않습니다. 오류를 로그에 남기고 다음 깨어남이나 다음 주기에 다시 읽습니다.

### commit → 전송 흐름

발행 측(UseCase 트랜잭션)과 전송 측(Relay)이 분리되어 있고, commit이 릴레이를 깨워 둘 사이의 지연을 줄입니다. Relay는 `fetch_pending`으로 미전송 메시지를 원자적으로 claim한 뒤 전송하고, 배치 확정 성공·영구 레코드 귀속 거부·transport 장애를 구분해 상태를 갱신합니다. 파티션 키가 있는 메시지는 키 단위로 claim·발행되어 상대 순서가 보전됩니다 — [Kafka 가이드](kafka.md)의 파티션 키 절 참조.

```mermaid
sequenceDiagram
  participant UseCase as "@Transactional UseCase"
  participant Bus as OutboxEventBus
  participant Storage as IOutboxStorage
  participant Relay as OutboxRelayBackgroundService
  participant Transport as IEventTransport
  participant Broker as 메시지 브로커

  UseCase->>Bus: publish(IntegrationEvent)
  Bus->>Storage: save(OutboxMessage)
  Note over UseCase,Storage: 같은 트랜잭션에서 commit
  UseCase-->>Relay: commit 직후 깨움 (rollback이면 깨우지 않음)
  loop 깨어날 때마다, 그리고 polling_interval_seconds 주기 (복구)
    Relay->>Storage: fetch_pending(batch_size, max_retry)
    Storage-->>Relay: 미전송 메시지 (claim)
    Relay->>Transport: send(...) 후 배치 끝 flush()
    alt 배치 확정 성공
      Transport->>Broker: 메시지 전달 확정
      Relay->>Storage: mark_published(id)
    else EventDeliveryRejectedError (영구 레코드 귀속 거부)
      Relay->>Storage: increment_retry(id) 또는 mark_abandoned(id)
    else transport 장애 (원래 예외 타입 유지)
      Note over Relay,Storage: 이 장애로 retry/abandon 예산을 쓰지 않음
    end
    Relay->>Storage: release_claim(message) — 발행·포기하지 않은 메시지
  end
```

`OutboxMessage`는 이 흐름을 거치며 상태가 전이됩니다. `claimed_at`은 릴레이가 메시지를 가져갈 때 잠금으로 찍힙니다. 보내지 못한 메시지는 릴레이가 바로 claim을 풀고, 릴레이가 claim을 풀지 못하고 죽은 경우에는 `claim_timeout_seconds`가 지나면 다른 읽기가 다시 claim할 수 있어(크래시 복구) 전송이 멈추지 않습니다.

```mermaid
stateDiagram-v2
  [*] --> Pending: save (트랜잭션 commit)
  Pending --> Claimed: fetch_pending (claimed_at 기록)
  Claimed --> Published: 배치 확정 성공 → mark_published
  Claimed --> Pending: 영구 레코드 귀속 거부 → increment_retry 후 release_claim
  Claimed --> Abandoned: 영구 레코드 귀속 거부 + retry 소진 → mark_abandoned
  Claimed --> Pending: transport 장애·키 보류 → retry 불변, release_claim
  Claimed --> Pending: claim_timeout 초과 (크래시 복구)
  Published --> [*]
  Abandoned --> [*]
```

`Abandoned`는 영구적이고 개별 레코드에 귀속된 거부가 반복되어 `max_retry_count`를 소진한 메시지의 종착 상태입니다. Transport 전체 장애는 이 상태로 전이시키지 않습니다. 레코드 거부를 소진 뒤에도 그대로 두면 메시지가 조회 대상에서만 빠진 채 "가장 오래된 미발행 메시지"로 남아 같은 파티션 키의 후속 메시지를 영구히 막습니다. `abandoned_at`이 찍힌 row는 발행 대기열을 떠나므로 그 키가 다시 진행하며, row 자체는 남아 있어 운영자가 성공 전달 0회로 끝난 메시지를 조회할 수 있습니다.

```sql
SELECT id, event_name, partition_key, retry_count, abandoned_at
FROM spakky_event_outbox
WHERE abandoned_at IS NOT NULL
ORDER BY abandoned_at DESC;
```

---

## 사용법

### 설정

`OutboxConfig`는 `@Configuration`이므로 환경변수에서 자동 로딩됩니다.

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
import spakky.outbox
import spakky.plugins.rabbitmq  # 또는 spakky.plugins.kafka
import spakky.plugins.sqlalchemy
import apps

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins(include={
        spakky.outbox.PLUGIN_NAME,
        spakky.plugins.sqlalchemy.PLUGIN_NAME,  # Outbox storage provider
        spakky.plugins.rabbitmq.PLUGIN_NAME,  # Transport 플러그인 필수
    })
    .scan(apps)
    .start()
)
```

Outbox는 storage 구현과 transport 구현이 있어야 시작합니다. 플러그인을 로드하면 event bus가 Outbox로
바뀌고 relay가 뜨는데, 둘 다 storage를 읽고 쓰고 relay는 transport로 보내기 때문입니다.
storage는 `spakky-sqlalchemy[outbox]`가, transport는 `spakky-rabbitmq`나 `spakky-kafka`가 제공합니다.
`IOutboxStorage`, `IAsyncOutboxStorage`, `IEventTransport`, `IAsyncEventTransport` 중 구현한 Pod가 없는
계약이 있으면 시작 시점에 `OutboxProviderUnavailableError`가 나고, 빠진 계약은 `provider_types`에 담깁니다.
`spakky-sqlalchemy`는 `SPAKKY_DATA__SUPPORT_ASYNC_MODE=false`이면 `IAsyncOutboxStorage` 구현을 등록하지
않으므로, 그 설정에서는 Outbox가 시작하지 않습니다.

환경변수 예시:

```bash
export SPAKKY_OUTBOX__POLLING_INTERVAL_SECONDS=1.0
export SPAKKY_OUTBOX__BATCH_SIZE=100
export SPAKKY_OUTBOX__MAX_RETRY_COUNT=5
export SPAKKY_OUTBOX__CLAIM_TIMEOUT_SECONDS=300.0
```

| 필드 | 환경변수 | 기본값 | 설명 |
|------|---------|--------|------|
| `polling_interval_seconds` | `SPAKKY_OUTBOX__POLLING_INTERVAL_SECONDS` | `1.0` | 복구용 주기 읽기 간격 (초). commit된 메시지는 이 주기를 기다리지 않고 나가며, 이 주기는 보내지 못한 메시지를 다시 읽는 데 쓰인다 |
| `batch_size` | `SPAKKY_OUTBOX__BATCH_SIZE` | `100` | 배치당 처리 메시지 수 |
| `max_retry_count` | `SPAKKY_OUTBOX__MAX_RETRY_COUNT` | `5` | 영구 레코드 귀속 거부의 최대 retry 횟수. 소진 시 발행 포기하며 transport 장애에는 소모하지 않음 |
| `claim_timeout_seconds` | `SPAKKY_OUTBOX__CLAIM_TIMEOUT_SECONDS` | `300.0` | 메시지 잠금 타임아웃 (초) |

### 이벤트 발행

코드 변경 없이 플러그인 로드만으로 동작합니다. 기존 `IAsyncEventPublisher.publish()` 호출이 그대로 Outbox를 통하게 됩니다.

```python
from spakky.core.stereotype.usecase import UseCase
from spakky.data.aspects.transactional import Transactional
from spakky.event.event_publisher import IAsyncEventPublisher

@UseCase()
class PlaceOrderUseCase:
    _publisher: IAsyncEventPublisher

    def __init__(self, publisher: IAsyncEventPublisher) -> None:
        self._publisher = publisher

    @Transactional()
    async def execute(self, order_id: UUID, total: float) -> None:
        event = OrderPlacedEvent(order_id=order_id, total_amount=total)
        await self._publisher.publish(event)
        # → OutboxEventBus가 Outbox 테이블에 저장 (트랜잭션 내)
        # → commit 직후 Relay가 깨어나 Kafka/RabbitMQ로 전송
```

### 핵심 컴포넌트

#### OutboxEventBus

`@Primary`로 등록되어 기본 `IEventBus` / `IAsyncEventBus`를 대체합니다. `send()` 호출 시 메시지를 직접 브로커로 전송하지 않고 `IOutboxStorage`에 저장합니다.

```python
from spakky.outbox.bus.outbox_event_bus import OutboxEventBus, AsyncOutboxEventBus
```

#### OutboxRelayBackgroundService

백그라운드 서비스로 실행되며, 메시지를 저장한 트랜잭션이 commit될 때와 `polling_interval_seconds`마다 Outbox 테이블에서 미전송 메시지를 가져와 `IEventTransport`로 전송합니다. commit 뒤 깨우기는 프레임워크 내부 장치(`spakky.data`의 `TransactionSynchronization`과 `OutboxRelayWakeup`)가 맡으므로 애플리케이션은 아무것도 호출하지 않습니다.

Relay는 claim한 메시지를 순서대로 `send()`하되, 직접 거부되거나 파티션 키 보류로 건너뛴 메시지는 배치 확정 대상에서 제외합니다. Transport에 실제로 넘긴 레코드 집합만 `flush()` 한 번으로 확정하고, 성공하면 그 레코드들을 각각 발행 완료로 표시합니다. 따라서 한 번 claim한 전체가 하나의 성공/실패 단위가 되는 것은 아닙니다.

- `send()` 또는 1건 재확인이 영구적인 레코드 귀속 거부인 `EventDeliveryRejectedError`를 올린 경우에만 그 레코드의 retry count를 올립니다. 남은 예산이 없으면 `mark_abandoned()`로 발행 대기열에서 제외합니다.
- 배치 `flush`가 실패하면 어느 메시지의 잘못인지 그 자리에서는 가릴 수 없으므로, 릴레이가 앞선 `send()`에 성공해 Transport에 넘긴 레코드만 **1건씩 다시 `send` + `flush`** 하여 브로커의 판정을 귀속시킵니다. 재확인에 성공한 레코드는 즉시 발행 완료로 표시하고 다음 레코드로 진행하므로, 이 경로는 전체 배치가 아니라 레코드별로 부분 확정될 수 있습니다. 이미 배치에서 전달된 레코드가 재확인 과정에서 다시 전달될 수 있으므로 소비자 멱등성이 전제입니다(at-least-once).
- 재확인에서 브로커가 **그 레코드를 영구 거부**하면(`EventDeliveryRejectedError`) 그 메시지만 retry count를 올리고 자기 파티션 키를 보류합니다. 재시도해도 같은 결과가 나올 메시지이므로 예산을 소모시켜 결국 발행 포기에 도달하게 하는 것이 맞습니다.
- 최초 `send`가 연결 끊김·타임아웃·queue 포화·그 밖의 transport 장애로 실패하면 transport는 원래 예외 타입을 유지하고 Relay는 그 자리에서 처리를 멈춥니다. 이 장애 전에 독립적으로 거부 처리된 레코드를 제외한 미확정 레코드는 DB에 남으며, transport 장애 자체는 retry count나 abandoned 상태를 바꾸지 않습니다.
- 1건씩 재확인하던 중 transport 장애가 나면, 그 전에 성공한 레코드의 발행 완료와 이미 확정된 레코드 거부의 retry/abandon 갱신은 유지됩니다. 장애가 난 현재 레코드와 아직 방문하지 않은 레코드는 미확정으로 남고, 이 transport 장애 때문에 예산을 쓰지는 않습니다. 브로커가 앞선 레코드를 이미 받았을 가능성은 남아 있어 다음 claim의 재전송은 중복을 만들 수 있습니다. 이것이 at-least-once 전달에서 소비자 멱등성이 필요한 이유입니다.
- 재확인은 실패 경로에서만 일어납니다. 정상 경로는 claim한 메시지 중 Transport에 넘긴 레코드 집합당 `flush` 1회이므로 처리량이 바뀌지 않습니다.
- 애플리케이션 종료로 transport가 닫히면(`EventTransportNotRunningError`) 미확정 레코드를 그대로 두고 릴레이를 멈춥니다. 종료는 전달 실패가 아니므로 retry count를 소모하지 않습니다.
- 정지 신호를 받은 뒤에는 처리 중인 배치에서 아직 넘기지 않은 메시지를 보내지 않고, 배치 `flush` 실패 뒤의 1건씩 재확인도 하지 않습니다. 정지 중에 transport가 `flush`를 그만두면(`EventTransportNotRunningError`) 그 배치도 그대로 둡니다. 남은 메시지는 발행 완료로 표시하지 않고 claim만 풀어 두므로 다음 기동에서 다시 보냅니다(at-least-once). 그래서 브로커가 답하지 않아도 릴레이의 정지가 브로커를 메시지마다 기다리지 않습니다.
- 위의 어느 경로든 발행 완료나 발행 포기로 끝나지 않은 메시지는 그 읽기가 끝날 때 `release_claim()`으로 claim을 풉니다. claim timeout까지 묶이지 않고 다음 읽기에서 다시 나갑니다. claim 해제가 DB 오류로 실패하면 로그만 남기며, 그 claim은 `claim_timeout_seconds` 뒤에 풀립니다.
- `fetch_pending()`·`mark_published()` 같은 저장소 호출이 DB 오류로 실패해도 릴레이 루프는 끝나지 않습니다. 오류를 로그에 남기고 다음 읽기에서 다시 시도합니다.

```python
from spakky.outbox.relay.relay import (
    OutboxRelayBackgroundService,
    AsyncOutboxRelayBackgroundService,
)
```

#### IOutboxStorage

Outbox 메시지의 저장/조회/상태 변경을 담당하는 포트 인터페이스입니다.
`spakky-sqlalchemy`는 `spakky.contributions.spakky.outbox` contribution으로
SQLAlchemy 구현체와 Outbox table을 제공합니다.

```python
from spakky.outbox.ports.storage import IOutboxStorage, IAsyncOutboxStorage
```

| 메서드 | 설명 |
|--------|------|
| `save(message)` | 현재 트랜잭션 내에서 메시지 저장 |
| `fetch_pending(limit, max_retry)` | 미전송 메시지 claim (잠금 포함). 파티션 키는 통째로 claim한다 — 키의 가장 오래된 미발행 메시지를 함께 잡지 못하면 그 키의 메시지를 넘기지 않는다 |
| `mark_published(message_id)` | 메시지를 전송 완료 처리 |
| `increment_retry(message_id)` | 재시도 카운트 증가 |
| `mark_abandoned(message_id)` | 재시도를 소진한 메시지를 발행 포기 처리 (발행 대기열에서 제외하되 레코드는 보존) |
| `release_claim(message)` | 보내지 못한 메시지의 claim을 풀어 다음 읽기에서 다시 나가게 한다. retry count는 그대로 두고, 발행 완료·발행 포기 메시지는 건드리지 않는다. `fetch_pending`이 돌려준 `message.claimed_at`이 저장된 claim과 같을 때만 풀어, claim timeout 뒤 다른 인스턴스가 다시 잡은 claim은 남긴다 |
| `purge_published(older_than)` | `published_at`이 `older_than`보다 이른 발행 완료 메시지를 지우고 지운 수를 반환. 미발행·발행 포기 메시지는 남긴다 |

발행을 마친 행은 릴레이가 지우지 않습니다. 주기 작업에서 `purge_published()`를 호출해 정리합니다.

```python
from datetime import UTC, datetime, timedelta

deleted = await storage.purge_published(datetime.now(UTC) - timedelta(days=7))
```

SQLAlchemy 구현은 독립 세션에서 삭제하고 바로 commit하므로 호출 측 트랜잭션이 필요 없습니다. 발행에 실패해 대기 중인 행과 `abandoned_at`이 기록된 행은 기간과 관계없이 남습니다.

#### OutboxMessage

영속성에 독립적인 Outbox 메시지 모델입니다.

```python
from spakky.outbox.common.message import OutboxMessage
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `id` | `UUID` | 메시지 고유 ID |
| `event_name` | `str` | 이벤트 이름 (라우팅 키) |
| `payload` | `bytes` | 직렬화된 이벤트 데이터 |
| `headers` | `dict[str, str]` | 메타데이터 헤더 (트레이스 전파 등) |
| `partition_key` | `str \| None` | 브로커 파티션을 고정하는 키. bus가 이벤트의 `partition_key`를 그대로 옮기며, `None`이면 라운드로빈 분산 |
| `created_at` | `datetime` | 생성 시각 |
| `published_at` | `datetime \| None` | 전송 완료 시각 |
| `retry_count` | `int` | 재시도 횟수 |
| `claimed_at` | `datetime \| None` | 잠금 시각 |
| `abandoned_at` | `datetime \| None` | 재시도를 소진하여 발행을 포기한 시각. `None`이면 아직 발행 대기 중 |

---

## 스키마 업그레이드 — `partition_key`·`abandoned_at` 컬럼 추가

`spakky-sqlalchemy`의 `OutboxMessageTable`은 migration용 table metadata만 제공하고, 운영 스키마 적용은 사용자 migration이 소유합니다(`SchemaRegistry`). 따라서 이미 `spakky_event_outbox` 테이블이 배포된 환경을 이 버전으로 올릴 때는 컬럼 추가 DDL을 직접 실행해야 합니다.

```sql
ALTER TABLE spakky_event_outbox ADD COLUMN partition_key TEXT NULL;
ALTER TABLE spakky_event_outbox ADD COLUMN abandoned_at TIMESTAMPTZ NULL;
```

DDL을 실행하지 않은 채 배포하면 다음 두 곳이 깨집니다.

| 위치 | 증상 |
|------|------|
| `IOutboxStorage.save()` | 존재하지 않는 컬럼을 참조하는 INSERT가 실패합니다. `save()`는 비즈니스 트랜잭션 안에서 호출되므로 **이벤트를 발행하는 모든 UseCase가 함께 롤백됩니다.** |
| `OutboxRelayBackgroundService` | `fetch_pending()`의 SELECT가 실패합니다. 릴레이는 오류를 로그에 남기고 계속 돌지만, DDL을 적용하기 전까지는 **매 읽기가 실패해 이벤트가 하나도 나가지 않습니다.** |

두 컬럼의 `NULL` 허용은 각각 "파티션 키 없음"(라운드로빈 발행)과 "아직 발행 대기 중"이라는 도메인 값을 표현하기 위한 것이며, 마이그레이션을 대신하지 않습니다. 기존 row는 DDL 적용 후 `partition_key`와 `abandoned_at`이 `NULL`이 되어 이전과 동일하게 라운드로빈으로 발행 대기합니다.

---

## 분산 트레이싱

`spakky-tracing`이 설치되면 `OutboxEventBus`가 현재 `TraceContext`를 메시지 헤더에 자동 주입합니다. Relay가 전송할 때 해당 헤더가 그대로 브로커 메시지에 포함되므로, 수신 측에서 트레이스 컨텍스트가 복원됩니다.

`spakky.event.telemetry.IEventTelemetry` 구현체(예: `spakky-opentelemetry`)가 컨테이너에 있으면 `OutboxEventBus` / `AsyncOutboxEventBus`는 Outbox에 저장한 발행마다 `outbox=True`인 발행 기록을 남깁니다. 구현체가 없으면 기록하지 않습니다.

- Outbox 메시지의 `traceparent` 헤더는 이 발행 기록의 span id를 가리킵니다. 그래서 소비자의 처리 스팬은 발행 스팬의 자식이 되고, 두 스팬 사이의 간격에 메시지가 Outbox에 머문 시간이 들어갑니다.
- Relay가 브로커로 보낸 시점은 따로 기록하지 않습니다.
- 스팬 이름과 속성은 [OpenTelemetry 통합](opentelemetry.md#event-spans)에 있습니다.

## 인증 컨텍스트 전파

`SPAKKY_AUTH_SNAPSHOT_PROPAGATION_ENABLED=true`가 설정되어 있고 현재 request/context scope에 `AuthContext`가 있으면 `OutboxEventBus` / `AsyncOutboxEventBus`는 Outbox message headers에 `spakky.auth.context_snapshot` metadata를 저장합니다. 이 값은 `IAuthContextSnapshotSigner`가 만든 signed `AuthContextSnapshot` envelope이며, raw bearer token은 저장하지 않습니다. 기존 `traceparent` header는 함께 보존됩니다.

## 사가의 원인 헤더와 Fault

`spakky-saga`를 함께 로드하면 `OutboxEventBus` / `AsyncOutboxEventBus`는 `@on_event` 핸들러 안에서 발행된 Integration Event의 Outbox message headers에 `x-spakky-saga-causes`를 저장합니다. 값은 그 핸들러가 처리하던 이벤트의 이름과 본문입니다. Relay가 전송할 때 이 헤더가 그대로 브로커 메시지에 포함됩니다.

구독자가 이벤트를 포기했을 때 나가는 `Fault`는 Outbox 테이블을 거치지 않고 `DirectEventBus` / `AsyncDirectEventBus`로 바로 브로커에 전송됩니다. 자세한 내용은 [사가 심화](saga-advanced.md#spakky-outbox)에 있습니다.

---

## 다음 단계

- [이벤트 기반 아키텍처 통합 가이드](event-driven.md) — events·outbox·saga를 함께 쓰는 분산 워크플로우
- [이벤트 시스템](events.md) — 도메인/통합 이벤트 발행과 핸들러 등록
- [코리오그래피 사가](saga.md) — `Fault`와 `@on_fault`로 되돌리는 이벤트 흐름과 Outbox 조합
