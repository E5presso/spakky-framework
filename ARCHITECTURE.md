# Spakky Framework Architecture

> Spakky Framework의 전체 아키텍처를 기술합니다.
> 코드와 문서가 불일치할 경우, **코드가 진실**입니다.

---

## 패키지 구조

모노레포는 **코어 패키지**와 **플러그인 패키지**로 나뉩니다.

| 계층 | 패키지 | 역할 |
|------|--------|------|
| **Core** | `spakky` | DI Container, AOP, 애플리케이션 부트스트랩 |
| **Core** | `spakky-domain` | DDD 빌딩 블록 (Entity, AggregateRoot, ValueObject, Event, CQRS) |
| **Core** | `spakky-auth` | Provider-neutral 인증/인가 package root와 feature entry point |
| **Core** | `spakky-data` | 데이터 접근 추상화 (Repository, Transaction, AggregateCollector) |
| **Core** | `spakky-event` | 제공자 중립 이벤트 계약·발행·handler 제공자 검증 |
| **Core** | `spakky-task` | 태스크 큐 추상화 (@TaskHandler, @task, @schedule, Crontab) |
| **Core** | `spakky-agent` | Agentic workflow runtime (multimodal model input, tool/context/retrieval, durable recovery, memory/evaluation/cost/telemetry contracts) |
| **Core** | `spakky-actuator` | Actuator 상태/정보 계약 (Health, Readiness, Liveness, Info) |
| **Core** | `spakky-cache` | 애플리케이션 데이터 캐시 계약 (CacheHit, CacheMiss, ICache) |
| **Core** | `spakky-tracing` | 분산 트레이싱 추상화 (TraceContext, ITracePropagator, W3C Propagator) |
| **Core** | `spakky-outbox` | Transactional Outbox 패턴 추상화 (IEventBus 교체, Relay) |
| **Core** | `spakky-saga` | 코리오그래피 사가 (구독자가 포기한 이벤트의 `Fault` 발행, `@on_fault` 핸들러, 원인 사슬) |
| **Plugin** | `spakky-fastapi` | FastAPI REST 컨트롤러 통합 |
| **Plugin** | `spakky-typer` | Typer CLI 컨트롤러 통합 |
| **Plugin** | `spakky-rabbitmq` | RabbitMQ 이벤트 브로커 통합 |
| **Plugin** | `spakky-mediator` | 명시적인 인프로세스 domain consumer·dispatcher |
| **Plugin** | `spakky-kafka` | Apache Kafka 이벤트 브로커 통합 |
| **Plugin** | `spakky-sqlalchemy` | SQLAlchemy ORM 통합 + Outbox/Agent persistence/멱등 소비 처리 기록 contribution |
| **Plugin** | `spakky-celery` | Celery 태스크 디스패치 및 스케줄 등록 |
| **Plugin** | `spakky-logging` | 구조화 로깅, 컨텍스트 전파, @logged AOP Aspect |
| **Plugin** | `spakky-opentelemetry` | OpenTelemetry SDK 브릿지 (TracerProvider, OTel Propagator, privacy-safe Agent telemetry, 이벤트 발행·처리 스팬) |
| **Plugin** | `spakky-grpc` | gRPC 서비스 컨트롤러 통합 (code-first, 타입 안전 프로토콜 생성) |
| **Plugin** | `spakky-redis` | Redis 기반 애플리케이션 데이터 캐시 backend |
| **Plugin** | `spakky-cryptography` | 암호화 유틸리티와 Auth snapshot/password provider |
| **Plugin** | `spakky-openfga` | OpenFGA 관계 검사 AuthZ provider |
| **Plugin** | `spakky-oidc` | OIDC/OAuth bearer credential 인증 provider |
| **Plugin** | `spakky-oauth` | 외부 API 호출용 OAuth 2.0 client (authorization code + PKCE, token 갱신·폐기) |
| **Plugin** | `spakky-policy` | YAML/TOML/JSON policy document 기반 AuthZ evaluator |
| **Plugin** | `spakky-llm` | Operator model catalog + multimodal official-SDK adapters + explicit fallback/cache/resilience/media URI policy + Google text embedding |
| **Plugin** | `spakky-agui` | AG-UI protocol adapter (multimodal inbound, SSE, HTTP streaming, WebSocket, stdio, deferred-tool HITL) |
| **Plugin** | `spakky-a2a` | A2A server/delegation adapter (multimodal inbound, AgentCard, JSON-RPC, REST, gRPC, remote teammate delegate) |
| **Plugin** | `spakky-mcp` | 외부 MCP 서버 도구를 Agent run에 lazy search/call 도구로 연결하는 client adapter |

---

## 의존성 그래프

```mermaid
graph TD
    subgraph core_packages ["Core Packages"]
        core["spakky<br/>DI · AOP · Plugin"]
        domain["spakky-domain<br/>Entity · Event · CQRS"]
        auth["spakky-auth<br/>Auth root · Entry Point"]
        data["spakky-data<br/>Repository · Transaction"]
        event["spakky-event<br/>Publisher · Contracts · Aspect"]
        task_pkg["spakky-task<br/>@task · @schedule · Crontab"]
        agent["spakky-agent<br/>Multimodal Model/Tool · Context/Memory · Recovery/Eval/Cost"]
        actuator["spakky-actuator<br/>Health · Readiness · Info"]
        cache["spakky-cache<br/>CacheHit · CacheMiss · ICache"]
        tracing["spakky-tracing<br/>TraceContext · Propagator"]
        outbox["spakky-outbox<br/>OutboxEventBus · Relay"]
        saga["spakky-saga<br/>Fault · on_fault · Causation"]
    end

    subgraph plugins ["Plugins"]
        mediator["spakky-mediator<br/>Domain Consumer · Dispatcher"]
        subgraph persistence ["Persistence"]
            sqlalchemy[spakky-sqlalchemy]
        end

        subgraph transport ["Transport"]
            rabbitmq[spakky-rabbitmq]
            kafka[spakky-kafka]
        end

        subgraph task_plugins ["Task"]
            celery_plugin[spakky-celery]
        end

        subgraph observability ["Observability"]
            logging_pkg[spakky-logging]
            otel[spakky-opentelemetry]
        end

        subgraph model_plugins ["Model"]
            llm["spakky-llm<br/>Catalog · Media · Fallback/Cache/Resilience"]
        end

        subgraph ui ["UI & Utility"]
            fastapi[spakky-fastapi]
            typer[spakky-typer]
            grpc[spakky-grpc]
            redis[spakky-redis]
            cryptography[spakky-cryptography]
            openfga[spakky-openfga]
            oidc[spakky-oidc]
            oauth[spakky-oauth]
            policy[spakky-policy]
            agui["spakky-agui<br/>AG-UI · Multimodal inbound"]
            a2a["spakky-a2a<br/>A2A · Multimodal inbound"]
            mcp[spakky-mcp]
        end
    end

    domain --> core
    auth --> core
    data --> domain
    event --> domain
    event --> data
    event --> auth
    event --> tracing
    task_pkg --> core
    agent --> core
    tracing --> core
    actuator --> core
    cache --> core
    outbox --> event
    outbox --> data
    outbox --> tracing
    saga --> core
    saga --> domain
    saga --> event

    sqlalchemy --> data
    mediator --> event
    sqlalchemy -. outbox contribution .-> outbox
    sqlalchemy -. agent persistence contribution .-> agent
    sqlalchemy -. event contribution .-> event
    rabbitmq --> auth
    rabbitmq --> event
    rabbitmq --> tracing
    kafka --> auth
    kafka --> event
    kafka --> tracing
    cryptography --> core
    cryptography --> auth
    openfga --> core
    openfga --> auth
    oidc --> core
    oidc --> auth
    oauth --> core
    policy --> core
    policy --> auth
    celery_plugin --> auth
    celery_plugin --> task_pkg
    celery_plugin --> tracing
    logging_pkg --> core
    otel --> core
    otel --> tracing
    otel --> agent
    otel --> event
    otel -.->|optional| logging_pkg
    fastapi --> core
    fastapi --> auth
    fastapi --> tracing
    fastapi --> actuator
    typer --> core
    typer --> auth
    typer --> actuator
    grpc --> core
    grpc --> auth
    grpc --> tracing
    redis --> cache
    redis --> actuator
    llm --> core
    llm --> agent
    agui --> core
    agui --> agent
    a2a --> core
    a2a --> agent
    mcp --> core
    mcp --> agent

    style core fill:#e1f5ff,stroke:#42a5f5,stroke-width:2px,color:#0d47a1
    style domain fill:#fff4e1,stroke:#ffa726,stroke-width:2px,color:#e65100
    style auth fill:#fff4e1,stroke:#ffa726,stroke-width:2px,color:#e65100
    style data fill:#e8f5e9,stroke:#66bb6a,stroke-width:2px,color:#1b5e20
    style event fill:#f3e5f5,stroke:#ab47bc,stroke-width:2px,color:#4a148c
    style outbox fill:#f3e5f5,stroke:#ab47bc,stroke-width:2px,color:#4a148c
    style task_pkg fill:#fce4ec,stroke:#ef5350,stroke-width:2px,color:#b71c1c
    style tracing fill:#e0f2f1,stroke:#26a69a,stroke-width:2px,color:#004d40
    style saga fill:#fff3e0,stroke:#ff9800,stroke-width:2px,color:#e65100

    style sqlalchemy fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style mediator fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style rabbitmq fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style kafka fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style celery_plugin fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style logging_pkg fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style otel fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style llm fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style fastapi fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style typer fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style cryptography fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style openfga fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style oidc fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style oauth fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style policy fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style grpc fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style agui fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style a2a fill:#f5f5f5,stroke:#9e9e9e,color:#424242
    style mcp fill:#f5f5f5,stroke:#9e9e9e,color:#424242
```

**핵심: 단방향 의존.** 하위 패키지는 상위 패키지를 모릅니다.

- **UI 플러그인** (fastapi, typer, grpc) → `spakky` 코어와 boundary auth/tracing/actuator 계약에 의존. inbound boundary에서 credential을 읽어 `AuthContext`를 request/context scope에 seed
- **인증/인가 코어** (spakky-auth) → `spakky` 코어에만 의존. provider-neutral semantic model, ABC port, `AuthCapability`, `spakky.contributions.spakky.auth` contribution contract, AOP enforcement, feature-local capability startup validation을 제공
- **Auth provider 플러그인** (spakky-cryptography, spakky-oidc, spakky-openfga, spakky-policy) → `spakky` + `spakky-auth`에 의존. snapshot/password, bearer authentication, relation check, policy/permission/role/scope capability를 `spakky.contributions.spakky.auth` contribution으로 등록
- **OAuth client 플러그인** (spakky-oauth) → `spakky` 코어에만 의존. 나가는 호출용 token을 얻어 보관하며 `spakky-auth`의 inbound 인증 계약과 무관합니다. Token·authorization state 저장소는 application이 `IOAuthTokenStore`, `IOAuthAuthorizationStateStore` Pod로 제공합니다. 두 저장소 Pod가 없어도 `OAuthClient`를 주입받는 Pod가 없으면 시작하고, 주입받는 Pod가 있는데 저장소가 빠져 있으면 `OAuthStoreValidationPostProcessor`가 시작 시점에 `OAuthStoreUnavailableError`를 냅니다.
- **인프라 플러그인** (sqlalchemy) → `spakky-data`에 의존. Base plugin은 SQLAlchemy substrate를 등록하고, Outbox 저장소는 `spakky-outbox`가 함께 설치·활성화된 경우 `spakky.contributions.spakky.outbox` contribution으로 등록하며, Agent state/signal/evidence 저장소는 `spakky-agent`가 함께 설치·활성화된 경우 `spakky.contributions.spakky.agent` contribution으로 등록하고, 멱등 소비의 처리 기록 저장소(`ProcessedEventTable`, `SqlAlchemyProcessedEventStore`)는 `spakky-event`가 함께 설치·활성화된 경우 `spakky.contributions.spakky.event` contribution으로 등록
- **트랜스포트 플러그인** (rabbitmq, kafka) → `spakky-event`까지 의존 (전체 코어 체인). `spakky-auth`와 `spakky-tracing`에도 의존 (auth snapshot + 컨텍스트 전파)
- **Outbox 코어** (spakky-outbox) → `spakky-event` + `spakky-data` + `spakky-tracing`에 의존 (추상화 + 오케스트레이션). `spakky-data`의 `TransactionSynchronization`으로 commit 직후 릴레이를 깨운다
- **태스크 코어** (spakky-task) → `spakky` 코어에만 의존
- **Agent 코어** (spakky-agent) → `spakky` 코어에만 의존. `@Agent` loop, state/signal/evidence, multimodal model input, tool/context/retrieval, durable checkpoint, scoped memory, pure offline evaluation, operator pricing·telemetry port를 제공하며 credential·provider SDK/SQLAlchemy/FastAPI/Typer/OpenTelemetry dependency와 production in-memory retrieval/memory/persistence fallback, price 상수, hidden judge model을 포함하지 않음
- **LLM 플러그인** (spakky-llm) → `spakky` + `spakky-agent`에 의존하는 outbound `IAgentModel` adapter. Operator-owned logical model catalog가 connection profile을 거쳐 OpenAI-compatible(vLLM dialect 포함), Anthropic, Gemini Developer API, Vertex AI 공식 SDK adapter로 routing하며, provider-bound media URI policy와 explicit route fallback/cache·profile resilience를 조정함. Optional `GoogleTextEmbedding`·batch/file/native-tool port를 auto-bind하지 않고 다른 plugin을 직접 import하지 않음
- **OpenTelemetry 플러그인** (spakky-opentelemetry) → `spakky` + `spakky-tracing` + `spakky-agent` + `spakky-event`에 의존. W3C propagator를 OTel로 교체하고 `IAgentTelemetry`를 `OpenTelemetryAgentTelemetry`로, `IEventTelemetry`를 `OpenTelemetryEventTelemetry`로 bind하며, `spakky-llm`과 다른 plugin을 import하지 않음 (`spakky-logging`은 optional extra)
- **Agent protocol adapter 플러그인** (spakky-agui, spakky-a2a, spakky-mcp) → `spakky` + `spakky-agent`에 의존. AG-UI/A2A는 typed media inbound를 `RunAgentInput.attachments`로 변환하고 `AgentRunner.run_events()`의 중립 `AgentEvent` stream을 각 프로토콜로 투영하며, MCP는 외부 MCP server tools를 lazy search/call 도구로 Agent run에 합류시킨다. 이 어댑터들은 `spakky-fastapi`/`spakky-grpc` 같은 inbound framework plugin에 역의존하지 않고 필요한 외부 SDK/FastAPI/Starlette/gRPC/MCP 라이브러리를 직접 사용한다.
- **Actuator 코어** (spakky-actuator) → `spakky` 코어에만 의존
- **캐시 코어** (spakky-cache) → `spakky` 코어에만 의존
- **트레이싱 코어** (spakky-tracing) → `spakky` 코어에만 의존
- **이벤트 코어** (spakky-event) → `spakky-domain` + `spakky-data` + `spakky-auth` + `spakky-tracing`에 의존
- **로컬 이벤트 제공자** (spakky-mediator) → `spakky-event`에 의존. 이벤트 코어는 mediator에 의존하지 않음
- **태스크 플러그인** (spakky-celery) → `spakky-task` + `spakky-auth` + `spakky-tracing`에 의존 (auth snapshot + 컨텍스트 전파)
- **로깅 플러그인** (spakky-logging) → `spakky` 코어에만 의존
- **OTel 플러그인** (spakky-opentelemetry) → `spakky` + `spakky-agent` + `spakky-event` + `spakky-tracing`에 의존, `spakky-logging` optional
- **사가 코어** (spakky-saga) → `spakky` + `spakky-domain` + `spakky-event`에 의존. 이벤트 코어는 saga에 의존하지 않음
- **gRPC 플러그인** (spakky-grpc) → `spakky` + `spakky-auth` + `spakky-tracing`에 의존 + `grpcio`, `grpcio-health-checking`, `grpcio-reflection`, `protobuf` 외부 의존성
- **Redis 캐시 플러그인** (spakky-redis) → `spakky-cache` + `spakky-actuator`에 의존 + `redis`, `pydantic-settings` 외부 의존성

---

## 코어: DI/IoC 컨테이너

### 어노테이션 시스템

프레임워크의 기반입니다. 모든 메타데이터는 `__spakky_annotation_metadata__` 속성에 저장됩니다.

```mermaid
classDiagram
    Annotation <|-- ClassAnnotation
    Annotation <|-- FunctionAnnotation

    class Annotation {
        기본 메타데이터 저장
    }
    class ClassAnnotation {
        클래스 대상
        class decorator
    }
    class FunctionAnnotation {
        함수 대상
        function decorator
    }
```

**MRO 기반 인덱싱**: 어노테이션 설정 시 `type(self).mro()` 전체를 인덱싱합니다.
`@Controller`로 마킹된 클래스에 `Pod.exists(obj)`를 호출해도 `True`가 반환됩니다.

```python
# 모든 어노테이션이 제공하는 정적 메서드
Annotation.exists(obj)           # 존재 여부
Annotation.get(obj)              # 단일 조회 (없으면 에러)
Annotation.get_or_none(obj)      # 단일 조회 (없으면 None)
Annotation.all(obj)              # 전체 조회
```

### `@Pod` 데코레이터

컨테이너에 등록될 의존성 관리 대상을 선언합니다.

```python
from spakky.core.pod.annotations.pod import Pod

@Pod()
class UserService:
    def __init__(self, repo: UserRepository) -> None:
        self._repo = repo
```

**Pod의 핵심 필드:**

| 필드 | 설명 |
|------|------|
| `id` | UUID (자동 생성) |
| `name` | 기본값: `PascalCase → snake_case` |
| `scope` | `Pod.Scope.SINGLETON` (기본), `PROTOTYPE`, `CONTEXT` |
| `type_` | 클래스 타입 또는 함수의 반환 타입 |
| `base_types` | generic MRO에서 추출한 다형성 조회용 타입 집합 |
| `dependencies` | `__init__` 파라미터에서 추출한 의존성 맵 |

