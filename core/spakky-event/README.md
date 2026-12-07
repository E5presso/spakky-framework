# Spakky Event

> [Spakky Framework](https://github.com/E5presso/spakky-framework)를 위한 이벤트 계약·발행·handler 제공자 검증 패키지입니다.

## 설치

```bash
pip install spakky-event
```

9.0.0부터 로컬 Domain Event consumer·dispatcher는 별도 `spakky-mediator` 플러그인이 제공합니다. 로컬 처리가 필요하면 다음 패키지도 설치하고 로드합니다. `spakky[event]`만 설치하면 mediator가 포함되지 않습니다.

```bash
pip install "spakky-mediator>=9.0.0"
# 또는 pip install "spakky[mediator]>=9.0.0"
```

기존 앱의 플러그인 선택과 구체 구현 import 변경은 [이벤트 9.0 마이그레이션](../../docs/guides/events-migration.md)을 참고하세요.

## 주요 기능

- **`@EventHandler`**: 이벤트 handler 클래스용 stereotype
- **`@on_event`**: 메서드를 이벤트 handler로 표시하는 decorator
- **타입 안전성**: 이벤트 타입에 대한 타입 힌트 지원
- **비동기 지원**: 이벤트 처리에 async/await 네이티브 지원

## 빠른 시작

### 이벤트 정의

이벤트는 `spakky-domain`의 이벤트 기반 클래스 중 하나를 상속해야 합니다.

- bounded context 내부 이벤트(in-process domain event)에는 `AbstractDomainEvent`를 사용합니다.
- 경계를 넘는 이벤트(message broker integration)에는 `AbstractIntegrationEvent`를 사용합니다.

메시지 브로커 플러그인(RabbitMQ/Kafka)을 사용할 때는 이벤트를 `AbstractIntegrationEvent`로 정의하세요.

```python
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractIntegrationEvent


@immutable
class UserCreatedEvent(AbstractIntegrationEvent):
    user_id: str
    email: str


@immutable
class UserDeletedEvent(AbstractIntegrationEvent):
    user_id: str
```

### EventHandler 생성

`@EventHandler` stereotype과 `@on_event` decorator를 함께 사용합니다.

```python
from spakky.event.stereotype.event_handler import EventHandler, on_event


@EventHandler()
class UserEventHandler:
    def __init__(self, notification_service: NotificationService) -> None:
        self.notification_service = notification_service

    @on_event(UserCreatedEvent)
    async def on_user_created(self, event: UserCreatedEvent) -> None:
        await self.notification_service.send_welcome_email(event.email)

    @on_event(UserDeletedEvent)
    async def on_user_deleted(self, event: UserDeletedEvent) -> None:
        await self.notification_service.send_goodbye_email(event.user_id)
```

### 메시지 브로커 통합

`@EventHandler` stereotype은 Spakky의 message broker 플러그인과 함께 동작합니다.

#### RabbitMQ

```bash
pip install spakky-rabbitmq
```

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins()  # Loads spakky-rabbitmq plugin
    .scan()
    .start()
)
```

#### Kafka

```bash
pip install spakky-kafka
```

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins()  # Loads spakky-kafka plugin
    .scan()
    .start()
)
```

## API 레퍼런스

### 스테레오타입

| 데코레이터 | 설명 |
|-----------|-------------|
| `@EventHandler(subscriber=None, retry=None)` / `@event_handler` | 클래스를 event handler로 표시(`@Pod` 확장). `subscriber`는 통합 이벤트를 독립적으로 읽는 구독자 이름, `retry`는 그 구독자에 선언하는 `RetryPolicy`. `@event_handler`는 인자 없는 형태 |
| `@on_event(EventType, name=None)` | 메서드를 특정 event type의 handler로 표시. `name`은 dead-letter 메타데이터와 멱등 키에 쓰는 처리기 이름(기본 `<클래스>.<메서드>`) |
| `@Idempotent()` / `@idempotent` | handler가 같은 이벤트를 한 번만 처리하도록 표시. 통합 이벤트와, `spakky-mediator`가 전달하는 도메인 이벤트에 적용 |

### 인터페이스

