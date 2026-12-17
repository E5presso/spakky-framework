# Spakky Kafka

> [Spakky Framework](https://github.com/E5presso/spakky-framework)를 위한 Apache Kafka 플러그인입니다.
> Event transport, consumer lifecycle, tracing/auth metadata propagation을 Kafka boundary에 연결합니다.

## 설치

```bash
pip install spakky-kafka
```

또는 Spakky extra로 설치합니다:

```bash
pip install spakky[kafka]
```

`IAsyncEventPublisher`와 함께 쓰는 Kafka 이벤트 서비스라면 event core까지 포함하는
`spakky[events-kafka]`를 권장합니다.

## 설정

`SPAKKY_KAFKA__` prefix를 가진 환경변수를 설정합니다:

```bash
export SPAKKY_KAFKA__GROUP_ID="my-consumer-group"
export SPAKKY_KAFKA__CLIENT_ID="my-app"
export SPAKKY_KAFKA__BOOTSTRAP_SERVERS="localhost:9092"
export SPAKKY_KAFKA__AUTO_OFFSET_RESET="earliest"  # earliest, latest, none
```

### SASL 인증 (선택)

```bash
export SPAKKY_KAFKA__SECURITY_PROTOCOL="SASL_SSL"
export SPAKKY_KAFKA__SASL_MECHANISM="PLAIN"
export SPAKKY_KAFKA__SASL_USERNAME="username"
export SPAKKY_KAFKA__SASL_PASSWORD="password"
```

### Topic 설정 (선택)

```bash
export SPAKKY_KAFKA__NUMBER_OF_PARTITIONS="3"
export SPAKKY_KAFKA__REPLICATION_FACTOR="1"
```

### 처리 실패 메시지 설정 (선택)

```bash
export SPAKKY_KAFKA__DEAD_LETTER_TOPIC_SUFFIX=".dlt"
export SPAKKY_KAFKA__RETRY_TOPIC_SUFFIX=".retry"
export SPAKKY_KAFKA__RETRY__MAX_ATTEMPTS="3"
export SPAKKY_KAFKA__RETRY__INITIAL_INTERVAL="1.0"
export SPAKKY_KAFKA__RETRY__MULTIPLIER="2.0"
export SPAKKY_KAFKA__RETRY__MAX_INTERVAL="60.0"
export SPAKKY_KAFKA__RETRY__MODE="blocking"
export SPAKKY_KAFKA__SUBSCRIBER_RETRY='{"search-index": {"max_attempts": 5}}'
export SPAKKY_KAFKA__DEAD_LETTER_DELIVERY_TIMEOUT="10.0"
export SPAKKY_KAFKA__REDRIVE_TIMEOUT="10.0"
```

### 발행·종료 시간 제한 (선택)

```bash
export SPAKKY_KAFKA__PRODUCER_CLOSE_TIMEOUT="10.0"
export SPAKKY_KAFKA__TOPIC_CREATION_TIMEOUT="10.0"
export SPAKKY_KAFKA__PRODUCER_DELIVERY_TIMEOUT="10.0"
```

### Consumer 설정 덧붙이기 (선택)

`max.poll.interval.ms`처럼 프레임워크가 정하지 않는 librdkafka consumer 설정은 JSON
환경변수로 덧붙입니다. 키는 librdkafka 이름이고 값은 문자열·정수·실수·불리언입니다.

```bash
# 모든 구독자의 consumer에 덧붙임
export SPAKKY_KAFKA__CONSUMER_OVERRIDES='{"max.poll.interval.ms": 900000}'
# 이름이 report-builder인 구독자의 consumer에만 덧붙임
export SPAKKY_KAFKA__SUBSCRIBER_CONSUMER_OVERRIDES='{"report-builder": {"max.poll.interval.ms": 1800000}}'
```

구독자 consumer의 설정은 `consumer_configuration_dict` → `consumer_overrides` →
`subscriber_consumer_overrides[구독자]` 순서로 덮어쓰고, `group.id`는 마지막에 프레임워크가
정합니다. 이름 없는 구독자는 `consumer_overrides`만 받습니다. redrive consumer도 같은 값을
받고 `group.id`만 redrive group으로 정해집니다. producer와 admin client에는 적용되지
않습니다.

`group.id`, `enable.auto.commit`, `auto.offset.reset`은 프레임워크가 동작의 전제로 쓰는
값이라 어느 override에 넣어도 설정 로딩이 `ValidationError`(`reserved_consumer_override`)로
거부합니다. `auto.offset.reset`은 `SPAKKY_KAFKA__AUTO_OFFSET_RESET`으로 정합니다.

> **Breaking change**: `max_handler_retries`(`SPAKKY_KAFKA__MAX_HANDLER_RETRIES`)는
> 제거되었습니다. 별칭은 없으며, 남아 있는 환경변수는 무시됩니다. 종전의
> `max_handler_retries=N`은 `SPAKKY_KAFKA__RETRY__MAX_ATTEMPTS=N+1`에 해당합니다(시도
> 횟수는 첫 전달을 포함). 또한 재시도는 이제 모든 핸들러가 아니라 실패한 핸들러만 다시
> 실행합니다.
>
> **Breaking change**: 토픽 생성 오류를 더 이상 무시하지 않습니다. 필요한 토픽이 없고
> `CreateTopics` 권한도 없으면 consumer 시작이 실패합니다 — [구독자](#구독자-subscriber)의
> "토픽 생성 권한" 참조.

## 전달 의미 (at-least-once)

`KafkaConnectionConfig`는 producer 설정과 consumer 설정을 분리하여 각각의 안전한
기본값을 프레임워크가 고정합니다. 환경변수로 덮어쓸 수 있는 항목이 아닙니다(consumer의
그 밖의 설정은 [Consumer 설정 덧붙이기](#consumer-설정-덧붙이기-선택) 참조).

| 속성 | 대상 | 고정 값 | 결과 |
|------|------|--------|------|
| `producer_configuration_dict` | `confluent_kafka.Producer` (이벤트 발행 + dead-letter 발행) | `enable.idempotence=true`, `acks=all` | 한 producer 세션의 재시도가 중복 발행·파티션 내 재정렬을 만들지 않고, 승인된 이벤트가 파티션 리더 장애를 견딤 |
| `async_producer_configuration_dict` | `aiokafka.AIOKafkaProducer` | `enable_idempotence=True`, `acks="all"` | 같은 값을 aiokafka 키 이름으로 표현 |
| `consumer_configuration_dict` | `confluent_kafka.Consumer`, `AIOConsumer` | `enable.auto.commit=false` | offset이 핸들러 결과에 따라서만 전진. 구독자별 `group.id`는 `subscriber_consumer_configuration()`이 덮어씀. 이 키와 `auto.offset.reset`은 override로 바꿀 수 없음 |
| `connection_configuration_dict` | `AdminClient` 및 위 3종의 공통 기반 | `client.id`, `bootstrap.servers`, SASL/TLS | 클러스터 접속 정보만 담음 |

`AsyncKafkaEventTransport`는 producer를 애플리케이션 수명 동안 하나로 유지하므로, 멱등
producer의 시퀀스 번호가 그 수명 내내 이어집니다. 따라서 위 `enable_idempotence` 설정이
서로 다른 `send` 호출 사이에서도 중복 발행과 파티션 내 재정렬을 막습니다. 발행마다
producer를 새로 만들면 시퀀스가 초기화되어 이 보장이 성립하지 않습니다 — 자세한 수명주기는
아래 "Producer 수명주기"를 참고하십시오.

Consumer는 구독자의 핸들러를 모두 실행한 뒤 그 결과(`spakky.event.delivery`의
`DeliveryOutcome`)를 offset 동작으로 옮깁니다.

| 전달 결과 | offset 처리 |
|-----------|------------|
| 모든 핸들러 성공 | 커밋 후 다음 메시지로 진행 |
| 실패, 시도 남음 (`blocking`) | 커밋하지 않고 파티션을 멈춘 뒤 실패한 핸들러만 다시 전달 |
| 실패, 시도 남음 (`delayed`) | retry 토픽 발행이 확인되면 커밋. 확인되지 않으면 `blocking`처럼 대기 |
| 시도 소진·재시도 불가·역직렬화 실패 | 구독자의 dead-letter 토픽 발행이 확인되면 커밋. 확인되지 않으면 그 메시지로 `seek` 되감기 |
| `EventDeferredError` | 커밋하지 않고 시도 횟수 없이 대기 |
| AuthContext DENY / snapshot CHALLENGE | warning 로그 후 그 핸들러를 건너뜀. 재시도해도 같은 결정임 |
| 본문 없는 메시지 | warning 로그 후 커밋. 처리할 대상이 없음 |
| 검증 provider 장애 | 예외를 전파하여 그 구독자의 poll 루프를 중단. 커밋하지 않았으므로 재시작 시 그 메시지부터 다시 처리. 다른 구독자는 계속 진행 |

**offset은 실패가 다른 곳에 저장된 뒤에만 전진합니다.** dead-letter 발행이 실패했는데
커밋해 버리면 그 이벤트의 마지막 사본이 사라집니다. 그래서 발행 실패는 커밋 대신 되감기로
이어집니다.

**커밋을 건너뛰는 것만으로는 재처리가 성립하지 않습니다.** `enable.auto.commit=false`는
브로커 커밋만 끄고 consumer의 소비 위치는 poll마다 전진합니다. 되감지 않으면 뒤따르는
메시지의 성공 커밋이 실패한 메시지의 offset을 지나쳐 버려 그 메시지는 rebalance나
재시작으로도 돌아오지 않습니다. `seek` 되감기가 재처리를 성립시키는 수단입니다.

전달 의미는 at-least-once이므로 **같은 이벤트가 두 번 이상 전달될 수 있습니다.** 이벤트
핸들러는 멱등해야 합니다. `@Idempotent()`(`spakky.event.idempotency`)를 붙이거나, 이미
처리한 이벤트 식별자를 저장하거나 upsert로 반영하는 방식이 필요합니다.

커밋과 되감기 실패는 로그로 남기고 삼킵니다. consumer 루프는 background service 스레드
(비동기는 asyncio 태스크)에서 돌기 때문에, 커밋 실패 예외를 전파하면 애플리케이션은 살아
있는 채로 그 구독자의 구독이 멈춥니다.

메시지 단위 동기 커밋은 브로커 왕복을 한 번씩 추가합니다. 처리량이 커밋 지연에 지배되는
워크로드라면 파티션 수를 늘려 consumer를 병렬화합니다.

## 사용법

### 이벤트 발행

```python
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.event.event_publisher import IEventPublisher
from spakky.core.pod.annotations.pod import Pod

class UserCreatedEvent(AbstractIntegrationEvent):
    user_id: int
    email: str

@Pod()
class UserService:
    def __init__(self, publisher: IEventPublisher) -> None:
        self.publisher = publisher

    def create_user(self, email: str) -> User:
        user = User(email=email)
        self.publisher.publish(UserCreatedEvent(user_id=user.id, email=email))
        return user
```

### 이벤트 수신

```python
from spakky.event.stereotype.event_handler import EventHandler, on_event

@EventHandler()
class UserEventHandler:
    def __init__(self, notification_service: NotificationService) -> None:
        self.notification_service = notification_service

    @on_event(UserCreatedEvent)
    async def on_user_created(self, event: UserCreatedEvent) -> None:
        await self.notification_service.send_welcome_email(event.email)
```

### 비동기 변형

비동기 애플리케이션에서는 `IAsyncEventPublisher`를 사용합니다:

```python
from spakky.event.event_publisher import IAsyncEventPublisher

@Pod()
class AsyncUserService:
    def __init__(self, publisher: IAsyncEventPublisher) -> None:
        self.publisher = publisher

    async def create_user(self, email: str) -> User:
        user = User(email=email)
        await self.publisher.publish(UserCreatedEvent(user_id=user.id, email=email))
        return user
```

## 분산 트레이싱

`spakky-tracing`은 필수 의존성으로 자동 설치됩니다. `ITracePropagator`가 컨테이너에 등록되어 있으면 이벤트 발행/소비 시 `TraceContext`가 자동으로 전파됩니다.

- **발행 측**: `DirectEventBus`(Outbox를 쓰면 `OutboxEventBus`)가 현재 `TraceContext`를 헤더에 주입하고, `IEventTransport.send()`가 그 헤더를 Kafka 메시지 헤더로 보냅니다
- **소비 측**: 수신 메시지에서 `TraceContext`를 추출하여 자식 스팬을 생성합니다
- 헤더가 없으면 새로운 루트 트레이스를 시작합니다
- `IEventTelemetry` 구현체(예: `spakky-opentelemetry`)가 컨테이너에 있으면 핸들러 호출마다 처리 스팬을 남깁니다. 이때 처리 스팬의 부모는 발행 스팬입니다
- `spakky-saga`처럼 `IDeliveryListener`를 등록한 플러그인이 있으면 전달 시도가 끝날 때마다 결과를 알립니다. listener가 예외를 내면 offset을 커밋하지 않고 그 구독자의 소비를 멈춥니다

## AuthContext 스냅샷 소비

`spakky-auth` 보호 decorator가 붙은 Kafka event handler는 raw bearer token을
받지 않습니다. Consumer는 사용자 handler 호출 직전에
`x-spakky-auth-context-snapshot` 또는 `spakky.auth.context_snapshot` Kafka header의
signed `AuthContextSnapshot`을 `IAuthContextSnapshotVerifier`로 검증하고,
`ApplicationContext`에 `AuthContext`를 seed합니다.

- snapshot 검증은 `KafkaPostProcessor`가 message별 `clear_context()`를 수행한 뒤,
  사용자 handler를 호출하기 전에 실행됩니다.
- missing, invalid, expired snapshot은 보호된 handler를 호출하지 않는 CHALLENGE
  fail-closed로 처리하며 Kafka consumer loop는 메시지를 처리 완료로 둡니다.
- 보호 요구사항 DENY도 handler 호출을 완료 처리하여 offset poison loop를 만들지
  않습니다.
- verifier provider unavailable은 ERROR로 전파되어 consumer route에서 삼키지 않고
  broker/runtime retry 정책에 맡깁니다.
- 기존 `traceparent` header와 event payload 역직렬화 의미는 그대로 유지됩니다.

## 구독자 (subscriber)

구독자는 이벤트 스트림을 독립적으로 읽는 단위입니다. `@EventHandler(subscriber=...)`로
이름을 주면 그 클래스의 integration handler는 그 구독자에 속합니다. 구독자마다 자기
consumer group(=자기 offset), 자기 재시도 상태, 자기 dead-letter 토픽을 가지므로 한
구독자의 실패나 지연이 다른 구독자에 영향을 주지 않습니다. 같은 구독자의 핸들러는 한
메시지에 대해 함께 실행되며, 한 핸들러가 실패해도 나머지는 실행됩니다.

```python
from spakky.event.stereotype.event_handler import EventHandler, on_event

@EventHandler(subscriber="billing")
class BillingHandler:
    @on_event(OrderPlacedEvent)
    async def charge(self, event: OrderPlacedEvent) -> None: ...

@EventHandler(subscriber="shipping")
class ShippingHandler:
    @on_event(OrderPlacedEvent)
    async def ship(self, event: OrderPlacedEvent) -> None: ...
```

`subscriber`를 생략한 핸들러는 이름 없는 구독자에 속하며, 종전과 같은 group id와
dead-letter 토픽을 씁니다. 구독자 이름 규칙(허용 문자, 예약된 이름)과 한 메시지에서 핸들러
결과가 섞였을 때의 판정 순서는 모든 브로커에 공통이며
[Integration Event 전달 계약](../../docs/guides/events.md#integration-event-전달-계약)을 따릅니다.

| 자원 | 이름 없는 구독자 | 구독자 `s` |
|------|------------------|------------|
| consumer group | `<group_id>` | `<group_id>.s` |
| dead-letter 토픽 | `<topic><dead_letter_topic_suffix>` (예: `OrderPlacedEvent.dlt`) | `<topic>.s<dead_letter_topic_suffix>` (예: `OrderPlacedEvent.billing.dlt`) |
| retry 토픽 (그 구독자의 `mode`가 `delayed`일 때만) | `<topic><retry_topic_suffix>` (예: `OrderPlacedEvent.retry`) | `<topic>.s<retry_topic_suffix>` (예: `OrderPlacedEvent.billing.retry`) |
| redrive group | `<group_id>.redrive` | `<group_id>.s.redrive` |

같은 이름을 `KafkaConnectionConfig.subscriber_group_id()` / `dead_letter_topic()` /
`retry_topic()` / `redrive_group_id()`로 계산할 수 있습니다. 구독자의 토픽은 consumer
시작 시 이벤트 토픽과 함께 자동 생성됩니다.

운영 시 유의점:

- 새 구독자는 커밋된 offset이 없는 새 consumer group이므로 `auto_offset_reset`
  (`earliest`/`latest`/`none`)에 따라 읽기 시작합니다. 기존 핸들러에 `subscriber`를 새로
  붙이는 것도 group이 바뀌는 것이므로 같은 규칙이 적용됩니다.
- 구독자마다 consumer client 하나와 retry·dead-letter용 producer client 하나, 그리고 poll
  루프 하나(동기는 스레드, 비동기는 asyncio 태스크)가 추가됩니다.
- 핸들러 이름은 dead-letter 메타데이터와 멱등 키에 기록됩니다. 기본값은
  `<클래스>.<메서드>`이며, 메서드 이름을 바꿀 가능성이 있으면
  `@on_event(OrderPlacedEvent, name="charge")`로 고정합니다.
- 한 구독자·이벤트 조합의 핸들러는 모두 동기이거나 모두 비동기여야 합니다.
- **토픽 생성 권한**: consumer는 시작할 때 없는 토픽을 만들고 브로커의 응답을 기다립니다.
  다른 consumer가 먼저 만든 경우(`TOPIC_ALREADY_EXISTS`)를 제외한 생성 오류는 시작을
  실패시킵니다. `CreateTopics` 권한이 없는 클러스터에서는 `<topic>`,
  `<topic>[.<subscriber>]<dead_letter_topic_suffix>`, 그리고 `delayed` 모드라면
  `<topic>[.<subscriber>]<retry_topic_suffix>`를 미리 만들어 두어야 합니다. 필요한 토픽이
  모두 있으면 생성을 요청하지 않습니다.

## 재시도

`retry`(`spakky.event.retry.RetryPolicy`)가 구독자마다 독립적으로 적용됩니다.

| 필드 | 환경변수 | 기본값 | 설명 |
|------|---------|--------|------|
| `retry.max_attempts` | `SPAKKY_KAFKA__RETRY__MAX_ATTEMPTS` | `1` | 첫 전달을 포함한 총 시도 횟수. `1`이면 재시도 없이 dead-letter |
| `retry.initial_interval` | `SPAKKY_KAFKA__RETRY__INITIAL_INTERVAL` | `0.0` | 두 번째 시도 전 대기 (초) |
| `retry.multiplier` | `SPAKKY_KAFKA__RETRY__MULTIPLIER` | `2.0` | 실패할 때마다 대기에 곱하는 배수 |
| `retry.max_interval` | `SPAKKY_KAFKA__RETRY__MAX_INTERVAL` | `60.0` | 대기 상한 (초) |
| `retry.mode` | `SPAKKY_KAFKA__RETRY__MODE` | `blocking` | `blocking` 또는 `delayed` |

재시도는 **아직 성공하지 못한 핸들러만** 다시 실행합니다. 역직렬화할 수 없는 본문과
`AbstractNonRetryableEventError`를 상속한 실패는 남은 시도와 무관하게 바로 dead-letter로
갑니다. `EventDeferredError`는 시도 횟수를 쓰지 않고 `retry_after`만큼 기다립니다.

| 모드 | 동작 | 순서 | 재시도 상태 |
|------|------|------|-------------|
| `blocking` | offset을 커밋하지 않고 그 파티션을 대기 시간만큼 멈춘 뒤 같은 메시지를 다시 전달 | 파티션 내 순서 유지. 뒤 메시지는 기다림 | consumer 메모리 |
| `delayed` | 원본 본문·key·헤더에 재시도 상태를 더해 구독자의 retry 토픽에 발행하고, 배달이 확인되면 원본 offset을 커밋. 같은 consumer가 retry 토픽도 읽으며, 때가 안 된 레코드는 그 retry 파티션만 멈춤 | 뒤 메시지가 먼저 처리됨 (순서 포기, 처리량 유지) | 레코드 헤더 |

- `blocking` 모드의 재시도 상태는 메모리에만 있으므로, 프로세스가 죽거나 파티션이
  재할당되면 그 메시지는 첫 시도로 다시 전달되고 이미 성공한 핸들러도 다시 실행됩니다.
  핸들러에 `@Idempotent()`(`spakky.event.idempotency`)를 붙여 두면 이미 처리한 이벤트를
  건너뜁니다.
- `delayed` 모드의 retry 레코드는 `x-spakky-delivery-attempt`,
  `x-spakky-delivery-pending-handlers`, `x-spakky-delivery-not-before`(실행 가능 시각,
  epoch 초) 헤더와 원본 좌표 헤더를 싣습니다. retry 레코드 발행이 확인되지 않으면 원본을
  커밋하지 않고 `blocking`과 같은 방식으로 제자리에서 기다립니다. 재시도는 예정 시각보다
  늦어질 수는 있어도 빨라지지는 않습니다.
- retry 토픽은 그 구독자만 쓰므로, 구독자의 group이 커밋한 offset이 없는 retry 파티션은
  `auto_offset_reset`과 무관하게 **처음부터** 읽습니다. `latest`로 운영해도 재시작 전에
  발행되고 아직 소비되지 않은 retry 레코드를 건너뛰지 않습니다. 이벤트 토픽은 계속
  `auto_offset_reset`을 따릅니다. 이 판단을 위해 할당 시점에 커밋된 offset을 조회하며,
  조회에 실패하면 그 구독자의 poll 루프를 오류로 끝냅니다(`earliest`에서는 조회하지
  않습니다). `group_id`를 바꾸면 새 group은 retry 토픽에 남아 있는 레코드를 처음부터 다시
  전달받습니다.
- `delayed`에서 `blocking`으로 되돌리면 retry 토픽을 더 이상 읽지 않습니다. 전환 전에
  retry 토픽이 비었는지 확인하십시오.


### 구독자마다 다른 재시도

`retry`는 모든 구독자의 바탕입니다. 구독자마다 다른 재시도가 필요하면 코드에서
`@EventHandler(retry=...)`로 선언하거나, 배포 설정의 `subscriber_retry`로 줍니다.
한 구독자의 정책은 다음 순서로 **필드마다** 덮어 정합니다
(`KafkaConnectionConfig.subscriber_retry_policy(subscriber, declared)`).

1. `retry`(`SPAKKY_KAFKA__RETRY__*`)가 바탕입니다.
2. 그 위에 `@EventHandler(retry=...)`가 **명시한 필드**를 덮습니다.
3. 그 위에 `subscriber_retry[구독자 이름]`이 **명시한 필드**를 덮습니다.

"명시한 필드"는 pydantic의 `model_fields_set`입니다. `RetryPolicy`의 모든 필드에
기본값이 있으므로, 통째로 바꾸면 `max_attempts`만 준 설정이 `mode`를 `blocking`으로
되돌립니다. 필드마다 덮기 때문에 코드에는 순서 요구(`mode`)만 적고 횟수와 간격은 배포
설정에 둘 수 있습니다.

```python
from spakky.event.retry import RetryMode, RetryPolicy
from spakky.event.stereotype.event_handler import EventHandler, on_event


@EventHandler(subscriber="search-index", retry=RetryPolicy(mode=RetryMode.DELAYED))
class SearchIndexHandler:
    @on_event(OrderPlacedEvent)
    async def index(self, event: OrderPlacedEvent) -> None: ...
```

```bash
# 횟수와 간격은 배포 설정에서 준다. 이름 없는 구독자의 키는 "" 이다.
export SPAKKY_KAFKA__SUBSCRIBER_RETRY='{"search-index": {"max_attempts": 5, "initial_interval": 1.0}}'
```

- 구독자 하나의 정책은 그 구독자의 모든 이벤트에 같습니다. 구독자마다 worker가 하나이기
  때문입니다. retry 토픽도 그 구독자의 `mode`가 `delayed`일 때만 만들고 읽습니다.
- 같은 구독자 이름의 클래스가 여럿이면 `retry`를 주지 않은 클래스는 그 구독자에 선언된
  값을 따릅니다. 서로 다른 값을 선언하면 등록할 때
  `ConflictingSubscriberRetryPolicyError`(`spakky.event.subscription`)로 실패합니다.
- `subscriber_retry`는 JSON으로만 줍니다. `__`로 나눈 키
  (`SPAKKY_KAFKA__SUBSCRIBER_RETRY__<이름>__...`)는 쓰지 않습니다. 구독자 이름이 될 수
  없는 키는 설정을 읽을 때 거부됩니다.
- `retry` 선언과 `subscriber_retry`를 모두 주지 않으면 모든 구독자가 `retry`를 씁니다.

## 처리 실패 메시지 (dead-letter)

시도 횟수를 다 쓴 메시지, 재시도로 고칠 수 없는 실패, 역직렬화할 수 없는 본문은 **그
구독자의** dead-letter 토픽으로 갑니다. 다른 구독자의 진행과 dead-letter 토픽에는 영향이
없습니다. 원본 본문과 key는 바이트 그대로 전달하고, 원본 헤더는 consumer가 읽은 문자열
형태로 함께 싣습니다(값이 없거나 UTF-8 문자열이 아닌 헤더는 제외). 여기에 다음 헤더를
덧붙입니다.

| 헤더 | 값 |
|------|-----|
| `x-spakky-dead-letter-original-topic` / `-partition` / `-offset` / `-timestamp` | 이벤트 토픽에서의 원본 좌표 (retry 토픽을 거쳐도 유지) |
| `x-spakky-dead-letter-consumer-group` | 포기한 구독자의 consumer group |
| `x-spakky-dead-letter-exception-type` / `-exception-message` | 첫 번째 실패 핸들러의 예외 |
| `x-spakky-dead-letter-original-destination` | 이벤트 이름(토픽) |
| `x-spakky-dead-letter-subscriber` | 구독자 이름 (이름 없는 구독자는 빈 문자열) |
| `x-spakky-dead-letter-failures` | 성공하지 못한 핸들러별 `handler`, `exception_type`, `exception_message`, `retryable`의 JSON 배열 |
| `x-spakky-dead-letter-attempts` | 포기할 때까지의 시도 횟수 |
| `x-spakky-dead-letter-failed-at` | 마지막 시도가 끝난 시각 (ISO 8601) |

아래 다섯 헤더는 모든 브로커가 공통으로 쓰는 `spakky.event.delivery.DeadLetter`
메타데이터이며 `DeadLetter.from_headers()`로 읽을 수 있습니다.

retry·dead-letter 레코드 발행은 `dead_letter_delivery_timeout`(기본 10초)까지만 배달을
기다립니다. **offset은 그 레코드가 브로커에 도달한 것이 확인된 뒤에만 전진합니다.** 크기
제한 초과·producer 큐 포화·브로커 거절·시간 초과는 오류 로그를 남기고, dead-letter는
커밋 대신 그 메시지로 되감아 다시 받습니다. 비동기 경로에서 배달 확인이 시간 안에 오지
않은 경우는 확정 실패와 구분해 "unconfirmed"로 기록합니다 — 그 레코드는 나중에 배달될 수
있어 dead-letter 토픽에 중복이 생길 수 있습니다.

## Redrive

`KafkaEventConsumer`는 `IEventRedriver`를, `AsyncKafkaEventConsumer`는
`IAsyncEventRedriver`(`spakky.event.redrive`)를 구현합니다. redrive는 dead letter를 **실패한
구독자에게만**, 그리고 **실패로 기록된 핸들러에게만** 다시 전달합니다. 같은 이벤트의 다른
구독자는 그 메시지를 다시 받지 않습니다.

```python
from spakky.event.redrive import IAsyncEventRedriver, RedriveResult

@Pod()
class BillingOperations:
    def __init__(self, redriver: IAsyncEventRedriver) -> None:
        self._redriver = redriver

    async def redrive_billing(self) -> RedriveResult:
        return await self._redriver.redrive(
            OrderPlacedEvent, subscriber="billing", limit=100
        )
```

- redrive는 구독자의 dead-letter 토픽을 전용 group(`<구독자 group>.redrive`)으로 읽으며,
  그 group이 커밋한 offset(없으면 토픽의 처음)부터 **호출이 시작될 때의 끝 offset까지만**
  읽습니다. `auto_offset_reset`의 영향을 받지 않습니다. `limit`은 이번 호출에서 가져갈 최대
  건수입니다(`None`이면 시작 시점에 쌓여 있던 전부).
- dead letter마다 한 번 시도합니다. 실패했던 핸들러가 모두 끝나면 그 레코드의 offset을
  커밋해 소비 처리하고 `succeeded`로 셉니다.
- 다시 실패하면 새 메타데이터(누적 시도 횟수, 이번에 실패한 핸들러)로 dead-letter 토픽
  끝에 다시 발행한 뒤 원래 레코드의 offset을 커밋하고 `failed`로 셉니다. Kafka는 중간
  레코드만 남겨 둘 수 없으므로, 이렇게 해야 뒤에 있는 dead letter를 계속 처리하면서도
  실패한 것을 다음 redrive에 남길 수 있습니다. 재발행이 확인되지 않으면 커밋하지 않고 그
  호출을 멈춥니다.
- 새 메타데이터 헤더가 없는 예전 dead letter는 그 구독자의 모든 핸들러를 실행합니다.
- 실패로 기록된 핸들러가 더 이상 등록되어 있지 않으면(이름 변경·삭제) 그 dead letter는
  성공으로 소비되지 않고 `failed`로 남습니다.
- 한 consumer의 redrive는 한 번에 하나씩 실행됩니다. 여러 프로세스에서 같은 구독자를
  동시에 redrive하면 같은 dead letter가 두 번 전달될 수 있으므로 핸들러 멱등성이
  전제입니다.
- 브로커가 `redrive_timeout`(기본 10초) 동안 dead letter를 내주지 않으면 그때까지의
  결과를 돌려주고 멈춥니다.
- redrive 중 인증 provider 장애는 호출자에게 전파되고 그 dead letter는 커밋되지 않습니다.

## Producer 수명주기

- 두 transport 모두 producer를 하나만 두고 재사용합니다. 비동기 transport는 `IAsyncService`로 등록되어 애플리케이션이 서비스를 시작할 때 `AIOKafkaProducer`를 열고 종료할 때 닫습니다. 시작 시점에 브로커에 연결하지 못하면 `app.start()`가 실패합니다.
- `send()`는 레코드를 producer에 넘기고 broker 응답을 기다리지 않으므로 연속 발행이 한 배치로 묶입니다. 배치 끝에서 호출하는 `flush()`가 배치를 내보내고 결과를 확정합니다. `DirectEventBus`는 발행 1건마다, outbox relay는 배치 1개마다 `flush()`를 호출합니다.
- 동기·비동기 `send()`는 producer가 즉시 보고한 레코드 크기 거부만 `EventDeliveryRejectedError`로 올립니다. `flush()`도 동기 delivery callback의 `MSG_SIZE_TOO_LARGE`와 비동기 delivery future의 `MessageSizeTooLargeError`만 같은 공통 예외로 변환합니다. 동기 경로의 로컬 producer 큐 포화(`BufferError`)·그 밖의 `KafkaException`, 비동기 connection·timeout 오류를 포함한 나머지 실패는 원래 client 예외 타입을 보존하며, 한 배치에 두 종류가 섞이면 transport 장애를 우선합니다. 이 구분으로 영구적이고 특정 레코드에 귀속되는 거부만 호출자의 retry 예산을 소모합니다.
- 비동기 `flush()`가 확정하는 대상은 **그 발행자가 넘긴 레코드**입니다. 여러 발행자가 같은 transport Pod를 동시에 쓰더라도 한 발행자의 flush가 다른 발행자의 거부를 대신 받거나 삼키지 않습니다. 따라서 한 배치의 `send`와 `flush`는 같은 실행 문맥(asyncio 태스크)에서 호출해야 하며, event bus와 outbox relay가 그렇게 호출합니다.
- 애플리케이션이 transport를 시작하기 전이나 종료한 뒤의 비동기 발행은 `EventTransportNotRunningError`로 거부됩니다. outbox relay는 이 에러를 전달 실패와 구분하여 retry count를 올리지 않고 배치를 그대로 남깁니다.
- aiokafka는 producer를 생성한 event loop에 묶으므로, 다른 loop(HTTP 요청 핸들러·테스트)에서 발행하면 transport가 producer의 loop로 호출을 넘깁니다.
- 토픽으로 처음 보낼 때 transport가 토픽을 조회하고, 없으면 `number_of_partitions`와 `replication_factor`로 만듭니다. 조회와 생성은 합쳐서 `topic_creation_timeout`(기본 10초)까지만 브로커를 기다립니다. 브로커가 그 안에 답하지 않으면 `send()`가 `KafkaException`(코드 `_TIMED_OUT`)으로 실패하고 레코드를 producer에 넣지 않습니다. 브로커가 있다고 확인한 토픽은 다시 조회하지 않습니다. 그래서 transport가 실행되는 동안 토픽을 지우면 transport는 그 토픽을 다시 만들지 않습니다. 다른 client가 같은 때에 만든 토픽은 있는 토픽으로 봅니다. 브로커가 생성을 거부하면(권한 부족 등) 오류 로그를 남기고 레코드는 그대로 보냅니다. 이 토픽은 확인한 것으로 기록하지 않아서 다음 `send()`가 다시 조회합니다.
- 비동기 transport는 토픽 조회와 생성을 worker 스레드에서 돌립니다. confluent-kafka의 `AdminClient`는 브로커가 답할 때까지 부른 스레드를 막기 때문입니다. 그래서 조회가 브로커를 기다리는 동안에도 이벤트 루프는 다른 태스크와 애플리케이션의 정지를 처리합니다.
- 배치 끝의 `flush()`는 `producer_delivery_timeout`(기본 10초)까지만 브로커를 기다립니다. 그 안에 브로커가 모든 레코드를 받았다고 답하지 않으면 transport 장애로 실패합니다. 동기 transport는 `KafkaException`(코드 `_TIMED_OUT`)을, 비동기 transport는 `KafkaTimeoutError`를 올립니다. 이 제한이 없으면 비동기 멱등 producer는 브로커가 답할 때까지, 동기 producer는 librdkafka의 `message.timeout.ms`(기본 300초)가 레코드를 만료시킬 때까지 기다립니다. 실패한 배치의 레코드는 producer에 남아 있어서 브로커가 돌아오면 나중에 도착할 수 있습니다. outbox relay는 실패한 배치를 다시 보내므로 이 레코드는 두 번 도착할 수 있습니다(at-least-once).
- 비동기 `send()`는 레코드를 producer에 넘기는 단계도 `producer_delivery_timeout`까지만 기다립니다. producer는 토픽의 metadata가 없거나 버퍼가 찼을 때만 이 단계에서 기다립니다. 시간을 넘기면 `KafkaTimeoutError`로 실패하고, 그 레코드는 보내지 않습니다.
- 애플리케이션을 멈출 때 producer가 브로커를 기다리는 시간은 `producer_close_timeout`(기본 10초)으로 제한합니다. 동기 transport는 마지막 `flush()`를 이 시간까지만 기다립니다. 비동기 transport는 남은 레코드를 보내는 단계와 producer를 닫는 단계가 이 시간 하나를 나눠 씁니다. 이 시간 안에 닫히지 않으면 남은 레코드를 버리고 producer의 sender 태스크를 취소해 태스크가 남지 않게 한 뒤, producer가 닫히기를 1초 더 기다립니다. 이때 producer는 브로커를 기다리지 않고 자기 태스크가 끝나기만 기다립니다. 그래도 닫히지 않으면 연결을 직접 닫습니다. 그래서 브로커가 답하지 않으면 비동기 transport의 정지는 이 시간에 1초와 연결을 닫는 시간을 더한 만큼 걸립니다. 정지 도중 호출한 쪽이 취소되면 남은 레코드를 버리고 sender를 취소한 뒤 producer가 닫히기를 1초까지만 기다리고, 연결을 닫은 다음 취소를 다시 올립니다. 그때까지 브로커가 받았다고 답하지 않은 레코드는 버리고 그 수를 오류 로그로 남깁니다. aiokafka의 멱등 producer는 이미 보낸 배치를 브로커가 답할 때까지 재시도하고, `flush()`와 `stop()`에는 시간 제한이 없어서 이 제한이 없으면 브로커 장애 중의 정지가 끝나지 않습니다. 구독자 worker의 producer는 같은 방식으로 `dead_letter_delivery_timeout`까지 기다립니다.
- 두 transport는 애플리케이션의 정지 신호를 받습니다. 정지 신호가 온 뒤에는 배치 `flush()`와 토픽 조회가 `producer_delivery_timeout`·`topic_creation_timeout`을 다 기다리지 않고 0.05초 안에 `EventTransportNotRunningError`로 끝납니다. `send()`는 아직 확인하지 않은 토픽을 새로 조회하지 않고 같은 에러로 거부합니다. 이미 확인한 토픽으로는 정지 중에도 보냅니다. `flush()`가 그만둔 레코드는 producer에 남아 있어서, 정지의 마지막 flush가 `producer_close_timeout` 안에 보낼 수 있습니다.
- retry·dead-letter 발행은 구독자별 worker가 자기 producer로 수행하므로 위 수명주기와 무관합니다.

### 정지의 최악 시간 { #shutdown-bound }

애플리케이션은 서비스를 시작한 순서의 반대로 하나씩 멈춥니다. 그래서 브로커가 답하지 않을 때 정지에 걸리는 시간은 아래 항목의 합입니다. 기호의 뜻은 다음과 같습니다.

- `T_c` = `producer_close_timeout`, `T_dl` = `dead_letter_delivery_timeout`, `T_p` = `poll_timeout`
- `N` = 구독자 worker의 수(이름 있는 구독자마다 하나, 이름 없는 구독자 하나)
- `H` = 정지 신호를 받을 때 worker가 처리하던 메시지의 handler 시간
- `C` = consumer 하나를 닫는 시간. 프레임워크가 제한하지 않습니다.
- `L` = 비동기 producer의 연결을 직접 닫는 시간

| 정지 단계 | 동기 구성 | 비동기 구성 |
|---|---|---|
| outbox relay가 진행 중인 배치를 끝냄 | `0.05` | `0.05` |
| event transport의 producer를 닫음 | `T_c` | `T_c + 1 + L` |
| 구독자 worker의 poll loop가 끝남 | `T_p + H + T_dl` | `T_p + H + T_dl` |
| 구독자 worker의 producer와 consumer를 닫음 | `N·(T_dl + C)` | `N·(T_dl + 1 + L + C)` |

- 동기 구성: `정지 ≤ 0.05 + T_c + (T_p + H + T_dl) + N·(T_dl + C)`
- 비동기 구성: `정지 ≤ 0.05 + (T_c + 1 + L) + (T_p + H + T_dl) + N·(T_dl + 1 + L + C)`

기본값이면 동기 구성은 `21.05 + H + N·(10 + C)`초, 비동기 구성은 `22.05 + H + L + N·(11 + L + C)`초 안에 끝납니다(`T_p` = 1초).

- 정지 신호가 오면 outbox relay는 처리 중인 배치에서 아직 보내지 않은 행을 보내지 않고, `flush()`가 실패한 배치를 한 건씩 다시 보내지도 않습니다. transport는 진행 중인 토픽 조회와 `flush()`를 0.05초 안에 그만둡니다. 보내지 못한 행은 발행 완료로 표시하지 않고 미전송으로 돌려놓아, 다음 기동에서 다시 보냅니다(at-least-once). outbox relay를 쓰지 않으면 이 항은 0입니다.
- 비동기 transport와 비동기 worker의 producer 닫기에 붙는 1초는 sender를 취소한 뒤 producer가 자기 태스크를 끝내기를 기다리는 시간입니다. 이유는 위 `producer_close_timeout` 항목에 있습니다.

## 주요 기능

- **자동 topic 생성**: 이벤트 타입 이름을 기준으로 topic 생성 (구독자별 retry·dead-letter topic 포함)
- **at-least-once 전달**: 멱등 producer + 실패가 저장된 뒤에만 전진하는 명시적 offset 커밋
- **독립 구독자**: `@EventHandler(subscriber=...)`마다 자기 consumer group·재시도·dead-letter topic
- **재시도 정책**: `RetryPolicy`에 따른 횟수·간격·모드(`blocking`/`delayed`), 실패한 핸들러만 재실행
- **Dead-letter 경로**: 처리 실패 메시지를 원본 좌표·실패 핸들러 메타데이터와 함께 구독자의 `.dlt` topic으로 전달
- **Redrive**: dead letter를 실패한 구독자의 실패한 핸들러에게만 다시 전달
- **파티션 키 라우팅**: `AbstractIntegrationEvent.partition_key`를 오버라이드하면 같은 키의 이벤트가 같은 파티션으로 가서 순서가 유지됩니다. 기본값 `None`은 라운드로빈 분산
- **동기/비동기 지원**: 동기 및 비동기 publisher/consumer 모두 지원
- **Background service 패턴**: consumer polling을 background service로 실행
- **Pydantic 직렬화**: 이벤트를 Pydantic으로 직렬화/역직렬화
- **Confluent Kafka client**: 안정적인 `confluent-kafka` library 기반
- **분산 트레이싱**: 서비스 간 trace 전파를 위한 `spakky-tracing` 통합

## 구성 요소

| 컴포넌트 | 설명 |
|-----------|-------------|
| `KafkaEventTransport` | 동기 event transport(`IEventTransport`, `IService`) |
| `AsyncKafkaEventTransport` | 비동기 event transport(`IAsyncEventTransport`, `IAsyncService`) |
| `KafkaEventConsumer` | 동기 event consumer(`IIntegrationEventConsumer`, `IEventRedriver`, background service) |
| `AsyncKafkaEventConsumer` | 비동기 event consumer(`IAsyncIntegrationEventConsumer`, `IAsyncEventRedriver`, background service) |
| `KafkaSubscriberWorker` / `AsyncKafkaSubscriberWorker` | 구독자 하나의 consumer client·poll 루프·재시도·dead-letter·redrive |
| `KafkaConnectionConfig` | 환경변수 기반 설정 |
| `DeadLetterHeaderKey` | dead-letter 메시지에 실리는 원본 좌표·예외 header 키 |
| `KafkaAuthBoundary` | signed `AuthContextSnapshot` 검증 및 `AuthContext` seeding |

## 개발 검증

패키지 단위 검증은 해당 패키지 디렉토리에서 실행합니다.

```bash
uv run ruff format .
uv run ruff check .
uv run pyrefly check
uv run pytest
```

`pytest`는 각 패키지 `pyproject.toml`의 coverage 설정을 사용합니다.

## 라이선스

MIT License

### Event 코어와 로컬 Mediator의 조합

`spakky-event`는 로컬 consumer를 자동 등록하지 않습니다. Kafka는 integration consumer
역할을 제공하고 자신의 구체 consumer에만 handler를 등록합니다. 로컬 domain handler도
필요하면 `spakky-mediator`를 명시적으로 설치·선택합니다. 동기 또는 비동기 handler가
없는 consumer 모드는 구독자 worker를 만들지 않으므로 broker client 없이 정상 종료합니다.

실제 broker 테스트는 기본 testcontainers fixture 또는 명시적인
`SPAKKY_KAFKA_TEST_BOOTSTRAP_SERVERS` 주소를 사용합니다. 이 옵션은 broker I/O를
mock하지 않으며, 독립적인 테스트 broker의 전체 suite를 실행할 때 사용합니다.



### 구독 핸들러가 없는 실행 모드

플러그인은 동기·비동기 소비자를 함께 등록합니다. 한쪽에 등록된 핸들러가 없으면
빈 topic 목록을 Kafka에 구독하지 않습니다. 따라서 발행 전용, 동기 전용, 비동기 전용
애플리케이션도 기본 플러그인의 시작·종료 수명을 그대로 사용할 수 있습니다.

### TLS 신뢰 및 client 인증서

자체 CA와 TLS client 인증서를 쓰는 listener에는 다음 파일 설정을 사용합니다.

```bash
export SPAKKY_KAFKA__SECURITY_PROTOCOL="SSL"
export SPAKKY_KAFKA__SSL_CA_LOCATION="/run/kafka-ca/ca.crt"
export SPAKKY_KAFKA__SSL_CERTIFICATE_LOCATION="/run/kafka-client/user.crt"
export SPAKKY_KAFKA__SSL_KEY_LOCATION="/run/kafka-client/user.key"
```

동기 admin/producer/consumer에는 librdkafka의 `ssl.*.location`으로 전달하고,
비동기 producer와 DLT producer에는 검증을 켠 Python `SSLContext`를 전달합니다.
인증서와 키는 함께 지정해야 하며 TLS 파일을 `PLAINTEXT` 경로에 지정하면 설정을
거부합니다. CA 또는 키 파일의 읽기·검증 실패는 전파되며 평문으로 전환하지 않습니다.
CA 파일을 생략한 `SSL`/`SASL_SSL`은 시스템 신뢰 저장소와 호스트 이름 검증을 사용합니다.
비밀 파일 교체 뒤에는 서비스 lifecycle을 재시작해 새 context를 읽습니다.

### Domain handler와 integration handler의 등록 경계

Kafka post-processor는 `KafkaEventConsumer`/`AsyncKafkaEventConsumer`에 integration
handler를 등록합니다. 명시적 mediator plugin의 `EventMediator`와 동일 컨테이너에
존재해도 generic `IEventConsumer` 선택이 충돌하지 않으며, domain event는 계속
in-process mediator에서 처리합니다. 애플리케이션이 generic consumer를 Kafka로
전역 바인딩해 domain event를 broker로 넘기는 우회는 필요하지 않습니다.

### 일시적인 소비 유예

외부 유지보수 fence처럼 아직 처리하면 안 되는 상태는 handler 실패와 구분할 수 있습니다.
효과를 만들기 전에 (또는 트랜잭션이 rollback되도록) `spakky.event.EventDeferredError`
를 발생시키면 Kafka consumer는 해당 partition을 원래 offset으로 되돌리고 잠시 멈춥니다.
`retry_after`는 초 단위의 유한한 양수이며 기본값은 `1.0`입니다.

```python
from spakky.event import EventDeferredError

if maintenance_pending:
    raise EventDeferredError(retry_after=1.0)
```

유예는 handler 실패 재시도 예산이나 DLT를 사용하지 않고 offset을 commit하지 않습니다.
같은 구독자의 다른 핸들러는 그대로 실행되며, 유예가 끝나면 성공하지 못한 핸들러만 다시
실행됩니다.
다른 partition과 rebalance callback을 위한 poll은 계속됩니다. 재시도 시 원래 offset을
다시 확인하며, revoke/lost/새 assignment에는 이전 소유자의 timer를 버립니다. 종료는
유예 만료나 외부 fence 해제를 기다리지 않으므로 다음 consumer가 미확인 offset부터
재전달받습니다. 그때는 이미 실행된 다른 handler도 다시 실행되므로 멱등이어야 합니다.
이 계약은 handler 내부의 긴 작업이나 무한 대기를 중단시키지는 않습니다. 그런 작업을
유예로 표현하려면 먼저 반환/rollback해야 합니다.

실제 Kafka 회귀는 poll 제한을 6초로 낮추고 35초 이상 유예하는 동안 독립 partition,
재할당, 종료, 재시작 후 원래 순서의 전달과 commit을 검사합니다. 기존 broker를 사용하는
경우 테스트 전용 `SPAKKY_KAFKA_TEST_BOOTSTRAP_SERVERS`를 지정할 수 있습니다.