**Pod 초기화 로직 (`_initialize`):**

- **클래스 Pod**: `type_ = obj`, `__init__` 파라미터에서 의존성 추출
- **함수 Pod**: `type_ = return_annotation`, 함수 파라미터에서 의존성 추출
- `Annotated[T, Qualifier(...)]`로 한정자(qualifier)를 지정 가능
- `list[T]`, `tuple[T, ...]`, `dict[str, T]` 의존성은 같은 타입의 모든 Pod 후보를 안정적인 Pod name 순서로 주입
- 유효성 검사: `*args`/`**kwargs` 불가, positional-only 불가, 타입 힌트 필수

### 복수 구현체 DI Resolution

`ApplicationContext`는 하나의 interface/port에 여러 Pod가 등록되어도 registration을 허용합니다. 단수 의존성 주입이나 `get()` 호출에서 하나의 구현체가 필요할 때만 후보를 선택합니다.

| 선택 방식 | API | 우선순위 |
|-----------|-----|----------|
| Qualifier | `Annotated[T, Qualifier(...)]` | 1 |
| 명시 이름 조회 | `context.get(T, name="...")` | 2 |
| Application binding | `context.bind(PodBinding(...))`, `bind_to_type()`, `bind_to_name()` | 3 |
| Primary | `@Primary()`가 붙은 후보가 정확히 하나 | 4 |
| Legacy parameter name | 생성자 파라미터명이 Pod name과 일치 | 5 |
| 단일 후보 | 후보가 하나뿐인 타입 조회 | 6 |

Application binding은 애플리케이션 설정이 interface와 구현체 선택을 연결하는 정책 값입니다. `spakky.core.pod.binding.PodBinding(interface=T, implementation_type=Impl)` 또는 `PodBinding(interface=T, implementation_name="impl")` 중 정확히 하나의 target selector를 지정해야 하며, 둘 다 없거나 둘 다 있으면 `InvalidPodBindingError`가 발생합니다. Binding 대상이 등록 후보와 일치하지 않으면 `NoSuchPodBindingTargetError`가 발생합니다.

`list[T]`, `tuple[T, ...]`, `dict[str, T]` collection dependency는 모든 후보를 주입하므로 binding/`@Primary`로 단일화하지 않습니다. `dict[str, T]`는 등록된 Pod name을 key로 사용합니다. `set[T]`, bare collection type, `dict[K, T]`에서 `K != str`인 형태는 지원하지 않습니다.

### Pod 스코프

| 스코프 | 생명주기 | 구현 |
|--------|---------|------|
| `SINGLETON` | 컨테이너당 하나 | `RLock` 기반 double-checked locking |
| `PROTOTYPE` | 요청마다 새 인스턴스 | 캐시 없음 |
| `CONTEXT` | 요청/컨텍스트 단위 | `contextvars.ContextVar` 기반 캐시 |

### Pod 어노테이션

| 어노테이션 | 위치 | 용도 |
|-----------|------|------|
| `@Primary` | `spakky.core.pod.annotations.primary` | 복수 후보 중 우선 구현체 지정 |
| `@Order(n)` | `spakky.core.pod.annotations.order` | 실행 순서 제어 (낮을수록 먼저, 기본값: `sys.maxsize`) |
| `@Lazy` | `spakky.core.pod.annotations.lazy` | 첫 접근 시까지 초기화 지연 |
| `@Tag` | `spakky.core.pod.annotations.tag` | 커스텀 메타데이터 태그 |
| `Qualifier` | `spakky.core.pod.annotations.qualifier` | `Annotated[T, Qualifier(...)]` 형태로 의존성 한정 |

### 스테레오타입

모든 스테레오타입은 **`Pod`의 서브클래스**입니다. MRO 기반 인덱싱으로 `Pod.exists()`가 모든 스테레오타입에 대해 동작합니다.

| 스테레오타입 | 패키지 | 용도 |
|-------------|--------|------|
| `@Controller` | `spakky.core.stereotype.controller` | 기본 컨트롤러 |
| `@UseCase` | `spakky.core.stereotype.usecase` | 비즈니스 로직 |
| `@Configuration` | `spakky.core.stereotype.configuration` | 설정 클래스 |
| `@Repository` | `spakky.data.stereotype.repository` | 데이터 접근 |
| `@EventHandler` | `spakky.event.stereotype.event_handler` | 이벤트 처리 |
| `@TaskHandler` | `spakky.task.stereotype.task_handler` | 태스크 핸들러 |
| `@GrpcController` | `spakky.plugins.grpc.stereotypes.grpc_controller` | gRPC 서비스 컨트롤러 |
| `@Aspect` / `@AsyncAspect` | `spakky.core.aop.aspect` | AOP 관점 |

### 컨테이너 (`ApplicationContext`)

`IApplicationContext(IContainer, ITagRegistry, ABC)`의 구현체입니다.

**내부 캐시 구조:**

| 캐시 | 용도 |
|------|------|
| `__pods: dict[str, Pod]` | name → Pod 레지스트리 |
| `__type_cache: dict[type, set[Pod]]` | type → Pods (O(1) 다형성 조회) |
| `__singleton_cache: dict[str, object]` | 싱글턴 인스턴스 캐시 |
| `__context_cache: ContextVar[dict]` | CONTEXT 스코프 인스턴스 캐시 |
| `__tags: set[Tag]` | 태그 레지스트리 |

**의존성 해결 순서:**

1. `__type_cache`에서 타입으로 후보 조회 (O(1))
2. Qualifier 또는 명시 name selector가 있으면 해당 후보로 필터링
3. 설정 binding → `@Primary` → legacy parameter name 순으로 필터링
4. selector 없이 후보가 1개만 남으면 단일 후보를 반환
5. 여전히 모호 → 후보 Pod와 해결 힌트가 포함된 `NoUniquePodError`

`contains(type_)`는 타입 후보 존재 여부만 나타냅니다. 후보가 둘 이상이고
단수 resolution이 모호해도 후보가 등록되어 있으면 `True`이며, 실제 단수
선택 가능성은 `get(type_)` 또는 의존성 주입 시점에 판정합니다.

`NoUniquePodError`는 요청 타입, 후보 Pod name/type, `@Primary` 여부,
dependency path, 해결 힌트를 구조화된 diagnostic으로 제공합니다.

**인스턴스화 시 순환 참조 감지:**

- 불변 튜플 `dependency_hierarchy`로 재귀 경로를 추적
- 이미 방문한 타입 발견 시 `CircularDependencyGraphDetectedError` (체인 정보 포함)
- 누락·순환 의존성 진단은 `Pod.dependencies` 메타데이터에서 실패 Pod, 파라미터, 요청 타입, 경로를 구성합니다.

### Post-Processor 파이프라인

Pod 생성 후 순차적으로 적용되는 후처리기입니다.

```mermaid
flowchart TD
    pod[Pod 생성]
    aware[ApplicationContextAwareProcessor]
    inject["IContainerAware<br/>ITagRegistryAware<br/>IApplicationContextAware 주입"]
    aspect[AspectPostProcessor]
    proxy[매칭되는 Aspect의 Dynamic Proxy 래핑]
    service[ServicePostProcessor]
    lifecycle[IService / IAsyncService 라이프사이클 등록]
    custom["사용자 정의 IPostProcessor<br/>@Order 순서"]

    pod --> aware --> inject --> aspect --> proxy --> service --> lifecycle --> custom
```

### 애플리케이션 부트스트랩

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins()   # entry_points("spakky.plugins") 기반 플러그인 로드
    .add(CustomPod)   # 개별 Pod 등록
    .scan()           # 호출자 패키지 자동 감지 → 모듈 스캔 → Pod/Tag 등록
    .start()          # Post-Processor 등록 → 비-Lazy 싱글턴 초기화 → 서비스 시작
)
```

**`scan()` 자동 감지**: `inspect.stack()`으로 호출자의 패키지를 찾고, 하위 모듈을 재귀 순회하며 `Pod.exists()` 또는 `Tag.exists()`인 객체를 등록합니다.

**Startup diagnostics**: `enable_startup_diagnostics()`는 no-op 기본 recorder를 활성 recorder로 교체합니다. 활성화된 앱은 startup attempt별 `StartupReport`를 생성하고 `load_plugins`, `scan`, `registration`, `post_processor_registration`, `instantiation`, `post_processing`, `service_start` phase를 실행 순서대로 기록합니다. 각 record는 phase name, elapsed seconds, processed count, success/failure status, optional diagnostic details, optional structured failure summary를 포함합니다. `load_plugins` phase는 base plugin 이후 로드된 feature contribution의 loaded/skipped/failed count와 `inactive_feature`, `inactive_provider`, `include_filter` skip reason을 diagnostic detail로 기록합니다. 실패 phase는 기록된 뒤 기존 예외를 그대로 전파합니다.

**DiscoveryManifest 재사용**: `enable_discovery_manifest(path=None)`을 `scan()` 전에 호출하면 scan discovery 결과를 JSON manifest로 저장합니다. manifest fingerprint는 schema version, Python major/minor version, scan 대상 module/package, exclude pattern, source file mtime/size로 구성됩니다. decision은 `miss`, `hit`, `stale_schema`, `stale_input` 중 하나이며 startup diagnostics의 scan phase diagnostic detail로 기록됩니다. `hit`은 저장된 Pod/Tag 후보를 기존 등록 경로로 재생하고, stale/miss는 기존 fresh discovery로 돌아갑니다. container lookup/type cache는 변경하지 않습니다.

---

## 코어: AOP 시스템

### 포인트컷

메서드에 적용하여 "언제" 어드바이스를 실행할지 지정합니다.

| 포인트컷 | 실행 시점 |
|----------|----------|
| `@Before` | 대상 메서드 실행 전 |
| `@AfterReturning` | 대상 메서드 정상 반환 후 |
| `@AfterRaising` | 대상 메서드 예외 발생 후 |
| `@After` | 대상 메서드 종료 후 (항상) |
| `@Around` | 대상 메서드를 감싸서 실행 |

모든 포인트컷은 `pointcut: Callable[[Func], bool]` 선택자 함수를 받습니다.

### Aspect 인터페이스

| 인터페이스 | 위치 | 용도 |
|-----------|------|------|
| `IAspect` | `spakky.core.aop.interfaces.aspect` | 동기 어드바이스 메서드 |
| `IAsyncAspect` | `spakky.core.aop.interfaces.aspect` | 비동기 어드바이스 메서드 |

모든 어드바이스 메서드는 **기본 no-op 구현**을 가지므로, 필요한 것만 오버라이드합니다.

### Dynamic Proxy 메커니즘

```mermaid
flowchart TD
    processor["AspectPostProcessor"]
    collect["매칭되는 Aspect 수집"]
    order["@Order 정렬"]
    factory["ProxyFactory"]
    subclass["types.new_class('{TypeName}@DynamicProxy', ...)"]
    handler["AspectProxyHandler"]
    chain["Advisor 체인 구성"]
    advisor_call["Advisor.__call__"]
    before["before"]
    around["around(joinpoint)"]
    result["after_returning / after_raising"]
    after["after"]

    processor --> collect
    collect --> order
    order --> factory
    factory --> subclass
    subclass --> handler
    handler --> chain
    chain --> advisor_call
    advisor_call --> before
    before --> around
    around --> result
    result --> after
```

- **런타임 서브클래스**: `types.new_class()`로 프록시 클래스를 생성하여 `isinstance()` 투명성을 유지합니다.
- **Advisor 체이닝**: `self.next`가 다음 `Advisor`를 가리키며, `@Order` 순서에 따라 중첩됩니다.

### 실행 예시

```python
from spakky.core.aop.aspect import AsyncAspect
from spakky.core.aop.interfaces.aspect import IAsyncAspect
from spakky.core.aop.pointcut import Around
from spakky.core.pod.annotations.order import Order

@Order(0)
@AsyncAspect()
class TimingAspect(IAsyncAspect):
    @Around(lambda method: Timed.exists(method))  # Timed: 대상 메서드에 붙이는 FunctionAnnotation
    async def around_async(self, joinpoint, *args, **kwargs):
        start = time.time()
        result = await joinpoint(*args, **kwargs)
        logger.info("Elapsed: %.3fs", time.time() - start)
        return result