| 인터페이스 | 설명 |
|-----------|-------------|
| `IEventPublisher` / `IAsyncEventPublisher` | Event publish 진입점(type-based routing) |
| `IEventBus` / `IAsyncEventBus` | Integration event send 진입점(Outbox 경계) |
| `IEventTransport` / `IAsyncEventTransport` | 실제 message broker transport. `send`로 payload를 넘기고, 배치 끝에서 `flush`로 전송을 확정합니다. 영구적이고 특정 레코드에 귀속되는 거부만 `EventDeliveryRejectedError`로 통일하며, connection·timeout·queue 등 transport 전체 장애는 client 예외 타입을 보존합니다. 애플리케이션 수명 밖의 발행은 `EventTransportNotRunningError`로 거부됩니다 |
| `IEventConsumer` / `IAsyncEventConsumer` | Handler callback 등록 |
| `IDomainEventConsumer` / `IAsyncDomainEventConsumer` | 로컬 Domain Event handler 등록 역할 |
| `IIntegrationEventConsumer` / `IAsyncIntegrationEventConsumer` | 브로커 Integration Event handler 등록 역할. `register(event, handler, *, subscriber=None, handler_name=None, retry=None)`이며 구현체는 전달 계약을 따릅니다 |
| `IEventRedriver` / `IAsyncEventRedriver` | 구독자의 dead-letter를 그 구독자의 실패한 처리기에만 다시 전달 |
| `IProcessedEventStore` / `IAsyncProcessedEventStore` | 멱등 소비의 처리 기록 저장소 |
| `IEventDispatcher` / `IAsyncEventDispatcher` | In-process handler dispatch |

### 구현체

| 클래스 | 설명 |
|-------|-------------|
| `EventMediator` / `AsyncEventMediator` | 별도 `spakky-mediator` 플러그인이 제공하는 in-process Consumer/Dispatcher |
| `EventPublisher` / `AsyncEventPublisher` | Type-based router(DomainEvent→Mediator, IntegrationEvent→EventBus) |
| `DirectEventBus` / `AsyncDirectEventBus` | 기본 EventBus → EventTransport 위임 구현 |
| `AuthContextSnapshotHeaderInjector` | Event/Outbox outbound header에 signed `AuthContextSnapshot` metadata를 주입하는 helper |
| `EventHandlerRegistrationPostProcessor` | 별도 `spakky-mediator` 플러그인이 domain handler를 자동 등록 |
| `EventHandlerProviderValidationPostProcessor` | 코어에서 handler 종류·동기/비동기에 맞는 consumer 제공자 검증 |

### 전파 metadata

`DirectEventBus`와 `AsyncDirectEventBus`는 `IEventTransport.send(event_name, payload, headers, partition_key)` public signature로 outbound header를 구성하고, 이벤트가 선언한 partition key를 그대로 넘깁니다. 직접 발행은 1건 배치이므로 두 bus는 `send` 직후 `flush`를 호출하여 전송을 확정한 뒤 반환합니다.

| metadata | 조건 | 설명 |
|----------|------|------|
| `traceparent` | `spakky-tracing` propagator 활성 | 기존 W3C tracing header를 보존합니다. |
| `spakky.auth.context_snapshot` | `SPAKKY_AUTH_SNAPSHOT_PROPAGATION_ENABLED=true` + request-scope `AuthContext` + snapshot signer provider | raw bearer token 대신 signed `AuthContextSnapshot` envelope를 전파합니다. |

`Authorization: Bearer ...` 같은 raw bearer credential은 event header로 전파하지 않습니다.

### 타입

| 타입 | 설명 |
|------|-------------|
| `EventRoute` | event routing metadata용 annotation 클래스(`spakky.event.stereotype.event_handler`) |
| `EventHandlerCallback` | 동기 event callback용 type alias(`spakky.event.event_consumer`) |
| `AsyncEventHandlerCallback` | 비동기 event callback용 type alias(`spakky.event.event_consumer`) |

### 에러

| 클래스 | 설명 |
|-------|-------------|
| `AbstractSpakkyEventError` | event operation 기반 error |
| `AuthSnapshotPropagationContextUnavailableError` | snapshot 전파가 활성화되었지만 `ApplicationContext`를 읽을 수 없을 때 발생 |
| `AuthSnapshotPropagationSignerUnavailableError` | snapshot 전파가 활성화되었지만 signer provider가 없을 때 발생 |
| `InvalidMessageError` | message가 malformed일 때 발생 |
| `EventHandlerProviderUnavailableError` | 선언한 handler 역할의 consumer가 없어 기동 실패 |
| `DomainEventDispatcherUnavailableError` | dispatcher 없이 Domain Event 발행 |
| `IntegrationEventTransportUnavailableError` | 기본 EventBus에서 transport 없이 Integration Event 발행 |