```

---

## 코어: 플러그인 시스템

### Entry Point 기반 발견

각 서브패키지의 `pyproject.toml`에 등록합니다:

```toml
[project.entry-points."spakky.plugins"]
spakky-data = "spakky.data.main:initialize"
```

`SpakkyApplication.load_plugins()`는 `importlib.metadata.entry_points(group="spakky.plugins")`로 등록된 base 플러그인을 발견하고, 각 플러그인의 `initialize(app: SpakkyApplication)` 함수를 호출합니다. 그 뒤 active core feature마다 `spakky.contributions.<feature>` group을 조회해 feature contribution을 base plugin 이후, `scan()`/`start()` 이전에 호출합니다. Feature plugin 이름의 `-`는 entry point group에서 `.`로 정규화되므로 `spakky-outbox`의 group은 `spakky.contributions.spakky.outbox`입니다. 복수 구현체 DI resolution은 이 자동 활성화 모델을 유지합니다. 여러 플러그인이 같은 port 후보를 등록해도 플러그인은 그대로 초기화되고, 단수 주입 지점에서만 Qualifier/name/binding/`@Primary`/legacy parameter name 순서로 하나를 선택합니다.

### 플러그인 자동 등록 요약

아래 표는 각 base plugin `initialize()` 또는 contribution `initialize()`가 `app.add(...)`로 등록하는 구성요소를 요약합니다. 공개 helper/API는 각 패키지 README와 API Reference에서 설명합니다.

| Entry point | 자동 등록 구성요소 |
|-------------|--------------------|
| `spakky-logging` | `LoggingConfig`, `LoggingSetupPostProcessor`, `LoggingAspect`, `AsyncLoggingAspect`, `LogContextBinder` |
| `spakky-domain` | (없음 — 모델만 제공) |
| `spakky-auth` | `auth_snapshot_propagation_config`, `AuthCapabilityStartupValidationService`, `AuthorizationAspect`, `AsyncAuthorizationAspect` |
| `spakky-cryptography` | `CryptographyAuthProviderConfig`, `CryptographyAuthProvider` |
| `spakky-cryptography` contribution for `spakky-auth` | `cryptography_auth_provider_contribution` |
| `spakky-policy` | `SpakkyPolicyConfig`, `spakky_policy_document`, `SpakkyPolicyAuthProvider` |
| `spakky-policy` contribution for `spakky-auth` | `policy_auth_provider_contribution` |
| `spakky-oidc` | `OidcProviderConfig`, `OidcAuthenticationProvider` |
| `spakky-oidc` contribution for `spakky-auth` | `oidc_auth_provider_contribution` |
| `spakky-oauth` | `OAuthConfig`, `OAuthClient`, `OAuthStoreValidationPostProcessor` |
| `spakky-openfga` | `OpenFgaConfig`, `OpenFgaSdkCheckClient`, `OpenFgaAuthProvider` |
| `spakky-openfga` contribution for `spakky-auth` | `openfga_auth_provider_contribution` |
| `spakky-data` | `DataConfig`, `TransactionalAspect`, `AggregateCollector`, `TransactionSynchronization`, `TransactionProviderValidationPostProcessor`; async mode 활성화 시 `AsyncTransactionalAspect` |
| `spakky-event` | `AsyncTransactionalEventPublishingAspect`, `TransactionalEventPublishingAspect`, `AsyncIdempotentAspect`, `IdempotentAspect`, `EventPublisher`, `AsyncEventPublisher`, `AuthContextSnapshotHeaderInjector`, `EventDeliveryInstruments`, `DirectEventBus`, `AsyncDirectEventBus`, `EventHandlerProviderValidationPostProcessor` |
| `spakky-fastapi` | `FastAPIConfig`, `fastapi_app`(기존 FastAPI Pod가 없을 때), `FastAPIActuatorConfig`, `ServerShutdownSignal`, `BindLifespanPostProcessor`, `AddBuiltInMiddlewaresPostProcessor`, `RegisterActuatorPostProcessor`, `RegisterRoutesPostProcessor` |
| `spakky-typer` | `typer_app`(기존 Typer Pod가 없을 때), `ActuatorTyperConfig`, `ActuatorTyperCommandPostProcessor`, `TyperCLIPostProcessor` |
| `spakky-rabbitmq` | `RabbitMQConnectionConfig`, `RabbitMQPostProcessor`, `RabbitMQEventConsumer`, `RabbitMQEventTransport`, `AsyncRabbitMQEventConsumer`, `AsyncRabbitMQEventTransport` |
| `spakky-mediator` | `EventMediator`, `AsyncEventMediator`, `EventHandlerRegistrationPostProcessor` |
| `spakky-kafka` | `KafkaConnectionConfig`, `KafkaEventConsumer`, `KafkaEventTransport`, `AsyncKafkaEventConsumer`, `AsyncKafkaEventTransport`, `KafkaPostProcessor` |
| `spakky-sqlalchemy` | `SQLAlchemyConnectionConfig`, `SchemaRegistry`, `ConnectionManager`, `SessionManager`, `Transaction`; async mode 활성화 시 `AsyncConnectionManager`, `AsyncSessionManager`, `AsyncTransaction` |
| `spakky-sqlalchemy` contribution for `spakky-outbox` | `OutboxMessageTable`, `SqlAlchemyOutboxStorage`; async mode 활성화 시 `AsyncSqlAlchemyOutboxStorage` |
| `spakky-sqlalchemy` contribution for `spakky-event` | `ProcessedEventTable`, `SqlAlchemyProcessedEventStore`; async mode 활성화 시 `AsyncSqlAlchemyProcessedEventStore` |
| `spakky-sqlalchemy` contribution for `spakky-agent` | `AgentStateTable`, `AgentSignalTable`, `AgentEvidenceTable`, `AgentEvidenceOriginTable`, `AgentConversationTurnTable`, `SqlAlchemyAgentStateRepository`, `SqlAlchemyAgentSignalRepository`, `SqlAlchemyAgentEvidenceRepository`, `SqlAlchemyAgentTaskStore` |
| `spakky-outbox` | `OutboxConfig`, `OutboxProviderValidationPostProcessor`, `OutboxRelayWakeup`, `OutboxEventBus`, `AsyncOutboxEventBus`, `OutboxRelayBackgroundService`, `AsyncOutboxRelayBackgroundService` |
| `spakky-task` | `DirectTaskExecutor`, `TaskRegistrationPostProcessor` |
| `spakky-actuator` | `ActuatorConfig`, `ActuatorExtensionRegistry`, `_startup_report_info_contributor(app)`, `ActuatorExtensionPostProcessor`, `ActuatorAggregationService` |
| `spakky-cache` | `CacheAspect`, `AsyncCacheAspect`, `CacheProviderValidationPostProcessor` |
| `spakky-celery` | `CeleryConfig`와 `celery_app`(둘 다 기존 Celery Pod가 없을 때), `CeleryPostProcessor`, `CeleryTaskDispatchAspect`, `AsyncCeleryTaskDispatchAspect` |
| `spakky-tracing` | `W3CTracePropagator` |
| `spakky-opentelemetry` | `OpenTelemetryConfig`, `OTelSetupPostProcessor`, `LogContextBridge`, `OpenTelemetryAgentTelemetry`, `OpenTelemetryEventTelemetry`; `IAgentTelemetry`, `IEventTelemetry` binding |
| `spakky-saga` | `KnownEvents`, `KnownEventPostProcessor`, `CausationContextCarrier`, `FaultDeliveryListener`, `AsyncFaultDeliveryListener` |
| `spakky-grpc` | `GrpcConfig`, `descriptor_registry`, `grpc_health_servicer`, `grpc_server_spec`, `RegisterServicesPostProcessor`, `AddInterceptorsPostProcessor`, `BindServerPostProcessor` |
| `spakky-redis` | `RedisCacheConfig`, `RedisCache`, `redis_cache_health_probe`, `redis_cache_metrics_info_contributor` |
| `spakky-llm` | `LlmConfig`, `OpenAIChatProvider`, `OpenAIResponsesProvider`, `AnthropicMessagesProvider`, `GoogleGenerateContentProvider`, `LlmAgentModel`; `IAgentModel` binding |
| `spakky-agent` | `InProcessAgentSignalMailbox`, `AgentRunnerFactory`, `AgentBootstrapValidationPostProcessor` |
| `spakky-agui` | `AgentRunnerFactory`(`IAgentRunnerFactory` Pod가 없을 때), `AgUiConfig`, `AgUiAgentRegistry`, `MountAgUiFastAPIPostProcessor` |
| `spakky-a2a` | `AgentRunnerFactory`(`IAgentRunnerFactory` Pod가 없을 때), `A2AConfig`, `A2AAgentDelegate`(`IAgentDelegate` binding), `A2AAgentRegistry`, `A2AAgentServerSpec`, `RegisterA2AAgentServersPostProcessor`, `MountA2AASGIPostProcessor`, `RegisterA2AGRPCPostProcessor` |
| `spakky-mcp` | `McpConfig`, `McpHttpClientProvider`, `McpRuntimeServerResolver`, `McpClient`; `IMcpHttpClientProvider`, `IMcpRuntimeServerResolver`, `IAgentRunnerFactory` binding |

### Agentic workflow layer

`spakky-agent`는 LLM SDK wrapper가 아니라 application layer building block입니다. `@Agent`는 `@UseCase`와 동격인 `@Pod` 계열 stereotype이고, inbound adapter는 `execute()`가 내보내는 `AgentYield` stream을 HTTP/WebSocket/CLI 이벤트로 변환합니다. Agent 내부의 비결정적 orchestration은 business workflow로 남고, 외부 세계 접근은 constructor DI로 받은 outbound port와 `@agent_tool` descriptor를 통해서만 표현합니다. `AgentExecutionSpec`은 `instructions`, `output_type`, `limits`, `teammates`, `compaction`, `delegation_allowed`, `metadata` 같은 실행 의미를 DI metadata로 보존하고, spec과 `@agent_tool` 메서드만 선언하고 `execute()`를 작성하지 않으면 `@Agent`가 `AgentRunner` 기반 bounded iterative orchestration을 `execute()`로 자동 바인딩합니다(ADR-0017). `AgentRunner`는 같은 orchestration 위에 inbound adapter용 public `AgentYield` stream(`run()`)과 protocol adapter용 중립 `AgentEvent` stream(`run_events()`)을 노출합니다. 후자는 message/reasoning delta, tool call lifecycle, run/step 경계를 분리하지만 외부 protocol과 event 개수·필드가 1:1이라는 뜻은 아닙니다. AG-UI는 lifecycle frame을 합성하고 A2A는 task status/message/artifact로 변환하며 protocol에 대응되지 않는 metadata는 생략할 수 있습니다(ADR-0013 §3).

Core public API의 중심은 `AgentExecutionSpec`/`AgentExecutionLimits`, state/signal/evidence, `TextPart`와 image/audio/video/document input, model/tool/context/retrieval, `MemoryEntry`/`IMemoryStore`/`MemoryRetriever`, offline evaluation dataset/suite/evaluator, `ModelPricingCatalog`/`ModelCost`, `IAgentTelemetry`/`AgentSpanRecord`, delegation/safety/recovery contract입니다. `AgentExecutionLimits(max_steps=None, max_tool_calls=None, max_tokens=None, max_cost=None, timeout_seconds=None)`가 표준 loop의 유일한 limit surface이며 `max_cost`는 positive finite `Decimal`전용이고 `AgentExecutionSpec.timeout_seconds` alias는 없습니다. `RunAgentInput.parent_run_id`는 delegated child run을 parent run과 연결하는 중립 attribution이고, `ToolCallStartEvent.parent_message_id`와 `ToolCallResultEvent.message_id`는 adapter가 사용할 수 있는 중립 message link입니다. 모든 `AgentEvent`가 attribution과 metadata를 갖지만 protocol adapter가 전체를 wire에 복제하는 계약은 아닙니다. Durable 실행은 `RecoveryStrategy.ACTION_BOUNDARY` 또는 `accepted_signals`에서 파생되고 state/signal/evidence repository 세 개를 bootstrap에서 검증합니다. Core는 production in-memory state/retrieval/memory fallback, provider price 상수, hidden evaluator model이나 telemetry SDK를 제공하지 않습니다.

`ModelMessage.content`는 기존 plain `str` 또는 ordered `TextPart`/`ImagePart`/`AudioPart`/`VideoPart`/`DocumentPart` sequence입니다. `ModelMessage.user()`가 canonical shortcut이고 `RunAgentInput.attachments`는 기존 positional fields 뒤에 append되어 instruction을 첫 text part로 유지합니다. Media는 URI/bytes 중 정확히 하나, MIME family, optional source/digest와 document filename을 보존합니다. Default `MediaSafetyLimits`는 HTTPS, request 전체 16 parts와 inline bytes 합계 20 MiB이며 custom part가 더 작은 bound를 갖으면 aggregate도 그 값을 사용합니다. URI value construction은 DNS/fetch 없는 순수 validation이고 common model output은 계속 text/structured/tool contract입니다. `ModelRequest.__post_init__()`은 outer messages/context sequence를 tuple로 고정하고 request-level metadata를 snapshot하며 type과 request-wide media aggregate를 검증합니다. Nested message/context/manifest/digest/tool/schema copy는 `ModelRequest.snapshot()`이 수행하고 `LlmAgentModel.complete()`/`stream()`이 진입 시 그 deep snapshot을 만들어 capability, cache, provider와 store가 같은 request를 관찰하게 합니다.

`AgentExecutionSpec.output_type` 선언은 Pydantic `BaseModel`, 표준 `dataclass`, `TypedDict`를 strict portable structured-output contract로 컴파일합니다. 재귀하지 않는 local schema reference는 펼치고 재귀 reference는 `$defs`로 남기며, object는 closed shape로 정규화합니다. Pydantic이 만든 JSON Schema 2020-12 keyword는 유지하고 외부·없는 reference와 non-finite JSON만 정의 시점에 거부합니다(ADR-0026). Runner는 selected route의 `supports_structured_output`을 request 전에 확인하고, tool이 없는 final model step에서 하나의 structured payload만 strict materialization합니다. Missing, multiple, tool call과 동시 반환, coercion/extra-key/shape-loss는 각각 typed terminal로 fail closed합니다. `run()`은 선언한 Python 타입을 `Final.output`으로 반환하고 `run_events()`는 JSON-safe `output`과 `output_type`을 성공 terminal metadata에 넣습니다. `output_type=None`은 structured request를 생성하지 않고 기존 `AgentRunResult`를 반환합니다.

`RunAgentInput.context` 정적 envelope과 constructor-injected optional `IAgentContextProvider` 동적 envelope는 model step에서 static-first 순서로 결합됩니다. Pack id는 전체에서 unique해야 하고 manifest는 pack 순서·id·source·role을 정확히 커버해야 하며 digest는 같은 manifest와 모든 pack id를 순서대로 커버해야 합니다. 두 envelope가 각자 manifest를 갖으면 component reference를 남긴 composite manifest를 만들지만 한쪽만 커버하는 digest를 전체 digest로 승격시키지 않고 fail closed합니다. Default는 invocation의 첫 provider result를 후속 model step에 cache하고 `refresh_context_each_step=True`는 1-based step마다 provider를 다시 호출합니다. Durable resume은 raw context를 checkpoint하지 않고 prepared static context의 `static_context_fingerprint`만 보존하므로 caller가 같은 prepared static identity를 만드는 envelope를 다시 넘겨야 합니다. Missing·changed·additive static context는 `agent_checkpoint_invalid`, dynamic context는 fresh provider call로 처리합니다.

Model에 넘기기 전에 context content는 sensitive-field descriptor와 `REDACTED` marker로 deterministic guard되고 pack token budget으로 잘립니다. Arbitrary pack metadata/sensitive descriptor, manifest entry metadata, digest summary/metadata는 downstream request·durable evidence에 복제하지 않고 framework-generated truncation metadata, composite manifest reference, exact allowlist/type/framing을 통과한 reserved `retrieval` metadata만 유지할 수 있습니다. Durable evidence는 실제로 있는 `CONTEXT`, `CONTEXT_MANIFEST`, `CONTEXT_DIGEST` provenance만 model step과 전체 prepared-context fingerprint에 결속해 append하고 raw content를 저장하지 않습니다. 같은 step의 같은 fingerprint는 retry에서 deduplicate하지만 context가 바뀌면 새 evidence set을 남깁니다. 식별자·origin/evidence/digest reference는 의도적으로 남으므로 secret을 사용하지 않아야 합니다.

Minimal retrieval runtime은 `spakky-agent`의 application port로 유지하며 별도 package/plugin을 만들지 않습니다. `IRetriever.retrieve(query, *, limit, tenant_id, namespace, filters)`는 ordered `RetrievalHit` sequence를 반환하고, `RetrievalContext`는 이를 pre-model `AgentContext`로, `RetrievalTool`은 같은 port를 model-callable read-only tool로 변환합니다. Tenant/namespace/filters는 wrapper 생성 시 고정하고 model-facing tool에는 query만 노출합니다. Bound scope는 exact match만, unbound wrapper는 unscoped hit만 받고 malformed/duplicate/cross-scope result는 `AgentRetrievalError`로 fail closed합니다. Classic empty result의 default는 failure이며 `allow_empty=True`만 empty context를 허용합니다.

```mermaid
flowchart LR
    retriever["IRetriever<br/>application/vendor implementation"]:::port --> classic["RetrievalContext<br/>IAgentContextProvider"]:::adapter
    retriever --> agentic["RetrievalTool<br/>IAgentToolProvider"]:::adapter
    classic --> context["budgeted AgentContext<br/>before model"]:::core
    agentic --> tool["read-only tool<br/>model decides when"]:::core
    context --> runner["AgentRunner"]:::runner
    tool --> runner

    classDef port fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
    classDef adapter fill:#FFF3E0,stroke:#EF6C00,color:#E65100
    classDef core fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
    classDef runner fill:#ECEFF1,stroke:#546E7A,color:#263238
```

`IAgentToolProvider`는 retrieval에 고정된 특수 케이스가 아닙니다. Runner는 agent instance에 주입된 모든 provider catalog를 class-level `Agent.tool_catalog`을 변경하지 않는 runner-local copy에 merge합니다. Provider descriptor의 normal instance method는 provider instance에 bind되고 native `@agent_tool`은 agent instance에 bind됩니다. Merge 후도 기존 schema-name/identity uniqueness, batch authority, approval, limits, timeout/cancellation, tool result/evidence/checkpoint 의미를 적용합니다. `RetrievalTool` result의 typed provenance와 raw hit content는 모델 후속 판단을 위해 `TOOL` history에 들어가며 durable run에서는 기존 tool semantics대로 evidence/checkpoint에도 영속됩니다. Arbitrary `RetrievalHit.metadata`는 이 결과에 포함하지 않습니다.

Vector와 reranking은 필요할 때만 `ITextEmbedding`/`EmbeddingPurpose`/`EmbeddingVector`/`IVectorSearch`/`VectorRetriever`, `IReranker`/`RerankedRetriever`를 조합하는 advanced seam입니다. Core는 production implementation이나 in-memory fallback을 자동 등록하지 않습니다. Existing knowledge base/index 수명주기는 application/vendor가 소유하고, vector backend을 하나로 고르지 않은 것은 이 retrieval runtime의 blocker가 아닙니다. `spakky-llm`의 `GoogleTextEmbedding`은 explicit Google route에서 생성할 수 있는 optional adapter이지 plugin이 `ITextEmbedding`에 auto-bind하는 default가 아닙니다. 결정 배경은 [ADR-0019](docs/adr/0019-minimal-retrieval-runtime.md)를 참조합니다.

Conversation replay와 long-term memory는 소유권을 분리합니다. `ITaskStore`는 `conversation_id`별 text-only user/assistant `ConversationTurn`을 append/load하고, same durable run의 multimodal history는 checkpoint가 복원하되 이후 server-session turn에 attachment를 자동 replay하지 않습니다. Assistant text가 없는 typed final은 deterministic JSON text로 transcript에 저장합니다. `IMemoryStore`는 exact tenant+user+namespace의 immutable `MemoryEntry` revision을 save/search/delete합니다. `MemoryKind` 값은 semantic/episodic/user이고 entry는 aware created/expiry timestamp, content digest/revision과 optional `supersedes`를 보존합니다. `MemoryRetriever`는 `IRetriever`를 구현해 TTL-expired·superseded revision을 제거하고 store result의 exact scope/kind를 재검증하지만 production memory store를 추론하지 않습니다.

Evaluation은 runtime loop와 분리된 pure offline contract입니다. `AgentEvaluationDataset` case와 explicit sample을 `AgentEvaluationSuite`가 dataset/evaluator order로 sequential pair하고 tool trace, strict structured output, citation precision/recall, retrieval-reference groundedness를 deterministic evaluator로 계산합니다. Model judge는 `ModelJudgeEvaluator`에 explicit `IModelJudge`를 넘긴 경우만 사용합니다. Metric evidence는 evaluator/metric/pass/score/case/sample ref만 `AgentEvidenceKind.EVALUATION`으로 남기고 inbound user/steering audit은 새 `SIGNAL` kind으로 분리합니다.

`ModelPricingCatalog`은 operator가 제공하는 versioned immutable logical-model mapping이고 `ModelPrice`는 per-million input/output/cache-read/aggregate-write/5m-write/1h-write `Decimal` rate를 갖습니다. Optional rate는 상위 write 또는 input rate로 fallback하되, distinct 5m/1h rate가 있는 nonzero write에 category breakdown이 없거나 category 합과 aggregate가 다르면 fail closed합니다. Cached + aggregate write는 inclusive input을 넘지 못합니다. Runner는 pricing이 주입된 every terminal model step을 route `model_ref`와 usage로 계산하고 cumulative exact cost를 metadata/evidence/checkpoint에 문자열로 보존합니다. `max_cost`가 있는데 pricing이 없으면 request 전 `agent_cost_unavailable`, cumulative cost가 limit보다 크면 response 이후 `agent_max_cost_exceeded`이며 tool/final은 실행하지 않습니다. Resume는 pricing fingerprint/version/currency를 재검증하고 every append-only MODEL evidence의 route/usage로 cost를 재계산해 checkpoint total과 대조하므로 checkpoint 값만 신뢰하지 않습니다.

`IAgentTelemetry`는 completed RUN/MODEL/TOOL/RETRIEVAL `AgentSpanRecord`를 받는 optional port입니다. Runner는 `time_ns()` timestamp와 scalar attributes만 사용하고 prompt/system instruction, context/retrieval query/body, tool argument/result를 보내지 않습니다. Model route/usage/cost, tool identity/kind, classic retrieval count/limit/bound scope, run outcome만 남기며 sink failure는 `AgentTelemetryError`로 fail closed합니다. `run()`/`run_events()`는 completed/failed/approval-paused/cancelled outcome의 actual accumulated cost를 같은 RUN span attributes로 남깁니다. `spakky-opentelemetry`는 이 port를 `OpenTelemetryAgentTelemetry`로 bind하되 Agent content나 LLM provider를 알지 못합니다. 이 memory/evaluation/pricing/telemetry 결정은 [ADR-0020](docs/adr/0020-agent-memory-evaluation-cost-telemetry.md)을 참조합니다.

```mermaid
flowchart TD
    before["model limit gate"]:::gate --> model["model-N<br/>stream 또는 guarded complete"]:::model
    model --> terminal["DONE · usage · route metadata"]:::gate
    terminal --> candidates{"tool batch?"}:::gate
    candidates -->|없음| final["single final / RunFinished"]:::terminal
    candidates -->|있음| validate["batch prevalidation + tool budget"]:::gate
    validate --> approval["batch-wide approval"]:::gate
    approval --> tools["tool-N sequential dispatch"]:::tool
    tools --> continuation["ASSISTANT tool_calls + TOOL results<br/>checkpoint · evidence"]:::state
    continuation --> before

    classDef model fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
    classDef gate fill:#FFF3E0,stroke:#EF6C00,color:#E65100
    classDef tool fill:#F3E5F5,stroke:#7B1FA2,color:#4A148C
    classDef state fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
    classDef terminal fill:#ECEFF1,stroke:#546E7A,color:#263238
```

각 model step은 기본 streaming mode에서 `IAgentModel.stream()`, `NO_STREAM_UNTIL_FINAL_GUARDED`에서 `IAgentModel.complete()`를 사용한 뒤 동일한 terminal accumulator로 합류합니다. Exactly one `DONE`과 provider usage를 확인하고, candidate가 있으면 batch 전체의 call id/descriptor/signature binding/approval plan과 tool budget을 dispatch 전에 검증합니다. `seen_call_ids`와 accumulated assistant text는 full validation과 tool-limit gate를 통과한 뒤에만 commit해 failed batch가 resume state/TaskStore에 새지 않습니다. Provider가 candidate-only lifecycle을 내면 runner가 missing START/END side만 합성하고 이미 관찰한 frame은 중복하지 않습니다. 모든 approval gate가 열린 뒤 tool을 선언 순서대로 실행하므로 invalid/rejected batch는 prefix tool도 실행하지 않지만, 앞 tool의 이미 완료된 side effect를 뒤 tool failure 시 rollback하는 transaction atomicity는 제공하지 않습니다.

Runner는 assistant tool-call message와 call-correlated `TOOL` result message를 history에 추가한 뒤 다음 model request를 실행합니다. `MODIFY`는 signature binding과 assistant envelope update를 임시 copy에서 함께 검증한 뒤 pending call/history를 atomic하게 교체합니다. Provider call metadata와 `model_ref`/profile/provider/model routing을 assistant history·step metadata·durable model evidence에 보존하며 Google thought signature도 다음 native request로 round-trip합니다. Usage failure도 route capture → usage/counter 계산 → error-bearing MODEL evidence → failed state 순서로 기록합니다. `run_events()`는 각 round를 unique `model-N`/`tool-N` step으로 나타내고 AG-UI projector는 `STEP_FINISHED` 전에 열린 message/reasoning/tool frame을 닫아 다음 step과 섞이지 않게 합니다.

Limit timing은 의도적으로 분리됩니다. `max_steps`는 다음 request 전, `max_tool_calls`는 batch 전체 dispatch 전, `max_tokens`는 terminal response usage를 누적한 뒤 집행합니다. `max_cost`는 positive `Decimal`이며 pricing이 없으면 request 전, pricing이 있으면 terminal route/usage로 cumulative cost를 계산한 뒤 집행합니다. Pricing을 주입한 run은 limit가 없어도 missing price/route/input-output usage에 `agent_cost_unavailable`로 fail closed합니다. Token limit의 total usage가 없으면 `agent_usage_unavailable`입니다. Optional wall-clock timeout은 invocation별 monotonic deadline으로 model/async-tool await를 감싸고 tool-local timeout과 겹치면 더 이른 deadline을 사용합니다. Active deadline 아래 in-process sync tool은 중단 가능하다고 주장하지 않고 approval/dispatch 전에 batch 전체를 `agent_sync_tool_timeout_unenforceable`로 차단합니다. Durable cancellation은 loop 시작, model event, batch dispatch와 tool 전후의 경계에서 확인하고 `run_events()`에는 항상 canonical `cancelled` error shape를 냅니다. 이 확인은 실행별 inbox의 메모리 조회입니다. 실행은 `IAgentSignalSubscriber`로 `AgentRunMailbox`를 먼저 구독한 뒤 미소비 원장을 1회 재생하고, 이후에는 `IAgentSignalPublisher`가 커밋 후 게시한 신호만 받습니다. `CANCEL`과 `AgentSignalPriority.URGENT` 신호는 control 차선으로 진행 중 모델 작업을 즉시 취소하고, 나머지는 steering 차선에서 응답 종료·도구 경계까지 기다립니다(ADR-0023).

Approval request와 checkpoint `approved_call_fingerprints`는 state/call id/**full SHA-256 arguments digest**에 결속되고 `MODIFY` payload는 signature와 assistant history에 다시 bind됩니다. Transcript, pending calls, counters, seen ids/fingerprints, route metadata와 pricing이 있는 경우 cumulative cost·pricing fingerprint/version/currency를 durable checkpoint에 저장합니다. Resume에서 pricing fingerprint가 다르거나 pricing field가 partial/malformed하면 `agent_checkpoint_invalid`입니다. Tampered pending arguments는 기존 approval을 재사용하지 않습니다. Fresh resume은 첫 model을 replay하지 않고 pending batch를 복구하며 incomplete non-idempotent tool boundary는 자동 재실행 대신 HITL로 멈춥니다. Model/tool/approval 전후 boundary와 model/tool/approval 결과는 append-only evidence로 남습니다.

Checkpoint save는 positive monotonic revision을 state와 `AgentEvidenceKind.CHECKPOINT`에 함께 기록하고 raw checkpoint SHA-256 fingerprint, JSON shape size, history length와 step을 evidence로 결속합니다. Resume은 repository order가 아니라 최대 revision을 latest로 정하고 revision/shape/fingerprint/history/step을 multipart decode·remote URI validation 전에 검사합니다. Initial history fingerprint는 serialized media body·URI·limits를 포함해 MODEL evidence와 대조하므로 older-checkpoint replay, raw media tamper와 reordered evidence를 fail closed합니다. Checkpoint는 original conversation id/user turn과 server-session persistence 선택을 bind하고 resume의 conversation switch를 거부합니다. 따라서 실패 뒤 성공한 resume은 `TaskStore`에 resume marker가 아니라 original user question을 기록합니다. Post-provider cache-store failure처럼 billable receipt가 있는 terminal도 usage/cost/counter와 MODEL evidence를 checkpoint에 저장해 exhausted budget과 이미 발생한 호출을 resume에서 잊지 않습니다.

Runner는 initial history와 compaction chain의 각 built-in/custom strategy 결과에서 assistant tool-call + complete TOOL-result correlation group을 검증합니다. Orphan/missing/duplicate correlation은 provider request 전에 `agent_model_execution_failed`로 종료합니다. Framework model/tool/checkpoint/approval failure는 각각 `agent_model_execution_failed`, `agent_tool_execution_failed`, `agent_checkpoint_invalid`, `agent_approval_invalid`로, neutral signal projection 불능은 `agent_signal_projection_unsupported`로 정규화합니다. USER_MESSAGE fallback과 STEERING hook의 `Progress`는 `run_events()`에서 `signal_progress` `ArtifactEvent`가 됩니다. 이들 inbound audit evidence는 `AgentEvidenceKind.SIGNAL`이고 `EVALUATION`은 offline evaluator metric에만 쓰입니다. Revisioned `AgentSteeringUpdate`는 별도 framework-owned 경로로 실제 model history를 갱신합니다. 일반 조향은 진행 중 응답이 끝난 안전 지점에서 주입하고, 긴급(control 차선) 조향은 blocked model iteration을 취소하고 cleanup을 기다린 뒤 같은 run을 계속합니다. Provisional input은 tool/final authority가 없고, revision fence는 undispatched batch와 stale final을 폐기하면서 committed TOOL correlation·effect receipt를 보존합니다. 이 경로의 `steering` Progress는 raw text 없는 revision metadata만 노출하며 raw SIGNAL evidence를 생성하지 않습니다. Retained final만 checkpoint input text를 보관하고 ephemeral input은 hash tombstone과 resume rehydration gate로 처리합니다. 세부 payload/retention 경계는 `core/spakky-agent/README.md`의 Revisioned steering을 따릅니다.

`AgentExecutionSpec.teammates`는 `AgentTeammate(pod=...)` 또는 `AgentTeammate(card_url=...)` 선언을 받아 `teammate.<name>.delegate` synthetic tool descriptor로 노출합니다. 로컬 teammate는 parent instance에 주입된 child `@Agent` Pod를 찾아 `AgentRunner.run_events()`로 in-process 실행하고, 원격 teammate는 parent에 주입된 `IAgentDelegate` port로 위임합니다. `spakky-a2a`의 `A2AAgentDelegate`는 이 원격 port의 공식 A2A 구현입니다.

`spakky-llm`은 `LlmConfig.default_model`/`models`/`profiles`를 `LlmAgentModel`이 해석하고 선택된 `LlmProviderApi`에 따라 `OpenAIChatProvider`, `OpenAIResponsesProvider`, `AnthropicMessagesProvider`, `GoogleGenerateContentProvider`로 위임하는 model provider plugin입니다. `LlmProfile`은 connection/backend/auth와 profile-scoped resilience를, `LlmModelRoute`는 physical model id, `ModelCapability`, model별 vLLM option, explicit fallback/cache policy를 소유합니다. Entry point는 네 replaceable provider default와 router를 등록하고 `IAgentModel -> LlmAgentModel` binding 하나만 추가합니다. Cache backend/scope resolver, custom media URI policy, optional batch/file/native-tool port와 `GoogleTextEmbedding`은 application authority가 필요한 explicit opt-in입니다. OpenAI-compatible Chat Completions endpoint는 standard와 vLLM dialect를 구분하고, OpenAI Responses API는 standard와 ChatGPT 로그인 dialect를 구분하며, 두 OpenAI API family 모두 call-time `ILLMCredentialProvider`를 받을 수 있고, Anthropic은 native Messages API, Google은 명시적으로 분리된 Gemini Developer API 또는 Vertex AI backend를 사용합니다.

Core `ModelSelection`은 `model_ref` 하나만 운반하고 whitespace-only만 거부하며 nonblank 원문을 보존합니다. Router는 앞뒤 공백만 제거한 case-sensitive opaque key를 operator catalog와 exact match하고 `/`를 분해하지 않으며, provider/profile/raw physical model fallback을 제공하지 않습니다. AG-UI와 A2A는 canonical `modelSelection.modelRef`만 `RunAgentInput.model_selection`으로 전달합니다. A2A는 모든 inbound data part를 검사해 legacy `model_selection` 또는 canonical selector 2개 이상을 거부합니다. Runner는 같은 selector를 `ModelRequest.model_selection`과 `capability_for(selection)`에 전달합니다. Selector는 `ConversationTurn`에 저장·상속되지 않으므로 다음 turn/resume에서 생략하면 adapter의 default가 다시 적용됩니다. Caller metadata는 endpoint, credential, header, profile이나 physical model의 routing authority가 아닙니다. Operator는 `support/primary` 같은 logical ref를 유지한 채 route의 profile/provider model을 교체할 수 있습니다. Catalog membership은 caller별 authorization이 아니며 route 접근 정책은 상위 application/auth boundary가 담당합니다.

AG-UI는 가장 최근 user message의 text fragments와 typed image/audio/video/document URL/base64 source를 instruction+attachments로 만들고 media-only·deprecated binary·invalid MIME/URI/base64를 runner 전에 거부합니다. A2A는 text와 raw/URL media part를 같은 core contract로 옮기되 structured data part를 attachment로 해석하지 않습니다. 두 adapter 모두 default 16 parts/20 MiB aggregate를 protocol 경계에서 적용하고 message id를 provenance로 남깁니다. A2A executor는 approval, identifiers, instruction/media, 모든 data part selector/metadata와 최종 `RunAgentInput`을 완전히 구성한 뒤에만 Task enqueue/working transition/approval signal append를 수행해 invalid inbound가 durable protocol state를 mutate하지 못하게 합니다.

Model route의 capability는 reasoning, context window, token counting, input/output modality, tool calling, structured output을 보존합니다. `LlmAgentModel.capability`는 default route를, `capability_for(selection)`은 selected primary route를 반환합니다. `spakky-llm`의 기본 `assistant/default` vLLM route는 text-in/text-out, tools와 structured output 지원을 선언하고 나머지는 base `ModelCapability` 기본값을 유지합니다. `IAgentModel.validate_request()`와 router는 request에 실제 존재하는 `TEXT`/`IMAGE`/`AUDIO`/`VIDEO`/`DOCUMENT`를 reachable route의 `input_modalities`와 provider I/O 전에 대조하고, `output_type` run은 `supports_structured_output`도 집행합니다. Provider별 MIME/source wire 제약은 generic capability보다 좁을 수 있으므로 adapter가 추가 검증합니다. Provider 이름에서 capability를 추론하지 않습니다. Blank/duplicate catalog key, unknown default/route profile/request ref, invalid capability와 non-vLLM route의 vLLM option은 설정 또는 routing 경계에서 fail closed합니다.

각 candidate에서 default `PublicLlmMediaUriPolicy(timeout_seconds=2.0)`가 cache/provider 전에 ordinary HTTP(S) hostname을 event-loop 밖에서 resolve하고 public address만 허용합니다. Explicit `allowed_uri_hosts`, custom scheme, `.test` hostname과 이미 검증된 literal IP는 DNS를 생략해 application/test/provider authority를 보존합니다. Policy는 `ILLMMediaUriPolicy`로 교체할 수 있고 DNS·timeout/private-address failure는 `CONFIGURATION` failure로 분류합니다. OpenAI-compatible은 supported image URI/inline, inline MP3/WAV와 filename-bearing inline PDF/text를, Anthropic은 supported image와 PDF URI/inline 및 inline plain text를, Google은 declared modality URI/bytes를 native content part로 매핑합니다. Unsupported source/MIME/role/media는 SDK 호출 전에 fail closed하고 remote body를 framework가 fetch하지 않습니다.

Fallback graph는 `LlmModelRoute.fallbacks`와 `fallback_on`을 함께 명시한 edge만 허용하며 missing/self/duplicate ref와 cycle을 config에서 거부합니다. Retry는 현재 candidate의 profile 안에서 먼저 적용되고 default `LlmResiliencePolicy`는 single attempt·unbounded concurrency·no local rate/circuit로 disabled입니다. SDK retry와 orchestration retry를 동시에 켤 수 없습니다. Fallback은 각 candidate route가 현재 failure class를 허용할 때만 declared order로 진행하며 global provider/raw-model fallback은 없습니다. Stream은 어떤 event도 내보내기 전까지만 retry/fallback하고 partial emission 뒤에는 `ERROR`+`DONE`으로 닫아 response prefix를 replay하지 않습니다.

Route cache default는 disabled입니다. Exact/semantic mode를 켜면 해당 mode의 `ILLMResponseCache` 하나와 trusted `ILLMCacheScopeResolver`가 필수이고 production in-memory cache는 없습니다. Exact key는 request snapshot의 route/connection/scope, guarded content hash, context ref, tool/schema/sampling을 결속하고 semantic backend만 ordered text와 media digest descriptor를 받습니다. Complete·tool-free response만 cache하며 stream은 bypass합니다. Lookup failure fallback은 route가 `CACHE`를 허용할 때만 가능하고 provider 성공 뒤 store failure는 billable model retry/fallback을 억제한 채 usage/routing receipt를 error에 첨부합니다. Runner는 이 receipt를 counter·cost·MODEL evidence·checkpoint에 기록합니다.

Provider adapter는 공식 `openai`, `anthropic`, `google-genai` SDK의 async request/streaming lifecycle을 사용해 structured output, tool-call candidate, reasoning delta와 usage를 provider-neutral `ModelResponse`/`ModelStreamEvent`로 정규화합니다. OpenAI와 Anthropic client는 async context로 닫습니다. Google은 `HttpOptions.async_client_args`에 `httpx.AsyncHTTPTransport`를 주입해 SDK async backend를 httpx로 고정하고 aiohttp fallback을 차단하며, SDK가 async client와 transport를 닫은 뒤 adapter가 root sync client도 `finally`에서 종료합니다. Complete/stream의 invalid URL·unsupported protocol, timeout, transport failure는 각각 `LlmConfigurationError`, `LlmTimeoutError`, `LlmTransportError`로 정규화합니다.

Usage는 core `ModelUsage` input/output/total과 optional cached-input/aggregate-write/5m-write/1h-write field로 정규화합니다. OpenAI는 prompt details cached/write, Anthropic은 cache read/creation을 inclusive input에 포함하고 SDK `cache_creation` 5m/1h category를 보존합니다. Anthropic nonzero creation에 breakdown이 없거나 category 합이 aggregate와 다르면 `LlmResponseError`입니다. Google은 cached content token만 보존하고 cache-write field는 제공하지 않습니다. `spakky-llm`은 provider 요금 상수를 내장하지 않고 operator `ModelPricingCatalog`이 selected logical `model_ref`와 이 usage를 결합해 cost를 계산합니다.

`LlmJsonCodec`은 schema와 provider가 돌려준 값을 `jsonschema-rs`의 JSON Schema 2020-12 validator로 검증합니다. `format`은 annotation이라 값을 검증하지 않고, 원격 `$ref`는 가져오지 않습니다. Schema가 2020-12 meta-schema를 어기면 `invalid_schema`, reference를 풀 수 없으면 `unresolvable_reference`, 값이 schema를 어기면 `value_mismatch`를 `details`의 `reason`에 담아 `LlmResponseError`를 냅니다. `NaN`, `Infinity`, `-Infinity`는 JSON number로 받지 않습니다. Provider가 받는 범위로 줄인 schema 사본은 `spakky.plugins.llm.schema_wire`가 만들고, 줄인 keyword는 codec이 출력에서 다시 검증합니다(ADR-0026).

Provider tool call은 request-declared catalog에 있는 name/schema만 허용합니다. `NONE`은 call을 금지하고 `REQUIRED`는 하나 이상을 요구하며, OpenAI의 `tool_calls`와 Anthropic의 `tool_use` terminal reason은 실제 call 유무와 일치해야 합니다. 모든 성공 stream은 terminal reason을 요구합니다. 세 adapter는 terminal/refusal, 전체 tool batch, choice/reason consistency, structured output을 모두 검증하기 전에는 side-effect authority인 `TOOL_CALL_CANDIDATE`를 게시하지 않습니다. OpenAI는 informational `START`/`ARGS_DELTA`만 먼저 stream할 수 있고 `END`/candidate를 보류하며, Anthropic은 모든 tool lifecycle event를, Google은 candidate를 terminal까지 buffer합니다.

Terminal reason은 SDK literal type이 아니라 adapter의 explicit allowlist로 판정합니다. OpenAI success는 `stop`/`length`/`tool_calls`, refusal은 `content_filter` 또는 non-empty message/delta refusal이며, `null`/legacy `function_call`/unknown reason은 `LlmResponseError`입니다. Anthropic success는 `end_turn`/`max_tokens`/`stop_sequence`/`tool_use`/`model_context_window_exceeded`, refusal은 `refusal` 또는 non-null `stop_details`이며, `null`/`pause_turn`/unknown reason은 `LlmResponseError`입니다. Google은 `STOP`/`MAX_TOKENS`만 success로 인정하고 `LANGUAGE`/`NO_IMAGE`와 safety·recitation·blocklist·content 계열은 refusal, 나머지는 malformed response로 처리합니다.

설치된 OpenAI·Anthropic SDK는 unknown terminal literal도 typed response object로 loose-construct할 수 있으므로 SDK validation 성공만으로 provider success를 추론하지 않습니다. 새 terminal reason은 adapter allowlist에 의미를 명시적으로 반영하기 전까지 fail closed합니다. Google은 selected route의 `supports_reasoning`이 true일 때 SDK에 thought part를 요청하고 이를 게시합니다. OpenAI-compatible·Anthropic adapter는 provider가 반환한 reasoning/thinking extension의 노출만 같은 capability로 gate하며 generic thought request를 추가하지 않습니다. OpenAI는 usage opt-out이면 SDK usage 요청을 생략하고 unsolicited usage도 무시합니다. 세 SDK의 malformed HTTP 200 payload와 decode/typed-response validation failure는 모두 `LlmResponseError`로 정규화합니다.

연결은 반드시 catalog route가 가리키는 등록 profile로 해석합니다. Environment/dotenv JSON catalog는 모든 depth의 duplicate key를 last-key-wins 처리하지 않고 거부합니다. `LlmConfig` constructor에 명시적으로 전달한 field는 같은 field의 malformed ambient JSON을 parsing 전에 mask하며, 명시하지 않은 field의 env 값은 계속 parsing·validation합니다. 세 field를 모두 명시하면 ambient `SPAKKY_LLM__...` source 전체가 effective config에 참여하지 않습니다. Standard OpenAI, Anthropic과 Gemini Developer API의 `base_url=None`은 코드에 고정된 공식 endpoint를 사용합니다. Vertex AI는 profile `base_url`이 있으면 이를 우선합니다. 없으면 `google_location="global"`은 `https://aiplatform.googleapis.com/`, multi-region `us`와 `eu`는 각각 `https://aiplatform.us.rep.googleapis.com/`와 `https://aiplatform.eu.rep.googleapis.com/`, 그 밖의 endpoint-safe region은 `https://{location}-aiplatform.googleapis.com/`로 만들어 `HttpOptions.base_url`에 명시합니다. 따라서 SDK의 ambient `GOOGLE_VERTEX_BASE_URL`은 backend endpoint를 바꾸지 못합니다. Gemini Developer API는 explicit API-key strategy와 `enterprise=False`를 요구하고 Vertex field를 금지합니다. Vertex AI는 explicit project/location과 ADC 또는 service-account-file strategy, `enterprise=True`를 요구하고 API key를 금지합니다. ADC credential chain 사용도 profile에서 선택해야 하며 backend, project/location이나 credential strategy를 request metadata에서 추론하지 않습니다. Gemini Developer API는 Google의 제품명이지 dev 환경을 뜻하지 않으며 local/CI test는 injected SDK/credential test double로 contract를 검증할 뿐 live commercial service 접근을 증명하지 않습니다.