## 관련 패키지

| 패키지 | 설명 |
|---------|-------------|
| `spakky-domain` | DDD building block 포함 `AbstractEvent`, `AbstractDomainEvent`, `AbstractIntegrationEvent` |
| `spakky-mediator` | 로컬 Domain Event consumer·dispatcher와 handler 자동 등록 |
| `spakky-rabbitmq` | RabbitMQ transport(`RabbitMQEventTransport`) |
| `spakky-kafka` | Kafka transport(`KafkaEventTransport`) |

## In-process 도메인 이벤트 발행

bounded context 내부 이벤트에는 `AbstractDomainEvent`를 정의하고 같은 publisher 진입점을 사용합니다. 위의 브로커 예제에 사용한 `UserCreatedEvent`는 Integration Event이므로 로컬 dispatch 대상이 아닙니다.

```python
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractDomainEvent
from spakky.event import IAsyncEventPublisher


@immutable
class UserCreated(AbstractDomainEvent):
    user_id: str
    email: str


# event + mediator를 로드한 앱에서 주입받은 publisher 사용
async def publish_user_created(publisher: IAsyncEventPublisher) -> None:
    await publisher.publish(UserCreated(user_id="123", email="test@example.com"))
```

애플리케이션 설정은 [이벤트 시스템 가이드](../../docs/guides/events.md#애플리케이션-설정)를 참고하세요.

### 아키텍처(ISP 준수)

in-process event system은 Interface Segregation Principle을 따릅니다.

- **Consumer**: event handler 등록(`register()` 메서드)
- **Dispatcher**: event를 handler로 dispatch(`dispatch()` 메서드)
- **Mediator**: 두 인터페이스를 단일 구현체로 결합
- **Publisher**: Consumer가 아니라 Dispatcher에만 의존

```mermaid
flowchart TD
    publisher[Publisher]
    dispatcher[Dispatcher]
    mediator["Mediator<br/>Consumer + Dispatcher"]
    handler["EventHandler<br/>@on_event"]

    publisher --> dispatcher
    dispatcher --> mediator
    mediator --> handler
```

## 개발 검증

패키지 단위 검증은 해당 패키지 디렉토리에서 실행합니다.

```bash
uv run ruff format .
uv run ruff check .
uv run pyrefly check
uv run pytest
```

`pytest`는 각 패키지 `pyproject.toml`의 coverage 설정을 사용합니다.

### 인프로세스 이벤트와 후속 작업

Domain Event만 사용하는 앱은 외부 transport 없이 기동할 수 있습니다. Integration Event를 발행할 때는 실제 transport 플러그인이 필요하며, 없으면 `IntegrationEventTransportUnavailableError`가 발생합니다.

트랜잭션 이벤트 Aspect는 커밋과 세션 정리가 끝난 뒤 이벤트를 발행합니다. 중첩된 `@Transactional` 호출에서 바깥에 합쳐진(`Propagation.REQUIRED`) 안쪽은 commit하지 않으므로 발행하지 않고, 가장 바깥이 commit한 뒤 안쪽에서 모은 이벤트까지 한 번 발행합니다. `Propagation.REQUIRES_NEW` 안쪽의 이벤트는 안쪽이 commit한 직후에 발행합니다. rollback만 가능해진 transaction(`TransactionRollbackOnlyError`)은 아무 이벤트도 발행하지 않습니다. 바깥이 끝난 뒤 시작한 자식 task의 `@Transactional`은 자기 transaction을 열어 commit하므로 그 이벤트도 자식의 commit 뒤에 발행됩니다. 발행할 배치와 collector를 먼저 분리하므로 핸들러가 새 `@transactional` 유스케이스를 호출해도 부모 이벤트를 재발행하지 않습니다. 커밋 실패 시 이벤트는 발행하지 않습니다. 인프로세스 이벤트는 영속 메시지 큐를 대신하지 않습니다.

## 명시적인 이벤트 제공자 선택

`spakky-event`는 이벤트 계약·발행·Aspect와 제공자 검증을 소유합니다. 로컬 domain
consumer/dispatcher는 별도 `spakky-mediator` 플러그인을 설치하고 선택해야 합니다.
Kafka/RabbitMQ만 사용하는 서비스에는 로컬 mediator가 자동으로 등록되지 않습니다.
`spakky[event]`도 mediator를 숨겨 설치하지 않습니다.

| 구성 | 가능한 동작 |
| --- | --- |
| event | 계약과 발행 진입점; 없는 제공자로의 발행은 명시적 오류 |
| event + mediator | 동기·비동기 domain event 등록과 로컬 dispatch |
| event + Kafka | 동기·비동기 integration event 발행·소비 |
| event + mediator + Kafka | 두 이벤트 종류가 각 제공자로 독립적으로 전달됨 |

선언한 handler의 동기/비동기 및 domain/integration 역할에 맞는 consumer가 없으면
`EventHandlerProviderUnavailableError`로 기동을 실패시킵니다. domain 발행에 dispatcher가
없으면 `DomainEventDispatcherUnavailableError`, integration 발행에 transport가 없으면
`IntegrationEventTransportUnavailableError`를 발생시킵니다. 누락된 이벤트를 조용히 버리지 않습니다.

구현 import 이전과 설치 예시는 [Spakky Mediator README](../../plugins/spakky-mediator/README.md)를 참고하세요.

### Transport 플러그인과 handler 등록

`spakky-mediator`의 `EventHandlerRegistrationPostProcessor`는 domain event handler를
자신의 `EventMediator`/`AsyncEventMediator`에 등록합니다. core는 제공자만 검증합니다. Kafka 등의 transport consumer가
같은 컨테이너에 있어도 generic consumer 포트의 구현 후보와 충돌하지 않으며,
integration handler의 등록은 해당 transport 플러그인의 post-processor가 소유합니다.

### 소비 유예 계약

`from spakky.event import EventDeferredError`로 효과를 만들기 전의 일시적 처리 유예를
표현합니다. `EventDeferredError(retry_after=1.0)`의 지연은 유한한 양수 초이며 잘못된
값은 `InvalidEventDeferralError`입니다. handler의 트랜잭션은 예외가 consumer에
도달하기 전에 rollback되어야 합니다. 같은 구독자의 다른 handler는 그대로 실행되고,
재전달에서는 성공하지 못한 handler만 다시 실행됩니다. 같은 전달에서 다른 handler가
재시도 불가 실패(`AbstractNonRetryableEventError`)를 내면 유예보다 dead-letter가 우선합니다.

전달 계약을 따르는 consumer는 이를 업무 실패/dead-letter와 구분하고, 시도 횟수를 세지 않은 채
확인(ack/commit) 없이 재전달합니다. Kafka plugin은 partition pause/rewind와 지속적인 poll로 구현합니다.
직접 in-process event dispatch는 broker 재전달을 만들지 않고 호출자에게 예외를
전파합니다. 유예가 이미 시작한 handler의 장기 작업을 취소하는 기능은 아닙니다.

## Integration Event 전달 계약

통합 이벤트 소비자는 모두 `spakky.event.delivery`의 계약을 따릅니다. 자세한 설명과 예제는 [이벤트 시스템 가이드](../../docs/guides/events.md)에 있습니다.

- **구독자**: `@EventHandler(subscriber="billing")`. 구독자마다 소비 위치, 재시도, dead-letter가 따로입니다.
- **처리기 실행**: 한 처리기가 실패해도 나머지를 모두 실행하고, 재시도는 실패한 처리기만 다시 실행합니다.
- **재시도**: `RetryPolicy(max_attempts, initial_interval, multiplier, max_interval, mode)`(`spakky.event.retry`). `mode`는 `blocking`(순서 유지) 또는 `delayed`(지연 재시도)입니다. `AbstractNonRetryableEventError`와 역직렬화 실패는 재시도하지 않습니다.
- **구독자별 재시도**: `@EventHandler(subscriber="billing", retry=RetryPolicy(mode=RetryMode.DELAYED))`. 명시한 필드만 구현체 설정의 `retry` 위에 덮습니다(`RetryPolicy.overlay`). 구독자의 모든 이벤트가 같은 정책을 쓰며, 같은 구독자의 클래스가 서로 다른 값을 선언하면 `ConflictingSubscriberRetryPolicyError`로 등록이 실패합니다.
- **dead-letter**: 구독자마다 하나이며, `DeadLetter` 메타데이터를 `x-spakky-dead-letter-*` 헤더로 저장합니다.
- **다시 넣기**: `IEventRedriver.redrive(event, subscriber=..., limit=...)`.
- **멱등 소비**: `@Transactional()`과 `@Idempotent()`를 함께 선언하면 `(구독자, 처리기, event_id)` 기록이 처리기의 트랜잭션에 들어갑니다. SQLAlchemy 구현은 `spakky-sqlalchemy[event]`가 제공합니다. `spakky-mediator`가 전달하는 도메인 이벤트 처리기에도 같은 선언이 적용됩니다.

구현체를 만들 때는 `EventSubscriptions`와 `SubscriptionDelivery.deliver()`(비동기는 `AsyncEventSubscriptions`, `AsyncSubscriptionDelivery`)로 처리기를 실행합니다. `register(..., retry=)`에 처리기 클래스의 선언을 넘기면 구독자의 정책이 `delivery.policy`에 정해지므로, 재시도 방식은 설정 대신 `delivery.policy.mode`로 고릅니다. 배포 설정으로 한 번 더 덮으려면 `EventSubscriptions(policy, resolver)`에 `(subscriber, declared) -> RetryPolicy` 함수를 넘깁니다. 그리고 반환된 `DeliveryCompleted | DeliveryRetry | DeliveryDeferred | DeliveryDeadLettered`를 브로커 동작으로 옮깁니다. 처리기 선언은 `EventHandler.routes()`로 클래스에서 읽습니다. 인스턴스는 AOP 프록시일 수 있어 bound method 검색으로는 처리기를 놓칩니다.

### 메모리 구현체

`spakky.event.memory`는 브로커 없이 같은 계약을 따르는 transport와 consumer입니다. 자동으로 등록되지 않으며 `spakky.event.memory.main.initialize(app)`로 켭니다.

```python
from spakky.event.memory.broker import InMemoryEventBroker
from spakky.event.memory.main import initialize as initialize_memory_broker

initialize_memory_broker(app)
app.start()
broker = app.container.get(InMemoryEventBroker)
await broker.drain_async()
```

설정은 `SPAKKY_EVENT_MEMORY__RETRY__*`와 `SPAKKY_EVENT_MEMORY__POLL_INTERVAL`입니다. 인가가 필요한 처리기는 지원하지 않습니다.

## 이벤트 텔레메트리

`spakky.event.telemetry.IEventTelemetry`는 끝난 발행 한 건과 핸들러 호출 한 건을 받는 선택적 포트입니다. 구현체가 컨테이너에 없으면 아무것도 기록하지 않고, 트레이스 헤더는 이전과 같이 실립니다.

- **발행**: `DirectEventBus`·`AsyncDirectEventBus.send`가 `EventSpanKind.PUBLISH` 기록을 남깁니다. 이벤트에 실리는 `traceparent`는 이 기록의 span id를 가리킵니다.
- **처리**: `SubscriptionDelivery`·`AsyncSubscriptionDelivery.deliver(..., instruments=)`가 `EventDeliveryInstruments.telemetry`로 핸들러 호출마다 `EventSpanKind.PROCESS` 기록을 남깁니다. `result`는 그 전달 시도가 `completed`, `retry`, `deferred`, `dead_lettered` 중 무엇으로 끝났는지입니다.
- **`EventSpanRecord`**: `kind`, `event_name`, `trace_id`, `span_id`, `parent_span_id`, `trace_flags`, `started_at_ns`, `ended_at_ns`, `subscriber`, `handler`, `attempt`, `error_type`, `error_message`, `result`, `outbox`.
- **`outbox`**: 이벤트를 바로 보내지 않고 outbox에 저장한 발행이면 `True`입니다. `spakky-outbox`의 버스가 설정합니다.

OpenTelemetry로 내보내는 구현체는 `spakky-opentelemetry`에 있습니다.

## 라이선스

MIT License