OpenRouter는 standard OpenAI-compatible profile로, vLLM은 explicit base URL과 `OpenAICompatibleDialect.VLLM`으로 구성합니다. Route의 `chat_template_kwargs`, `extra_body`와 vLLM structured-output extension은 vLLM dialect에서만 허용합니다. `ModelRequest.extensions`의 `LlmRequestOptions`는 선택된 route 하나의 model·template kwargs·reasoning effort·extra body를 요청마다 덮고 덮은 route를 다시 검증하며, fallback route는 덮지 않습니다. vLLM reasoning route는 assistant history의 `metadata["reasoning"]`을 `reasoning_content`로 다시 싣습니다. OpenAI organization/project/admin/webhook ambient 값은 explicit empty 값으로 차단하고, `OPENAI_CUSTOM_HEADERS`와 `ANTHROPIC_CUSTOM_HEADERS`가 존재하면 설정 오류로 처리하여 header 권한을 profile에 한정합니다.

`ILLMProvider.apis`는 구현 가능한 API family 집합이고 `is_default`는 replaceable default 여부입니다. First-party OpenAI/Anthropic/Google adapter는 `is_default=True`, custom 구현의 기본값은 false입니다. API family마다 non-default custom 구현이 정확히 하나면 함께 등록된 first-party default를 대체하고, non-default가 둘 이상이면 ambiguity로 실패합니다. Custom이 없을 때는 default가 정확히 하나여야 하며 empty API set·configured API 구현 누락도 `LlmConfigurationError`입니다. 이 규칙은 class 이름 검사가 아니라 port property만 사용합니다. First-party adapter가 만든 `ModelResponse`, `ModelStreamEvent`, `ModelToolCall`, normalized `ModelError`는 `model_ref`, `profile`, `provider`, `model` routing metadata를 공통으로 보존합니다. 이 metadata 계약을 core `AgentEvent` 전체나 외부 wire payload 전체로 확장해 해석하지 않습니다. SDK의 automatic tool execution은 사용하지 않고 validated candidate의 approval·dispatch와 assistant/TOOL continuation, result/evidence 방출은 `AgentRunner`가 소유합니다. Provider adapter는 runner가 전달한 assistant tool-call/TOOL history를 native SDK history로 복원하며 provider-specific call metadata를 유지합니다. 이 plugin은 core 또는 inbound adapter 외 다른 plugin을 역참조하지 않습니다. 결정 배경은 [ADR-0015](docs/adr/0015-multi-provider-llm-official-sdk-adapters.md), [ADR-0016](docs/adr/0016-operator-owned-model-catalog.md), [ADR-0017](docs/adr/0017-bounded-iterative-agent-loop.md), [ADR-0018](docs/adr/0018-typed-agent-output-and-context.md), [ADR-0021](docs/adr/0021-multimodal-model-content-and-llm-execution-policy.md)을 참조합니다.

`spakky-sqlalchemy`는 ADR-0010 feature contribution 정책에 따라 Agent persistence를 기여합니다. `spakky.contributions.spakky.agent` entry point는 `spakky-agent` feature와 `spakky-sqlalchemy` provider가 모두 active일 때 base plugin 이후 로드되어 `AgentStateTable`, `AgentSignalTable`, `AgentEvidenceTable`, `AgentEvidenceOriginTable`, `AgentConversationTurnTable`과 세 repository Pod, `SqlAlchemyAgentTaskStore`를 등록합니다. Signal은 `consumed_at`으로 pending queue를 구분하고, Evidence repository는 append/read만 노출해 append-only contract를 유지합니다. 별도 `spakky-agent-sqlalchemy` plugin은 만들지 않습니다.

### 애플리케이션 데이터 캐시

`spakky-cache`는 서비스·유스케이스 코드가 backend에 묶이지 않고 `CacheHit`/`CacheMiss`와 sync/async `ICache` 계약으로 애플리케이션 데이터를 캐시하기 위한 코어 패키지입니다. 이 캐시는 `ApplicationContext`의 type/singleton/context 내부 캐시와 별개이며 DI 컨테이너 lookup 동작을 변경하지 않습니다.

`spakky-cache` 플러그인은 backend-neutral `ICache` 계약과 `@cacheable`/`@cache_evict` 메서드를 처리하는 `CacheAspect`, `AsyncCacheAspect`와 `CacheProviderValidationPostProcessor`를 등록합니다. Core layer는 실제 저장소 backend를 제공하지 않습니다. `ICache` Pod가 없어도 `@cacheable`/`@cache_evict` 메서드가 없으면 시작하고, 그런 메서드가 있으면 `CacheProviderValidationPostProcessor`가 시작 시점에 `CacheProviderUnavailableError`를 냅니다. `spakky-redis`는 같은 계약을 Redis에 연결하는 backend plugin이며, configured key prefix 하위 항목만 clear하고 tag invalidation, Redis lock 기반 cache stampede protection, write-through/write-behind policy, metrics snapshot, actuator health/info extension을 제공합니다.

---

## 도메인 레이어 (spakky-domain)

### 모델 계층

```mermaid
classDiagram
    AbstractDomainModel <|-- AbstractEntity
    AbstractEntity <|-- AbstractAggregateRoot
    AbstractDomainModel <|-- AbstractValueObject
    AbstractDomainModel <|-- AbstractEvent
    AbstractEvent <|-- AbstractDomainEvent
    AbstractEvent <|-- AbstractIntegrationEvent

    class AbstractDomainModel {
        ABC
    }
    class AbstractEntity {
        Mutable
        필드 재대입 가능
        키워드 전용 생성자
    }
    class AbstractAggregateRoot {
        이벤트 보유
    }
    class AbstractValueObject {
        Immutable
        필드 재대입 불가
        키워드 전용 생성자
    }
    class AbstractEvent {
        Immutable
        validate()
        __post_init__()
    }
    class AbstractDomainEvent {
        Bounded Context 내부 이벤트
    }
    class AbstractIntegrationEvent {
        Bounded Context 간 이벤트
    }
```

> **`Mutable` / `Immutable`**: `spakky.core.common.mutability`의 기반 클래스입니다.
> 이 둘 중 하나를 상속한 클래스는 어노테이션이 붙은 속성으로 키워드 전용 `__init__`과 `__repr__`을 얻고, 그 하위 클래스도 데코레이터 없이 같은 방식으로 필드를 더합니다.
> `AbstractEntity`와 `AbstractAggregateRoot`는 `Mutable`, `AbstractValueObject`와 `AbstractEvent`, `AbstractCommand`, `AbstractQuery`는 `Immutable`입니다.
> 필드 설정은 같은 모듈의 `field()`로 하고(`dataclasses.field()`를 쓰면 `ForeignFieldError`), 필드 조회는 `fields()`, 일부만 바꾼 복사는 `replace()`로 합니다. 표준 `dataclasses` 모듈은 쓰지 않으므로 `dataclasses.fields()`, `dataclasses.replace()`, `dataclasses.asdict()`는 이 클래스들에 동작하지 않습니다.
> pydantic은 `__get_pydantic_core_schema__` 훅으로 이 클래스들을 읽습니다. 검증은 생성자를 거치고, 직렬화에는 생성자가 받는 필드만 들어갑니다.

### Entity

- `uid`, `version` (UUID v7), `created_at`, `updated_at` 필드
- 동등성: `uid` 기반 (identity equality)
- `__setattr__` 오버라이드: 유효성 검사 + `updated_at`/`version` 자동 갱신
- `persisted_version`/`mark_persisted()`: 저장소에 있다고 알고 있는 version 추적(낙관적 lock 비교용, 저장소 구현이 사용)
- 추상 메서드: `next_id()`
- `validate()`는 기본 no-op virtual hook이며, 필요 시 재정의한다. `__post_init__()`에서 생성 직후 호출하고 변경 시에도 재검증

### AggregateRoot

- `AbstractEntity`를 확장
- `__events: list[AbstractDomainEvent]`를 내부적으로 관리
- `add_event()`, `remove_event()`, `clear_events()`, `events` (프로퍼티, 복사본 반환)

### ValueObject

- 동등성: 필드 값을 `dataclasses.astuple`과 같은 모양의 tuple로 만들어 비교 (structural equality). 값을 deep copy하지 않음
- 모든 속성 타입이 hashable인지 `__init_subclass__`에서 검증
- `clone()` → `self` 반환 (불변이므로 안전)
- `validate()`는 기본 no-op virtual hook이며, 필요 시 재정의한다. `__post_init__()`에서 생성 직후 호출

### Event

- `event_id: UUID`, `timestamp: datetime`
- `event_name` → 클래스명
- `validate()`는 기본 no-op virtual hook이며, 필요 시 재정의한다. `__post_init__()`에서 생성 직후 호출
- `IComparable` 구현: `timestamp` 기반 비교

### CQRS

```text
ICommandUseCase.run(command: CommandT_contra) -> ResultT_co
IAsyncCommandUseCase.run(command: CommandT_contra) -> Awaitable[ResultT_co]
IQueryUseCase.run(query: QueryT_contra) -> ResultT_co
IAsyncQueryUseCase.run(query: QueryT_contra) -> Awaitable[ResultT_co]
```

Async interface는 covariant `ResultT_co`를 보존하기 위해 `def run(...) -> Awaitable[ResultT_co]`로 선언합니다. Concrete implementation은 `Coroutine`이 `Awaitable`의 subtype이므로 `async def run(...)`을 사용할 수 있습니다.

#### CQRS 조회 원칙

**조회(Query)는 사용자의 직접 구현을 원칙으로 합니다.**

- Repository에 다양한 조회 메서드(`find_by_xxx`, `search_xxx` 등)를 추가하지 않습니다.
- Repository는 Aggregate의 **영속성 관리**(CRUD)만 담당합니다.
- 복잡한 조회는 **QueryUseCase**에서 직접 ORM/SQL을 사용하여 구현합니다.

**이유**: Repository에 조회 관점이 침투하면 도메인이 인프라에 의존하게 되고,
결과적으로 **도메인 오염**의 위험이 높아집니다.

```python
# ❌ 잘못된 예: Repository에 조회 관점 추가
class IUserRepository:
    def find_by_email(self, email: str) -> User | None: ...  # 조회 관점!
    def search_by_name(self, name: str) -> list[User]: ...   # 조회 관점!

# ✅ 올바른 예: QueryUseCase에서 직접 구현
@UseCase()
class FindUserByEmailUseCase(IAsyncQueryUseCase[FindUserByEmailQuery, UserDTO]):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def run(self, query: FindUserByEmailQuery) -> UserDTO:
        # 직접 ORM/SQL 사용
        result = await self._session.execute(
            select(UserTable).where(UserTable.email == query.email)
        )
        ...
```

---

## 데이터 레이어 (spakky-data)

### `@Transactional`과 트랜잭션 Aspect

`Transactional(FunctionAnnotation)` — 메서드에 트랜잭션 경계를 선언합니다.
하나의 어노테이션으로 sync/async를 모두 처리합니다.

| Aspect | @Order | 대상 |
|--------|--------|------|
| `AsyncTransactionalAspect` | 1 | `@Transactional` + `iscoroutinefunction` |
| `TransactionalAspect` | 1 | `@Transactional` + sync |

```python
# 둘 다 동일한 @Transactional() 사용
from spakky.data.aspects.transactional import Transactional

@Transactional()
def sync_method(self): ...

@Transactional()
async def async_method(self): ...
```

두 Aspect는 transaction provider(`AbstractTransaction`, `AbstractAsyncTransaction` Pod) 없이도 만들어지므로, `@Transactional` 메서드가 없는 애플리케이션은 provider 없이 시작합니다. `@Transactional` 메서드가 있는데 그 메서드를 가로채는 Aspect의 provider가 없으면 `TransactionProviderValidationPostProcessor`가 시작 시점에 `TransactionProviderUnavailableError`를 냅니다.

`Transactional.propagation`(`Propagation.JOIN` 기본, `Propagation.SEPARATE`)이 중첩 호출을 정합니다.

| Propagation | 바깥 transaction이 있을 때 |
|-------------|---------------------------|
| `JOIN` | 바깥에 합쳐진다. 같은 session, commit·닫기는 가장 바깥이 한 번. 안쪽 예외가 메서드 밖으로 나가면 rollback-only로 표시되고, 바깥이 정상 종료하면 rollback 후 `TransactionRollbackOnlyError` |
| `SEPARATE` | 바깥을 두고 새 physical transaction을 연다(`initialize()`). 그것만 commit·rollback하고 `dispose()`로 바깥에 돌아간다 |

트랜잭션 Aspect는 scope에 들어간 뒤 `current_frame`으로 그 scope가 transaction을 열었는지(`owner`) 합쳤는지를 받습니다.
여는 호출이면 그 `PhysicalTransaction`에 묶인 `AggregateCollector` buffer를 열고(`begin_transaction`), 합친 호출이면
합친 transaction의 buffer로 모읍니다(`join_transaction` / `leave_transaction`). 합칠지 미리 묻고 나중에 scope를 여는 두 단계가
아니므로, 그 사이에 바깥이 끝나 buffer와 scope가 어긋나는 틈이 없습니다. 여는 호출은
그 transaction이 끝나면(autocommit이면 실제 commit 직후) `commit_transaction()`으로 buffer를 발행 대기열로 넘깁니다.
이 지점이 `@Transactional`의 단일한 "실제 commit 직후" 시점입니다(`spakky.data.aspects.transactional`의 `around`/`around_async`).
같은 자리에서 Aspect는 `TransactionSynchronization`의 after-commit 작업을 돌립니다. 이 작업은 실제로 commit했을 때만 돌고,
rollback·rollback-only·`autocommit=False`로 끝나면 버려집니다. 합쳐진(`JOIN`) 안쪽이 건 작업은 가장 바깥 commit 뒤에,
`SEPARATE` 안쪽이 건 작업은 그 안쪽 commit 직후에 돕니다. 프레임워크 내부 장치용이며(예: Outbox 릴레이 깨우기) 애플리케이션은 호출하지 않습니다.
작업 frame은 buffer와 같이 `PhysicalTransaction`에 묶여 같은 owner 판정으로 열리고 합쳐지며, 그 transaction이 `finished`가 되면
더는 작업을 받지 않습니다(바깥보다 오래 사는 자식 task가 이미 돈 작업 목록에 붙지 않음).

### Repository 인터페이스

`IGenericRepository[AggregateRootT, AggregateIdT_contra]`:
- `get()`, `get_or_none()`, `contains()`, `range()`
- `save()`, `save_all()`, `delete()`, `delete_all()`

`IAsyncGenericRepository` — 비동기 버전.

### AggregateCollector

```python
@Pod(scope=Pod.Scope.CONTEXT)
class AggregateCollector:
    """트랜잭션 내에서 save()된 Aggregate를 추적합니다."""
```

- **CONTEXT 스코프 + ContextVar**: 요청/실행 컨텍스트 단위로 격리
- **physical transaction 단위 buffer**: 가장 바깥 또는 `SEPARATE` transaction마다 buffer를 쌓고, buffer를 그 `PhysicalTransaction`에 묶는다. 합쳐진(`JOIN`) 안쪽은 합친 transaction의 buffer에 모은다
- **buffer stack은 불변 tuple, buffer는 공유 객체**: stack은 `@Transactional` scope를 그대로 따라간다. 자식 task·thread는 stack을 복사해 이어받으므로 합쳐진 자식이 모은 aggregate는 합친 transaction의 buffer에 들어가고, 자식이 연 buffer는 자식 context에만 남는다
- **끝난 transaction의 buffer는 거절한다**: buffer의 닫힘은 묶인 transaction의 `finished`와 같다. 끝난 transaction의 buffer에 모으려 하면 아래 buffer로 넘어가지 않고 `TransactionAlreadyFinishedError`를 낸다. session도 같은 표시를 보므로 쓰기와 aggregate가 서로 다른 transaction으로 갈리지 않는다
- `collect(aggregate)`: Repository에서 save 시 호출 (현재 scope의 transaction buffer에 추가)
- `all()` / `clear()`: 현재 buffer 조회 / 비우기
- `begin_transaction(transaction)` / `join_transaction(transaction)` / `leave_transaction()`: 트랜잭션 Aspect가 연 transaction의 buffer를 열거나, 합친 transaction의 buffer로 모으고 나온다
- `commit_transaction()` / `discard_transaction()`: commit 뒤 발행 대기열로 넘기거나 rollback 시 버린다
- `drain_committed()`: commit된 aggregate를 꺼낸다 (이벤트 발행 Aspect가 호출)

**핵심**: AggregateCollector는 **이벤트의 존재를 모릅니다**. Aggregate만 추적하며, 이벤트 추출은 `spakky-event`의 Aspect가 담당합니다.

### Transaction 추상화

```mermaid
flowchart TD
    tx["AbstractTransaction<br/>context manager"]
    scope["scope(propagation)"]
    frames["ContextVar frame stack (불변 tuple)<br/>frame = (PhysicalTransaction, owner)"]
    physical["PhysicalTransaction<br/>(공유 가변: rollback_only, finished)"]
    enter["__enter__() = scope(JOIN)"]
    init["initialize()<br/>자원을 PhysicalTransaction에 묶음"]
    join["join() / leave()<br/>합친 transaction의 자원 사용"]
    exit["__exit__()"]
    commit["commit()"]
    rollback["rollback()"]
    dispose["dispose()"]
    flag["autocommit_enabled 플래그"]
    async_tx["AbstractAsyncTransaction<br/>async context manager"]

    tx --> scope
    tx --> enter
    scope --> frames
    frames --> physical
    enter --> frames
    frames -->|"새 physical transaction"| init
    frames -->|"진행 중 transaction에 합침"| join
    tx --> exit
    exit -->|"가장 바깥 scope"| commit
    exit -->|"예외 또는 rollback_only"| rollback
    exit -->|"가장 바깥 scope"| dispose
    flag --> exit
    async_tx --> tx
```

- frame stack은 `ContextVar`의 불변 tuple이다. 자식 task·thread는 stack을 복사해 이어받는다.
- 합쳐진 scope의 frame은 바깥 frame과 같은 `PhysicalTransaction` 객체를 가리킨다. 그래서 자식 task에서 합쳐진 scope의 실패도 바깥의 `rollback_only`에 남는다.
- 자식이 연 `SEPARATE` frame과 그 자원(SQLAlchemy session stack도 `ContextVar`)은 자식 context에만 쌓인다.
- 자원은 `PhysicalTransaction`에 묶인다. `initialize()`는 새 자원을 `current_frame.transaction`에 묶고, 합치는 scope는 `join()`으로 합친 transaction의 자원을 자기 context 위에 올린다(`leave()`로 내린다). SQLAlchemy session stack은 frame stack을 그대로 따라가므로, session 조회는 언제나 현재 frame이 가리키는 transaction의 session이다.
- 연 scope가 commit 또는 rollback을 마치면 `dispose()` 전에 `PhysicalTransaction.finished`가 켜진다. 이 표시 하나를 frame 탐색, session 조회, aggregate buffer가 함께 본다.
  - 그 뒤 시작한 `JOIN`은 끝난 frame을 건너뛰어 아래의 살아 있는 transaction에 합치거나 새로 연다. 아래로 넘어가는 것은 이 시작 시점뿐이다.
  - 끝난 transaction의 session과 buffer는 아래 것으로 넘어가지 않고 `TransactionAlreadyFinishedError`를 낸다.
  - 이미 합쳐진 scope가 끝나기 전에 transaction이 먼저 끝났으면 그 scope는 나갈 때도 `TransactionAlreadyFinishedError`를 낸다.

### External Proxy 패턴

**외부 저장소 또는 서비스 호출**을 통한 데이터 접근을 추상화하는 읽기 전용 인터페이스입니다.

> **주의**: External Proxy는 **데이터베이스 접근이 아닙니다**. 외부 REST API, gRPC 서비스, 레거시 시스템,
> 메시지 큐 조회 등 **프로세스 외부의 서비스 호출**을 추상화합니다.
> Repository는 도메인 Aggregate의 영속성을, Proxy는 외부 서비스 데이터 조회를 담당합니다.

- `ProxyModel[ProxyIdT_contra]` — `Immutable`, identity equality
- `IGenericProxy` / `IAsyncGenericProxy` — `get()`, `get_or_none()`, `contains()`, `range()`

**사용 사례**:
- 외부 마이크로서비스 API 호출
- 서드파티 서비스 데이터 조회 (결제, 배송 등)
- 레거시 시스템 연동
- 외부 캐시 서버 조회

---

## 이벤트 레이어 (spakky-event)

### 이벤트 인터페이스 구조

> 설계 배경 및 대안 분석은 [ADR-0001](docs/adr/0001-event-system-redesign.md)을 참조하세요.

5가지 역할 축으로 구성됩니다:

```mermaid
flowchart TD
    subgraph publisher_group ["Publisher: 단일 진입점"]
        publisher[IEventPublisher]
        async_publisher[IAsyncEventPublisher]
    end

    subgraph dispatcher_group ["Dispatcher: 인프로세스 전달"]
        dispatcher[IEventDispatcher]
        async_dispatcher[IAsyncEventDispatcher]
    end

    subgraph bus_group ["EventBus: 외부 전송 진입점"]
        bus[IEventBus]
        async_bus[IAsyncEventBus]
    end

    subgraph consumer_group ["Consumer: 핸들러 등록"]
        consumer[IEventConsumer]
        async_consumer[IAsyncEventConsumer]
    end

    subgraph transport_group ["EventTransport: 실제 메시지 전송"]
        transport[IEventTransport]
        async_transport[IAsyncEventTransport]
    end

    publisher --> dispatcher
    async_publisher --> async_dispatcher
    publisher --> bus
    async_publisher --> async_bus
    consumer --> dispatcher
    async_consumer --> async_dispatcher
    bus --> transport
    async_bus --> async_transport
```

- **Publisher** (`IEventPublisher`): `publish(event: AbstractEvent)` — 타입 기반 라우팅
  - `AbstractDomainEvent` → `EventMediator` (인프로세스 dispatch)
  - `AbstractIntegrationEvent` → `IEventBus` (외부 전송)
- **EventBus** (`IEventBus`): `send(event: AbstractIntegrationEvent)` — Integration Event 발행 진입점, Outbox seam 역할. `DirectEventBus` / `AsyncDirectEventBus`는 기존 tracing header를 보존하고, `SPAKKY_AUTH_SNAPSHOT_PROPAGATION_ENABLED=true`와 request-scope `AuthContext`가 있으면 raw bearer token 대신 signed `AuthContextSnapshot` envelope를 `spakky.auth.context_snapshot` metadata로 주입합니다.
- **EventTransport** (`IEventTransport`): `send(event_name, payload, headers, partition_key)` — 실제 메시지 브로커 전송 (Kafka/RabbitMQ 구현). `partition_key`가 `None`이면 브로커가 라운드로빈으로 분산합니다.
- **Dispatcher**: `dispatch(event)` — 등록된 핸들러에 인프로세스 전달
- **Consumer**: `register(event_type, handler)` — 이벤트 타입과 콜백 연결

### EventPublisher 타입 기반 라우팅

`EventPublisher`는 이벤트 타입에 따라 경로를 결정하는 라우터입니다:

```python
@Pod()
class AsyncEventPublisher(IAsyncEventPublisher):
    _dispatcher: IAsyncEventDispatcher | None
    _bus: IAsyncEventBus

    async def publish(self, event: AbstractEvent) -> None:
        match event:
            case AbstractDomainEvent():
                if self._dispatcher is None:
                    raise DomainEventDispatcherUnavailableError()
                await self._dispatcher.dispatch(event)
            case AbstractIntegrationEvent():
                await self._bus.send(event)
            case _:
                raise UnknownEventTypeError(type(event))
```

- **`IEventBus`는 필수 의존성**: `spakky-event` 플러그인이 `DirectEventBus`를 기본 등록하므로 항상 사용 가능
- **Transport 플러그인 설치 시**: Kafka/RabbitMQ가 `IEventTransport`를 제공하여 `DirectEventBus`가 실제 메시지 브로커로 전송

### Mediator 패턴

별도 `spakky-mediator` 플러그인의 `EventMediator`가 domain Consumer + Dispatcher를 통합합니다. 로컬 제공자는 명시적인 플러그인 선택 없이 등록되지 않습니다.

- `_handlers: dict[type[AbstractEvent], list[callback]]`
- **Resilient dispatch**: 일반 핸들러 예외는 로그로 남기고 나머지 핸들러를 실행합니다. `EventDeferredError`는 호출자에게 전파하고 dispatch를 중단합니다.

`EventMediator` / `AsyncEventMediator`는 `IDomainEventConsumer` / `IAsyncDomainEventConsumer`를 구현합니다. 브로커 consumer는 `IIntegrationEventConsumer` / `IAsyncIntegrationEventConsumer`를 구현하여 역할을 분리합니다. 두 제공자를 함께 로드한 앱에서 consumer를 직접 주입받을 때는 역할별 계약을 사용합니다.

9.0.0의 설치·플러그인 선택·구체 구현 import 변경은 [이벤트 마이그레이션 가이드](docs/guides/events-migration.md)를 참고하세요.

### `@EventHandler`와 `@on_event`

```python
from spakky.event.stereotype.event_handler import EventHandler, on_event

@EventHandler()
class UserEventHandler:
    @on_event(UserCreatedEvent)
    async def on_user_created(self, event: UserCreatedEvent) -> None:
        ...
```

`spakky-mediator`의 `EventHandlerRegistrationPostProcessor`가 domain handler를 로컬 Consumer에 등록합니다. Kafka/RabbitMQ의 후처리기는 integration handler를 각 broker Consumer에 등록합니다.

코어의 `EventHandlerProviderValidationPostProcessor`는 handler의 이벤트 종류·동기/비동기에 맞는 consumer를 검증합니다. 제공자가 없으면 `EventHandlerProviderUnavailableError`로 기동을 실패시킵니다. dispatcher 없이 Domain Event를 발행하면 `DomainEventDispatcherUnavailableError`, 기본 EventBus에서 transport 없이 Integration Event를 발행하면 `IntegrationEventTransportUnavailableError`입니다.

### 전달 훅 (`spakky.event.delivery`)

소비자(Kafka, RabbitMQ, 메모리 구현체)와 mediator는 `EventDeliveryInstruments` Pod 하나를 주입받습니다. 이 Pod는 다른 패키지가 등록한 구현체를 선택 주입으로 모읍니다. 구현체가 없으면 각 값은 `None`이고 전달 동작은 바뀌지 않습니다.

| 타입 | 호출되는 때 | 구현체 |
|------|-------------|--------|
| `IEventContextCarrier` | 이벤트 버스가 통합 이벤트의 헤더를 만들 때 `inject(headers)`, 소비자가 한 이벤트의 핸들러를 돌리는 동안 `scope(event, headers)` | `spakky-saga`의 `CausationContextCarrier` |
| `IDeliveryListener` | sync 소비자의 전달 시도 하나가 끝날 때 `settled(event, outcome)` | `spakky-saga`의 `FaultDeliveryListener` |
| `IAsyncDeliveryListener` | async 소비자의 전달 시도 하나가 끝날 때 `settled(event, outcome)` | `spakky-saga`의 `AsyncFaultDeliveryListener` |
| `IEventTelemetry` | 발행과 핸들러 호출마다 스팬 기록 | `spakky-opentelemetry`의 `OpenTelemetryEventTelemetry` |

- `settled`는 `IEventContextCarrier`의 `scope` 안에서, 소비자가 `DeliveryOutcome`에 따라 메시지를 확인(ack, offset commit)하기 전에 호출됩니다. `settled`가 예외를 내면 예외가 `deliver()` 밖으로 나가고 메시지는 확인되지 않은 채 다시 전달됩니다.
- `DirectEventBus`, `AsyncDirectEventBus`, `OutboxEventBus`, `AsyncOutboxEventBus`는 `EventDeliveryInstruments`를 받지 않고 `IEventTelemetry`와 `IEventContextCarrier`를 생성자 인자 `telemetry`, `carrier`로 직접 선택 주입받습니다. listener가 `DirectEventBus`를 주입받으므로, 버스가 `EventDeliveryInstruments`를 받으면 생성 순서가 순환하기 때문입니다.

### 트랜잭션-이벤트 통합

`TransactionalEventPublishingAspect`가 `@Transactional` 메서드가 연 physical transaction이 commit된 뒤 이벤트를 자동 발행합니다.
바깥에 합쳐진 안쪽 호출은 commit하지 않으므로 발행하지 않고, 그 aggregate는 가장 바깥의 commit 뒤에 함께 발행됩니다.

```mermaid
sequenceDiagram
    participant U as @Transactional method
    participant EA as "TransactionalEventPublishingAspect<br/>@Order(0)"
    participant TA as "TransactionalAspect<br/>@Order(1)"
    participant R as Repository
    participant C as AggregateCollector
    participant P as EventPublisher
    participant DB as Transaction

    U->>EA: start
    EA->>TA: proceed
    TA->>DB: BEGIN
    TA->>C: begin_transaction(current_frame.transaction)
    TA->>U: UseCase 로직 실행
    U->>U: aggregate.add_event(...)
    U->>R: repository.save(aggregate)
    R->>C: collector.collect(aggregate)

    alt 정상 반환
        TA->>DB: COMMIT
        TA->>C: commit_transaction()
        EA->>C: drain_committed()
        C-->>EA: commit된 Aggregate 목록
        EA->>P: publish(event)
        EA->>U: aggregate.clear_events()
    else 예외 발생 또는 rollback-only
        TA->>DB: ROLLBACK
        TA->>C: discard_transaction()
    end
```

**이벤트는 commit 뒤에 발행된다. rollback된 transaction의 이벤트는 발행되지 않는다.**

### DomainEvent vs IntegrationEvent

| 특성 | DomainEvent | IntegrationEvent |
|------|------------|-----------------|
| **범위** | BC 내부 | BC 외부 (마이크로서비스 간) |
| **발생** | Aggregate에서 | EventHandler에서 명시적 생성 |
| **전달** | `EventMediator` (인프로세스) | `IEventBus` → Message Broker |
| **패키지** | `spakky-event` + `spakky-mediator` | `spakky-event` + 트랜스포트 플러그인 |
| **Outbox** | 불필요 | `IEventBus` `@Primary` 교체로 opt-in |

### Domain → Integration Event 변환 흐름

핸들러가 DomainEvent를 받아 IntegrationEvent를 **명시적으로** 생성합니다:

```python
@EventHandler()
class OrderEventHandler:
    _publisher: IAsyncEventPublisher  # DI 주입

    @on_event(OrderCreatedEvent)
    async def handle(self, event: OrderCreatedEvent) -> None:
        # 인프로세스 처리
        await self._notification_service.send(event.order_id)

        # 외부 전송이 필요한 경우 → IntegrationEvent 생성
        await self._publisher.publish(
            OrderCreatedIntegrationEvent(order_id=event.order_id)
        )
        # → EventPublisher → IEventBus.send() → Kafka/RabbitMQ
```

### Outbox 패턴 (opt-in)

`IEventBus`와 `IEventTransport`의 **2단 인터페이스 분리**로 Outbox PnP를 달성합니다:

```mermaid
flowchart TD
    event_bus["IEventBus"]
    direct["DirectEventBus"]
    outbox_bus["OutboxEventBus<br/>@Primary"]
    table["outbox_table.insert()<br/>같은 트랜잭션"]
    relay["OutboxRelay<br/>background"]
    transport["IEventTransport.send()"]
    broker["Kafka / RabbitMQ"]

    event_bus --> direct
    direct --> transport
    transport --> broker
    event_bus --> outbox_bus
    outbox_bus --> table
    table --> relay
    relay --> transport
```

- **DirectEventBus**: 기본 `IEventBus` 구현. `IEventTransport`에 직접 위임
- **OutboxEventBus**: Outbox 플러그인이 `@Primary`로 `IEventBus`를 교체
- **OutboxRelay**: `IEventTransport`에 의존하여 실제 전송 (DI 경쟁 없음). 메시지를 저장한 transaction이 commit되면 바로 깨어나고, 주기 읽기는 복구용
- **핵심**: `IEventBus`와 `IEventTransport`가 다른 인터페이스이므로 컨테이너의 DI 경쟁 없이 `@Primary` 하나로 PnP 달성

### 시퀀스 다이어그램

```mermaid
sequenceDiagram
    participant S as UseCase
    participant EA as "EventPublishingAspect<br/>(@Order=0)"
    participant TA as "TransactionalAspect<br/>(@Order=1)"
    participant R as Repository
    participant C as "AggregateCollector<br/>(CONTEXT)"
    participant A as Aggregate
    participant P as "EventPublisher<br/>(타입 라우터)"
    participant M as EventMediator
    participant H as EventHandler
    participant B as "EventBus<br/>(Kafka/RabbitMQ)"
    participant DB as Database

    Note over S,DB: @Transactional 메서드 호출

    S->>EA: execute()
    activate EA

    EA->>TA: around()
    activate TA
    TA->>DB: BEGIN TRANSACTION
    TA->>C: begin_transaction()

    TA->>S: 비즈니스 로직
    S->>A: Aggregate.create(...)
    A->>A: add_event(CreatedEvent)

    S->>R: save(aggregate)
    R->>DB: session.add(aggregate)
    R->>C: collect(aggregate)
    Note right of C: 이벤트 모름!<br/>Aggregate만 추적

    TA->>DB: COMMIT
    TA->>C: commit_transaction()
    deactivate TA

    Note over EA,H: @AfterReturning: commit 뒤 이벤트 발행

    EA->>C: drain_committed()
    C-->>EA: [Aggregate]

    loop for each aggregate
        EA->>A: aggregate.events
        A-->>EA: [DomainEvent]
        EA->>A: clear_events()
    end

    loop for each event
        EA->>P: publish(DomainEvent)
        P->>M: dispatch(DomainEvent)
        M->>H: @on_event handler
        opt Handler creates IntegrationEvent
            H->>P: publish(IntegrationEvent)
            P->>B: send(IntegrationEvent)
        end
    end

    deactivate EA
```

---

## 태스크 레이어 (spakky-task)

태스크 큐 추상화를 제공합니다. 구현체(Celery 등)와 독립된 선언적 인터페이스로, 비즈니스 로직에서 태스크 큐 세부사항을 분리합니다.

### `@TaskHandler`와 `@task`

```python
from spakky.task import TaskHandler, task

@TaskHandler()
class EmailTaskHandler:
    @task
    def send_email(self, to: str, subject: str, body: str) -> None:
        """AOP Aspect가 호출을 가로채 브로커로 디스패치합니다."""
        ...
```

- **`@TaskHandler`**: `Pod`의 서브클래스. 태스크 메서드를 포함하는 클래스를 마킹합니다.
- **`@task`**: 메서드에 `TaskRoute` 어노테이션을 부착. 플러그인 Aspect가 호출을 가로채 브로커로 디스패치합니다.
- **`@schedule`**: 정기 실행용. PostProcessor가 브로커 스케줄러에 등록합니다. `interval`, `at`, `crontab` 중 하나를 지정합니다.

### `Crontab`

Python 네이티브 타입 기반 cron 명세입니다. 문자열 대신 `Weekday`/`Month` IntEnum을 사용합니다.

| 필드 | 타입 | 기본값 |
|------|------|--------|
| `month` | `Month \| tuple[Month, ...] \| None` | `None` (매월) |
| `day` | `int \| tuple[int, ...] \| None` | `None` (매일) |
| `weekday` | `Weekday \| tuple[Weekday, ...] \| None` | `None` (매일) |
| `hour` | `int` | `0` |
| `minute` | `int` | `0` |

### `TaskRegistrationPostProcessor`

`@TaskHandler` Pod를 스캔하여 `@task` 메서드의 `TaskRoute`를 수집합니다. 수집한 라우트는 `get_task_routes()`로 조회합니다. `spakky-celery`의 `CeleryPostProcessor`는 이 PostProcessor를 거치지 않고 `@TaskHandler` Pod를 직접 스캔해 Celery task와 beat schedule을 등록합니다.

### `ITaskResult`

디스패치된 태스크의 결과 핸들입니다. 구현체(예: `CeleryTaskResult`)가 브로커별로 제공합니다.

- `task_id` — 디스패치된 태스크의 고유 식별자
- `get()` / `get_async()` — 태스크 완료까지 대기 후 결과 반환

> **분리 배경**: `@task`(온디맨드)와 `@schedule`(정기)의 분리 근거는 [ADR-0003](docs/adr/0003-task-schedule-decorator-split.md) 참조.

---

## 트레이싱 레이어 (spakky-tracing)

분산 트레이싱 추상화를 제공합니다. W3C Trace Context Level 2와 호환되는 `TraceContext`와 `ITracePropagator` 인터페이스를 정의하며, 순수 Python 구현체(`W3CTracePropagator`)를 기본 등록합니다.

### `TraceContext`

`Immutable` 클래스로, `contextvars` 기반의 ambient trace context를 관리합니다.

| 필드 | 설명 |
|------|------|
| `trace_id` | 128-bit hex (32자) |
| `span_id` | 64-bit hex (16자) |
| `parent_span_id` | 부모 span ID (루트는 `None`) |
| `trace_flags` | 트레이스 플래그 (0x01 = sampled) |

**주요 메서드:**

- `new_root()` → 새 루트 트레이스 생성
- `child()` → 현재 컨텍스트의 자식 스팬 생성
- `to_traceparent()` / `from_traceparent()` → W3C traceparent 직렬화/역직렬화
- `get()` / `set()` / `clear()` → `contextvars` 기반 ambient context 접근

### `ITracePropagator`

서비스 경계를 넘는 트레이스 컨텍스트 전파 인터페이스입니다. OpenTelemetry `TextMapPropagator` 규약을 따릅니다.

| 메서드 | 설명 |
|--------|------|
| `inject(carrier)` | 현재 `TraceContext`를 캐리어(헤더 딕셔너리)에 기록 |
| `extract(carrier)` | 캐리어에서 `TraceContext`를 복원 |
| `fields()` | 사용하는 헤더 필드명 반환 |

### `W3CTracePropagator`

기본 `ITracePropagator` 구현체입니다. `traceparent` 헤더를 사용합니다. 외부 의존성 없이 순수 Python으로 구현되어 있습니다.

### OTel 교체 메커니즘

`spakky-opentelemetry`가 설치되면 `OTelSetupPostProcessor`가 `W3CTracePropagator`를 `OTelTracePropagator`로 런타임 교체합니다. 자세한 내용은 [ADR-0004](docs/adr/0004-distributed-tracing-architecture.md) 참조.

---

## 아웃박스 레이어 (spakky-outbox)

Transactional Outbox 패턴의 추상화를 제공합니다. `IEventBus`를 `@Primary`로 교체하여 이벤트를 트랜잭션 내에서 아웃박스에 저장하고, 백그라운드 릴레이가 외부 트랜스포트로 전송합니다. bus는 저장할 때 `TransactionSynchronization`에 after-commit 작업으로 `OutboxRelayWakeup.notify`를 걸어, 그 transaction이 실제로 commit되면 릴레이가 polling 주기를 기다리지 않고 읽습니다. `@Transactional` 밖에서 저장한 메시지와 보내지 못한 메시지는 `polling_interval_seconds` 주기 읽기가 복구합니다.

### PnP 아키텍처

```mermaid
flowchart TD
    event_bus["IEventBus"]
    direct["DirectEventBus"]
    outbox_bus["OutboxEventBus<br/>@Primary"]
    table["outbox_table.insert()<br/>같은 트랜잭션"]
    relay["OutboxRelay<br/>background"]
    transport["IEventTransport"]
    broker["Kafka / RabbitMQ"]

    event_bus --> direct
    direct --> transport
    transport --> broker
    event_bus --> outbox_bus
    outbox_bus --> table
    table --> relay
    relay --> transport
```

`IEventBus`와 `IEventTransport`가 다른 인터페이스이므로 DI 경쟁 없이 `@Primary` 교체로 PnP를 달성합니다.

### 컴포넌트

| 컴포넌트 | 설명 |
|---------|------|
| `IOutboxStorage` / `IAsyncOutboxStorage` | 아웃박스 메시지 저장소 포트. 파티션 키를 통째로 claim하고, 재시도를 소진한 메시지를 발행 포기(abandoned) 상태로 분리하며, 보내지 못한 메시지의 claim을 `release_claim()`으로 바로 푼다 |
| `OutboxEventBus` / `AsyncOutboxEventBus` | `@Primary`로 `DirectEventBus`를 교체하는 EventBus seam. 저장되는 Outbox headers에는 tracing metadata와 signed `AuthContextSnapshot` metadata가 함께 보존되며 raw bearer token은 저장하지 않음 |
| `OutboxProviderValidationPostProcessor` | `IOutboxStorage`, `IAsyncOutboxStorage`, `IEventTransport`, `IAsyncEventTransport` 가운데 Pod가 없는 계약이 있으면 Pod를 만들기 전에 `OutboxProviderUnavailableError`(`provider_types`에 빠진 계약 전부)로 시작을 막음 |
| `OutboxRelayWakeup` | bus가 commit 뒤 릴레이를 깨우는 내부 신호. 릴레이는 시작할 때 구독하고 멈출 때 해제 |
| `OutboxRelayBackgroundService` / `AsyncOutboxRelayBackgroundService` | 백그라운드 릴레이 (commit 직후 깨어남 또는 복구용 주기 읽기 → 배치 `IEventTransport.send()` → 배치 끝 `flush()` → 발행 완료 표시). transport가 영구적이고 특정 레코드에 귀속되는 거부를 확정한 경우에만 retry 예산을 소모한다. connection·timeout·queue 등 transport 자체 장애는 retry/abandon 예산을 소모하지 않으며, 초기 `send()` 장애면 확인되지 않은 레코드를 pending으로 남긴다. 배치 `flush()` 장애 후 개별 재확인 중 transport 장애가 발생하면 그 전에 확정된 레코드만 published 처리하고 나머지를 pending으로 남긴다. 영구 거부된 파티션 키는 그 배치의 후속 메시지를 보류하여 키 단위 순서를 보전하고, 재시도를 소진한 메시지는 발행 포기 처리하여 키를 다시 진행. 한 읽기에서 발행·포기하지 않은 메시지는 `release_claim()`으로 claim을 풀고, 읽기 중 DB 오류는 로그만 남기고 루프를 계속 돈다 |
| `OutboxConfig` | 환경변수 기반 설정 (복구용 polling interval, batch size, retry 등) |
| `OutboxMessage` | 아웃박스 메시지 모델 |

### 저장소 구현

`spakky-sqlalchemy`는 `spakky.contributions.spakky.outbox` entry point로 `SqlAlchemyOutboxStorage`와 `OutboxMessageTable`을 기여합니다. 이 contribution은 `spakky-outbox` feature와 `spakky-sqlalchemy` provider가 모두 active일 때 base plugin 이후 로드됩니다. 커스텀 저장소는 `IAsyncOutboxStorage`를 구현합니다.

Agent persistence도 같은 contribution 모델을 사용합니다. `spakky.contributions.spakky.agent` entry point는 `SqlAlchemyAgentStateRepository`, `SqlAlchemyAgentSignalRepository`, `SqlAlchemyAgentEvidenceRepository`, `SqlAlchemyAgentTaskStore`(`ITaskStore`)와 `spakky_agent_state`, `spakky_agent_signal`, `spakky_agent_evidence`, `spakky_agent_evidence_origin`, `spakky_agent_conversation_turn` table을 등록합니다. Durable `@Agent`는 이 repository port가 없으면 bootstrap에서 실패하며, 운영용 in-memory fallback은 없습니다.

> **설계 배경**: [ADR-0002](docs/adr/0002-outbox-plugin-architecture.md), [ADR-0005](docs/adr/0005-merge-outbox-sqlalchemy-into-sqlalchemy.md), [ADR-0006](docs/adr/0006-move-outbox-to-core.md) 참조.

---

## 사가 레이어 (spakky-saga)

구독자가 이벤트 처리를 포기하면 그 이벤트의 `Fault`를 발행하고, 이벤트를 낸 쪽이 `@on_fault` 핸들러로 받아 자기 일을 되돌립니다. 흐름을 한 곳에서 지휘하는 오케스트레이터는 없습니다. `spakky-saga`는 `spakky-event`의 전달 훅(`IDeliveryListener`, `IAsyncDeliveryListener`, `IEventContextCarrier`) 구현체를 Pod로 등록하고, `spakky-event`는 `spakky-saga`를 import하지 않습니다.

### `Fault`와 `@on_fault`

```python
from spakky.event.stereotype.event_handler import EventHandler, on_event
from spakky.saga import Fault, on_fault

@EventHandler(subscriber="quota")
class QuotaHandler:
    @on_event(DocumentSubmitted)
    async def reserve(self, event: DocumentSubmitted) -> None:
        ...

    @on_fault(QuotaReserved)
    async def release(self, fault: Fault[QuotaReserved]) -> None:
        ...
```

`Fault[QuotaReserved]`는 `QuotaReserved`를 받은 구독자가 그 이벤트를 포기했다는 뜻의 이벤트입니다. `Fault.of_type(QuotaReserved)`가 `QuotaReserved`용 클래스를 처음 한 번 만들고, `@on_fault(QuotaReserved)`는 그 클래스로 `EventRoute`를 붙입니다. 그래서 소비자와 mediator에는 Fault를 위한 분기가 없습니다.

| 원래 이벤트 | Fault 클래스 | 전달 |
|-------------|--------------|------|
| `AbstractIntegrationEvent` | `IntegrationFault` | 브로커. 이름은 `<원래 이벤트 이름>.fault`, `partition_key`는 원래 이벤트의 값 |
| `AbstractDomainEvent` | `DomainFault` | 프로세스 안. `IEventDispatcher`, `IAsyncEventDispatcher` |

`Fault`의 필드는 `event`(원래 이벤트), `subscriber`(포기한 구독자), `failures`(`HandlerFailure` 튜플), `attempts`, `failed_at`이고, `error` 프로퍼티는 `failures`를 한 줄 문자열로 잇습니다. `event_id`는 원래 이벤트의 `event_id`와 구독자 이름에서 만든 UUIDv5라서, 같은 포기에서 나온 Fault는 몇 번 발행돼도 `event_id`가 같습니다.

### Fault를 내는 자리

`FaultDeliveryListener`(async는 `AsyncFaultDeliveryListener`)가 `settled(event, outcome)`에서 `DeliveryOutcome`을 봅니다.

| `outcome` | `event` | 하는 일 |
|-----------|---------|---------|
| `DeliveryDeadLettered` | Fault가 아닌 이벤트 | `Fault.of(event, dead_letter)`를 발행합니다 |
| `DeliveryDeadLettered` | Fault | 아무것도 하지 않습니다. Fault의 Fault는 없습니다 |
| `DeliveryCompleted` | Fault | 원인 사슬의 첫 이벤트를 `KnownEvents`로 되돌려 그 이벤트의 Fault(`fault.passed_to(parent)`)를 발행합니다 |
| `DeliveryRetry`, `DeliveryDeferred` | 모두 | 아무것도 하지 않습니다 |

통합 이벤트의 Fault는 `DirectEventBus`(async는 `AsyncDirectEventBus`)로 바로 브로커에 보냅니다. `spakky-outbox`가 로드돼 있어도 outbox 테이블을 거치지 않습니다. 메시지를 소비하는 중에는 outbox 레코드를 함께 커밋할 비즈니스 트랜잭션이 없기 때문입니다. 도메인 이벤트의 Fault는 컨테이너에서 찾은 `IEventDispatcher`(async는 `IAsyncEventDispatcher`)로 보내고, dispatcher가 없으면 `FaultDispatcherUnavailableError`가 납니다.

### 원인 사슬

```mermaid
sequenceDiagram
  participant Documents as 문서 서비스
  participant Quota as 용량 서비스
  participant Storage as 저장소 서비스

  Documents->>Quota: DocumentSubmitted
  Quota->>Storage: QuotaReserved (causes: DocumentSubmitted)
  Note over Storage: 구독자 storage가 포기
  Storage-->>Quota: Fault[QuotaReserved] (causes: DocumentSubmitted)
  Note over Quota: @on_fault(QuotaReserved) 완료
  Quota-->>Documents: Fault[DocumentSubmitted]
```

`CausationContextCarrier`가 원인 사슬을 나릅니다.

- `scope(event, headers)`: 핸들러가 도는 동안 `Causation`을 `ContextVar`에 둡니다. 받은 이벤트의 원인은 `x-spakky-saga-causes` 헤더(`CAUSES_HEADER`)에서 읽고, 헤더가 없는 프로세스 안 전달에서는 지금 발행 중인 원인을 씁니다.
- `inject(headers)`: 핸들러 안에서 나가는 통합 이벤트에 `x-spakky-saga-causes` 헤더를 붙입니다. 값은 `Cause`(이벤트 이름과 JSON 본문)의 목록이고 가까운 원인이 앞에 오며, 16개(`MAX_CAUSES`)까지만 싣습니다.
- Fault를 처리하는 동안 나가는 이벤트에는 원인을 싣지 않습니다. 되돌리는 유스케이스가 낸 이벤트는 새 흐름입니다.

`KnownEventPostProcessor`는 `@EventHandler` 클래스의 `@on_event` 이벤트 타입을 `KnownEvents`에 모읍니다. `KnownEvents.restore(cause)`가 헤더의 `Cause`를 이벤트 객체로 되돌리고, 그 타입을 받는 핸들러가 애플리케이션에 없으면 경고 로그를 남기고 Fault를 더 올리지 않습니다.

### 에러 계층

```mermaid
flowchart TD
    base["AbstractSpakkySagaError<br/>ABC"]
    unsupported[UnsupportedFaultEventTypeError]
    dispatcher[FaultDispatcherUnavailableError]
    unserializable[UnserializableCauseEventError]

    base --> unsupported
    base --> dispatcher
    base --> unserializable
```

> **설계 배경**: [ADR-0027](docs/adr/0027-choreography-saga-with-event-faults.md) 참조.

---

## 플러그인 구현체

### UI 플러그인

| 플러그인 | PostProcessor | 역할 |
|---------|---------------|------|
| `spakky-fastapi` | `RegisterRoutesPostProcessor` | `@ApiController`의 라우트를 FastAPI에 등록. FastAPI 표식(`Body()`, `Query()`, `Depends()` 등)이 없는 `Mutable`/`Immutable` 타입 핸들러 인자는 `ModelBodyParameters`가 요청 본문(`Body()`)으로 표시 |
| | `BindLifespanPostProcessor` | 앱 라이프사이클 바인딩 |
| | `AddBuiltInMiddlewaresPostProcessor` | `ErrorHandlingMiddleware` 추가. `ITracePropagator` Pod가 있으면 `TracingMiddleware`도 추가 |
| | `RegisterActuatorPostProcessor` | `ActuatorAggregationService`가 있을 때 FastAPI actuator route 등록 |
| `spakky-typer` | `TyperCLIPostProcessor` | `@CliController`의 커맨드를 Typer에 등록 |
| | `ActuatorTyperCommandPostProcessor` | `ActuatorAggregationService`가 있을 때 actuator command group 등록 |
| `spakky-grpc` | `RegisterServicesPostProcessor` | `@GrpcController`의 `@rpc` 메서드를 gRPC 서비스로 등록 |
| | `AddInterceptorsPostProcessor` | `ErrorHandlingInterceptor` 추가. `ITracePropagator` Pod가 있으면 `TracingInterceptor`도 추가 |
| | `BindServerPostProcessor` | gRPC 서버 바인딩 및 라이프사이클 관리 |

### Agent 프로토콜 플러그인

| 플러그인 | 등록/공개 컴포넌트 | 외부 의존성 |
|---------|------------------|-----------|
| `spakky-agui` | typed multimodal inbound, `AgUiConfig`, `AgUiProjector`, `AgUiRunDriver`, SSE/HTTP/WebSocket/stdio endpoints, deferred-tool HITL ingestion | `ag-ui-protocol`, `fastapi[standard]`, `pydantic-settings`, `spakky-agent` |
| `spakky-a2a` | validated multimodal inbound, A2A registry/server post-processors, `@A2ACompatible`, `A2AAgentDelegate`, in-memory `IA2ATaskRepository` fallback | `a2a-sdk[http-server]`, `grpcio`, `pydantic`, `pydantic-settings`, `spakky-agent` |
| `spakky-mcp` | `McpConfig`, `McpClient.open_runner`, runtime MCP server resolution, lazy `mcp_search_tools`/`mcp_call_tool` catalog merge | `mcp`, `httpx`, `pydantic-settings`, `spakky-agent` |

### 트랜스포트 플러그인

| 플러그인 | 등록 컴포넌트 | 외부 의존성 |
|---------|-------------|-----------|
| `spakky-rabbitmq` | ConnectionConfig, Consumer, `RabbitMQEventTransport`, PostProcessor | `aio-pika`, `pika`, `pydantic`, `spakky-tracing` (컨텍스트 전파) |
| `spakky-kafka` | ConnectionConfig, Consumer, `KafkaEventTransport`, PostProcessor | `aiokafka`, `confluent-kafka`, `pydantic`, `spakky-tracing` (컨텍스트 전파) |

### 인프라 플러그인

| 플러그인 | 등록 컴포넌트 | 외부 의존성 |
|---------|-------------|-----------|
| `spakky-sqlalchemy` | ConnectionConfig, SchemaRegistry, Session/ConnectionManager, Transaction; `spakky-outbox` contribution으로 `SqlAlchemyOutboxStorage` (sync+async), `OutboxMessageTable`; `spakky-agent` contribution으로 agent state/signal/evidence repository와 table; `spakky-event` contribution으로 `SqlAlchemyProcessedEventStore` (sync+async), `ProcessedEventTable` | `sqlalchemy`; outbox contribution에는 `outbox` extra, agent contribution에는 `agent` extra, event contribution에는 `event` extra 또는 별도 설치 필요 |
| `spakky-cryptography` | `CryptographyAuthProvider`; `spakky.contributions.spakky.auth` contribution으로 snapshot sign/verify와 password hash/verify capability 선언 | `argon2-cffi`, `bcrypt`, `pycryptodome`, `spakky-auth` |
| `spakky-policy` | `SpakkyPolicyAuthProvider`; `spakky.contributions.spakky.auth` contribution으로 policy/permission/role/scope capability 선언 | `pyyaml`, `spakky-auth` |
| `spakky-oidc` | `OidcAuthenticationProvider`; `spakky.contributions.spakky.auth` contribution으로 bearer authentication capability 선언 | `pyjwt[crypto]`, `spakky-auth` |
| `spakky-oauth` | `OAuthClient` (authorization code + PKCE, refresh, revoke); 저장소 port는 application이 구현 | `httpx`, `pydantic-settings` |
| `spakky-redis` | `RedisCacheConfig`, `RedisCache` (sync+async), `RedisCacheHealthProbe`, `RedisCacheMetricsInfoContributor` | `redis`, `pydantic-settings`, `spakky-cache`, `spakky-actuator` |
| `spakky-openfga` | `OpenFgaConfig`, `OpenFgaSdkCheckClient`, `OpenFgaAuthProvider` | `openfga-sdk`, `pydantic-settings`, `spakky-auth` |
| `spakky-llm` | `LlmConfig`, `LlmAgentModel`, OpenAI/Anthropic/Google SDK provider, explicit `GoogleTextEmbedding` | `openai`, `anthropic`, `google-genai`, `google-auth`, `httpx`, `httpx2`, `jsonschema-rs`, `pydantic-settings`, `spakky-agent` |

### 태스크 플러그인

| 플러그인 | 등록 컴포넌트 | 외부 의존성 |
|---------|-------------|----------|
| `spakky-task` | `DirectTaskExecutor`, `TaskRegistrationPostProcessor` | (없음 — 추상화만 제공) |
| `spakky-celery` | `CeleryConfig`, `CeleryPostProcessor`, `CeleryTaskDispatchAspect` (sync+async) | `celery`, `pydantic-settings`, `spakky-tracing` (컨텍스트 전파) |

**태스크 시스템 아키텍처:**

- **`@task`**: 온디맨드 디스패치용. AOP Aspect가 호출을 가로채 브로커로 전달
- **`@schedule`**: 정기 실행용. PostProcessor가 Celery Beat에 스케줄 등록
- **`Crontab`**: Python 네이티브 타입 기반 cron 명세 (문자열 대신 `Weekday`/`Month` IntEnum 사용)
- **분리 배경**: [ADR-0003](docs/adr/0003-task-schedule-decorator-split.md) 참조

### Observability 플러그인

| 플러그인 | 등록 컴포넌트 | 외부 의존성 |
|---------|-------------|-----------|
| `spakky-logging` | `LoggingConfig`, `LoggingSetupPostProcessor`, `LoggingAspect`, `AsyncLoggingAspect`, `LogContextBinder` | `pydantic-settings` |
| `spakky-opentelemetry` | `OpenTelemetryConfig`, `OTelSetupPostProcessor`, `LogContextBridge`, `OpenTelemetryAgentTelemetry` + `IAgentTelemetry` binding, `OpenTelemetryEventTelemetry` + `IEventTelemetry` binding | `opentelemetry-api/sdk/exporter`, `pydantic-settings`, `spakky-tracing`, `spakky-agent`, `spakky-event`; logging extra는 optional |

**OTel Propagator 교체 메커니즘:**

`spakky-tracing`은 기본 `W3CTracePropagator`를 등록합니다. `spakky-opentelemetry`가 설치되면 `OTelSetupPostProcessor`(`@Order(0)`)가 Pod 후처리 시 `W3CTracePropagator` 인스턴스를 감지하여 `OTelTracePropagator`로 교체합니다. 동시에 OTel `TracerProvider`(exporter, sampler, resource)를 초기화합니다.

`OpenTelemetryAgentTelemetry` 또한 plugin 초기화에서 `IAgentTelemetry`에 bind됩니다. RUN/MODEL/TOOL/RETRIEVAL을 각각 `invoke_agent`/`generate_content`/`execute_tool`/`retrieval`로 매핑하고 OTel span kind는 INTERNAL/CLIENT/INTERNAL/CLIENT입니다. Core record nanosecond timestamp를 `start_span(start_time=...)`/`end(end_time=...)`에 exact 전달하고 OK/ERROR status와 error code를 OTel status, `error.type`에 매핑합니다.

Parent는 ambient `TraceContext`가 있으면 같은 trace/span id·flags의 non-recording parent로 구성하고, 없으면 explicit empty context로 root span을 만듭니다. Ambient OTel current span을 자동 상속하거나 completed Agent record 사이의 parent/child를 추론하지 않습니다. Scalar attributes만 전달하고 prompt/context/retrieval query·body/tool argument·result raw key를 denylist로 제거한 뒤 semantic operation/error attribute를 adapter가 고정합니다.

**LogContextBridge:** `spakky-logging`이 함께 설치되면 `LogContextBridge.sync()`로 현재 `TraceContext`의 trace_id/span_id를 `LogContext`에 바인딩할 수 있습니다. optional dependency이므로 `spakky-logging` 미설치 시 no-op으로 동작합니다.

---

## 설계 결정

### 어노테이션 MRO 인덱싱

| 결정 | 선택 | 이유 |
|------|------|------|
| 어노테이션 조회 방식 | MRO 전체 인덱싱 | `Pod.exists()`가 모든 스테레오타입에 작동 |
| 메타데이터 저장 위치 | 객체의 `__spakky_annotation_metadata__` 속성 | 데코레이터 기반, 분산 선언 가능 |

### 싱글턴 vs ContextVar

| 결정 | 선택 | 이유 |
|------|------|------|
| SINGLETON 동시성 | `RLock` + double-checked locking | Thread-safe 싱글턴 보장 |
| CONTEXT 구현 | `contextvars.ContextVar` | asyncio 컨텍스트 격리 (요청 당 Session 등) |

### AOP Dynamic Proxy

| 결정 | 선택 | 이유 |
|------|------|------|
| 프록시 방식 | `types.new_class()` 런타임 서브클래스 | `isinstance()` 투명성 유지 |
| Advisor 체이닝 | `self.next` 링크드 리스트 | 다중 Aspect 중첩 지원, @Order로 순서 제어 |

### 이벤트 아키텍처

> 상세 배경 및 대안 분석은 [ADR-0001](docs/adr/0001-event-system-redesign.md)을 참조하세요.

| 결정 | 선택 | 이유 |
|------|------|------|
| UoW 패턴 | ❌ 불필요 | SQLAlchemy Session이 이미 UoW 역할 수행 |
| 이벤트 수집 | `AggregateCollector` + Aspect | 자동화, 사용자 코드 무침투 |
| Collector가 이벤트를 아나? | ❌ 모름 | Aggregate만 추적, SRP + 단방향 의존 |
| Aspect 순서 | `@Order`로 제어 | Event(0)가 바깥, Transaction(1)이 안쪽. commit이 끝난 뒤 발행 |
| 발행 진입점 | `IEventPublisher` 단일 | 타입 기반 라우팅으로 Domain/Integration 통합 |
| Domain Event 전달 | 명시적 `spakky-mediator`의 `EventMediator` | Spring `@EventListener`, eShop `MediatR` 패턴 |
| Integration Event 전송 | `IEventBus` → `IEventTransport` 2단 분리 | eShop `IEventBus` 패턴, Outbox seam 확보, DI 경쟁 제거 |
| Outbox 패턴 | `IEventBus` `@Primary` 교체, opt-in | 2단 인터페이스 분리로 PnP 달성, 강제 아닌 선택 |
| 제공자 미설치 시 | handler 선언은 기동 오류, 미지원 발행은 typed configuration 오류 | 누락과 조용한 이벤트 폐기 방지 |
| Handler 실패 | 로그 후 나머지 handler 실행 | commit 뒤에 실행하므로 rollback하지 않음. `EventDeferredError`만 호출자에게 전파 |

### 플러그인 시스템

| 결정 | 선택 | 이유 |
|------|------|------|
| 플러그인 발견 | `importlib.metadata.entry_points` | 표준 Python 패키징 메커니즘 활용 |
| 초기화 규약 | `initialize(app: SpakkyApplication)` | 단순한 함수 호출 인터페이스 |

---

## Architecture Decision Records

주요 아키텍처 의사결정은 [docs/adr/](docs/adr/README.md)에 ADR(Architecture Decision Record)로 관리합니다.

| ADR | 결정 | 상태 |
|-----|------|------|
| [0001](docs/adr/0001-event-system-redesign.md) | 이벤트 시스템 재설계 | Accepted |
| [0002](docs/adr/0002-outbox-plugin-architecture.md) | Outbox plugin architecture | Accepted |
| [0003](docs/adr/0003-task-schedule-decorator-split.md) | `@task`/`@schedule` 분리 | Accepted |
| [0004](docs/adr/0004-distributed-tracing-architecture.md) | 분산 tracing architecture | Accepted |
| [0005](docs/adr/0005-merge-outbox-sqlalchemy-into-sqlalchemy.md) | Outbox SQLAlchemy 구현 통합 | Accepted |
| [0006](docs/adr/0006-move-outbox-to-core.md) | `spakky-outbox` core 승격 | Accepted |
| [0007](docs/adr/0007-spakky-saga-plan.md) | Saga orchestration core | Superseded by [0027](docs/adr/0027-choreography-saga-with-event-faults.md) |
| [0008](docs/adr/0008-type-safety-hardening.md) | Type safety hardening | Accepted |
| [0009](docs/adr/0009-agentic-hexagonal-architecture.md) | Agentic Hexagonal Architecture | Accepted |
| [0010](docs/adr/0010-feature-contribution-policy.md) | Feature contribution policy | Accepted |
| [0011](docs/adr/0011-auth-contribution-routing-boundary.md) | Auth contribution routing boundary | Proposed |
| [0012](docs/adr/0012-contribution-routing-policy.md) | Contribution routing policy | Proposed |
| [0013](docs/adr/0013-declarative-agent-loop-ownership.md) | 선언형 Agent loop ownership | Accepted |
| [0014](docs/adr/0014-ai-pr-review-auto-approval-policy.md) | AI PR review auto-approval policy | Accepted |
| [0015](docs/adr/0015-multi-provider-llm-official-sdk-adapters.md) | Multi-provider LLM official SDK adapters | Accepted |
| [0016](docs/adr/0016-operator-owned-model-catalog.md) | Operator-owned model catalog와 opaque model routing | Accepted |
| [0017](docs/adr/0017-bounded-iterative-agent-loop.md) | Bounded iterative model/tool loop | Accepted |
| [0018](docs/adr/0018-typed-agent-output-and-context.md) | Typed agent output과 composed execution context | Accepted |
| [0019](docs/adr/0019-minimal-retrieval-runtime.md) | Minimal retrieval runtime | Accepted |
| [0020](docs/adr/0020-agent-memory-evaluation-cost-telemetry.md) | Semantic memory, evaluation, pricing과 Agent telemetry | Accepted |
| [0021](docs/adr/0021-multimodal-model-content-and-llm-execution-policy.md) | Multimodal model content와 explicit LLM execution policy | Accepted |
| [0022](docs/adr/0022-optional-domain-event-mediator-provider.md) | 로컬 domain event mediator의 명시적 플러그인 분리 | Accepted |
| [0023](docs/adr/0023-live-per-run-signal-mailbox.md) | 실행별 신호 메일박스와 control·steering 두 차선 | Accepted |
| [0024](docs/adr/0024-subscriber-delivery-contract.md) | 구독자별 전달 계약과 멱등 소비, 메모리 통합 이벤트 구현체 | Accepted |
| [0025](docs/adr/0025-application-custom-agent-events.md) | 애플리케이션 정의 Agent 이벤트 | Accepted |
| [0026](docs/adr/0026-full-json-schema-2020-12-structured-output.md) | 구조화 출력과 도구 스키마의 JSON Schema 2020-12 전체 지원 | Accepted |
| [0027](docs/adr/0027-choreography-saga-with-event-faults.md) | 이벤트 `Fault`와 `@on_fault` 기반 코리오그래피 사가, 오케스트레이터 삭제 | Accepted |

---

## 참고 자료

- [Martin Fowler — Unit of Work](https://martinfowler.com/eaaCatalog/unitOfWork.html)
- [Microsoft — Transactional Outbox Pattern](https://learn.microsoft.com/en-us/azure/architecture/best-practices/transactional-outbox-cosmos)
- [Spring Data — @DomainEvents](https://docs.spring.io/spring-data/commons/docs/current/api/org/springframework/data/domain/DomainEvents.html)
- [Cosmic Python — Architecture Patterns with Python](https://www.cosmicpython.com/book/chapter_08_events_and_message_bus.html)
- [Spakky Framework Repository](https://github.com/E5presso/spakky-framework)
