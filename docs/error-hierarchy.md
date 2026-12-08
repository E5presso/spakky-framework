# 에러 계층 구조

> Spakky Framework의 에러 클래스 계층 구조와 사용법을 설명합니다.
> 모든 항목은 현재 `core/*/src` 및 `plugins/*/src`의 실제 에러 클래스를 기준으로 합니다.

---

## 개요

Spakky는 구조화된 에러 계층을 제공합니다. 대부분의 프레임워크 에러는 `AbstractSpakkyFrameworkError`를 상속하며, 패키지별 기반 에러 클래스 아래에 모입니다. Provider-local 입력 검증 예외처럼 프레임워크 경계 밖에서 쓰이는 예외는 해당 섹션에 별도로 표시합니다.

```mermaid
flowchart TD
  Exception --> AbstractSpakkyFrameworkError

  AbstractSpakkyFrameworkError --> AbstractSpakkyApplicationError
  AbstractSpakkyFrameworkError --> AbstractSpakkyAOPError
  AbstractSpakkyFrameworkError --> AbstractSpakkyPodError
  AbstractSpakkyFrameworkError --> AbstractSpakkyDomainError
  AbstractSpakkyFrameworkError --> AbstractSpakkyPersistencyError
  AbstractSpakkyFrameworkError --> AbstractSpakkyExternalError
  AbstractSpakkyFrameworkError --> AbstractSpakkyEventError
  AbstractSpakkyFrameworkError --> AbstractSpakkyTaskError
  AbstractSpakkyFrameworkError --> AbstractSpakkyAuthError
  AbstractSpakkyFrameworkError --> AbstractSpakkyActuatorError
  AbstractSpakkyFrameworkError --> AbstractSpakkyCacheError
  AbstractSpakkyFrameworkError --> AbstractSpakkyTracingError
  AbstractSpakkyFrameworkError --> AbstractSpakkyOutboxError
  AbstractSpakkyFrameworkError --> AbstractSpakkySagaError
  AbstractSpakkyFrameworkError --> AbstractSpakkyAgentError
  AbstractSpakkyFrameworkError --> AbstractAgentModelError
  AbstractSpakkyFrameworkError --> AbstractAgUiError
  AbstractSpakkyFrameworkError --> AbstractSpakkyA2AError
  AbstractSpakkyFrameworkError --> AbstractMcpError
  AbstractSpakkyFrameworkError --> AbstractSpakkyFastAPIError
  AbstractSpakkyFrameworkError --> AbstractSpakkySqlAlchemyError
  AbstractSpakkyFrameworkError --> AbstractSpakkyCeleryError
  AbstractSpakkyFrameworkError --> AbstractSpakkyOpenTelemetryError
  AbstractSpakkyFrameworkError --> AbstractSpakkyGrpcError
  AbstractSpakkyFrameworkError --> AbstractSpakkyLoggingError
  AbstractSpakkyFrameworkError --> AbstractSpakkyOidcError
  AbstractSpakkyFrameworkError --> AbstractSpakkyOAuthError
  AbstractSpakkyFrameworkError --> AbstractSpakkyRabbitMQError
  AbstractSpakkyFrameworkError --> AbstractOpenFgaError
  AbstractSpakkyFrameworkError --> CryptographyErrors[spakky-cryptography concrete errors]
  AbstractSpakkyFrameworkError --> CommonErrors[common concrete errors]
  AbstractSpakkyFrameworkError --> PolicyDocumentError

  AbstractSpakkyDomainError --> AbstractDomainValidationError
  AbstractSpakkyDomainError --> EntityNotFoundError
  AbstractSpakkyDomainError --> VersionConflictError
  AbstractSpakkyDomainError --> EntityAlreadyExistsError
  AbstractSpakkyDomainError --> CannotMonkeyPatchEntityError
  AbstractSpakkyDomainError --> UnhashableFieldTypeError

  AbstractSpakkyPersistencyError --> TransactionRollbackOnlyError
  AbstractSpakkyPersistencyError --> TransactionAlreadyFinishedError
  AbstractSpakkyPersistencyError --> TransactionNotActiveError
  AbstractSpakkyPersistencyError --> AggregateBufferNotOpenError
  AbstractSpakkyPersistencyError --> TransactionSynchronizationNotOpenError
  AbstractSpakkyPersistencyError --> TransactionProviderUnavailableError

  AbstractSpakkyEventError --> EventDeferredError
  AbstractSpakkyEventError --> AbstractNonRetryableEventError
  AbstractNonRetryableEventError --> EventHandlerNotRegisteredError
  EventDeferredError --> DuplicateProcessedEventError

  AbstractSpakkySagaError --> UnsupportedFaultEventTypeError
  AbstractSpakkySagaError --> FaultDispatcherUnavailableError
  AbstractSpakkySagaError --> UnserializableCauseEventError

  AbstractAgUiError --> AgUiApprovalDecodeError
  AbstractAgUiError --> AgUiPendingApprovalError
  AbstractAgUiError --> AgUiRunResolutionError
  AbstractAgUiError --> AgUiEndpointConflictError
  AbstractAgUiError --> AgUiReservedCustomEventNameError

  AbstractSpakkyA2AError --> A2AAgentServerNotRegisteredError
  AbstractSpakkyA2AError --> A2AAgentCardDerivationError
  AbstractSpakkyA2AError --> A2AEndpointConflictError
  AbstractSpakkyA2AError --> A2ARunResolutionError
  AbstractSpakkyA2AError --> UnsupportedAgentEventError
  AbstractSpakkyA2AError --> UnsupportedFinalOutputError
  AbstractSpakkyA2AError --> InvalidApprovalDecisionError
  AbstractSpakkyA2AError --> UnsupportedA2AGrpcResultError
  AbstractSpakkyA2AError --> UnsupportedA2AGrpcEventError

  AbstractMcpError --> McpServerConfigurationError
  AbstractMcpError --> McpTransportError
  AbstractMcpError --> McpToolDiscoveryError
  AbstractMcpError --> McpToolInvocationError
  AbstractMcpError --> McpResponseError
  AbstractMcpError --> McpCatalogMergeError

  AbstractSpakkyAgentError --> AgentDefinitionError
  AbstractSpakkyAgentError --> AgentToolBindingError
  AbstractSpakkyAgentError --> AgentToolDispatchError
  AbstractSpakkyAgentError --> AgentBootstrapError
  AbstractSpakkyAgentError --> AgentOutputGuardError
  AbstractSpakkyAgentError --> AgentRetrievalError
  AbstractSpakkyAgentError --> AgentMemoryError
  AbstractSpakkyAgentError --> AgentPricingError
  AbstractSpakkyAgentError --> AgentTelemetryError
  AbstractSpakkyAgentError --> AgentEvidenceOriginQueryUnsupportedError
  AbstractSpakkyAgentError --> AgentSignalInboxConflictError
  AbstractSpakkyAgentError --> AgentCustomEventChannelUnavailableError
  AgentBootstrapError --> AgentPersistenceConfigurationError
  AgentBootstrapError --> AgentModelConfigurationError
  AgentBootstrapError --> AgentSignalMailboxConfigurationError

  AbstractSpakkyAuthError --> AuthContextError
  AbstractSpakkyAuthError --> CredentialCarrierError
  AbstractSpakkyAuthError --> AuthenticationError
  AbstractSpakkyAuthError --> AuthorizationError
  AbstractSpakkyAuthError --> AuthContextSnapshotError
  AuthContextError --> AuthContextNotFoundError
  AuthContextError --> InvalidAuthContextValueError
  AuthorizationError --> ConflictingAuthMetadataError
  AuthorizationError --> AuthRequirementDeniedError
  AuthorizationError --> AuthRequirementProviderUnavailableError
  AuthRequirementProviderUnavailableError --> RabbitMQAuthRequeueError
  AuthorizationError --> InvalidAuthDynamicRefKindError
  AuthRequirementDeniedError --> AuthDynamicRefUnresolvedError
  AuthContextSnapshotError --> MissingAuthContextSnapshotError
  AuthContextSnapshotError --> InvalidAuthContextSnapshotError
  AuthContextSnapshotError --> ExpiredAuthContextSnapshotError
  AuthContextSnapshotError --> AuthVerificationProviderUnavailableError

  AbstractSpakkyCacheError --> InvalidCacheTTLError
  AbstractSpakkyCacheError --> CacheKeyGenerationError
  AbstractSpakkyCacheError --> CacheBackendCapabilityError
  AbstractSpakkyCacheError --> CacheProviderUnavailableError
  AbstractSpakkyCacheError --> AbstractSpakkyRedisError
  AbstractSpakkyOutboxError --> OutboxProviderUnavailableError
  AbstractSpakkyRedisError --> RedisCacheOperationError
  AbstractSpakkyRedisError --> RedisCacheSerializationError
  AbstractSpakkyRedisError --> RedisCacheLockTimeoutError

  AbstractSpakkySqlAlchemyError --> AbstractSpakkySqlAlchemyORMError
  AbstractSpakkySqlAlchemyError --> AbstractSpakkySqlAlchemyPersistencyError
  AbstractSpakkySqlAlchemyPersistencyError --> AgentPersistenceRowNotFoundError
  AbstractSpakkySqlAlchemyPersistencyError --> AgentSignalTransactionMissingError
  AbstractSpakkySqlAlchemyPersistencyError --> AgentConversationAppendConflictError
  AbstractSpakkyRabbitMQError --> SubscriberExchangeRequiredError
  AbstractSpakkyRabbitMQError --> SubscriberRetryModeUnsupportedError
  AbstractSpakkyGrpcError --> AbstractGrpcStatusError
  AbstractSpakkyGrpcError --> NoControllerFoundError
  AbstractSpakkyActuatorError --> CannotEvaluateAsyncExtensionSynchronouslyError
  AbstractSpakkyOidcError --> OidcDiscoveryError
  AbstractSpakkyOidcError --> OidcJwksError
  AbstractSpakkyOidcError --> OidcCredentialError
  AbstractSpakkyOidcError --> OidcTokenValidationError
  AbstractOpenFgaError --> OpenFgaProviderUnavailableError
  AbstractOpenFgaError --> OpenFgaReferenceMappingError
  AbstractAgentModelError --> AgentModelStepRestartError
  AbstractAgentModelError --> AbstractLlmError
  AbstractLlmError --> LlmConfigurationError
  AbstractLlmError --> LlmModelSelectionError
  LlmModelSelectionError --> LlmRequestOptionsError
  AbstractLlmError --> LlmProviderUnavailableError
  AbstractLlmError --> LlmStreamingDisabledError
  AbstractLlmError --> LlmTransportError
  AbstractLlmError --> LlmTimeoutError
  AbstractLlmError --> LlmRateLimitError
  AbstractLlmError --> LlmQuotaExhaustedError
  AbstractLlmError --> LlmAuthenticationError
  LlmTransportError --> LlmStreamInterruptedError
  AbstractLlmError --> LlmConcurrencyLimitError
  AbstractLlmError --> LlmCircuitOpenError
  AbstractLlmError --> LlmResponseError
  AbstractLlmError --> LlmModelRefusalError
  AbstractLlmError --> LlmCapabilityError
  AbstractLlmError --> LlmUnsupportedFeatureError
  AbstractLlmError --> LlmCacheConfigurationError
  AbstractLlmError --> LlmPlatformBoundaryError
  PolicyDocumentError --> PolicyDocumentLoadError
  PolicyDocumentError --> PolicyDocumentValidationError
  PolicyDocumentError --> PolicyEvaluationError
```

---

## 기반 에러 클래스

### AbstractSpakkyFrameworkError

모든 Spakky 프레임워크 에러의 최상위 기반 클래스입니다.

```python
from spakky.core.common.error import AbstractSpakkyFrameworkError

class AbstractSpakkyFrameworkError(Exception, ABC):
    """모든 Spakky 프레임워크 에러의 기반 클래스"""

    message: ClassVar[str]  # 에러 메시지 (클래스 수준 또는 인스턴스 수준)
```

**특징:**

- `message` 속성으로 사람이 읽을 수 있는 에러 메시지 제공
- 클래스 수준 기본 메시지 또는 인스턴스별 커스텀 메시지 지원

---

## 코어 패키지 에러

### spakky (코어)

#### AbstractSpakkyApplicationError

애플리케이션 부트스트랩 관련 에러입니다.

```python
from spakky.core.application.error import AbstractSpakkyApplicationError
from spakky.core.application.startup_diagnostics import (
    StartupElapsedTimeCannotBeNegativeError,
    StartupFailureSummaryNotAllowedError,
    StartupFailureSummaryRequiredError,
    StartupProcessedCountCannotBeNegativeError,
)
```

| 에러                                                    | 설명                                  |
| ------------------------------------------------------- | ------------------------------------- |
| `CannotDetermineScanPathError`                          | 스캔 경로를 자동 결정할 수 없음       |
| `CannotAssignSystemContextIDError`                      | 시스템 컨텍스트 ID 덮어쓰기 시도      |
| `ApplicationContextAlreadyStartedError`                 | 이미 시작된 컨텍스트를 재시작 시도    |
| `ApplicationContextAlreadyStoppedError`                 | 이미 중지된 컨텍스트를 재중지 시도    |
| `EventLoopThreadNotStartedInApplicationContextError`    | 이벤트 루프 스레드 미시작 상태에서 접근 |
| `EventLoopThreadAlreadyStartedInApplicationContextError`| 이벤트 루프 스레드 중복 시작 시도     |
| `StartupElapsedTimeCannotBeNegativeError`               | startup phase elapsed time이 음수      |
| `StartupProcessedCountCannotBeNegativeError`            | startup phase processed count가 음수   |
| `StartupFailureSummaryRequiredError`                    | 실패 phase record에 failure summary가 없음 |
| `StartupFailureSummaryNotAllowedError`                  | 성공 phase record에 failure summary가 있음 |

#### AbstractSpakkyPodError

Pod 등록 및 인스턴스화 관련 에러입니다.

```python
from spakky.core.pod.error import AbstractSpakkyPodError
from spakky.core.pod.annotations.pod import UnsupportedCollectionDependencyTypeError
```

| 에러                                      | 설명                               |
| ----------------------------------------- | ---------------------------------- |
| `PodAnnotationFailedError`                | Pod 어노테이션 처리 실패           |
| `PodInstantiationFailedError`             | Pod 인스턴스 생성 실패             |
| `NegativeOrderValueError`                 | 음수 `@Order` 값 지정              |
| `QualifierSelectorNotCallableError`       | `@Qualifier` selector가 호출 불가  |
| `CannotDeterminePodTypeError`             | Pod 타입 추론 불가                 |
| `CannotUseVarArgsInPodError`              | \*args/\*\*kwargs 사용 금지        |
| `CannotUsePositionalOnlyArgsInPodError`   | 위치 전용 인자 사용 금지           |
| `CannotUseOptionalReturnTypeInPodError`   | Optional 반환 타입 금지 (함수 Pod) |
| `UnsupportedCollectionDependencyTypeError` | 지원하지 않는 collection 의존성 타입 |
| `UnexpectedDependencyNameInjectedError`   | 예상치 못한 이름의 의존성 주입     |
| `UnexpectedDependencyTypeInjectedError`   | 예상치 못한 타입의 의존성 주입     |

#### 컨테이너 에러

```python
from spakky.core.pod.interfaces.container import (
    CircularDependencyGraphDetectedError,
    NoSuchPodError,
    NoSuchPodBindingTargetError,
    NoUniquePodError,
    InvalidPodBindingError,
    PodBindingNotSupportedError,
    CannotRegisterNonPodObjectError,
    PodNameAlreadyExistsError,
)
```

| 에러                                   | 설명                       |
| -------------------------------------- | -------------------------- |
| `CircularDependencyGraphDetectedError` | 순환 의존성 감지           |
| `NoSuchPodError`                       | 요청한 Pod를 찾을 수 없음  |
| `NoSuchPodBindingTargetError`          | 명시 binding 대상 없음     |
| `NoUniquePodError`                     | 여러 후보 Pod 중 선택 불가 |
| `InvalidPodBindingError`               | 잘못된 binding policy      |
| `PodBindingNotSupportedError`          | 컨테이너가 binding 미지원  |
| `CannotRegisterNonPodObjectError`      | @Pod 없는 객체 등록 시도   |
| `PodNameAlreadyExistsError`            | Pod 이름 중복              |

#### 공통 유틸리티 에러

```python
from spakky.core.common.annotation import AnnotationNotFoundError, MultipleAnnotationFoundError
from spakky.core.common.error import GenericMROTypeError
from spakky.core.common.importing import CannotScanNonPackageModuleError
from spakky.core.common.metadata import InvalidAnnotatedTypeError, MetadataNotFoundError
```

| 에러                           | 설명                                  |
| ------------------------------ | ------------------------------------- |
| `GenericMROTypeError`          | `generic_mro()`에 타입이 아닌 값 전달 |
| `CannotScanNonPackageModuleError` | 패키지가 아닌 모듈을 스캔 대상으로 지정 |
| `AnnotationNotFoundError`      | 요청한 어노테이션 메타데이터 없음     |
| `MultipleAnnotationFoundError` | 동일 어노테이션이 여러 개 발견됨      |
| `MetadataNotFoundError`        | `Annotated` 타입에서 기대 메타데이터 없음 |
| `InvalidAnnotatedTypeError`    | 유효하지 않은 `Annotated` 타입 전달   |

#### AbstractSpakkyAOPError

AOP 관련 에러입니다.

```python
from spakky.core.aop.error import AbstractSpakkyAOPError
```

| 에러                     | 설명                                 |
| ------------------------ | ------------------------------------ |
| `AspectInheritanceError` | Aspect가 IAspect/IAsyncAspect 미구현 |

---

### spakky-domain

도메인 모델 관련 에러입니다.

```python
from spakky.domain.error import (
    AbstractSpakkyDomainError,
    AbstractDomainValidationError,
)
```

| 에러                            | 설명                         |
| ------------------------------- | ---------------------------- |
| `AbstractSpakkyDomainError`     | 도메인 에러 기반 클래스      |
| `AbstractDomainValidationError` | 도메인 검증 에러 기반 클래스 |
| `CannotMonkeyPatchEntityError`  | Entity 속성 직접 변경 시도   |
| `UnhashableFieldTypeError`      | ValueObject 필드 타입이 해시 불가 |

---

### spakky-auth

인증/인가 semantic model, provider capability validation, snapshot propagation 관련 에러입니다.

```python
from spakky.auth.error import (
    AbstractSpakkyAuthError,
    AuthContextError,
    AuthContextNotFoundError,
    InvalidAuthContextValueError,
    CredentialCarrierError,
    AuthenticationError,
    AuthorizationError,
    ConflictingAuthMetadataError,
    AuthRequirementDeniedError,
    AuthDynamicRefUnresolvedError,
    InvalidAuthDynamicRefKindError,
    AuthRequirementProviderUnavailableError,
    AuthContextSnapshotError,
    MissingAuthContextSnapshotError,
    InvalidAuthContextSnapshotError,
    ExpiredAuthContextSnapshotError,
    AuthVerificationProviderUnavailableError,
)
from spakky.auth.startup import (
    AuthStartupCapabilityValidationError,
    AuthStartupContainerUnavailableError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AbstractSpakkyAuthError` | auth 에러 기반 클래스 |
| `AuthContextError` | `AuthContext` 저장 또는 조회 실패 기반 클래스 |
| `AuthContextNotFoundError` | `ApplicationContext`에 `AuthContext` 값이 없음 |
| `InvalidAuthContextValueError` | context 값이 `AuthContext` 인스턴스가 아님 |
| `CredentialCarrierError` | credential carrier를 해석할 수 없음 |
| `AuthenticationError` | 인증 실패 |
| `AuthorizationError` | 인가 실패 기반 클래스 |
| `ConflictingAuthMetadataError` | public marker와 protected requirement가 함께 유효함 |
| `AuthRequirementDeniedError` | requirement decision이 `ALLOW`가 아니며 `decision`을 보존함 |
| `AuthDynamicRefUnresolvedError` | 요청에서 정해지는 tenant를 해석하지 못함. `AuthRequirementDeniedError` 하위이며 `expression`을 보존함 |
| `InvalidAuthDynamicRefKindError` | tenant 자리에 `TENANT`가 아닌 dynamic ref를 선언함 |
| `AuthRequirementProviderUnavailableError` | 보호 requirement를 처리할 provider가 없음 |
| `AuthContextSnapshotError` | snapshot 전파/검증 실패 기반 클래스 |
| `MissingAuthContextSnapshotError` | snapshot metadata가 없음 |
| `InvalidAuthContextSnapshotError` | snapshot envelope가 malformed 또는 unsigned 상태 |
| `ExpiredAuthContextSnapshotError` | snapshot 유효 시간이 만료됨 |
| `AuthVerificationProviderUnavailableError` | snapshot verifier provider를 사용할 수 없음 |
| `AuthStartupCapabilityValidationError` | 필요한 auth capability provider 수가 0개 또는 2개 이상 |
| `AuthStartupContainerUnavailableError` | startup validation에 필요한 container가 없음 |

---

### spakky-event

이벤트 시스템 관련 에러입니다.

```python
from spakky.event.error import (
    AbstractNonRetryableEventError,
    AbstractSpakkyEventError,
    AuthSnapshotPropagationContextUnavailableError,
    AuthSnapshotPropagationSignerUnavailableError,
    DomainEventDispatcherUnavailableError,
    EventDeferredError,
    EventDeliveryContextUnavailableError,
    EventDeliveryRejectedError,
    EventHandlerNotRegisteredError,
    EventHandlerProviderUnavailableError,
    EventTransportNotRunningError,
    IntegrationEventTransportUnavailableError,
    InvalidDeliveryHeaderError,
    InvalidEventDeferralError,
    InvalidMessageError,
    SubscriptionNotFoundError,
    UnknownEventTypeError,
)
from spakky.event.idempotency import ProcessedEventStoreUnavailableError
from spakky.event.memory.post_processor import InMemoryProtectedHandlerUnsupportedError
from spakky.event.subscription import (
    ConflictingSubscriberRetryPolicyError,
    DuplicateEventHandlerNameError,
    InvalidSubscriberNameError,
    MixedSubscriptionModeError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AuthSnapshotPropagationContextUnavailableError` | snapshot 전파가 활성화되었지만 `ApplicationContext`를 읽을 수 없음 |
| `AuthSnapshotPropagationSignerUnavailableError` | snapshot 전파가 활성화되었지만 signer provider가 없음 |
| `DomainEventDispatcherUnavailableError` | 로컬 dispatcher 없이 Domain Event 발행 |
| `EventHandlerProviderUnavailableError` | 선언한 handler의 이벤트 종류·동기/비동기에 맞는 consumer가 없어 기동 실패 |
| `IntegrationEventTransportUnavailableError` | 기본 EventBus에서 transport 없이 Integration Event 발행 |
| `EventDeliveryRejectedError` | Transport가 영구적인 전달 거부를 특정 레코드에 귀속함. Outbox가 메시지별 retry/abandon 예산을 쓰는 경계 |
| `EventTransportNotRunningError` | Transport가 애플리케이션 lifecycle 밖에서 사용됨. 레코드 전달 실패가 아니므로 Outbox retry 예산을 소모하지 않음 |
| `InvalidMessageError` | 잘못된 메시지 형식 |
| `UnknownEventTypeError` | Domain/Integration Event가 아닌 타입 발행 |
| `EventDeferredError` | 실패 횟수를 세지 않고 ack도 하지 않은 채 전달을 미룸. `retry_after`(초, 기본 `1.0`)를 가짐 |
| `InvalidEventDeferralError` | `EventDeferredError`의 `retry_after`가 유한한 양수가 아님 |
| `AbstractNonRetryableEventError` | 다시 전달해도 해결되지 않는 handler 실패의 기반 클래스. consumer가 남은 재시도를 건너뛰고 메시지를 subscriber의 dead-letter로 보냄 |
| `EventHandlerNotRegisteredError` | 재시도·redrive 메시지가 가리키는 handler가 subscription에 더 이상 없음. `AbstractNonRetryableEventError` 하위 |
| `InvalidDeliveryHeaderError` | 전달 또는 dead-letter 헤더를 해석할 수 없음 |
| `EventDeliveryContextUnavailableError` | consumer가 호출한 handler 밖에서 전달 메타데이터를 읽음 |
| `SubscriptionNotFoundError` | subscriber와 이벤트 타입에 등록된 handler가 없음. `subscriber`와 `event_type`을 가짐 |
| `ProcessedEventStoreUnavailableError` | 멱등 handler가 processed-event store provider 없이 실행됨 |
| `InMemoryProtectedHandlerUnsupportedError` | auth로 보호된 handler를 in-memory broker에 등록함. in-memory broker는 전파된 auth snapshot을 검증하지 않음 |
| `InvalidSubscriberNameError` | subscriber 이름이 `[A-Za-z0-9][A-Za-z0-9_-]{0,62}` 형식이 아니거나 `dlq`, `dlt`, `retry`, `redrive` 중 하나임 |
| `DuplicateEventHandlerNameError` | 한 subscription의 두 handler가 같은 handler 이름을 씀 |
| `MixedSubscriptionModeError` | 한 subscriber의 한 이벤트에 sync handler와 async handler가 섞임 |
| `ConflictingSubscriberRetryPolicyError` | 한 subscriber의 handler 클래스들이 서로 다른 retry 정책을 선언함 |

---

### spakky-data

데이터 접근 관련 에러입니다.

```python
from spakky.data.persistency.error import (
    AbstractSpakkyPersistencyError,
    AggregateBufferNotOpenError,
    TransactionAlreadyFinishedError,
    TransactionNotActiveError,
    TransactionRollbackOnlyError,
    TransactionSynchronizationNotOpenError,
)
from spakky.data.persistency.repository import (
    EntityAlreadyExistsError,
    EntityNotFoundError,
    VersionConflictError,
)
from spakky.data.external.error import AbstractSpakkyExternalError
```

| 에러                            | 설명                           | 상속                          |
| ------------------------------- | ------------------------------ | ----------------------------- |
| `AbstractSpakkyPersistencyError` | 영속성 에러 기반 클래스        | `AbstractSpakkyFrameworkError` |
| `EntityNotFoundError`           | 엔티티 조회 실패               | `AbstractSpakkyDomainError`   |
| `VersionConflictError`          | 낙관적 락 충돌                 | `AbstractSpakkyDomainError`   |
| `EntityAlreadyExistsError`      | 새 Aggregate 저장이 이미 있는 유일 키와 충돌 | `AbstractSpakkyDomainError`   |
| `TransactionRollbackOnlyError`  | 합쳐진 안쪽 scope가 실패해 rollback만 가능해진 transaction을 바깥이 정상 종료하려 함 (rollback 후 발생) | `AbstractSpakkyPersistencyError` |
| `TransactionAlreadyFinishedError` | 이미 commit·rollback된 transaction의 session·aggregate buffer를 쓰려 하거나, 합쳐진 scope(주로 바깥보다 오래 사는 자식 task·thread)가 끝나기 전에 그 transaction이 먼저 끝남 | `AbstractSpakkyPersistencyError` |
| `TransactionNotActiveError`     | 열린 scope 없이 transaction scope를 닫으려 함 | `AbstractSpakkyPersistencyError` |
| `AggregateBufferNotOpenError`   | 열지 않은 `AggregateCollector` buffer를 닫으려 함 | `AbstractSpakkyPersistencyError` |
| `TransactionSynchronizationNotOpenError` | 열린 transaction 없이 commit 후 작업(transaction synchronization)을 사용함 | `AbstractSpakkyPersistencyError` |
| `TransactionProviderUnavailableError` | `@Transactional` 메서드가 있는데 필요한 transaction provider Pod가 없음 (시작 시점에 발생, `method`·`provider_type` 보유) | `AbstractSpakkyPersistencyError` |
| `AbstractSpakkyExternalError`   | 외부 서비스 에러 기반 클래스   | `AbstractSpakkyFrameworkError` |

---

### spakky-task

태스크 시스템 관련 에러입니다.

```python
from spakky.task.error import (
    AbstractSpakkyTaskError,
    TaskNotFoundError,
    TaskApplicationContextNotFoundError,
    TaskAsyncInvocationRequiredError,
    DuplicateTaskError,
    InvalidScheduleSpecificationError,
)
```

| 에러                                | 설명                                                    |
| ----------------------------------- | ------------------------------------------------------- |
| `TaskNotFoundError`                 | 레지스트리에서 태스크를 찾을 수 없음                    |
| `TaskApplicationContextNotFoundError` | 직접 실행에 필요한 `ApplicationContext`가 없음         |
| `TaskAsyncInvocationRequiredError`  | async task를 sync 직접 실행 경로로 호출함               |
| `DuplicateTaskError`               | 중복 태스크 등록 시도                                   |
| `InvalidScheduleSpecificationError` | `@schedule`에 `interval`/`at`/`crontab` 중 하나만 필요 |

---

### spakky-actuator

Actuator health/info extension 평가 관련 에러입니다.

```python
from spakky.actuator.error import (
    AbstractSpakkyActuatorError,
    CannotEvaluateAsyncExtensionSynchronouslyError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AbstractSpakkyActuatorError` | actuator 에러 기반 클래스 |
| `CannotEvaluateAsyncExtensionSynchronouslyError` | sync 평가 경로에서 async-only extension을 평가하려 함 |

---

### spakky-cache

애플리케이션 데이터 캐시 관련 에러입니다.

```python
from spakky.cache.error import (
    AbstractSpakkyCacheError,
    CacheBackendCapabilityError,
    CacheKeyGenerationError,
    CacheProviderUnavailableError,
    InvalidCacheTTLError,
)
```

| 에러                      | 설명                           |
| ------------------------- | ------------------------------ |
| `InvalidCacheTTLError`    | 0 이하 TTL 값 지정 시도        |
| `CacheKeyGenerationError` | cache 어노테이션 key 생성 실패 |
| `CacheBackendCapabilityError` | cache annotation이 backend 미지원 capability를 요구 |
| `CacheProviderUnavailableError` | cache 어노테이션을 선언한 메서드가 있는데 `ICache` backend Pod가 없음 (시작 시점에 발생, `method`·`provider_type` 보유) |

---

### spakky-tracing

분산 트레이싱 관련 에러입니다.

```python
from spakky.tracing.error import (
    AbstractSpakkyTracingError,
    InvalidTraceparentError,
)
```

| 에러                      | 설명                               |
| ------------------------- | ---------------------------------- |
| `InvalidTraceparentError` | `traceparent` 헤더 형식이 유효하지 않음 |

---

### spakky-agent

Agentic workflow contract 관련 에러입니다.

```python
from spakky.agent.error import (
    AbstractSpakkyAgentError,
    AgentDefinitionError,
    AgentToolBindingError,
    AgentToolDispatchError,
    AgentBootstrapError,
    AgentPersistenceConfigurationError,
    AgentModelConfigurationError,
    AgentOutputGuardError,
    AgentRetrievalError,
    AgentMemoryError,
    AgentEvidenceOriginQueryUnsupportedError,
    AgentSignalMailboxConfigurationError,
    AgentSignalInboxConflictError,
    AgentCustomEventChannelUnavailableError,
)
from spakky.agent.cost import AgentPricingError
from spakky.agent.interfaces.model import (
    AbstractAgentModelError,
    AgentModelStepRestartError,
)
from spakky.agent.telemetry import AgentTelemetryError
```

| 에러                                    | 설명                                      | 상속                       |
| --------------------------------------- | ----------------------------------------- | -------------------------- |
| `AbstractSpakkyAgentError`              | agent 에러 기반 클래스                    | `AbstractSpakkyFrameworkError` |
| `AbstractAgentModelError`               | billable usage/routing receipt를 붙일 수 있는 model failure base | `AbstractSpakkyFrameworkError` |
| `AgentDefinitionError`                  | `@Agent`/`@agent_tool` 정의 계약 오류     | `AbstractSpakkyAgentError` |
| `AgentToolBindingError`                 | model tool-call payload를 Python signature에 bind할 수 없음 | `AbstractSpakkyAgentError` |
| `AgentToolDispatchError`                | model tool call이 등록되지 않은 tool을 가리키거나 dispatch할 수 없음 | `AbstractSpakkyAgentError` |
| `AgentBootstrapError`                   | agent bootstrap 검증 실패                 | `AbstractSpakkyAgentError` |
| `AgentPersistenceConfigurationError`     | durable agent persistence contribution 누락 | `AgentBootstrapError`      |
| `AgentModelConfigurationError`          | 필요한 model adapter 등록 또는 requested input capability 누락 | `AgentBootstrapError`      |
| `AgentOutputGuardError`                 | streaming output guard가 unsafe exposure를 감지 | `AbstractSpakkyAgentError` |
| `AgentRetrievalError`                   | retrieval 입력·hit·scope·provenance가 안전한 계약을 충족하지 않음 | `AbstractSpakkyAgentError` |
| `AgentMemoryError`                      | memory runtime query/filter/store result/scope가 유효하지 않음 | `AbstractSpakkyAgentError` |
| `AgentPricingError`                     | price/cost/usage를 exact `Decimal` cost로 계산할 수 없음 | `AbstractSpakkyAgentError` |
| `AgentTelemetryError`                   | injected telemetry sink가 completed span을 기록하지 못함 | `AbstractSpakkyAgentError` |
| `AgentEvidenceOriginQueryUnsupportedError` | evidence store에 context origin reference 색인이 없어 조회할 수 없음 | `AbstractSpakkyAgentError` |
| `AgentSignalMailboxConfigurationError`  | run이 live input을 기다려야 하는데 signal mailbox가 없음 | `AgentBootstrapError`      |
| `AgentSignalInboxConflictError`         | 한 runner가 같은 agent state에 live inbox를 두 개 엶 | `AbstractSpakkyAgentError` |
| `AgentCustomEventChannelUnavailableError` | merged stream이 듣고 있지 않은 곳에서 custom event를 emit함 | `AbstractSpakkyAgentError` |
| `AgentModelStepRestartError`            | model adapter가 진행 중인 model step의 출력을 버리고 같은 요청을 다시 보내게 함 | `AbstractAgentModelError`  |

`AgentToolBindingError`는 tool callable 실행 전에 발생하므로, schema에 없는 인자·필수 인자 누락·positional/keyword 중복 같은 잘못된 model payload가 side effect를 만들기 전에 차단됩니다.

`AgentExecutionLimits`의 0 이하 count/token/time과 positive finite `Decimal`이 아닌
`max_cost`는 definition contract 오류입니다. `timeout_seconds`를 `AgentExecutionSpec`
top-level에 두는 사용도 허용하지 않으며 timeout은
`AgentExecutionSpec.limits.timeout_seconds`에만 둡니다.

다음 값은 Python exception class가 아니라 iterative runner가 public `ERROR` yield 또는
`RunFinishedEvent.error`에 싣는 terminal code입니다.

| code | 검사 시점 | 의미 |
| --- | --- | --- |
| `agent_tool_batch_invalid` | terminal model batch 전체 사전검증 | call 하나라도 catalog/ID/signature/approval-plan 계약을 위반해 0개 dispatch |
| `agent_model_terminal_invalid` | model step 종료 | terminal `DONE`이 정확히 하나가 아님 |
| `agent_model_execution_failed` | model/context/compaction framework 경계 | stream/complete, context provider/provenance 또는 history compaction failure |
| `agent_tool_execution_failed` | tool invoke/result commit | tool의 typed framework failure 또는 result JSON serialization 실패 |
| `agent_checkpoint_invalid` | resume checkpoint restore/revalidation | checkpoint field나 restored pending batch가 유효하지 않음 |
| `agent_max_steps_exceeded` | 다음 model request 직전 | 누적 model step 한도 도달 |
| `agent_max_tool_calls_exceeded` | whole batch dispatch 직전 | batch를 추가하면 실제 tool-call 한도 초과 |
| `agent_max_tokens_exceeded` | terminal usage 또는 다음 model preflight | 누적값이 초과했거나 continuation 전에 이미 budget 소진 |
| `agent_usage_unavailable` | token budget이 켜진 model step 종료 | provider가 `total_tokens`를 제공하지 않아 budget을 집행할 수 없음 |
| `agent_max_cost_exceeded` | terminal cost 또는 다음 model preflight | cumulative cost가 초과했거나 continuation 전에 이미 budget 소진 |
| `agent_cost_unavailable` | model preflight 또는 terminal usage pricing | pricing 누락, unknown logical ref, input/output usage 누락·불일치로 cost를 계산할 수 없음 |
| `agent_timeout` | model 또는 async tool await | enforceable run/tool deadline 초과 |
| `agent_sync_tool_timeout_unenforceable` | batch authority 전 | deadline이 있는 batch에 preempt할 수 없는 in-process sync tool이 있어 0개 dispatch |
| `agent_approval_invalid` | authority/decision/MODIFY 검증 | malformed approval, modified bind 실패 또는 assistant history mismatch로 dispatch 불가 |
| `agent_approval_unavailable` | approval-required batch의 stateless 경로 | durable state/signal/evidence authority가 없어 dispatch 불가 |
| `agent_signal_projection_unsupported` | `run_events()` signal projection | hook이 neutral event로 지원하지 않는 non-Progress yield shape를 반환 |
| `agent_structured_output_unsupported` | model request 전 capability preflight | selected model이 declared structured output을 지원하지 않음 |
| `agent_structured_output_missing` | tool call 없는 final model step | declared output의 structured payload가 없음; text JSON fallback 금지 |
| `agent_structured_output_ambiguous` | terminal model step | structured payload가 여러 개이거나 tool candidate와 함께 존재 |
| `agent_structured_output_invalid` | strict materialization | extra/missing/wrong type, coercion 또는 JSON shape/serialization 불일치 |
| `cancelled` | model/tool 사이의 cancel poll | continuation과 public final 없이 cancellation lifecycle 종료 |

Provider `ModelError`도 code/message/retryable/metadata를 유지한 채 runner terminal error가
되며 다음 model step이나 public final로 진행하지 않습니다.

Token budget terminal은 현재 step의 route, usage, 누적 counter를 error metadata와 durable
model evidence에 함께 남깁니다. Canonical event-surface cancel은 code/message와
`state="cancelled"`, `signal_id`, optional `requested_by` metadata를 가진 정확히 하나의
`RunFinishedEvent.error`입니다.

Unsupported/nonportable `output_type`은 `@Agent` declaration에서 `AgentDefinitionError`입니다.
Context provider failure/invalid return 또는 model-step context combination failure는 provider
request 전에 `agent_model_execution_failed`, context provider deadline은 `agent_timeout`으로
terminalize됩니다. Durable resume의 static-context fingerprint mismatch는
`agent_checkpoint_invalid`입니다.

`RetrievalHit`, `RetrievalContext`, `RetrievalTool`, vector/reranking port를 직접 구성하거나
호출할 때의 blank/invalid/scope mismatch/duplicate failure는 `AgentRetrievalError`입니다.
같은 오류가 runner의 injected `RetrievalContext`에서 발생하면 provider request 전
`agent_model_execution_failed`, injected `RetrievalTool` 실행 중 발생하면
`agent_tool_execution_failed`로 정규화됩니다. Model arguments의 missing/extra field처럼
Python signature에 bind할 수 없는 shape는 callable 실행 전 `agent_tool_batch_invalid`이며
batch 전체가 0-dispatch입니다. Bind는 되지만 query가 non-text/blank인 경우에는
`RetrievalTool` 실행 경계의 `agent_tool_execution_failed`입니다.

`MemoryEntry`와 `MemoryRetriever`의 잘못된 immutable definition/binding은
`AgentDefinitionError`, bound retriever의 query/filter 또는 store가 반환한 scope/revision
오류, conflicting correction과 active correction cycle은 `AgentMemoryError`입니다. Runner에서 memory를 `RetrievalContext`로 사용하면 runtime
failure는 `agent_model_execution_failed`, `RetrievalTool`로 사용하면
`agent_tool_execution_failed`입니다.

`ModelPrice`, `ModelPricingCatalog`, `ModelCost`를 직접 구성·계산하는 오류는
`AgentPricingError`입니다. Runner가 pricing을 적용하는 중 같은 문제가 나면 typed terminal
`agent_cost_unavailable`로 변환합니다. Durable resume의 pricing fingerprint mismatch는
`agent_checkpoint_invalid`입니다. Resume은 completed step의 `MODEL` evidence route/full usage로
cost를 재계산하며 missing/duplicate/tampered evidence 또는 checkpoint total mismatch도 같은
code입니다. Evaluation dataset/sample/evaluator/result의 잘못된 tuple,
correlation, score와 strict output은 `AgentDefinitionError`이며 별도 runtime terminal code를
만들지 않습니다.

`IAgentTelemetry.record()` 구현이 예외를 내면 runner는 `AgentTelemetryError`를 raise합니다.
Telemetry는 실행 결과를 바꾸는 fallback 경로가 아니므로 이 오류를 success/final로
정규화하지 않습니다.

Multimodal part의 malformed MIME/source/URI/aggregate budget은 construction에서
`AgentDefinitionError`입니다. Fixed `IAgentModel`이 required input modality를 지원하지 않으면
provider I/O 전에 `AgentModelConfigurationError`이고 runner에서는
`agent_model_execution_failed`입니다. Catalog-aware `LlmAgentModel`은 아래
`LlmCapabilityError`와 explicit fallback 규칙을 사용합니다.

Durable state checkpoint는 append-only `CHECKPOINT` evidence의 latest revision, JSON shape와
fingerprint를 media decode 전에 검증합니다. Missing/duplicate/old replay/tampered checkpoint,
initial-history evidence mismatch와 restored pending batch 오류는 모두
`agent_checkpoint_invalid`입니다.

---

## 플러그인 에러

### spakky-fastapi

FastAPI 통합 관련 에러입니다. HTTP 상태 코드와 JSON 응답 변환을 지원합니다.

```python
from spakky.plugins.fastapi.error import (
    AbstractSpakkyFastAPIError,
    BadRequest,
    Unauthorized,
    Forbidden,
    NotFound,
    Conflict,
    InternalServerError,
)
from spakky.plugins.fastapi.routes.sse import (
    SseEndpointNotGeneratorError,
    SseStreamNotAsyncIterableError,
)
from spakky.plugins.fastapi.shutdown import ShutdownGuardOutsideTaskError
```

| 에러                  | HTTP 상태 | 설명           |
| --------------------- | --------- | -------------- |
| `BadRequest`          | 400       | 잘못된 요청    |
| `Unauthorized`        | 401       | 인증 필요      |
| `Forbidden`           | 403       | 접근 권한 없음 |
| `NotFound`            | 404       | 리소스 없음    |
| `Conflict`            | 409       | 리소스 충돌    |
| `InternalServerError` | 500       | 내부 서버 에러 |
| `SseEndpointNotGeneratorError` | —  | `@sse`를 generator도 coroutine도 아닌 메서드에 붙임 |
| `SseStreamNotAsyncIterableError` | 500 | coroutine `@sse` 메서드가 async iterator를 반환하지 않음 |
| `ShutdownGuardOutsideTaskError` | — | shutdown guard가 감싼 stream을 asyncio task 밖에서 순회함 |

**JSON 응답 변환:**

```python
from spakky.plugins.fastapi.error import NotFound

try:
    user = await repository.find_by_id(user_id)
    if user is None:
        raise NotFound()
except NotFound as e:
    return e.to_response(show_traceback=False)
```

응답 예시:

```json
{
	"message": "Not Found",
	"args": [],
	"traceback": null
}
```

### spakky-sqlalchemy

SQLAlchemy 통합 관련 에러입니다.

```python
from spakky.plugins.sqlalchemy.error import AbstractSpakkySqlAlchemyError
from spakky.plugins.sqlalchemy.orm.error import AbstractSpakkySqlAlchemyORMError
from spakky.plugins.sqlalchemy.persistency.error import AbstractSpakkySqlAlchemyPersistencyError
from spakky.plugins.sqlalchemy.agent.error import (
    AgentConversationAppendConflictError,
    AgentPersistenceRowNotFoundError,
    AgentSignalTransactionMissingError,
)
from spakky.plugins.sqlalchemy.event.store import DuplicateProcessedEventError
```

| 에러                                      | 설명                             | 상속                           |
| ----------------------------------------- | -------------------------------- | ------------------------------ |
| `AbstractSpakkySqlAlchemyError`           | SQLAlchemy 에러 기반 클래스      | `AbstractSpakkyFrameworkError` |
| `AbstractSpakkySqlAlchemyORMError`        | ORM 에러 기반 클래스             | `AbstractSpakkySqlAlchemyError` |
| `AbstractSpakkySqlAlchemyPersistencyError`| 영속성 에러 기반 클래스          | `AbstractSpakkySqlAlchemyError` |
| `CannotUseTableAnnotationError`           | @Table 데코레이터 사용 오류      | `AbstractSpakkySqlAlchemyORMError` |
| `TargetDomainNotSpecifiedError`           | @Table에 도메인 타입 미지정      | `AbstractSpakkySqlAlchemyORMError` |
| `NoSchemaFoundFromDomainError`            | 도메인 타입에 대한 스키마 없음   | `AbstractSpakkySqlAlchemyORMError` |
| `CannotDetermineAggregateTypeError`       | Aggregate 타입 추론 불가         | `AbstractSpakkySqlAlchemyPersistencyError` |
| `SessionNotInitializedError`              | 세션 미초기화 상태에서 접근      | `AbstractSpakkySqlAlchemyPersistencyError` |
| `SessionNotBoundError`                    | 이 context에 session이 없는 transaction에 합치려 함 | `AbstractSpakkySqlAlchemyPersistencyError` |
| `AgentPersistenceRowNotFoundError`        | agent persistence row를 찾을 수 없음 | `AbstractSpakkySqlAlchemyPersistencyError` |
| `AgentSignalTransactionMissingError`      | staged agent signal을 함께 commit할 열린 transaction이 없음 | `AbstractSpakkySqlAlchemyPersistencyError` |
| `AgentConversationAppendConflictError`    | 다른 writer가 같은 conversation에 먼저 append함 | `AbstractSpakkySqlAlchemyPersistencyError` |
| `DuplicateProcessedEventError`            | 같은 이벤트를 다른 전달이 동시에 기록함. 실패가 아니라 전달을 미루는 에러이며 `key`를 가짐 | `EventDeferredError` (`spakky-event`) |

### spakky-celery

Celery 통합 관련 에러입니다.

```python
from spakky.plugins.celery.error import (
    AbstractSpakkyCeleryError,
    InvalidTimezoneError,
    InvalidScheduleRouteError,
    AuthSnapshotPropagationSignerUnavailableError,
)
```

| 에러                          | 설명                                          |
| ----------------------------- | --------------------------------------------- |
| `AbstractSpakkyCeleryError`   | Celery 에러 기반 클래스                        |
| `InvalidTimezoneError`        | 유효하지 않은 IANA timezone 문자열             |
| `InvalidScheduleRouteError`   | ScheduleRoute에 유효한 스케줄 명세가 없음      |
| `AuthSnapshotPropagationSignerUnavailableError` | 서명된 task snapshot 전파에 signer provider가 없음. `spakky.event.error`의 같은 이름 클래스와 다른 클래스 |

### spakky-cryptography

암호화와 패스워드 해싱 관련 에러입니다. `spakky-cryptography` 에러들은 패키지별 기반 클래스 없이 `AbstractSpakkyFrameworkError`를 직접 상속합니다.

```python
from spakky.plugins.cryptography.error import (
    DecryptionFailedError,
    KeySizeError,
    PrivateKeyRequiredError,
    CannotImportAsymmetricKeyError,
    InvalidKeyConstructorCallError,
    IncompatibleKeyTypeError,
    PasswordRequiredError,
    AsymmetricKeyRequiredError,
)
```

| 에러                              | 설명                              |
| --------------------------------- | --------------------------------- |
| `DecryptionFailedError`          | 복호화 실패 (키 오류 또는 데이터 손상) |
| `KeySizeError`                   | 유효하지 않은 암호화 키 크기       |
| `PrivateKeyRequiredError`        | 비대칭 키 연산 시 개인키 미제공    |
| `CannotImportAsymmetricKeyError` | 비대칭 키 임포트 실패              |
| `InvalidKeyConstructorCallError` | `Key()` 생성자 호출 인자 오류      |
| `IncompatibleKeyTypeError`       | 호환되지 않는 키 타입 비교         |
| `PasswordRequiredError`          | 필수 password 파라미터 누락        |
| `AsymmetricKeyRequiredError`     | 비대칭 키 또는 크기 파라미터 누락  |

### spakky-oidc

OIDC bearer authentication provider 관련 에러입니다. Provider는 이 에러들을 인증 실패 decision으로 매핑하거나 adapter 경계에서 fail-closed 응답으로 변환합니다.

```python
from spakky.plugins.oidc.error import (
    AbstractSpakkyOidcError,
    OidcCredentialError,
    OidcDiscoveryError,
    OidcJwksError,
    OidcTokenValidationError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AbstractSpakkyOidcError` | OIDC provider 에러 기반 클래스 |
| `OidcDiscoveryError` | discovery metadata를 로드하거나 신뢰할 수 없음 |
| `OidcJwksError` | JWKS key material이 없거나 bearer credential 검증에 실패 |
| `OidcCredentialError` | credential carrier가 bearer token으로 사용할 수 없음 |
| `OidcTokenValidationError` | JWT signature, issuer, audience, 시간 claim 등 OIDC 검증 실패 |

### spakky-oauth

OAuth 2.0 client 관련 에러입니다. `OAuthClient`가 authorization 시작, code 교환, token 갱신과 폐기에서 올립니다.

```python
from spakky.plugins.oauth.error import (
    AbstractSpakkyOAuthError,
    OAuthAuthorizationRequestError,
    OAuthAuthorizationRequiredError,
    OAuthAuthorizationStateError,
    OAuthClientNotConfiguredError,
    OAuthRevocationError,
    OAuthRevocationNotSupportedError,
    OAuthStoreUnavailableError,
    OAuthTokenEndpointError,
    OAuthTokenResponseError,
    OAuthTransportError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AbstractSpakkyOAuthError` | OAuth client 에러 기반 클래스 |
| `OAuthClientNotConfiguredError` | 이름에 해당하는 client registration이 없음 |
| `OAuthAuthorizationRequestError` | 요청별 parameter가 protocol field를 덮어쓰거나 `client_id` override가 비어 있음 |
| `OAuthAuthorizationStateError` | callback `state`를 모르거나 이미 썼거나 만료됨 |
| `OAuthAuthorizationRequiredError` | token이 없거나 server가 `invalid_grant`로 답해 다시 로그인해야 함 |
| `OAuthTokenEndpointError` | token endpoint가 `invalid_grant`가 아닌 이유로 실패. `status_code`(HTTP 상태)와 `error`(RFC 6749 §5.2 `error`, 본문이 JSON 객체가 아니거나 문자열 `error`가 없으면 `None`)를 가짐 |
| `OAuthTokenResponseError` | token 응답이 사용할 수 있는 bearer token이 아님 |
| `OAuthTransportError` | authorization server에 연결하지 못함 |
| `OAuthRevocationError` | server에 닿지 못했거나 server가 폐기를 확인하지 않음. `status_code`(연결 실패면 `None`)와 `error`를 가짐. `revoke()`에서는 local token을 이미 삭제한 뒤임 |
| `OAuthRevocationNotSupportedError` | `revocation_endpoint`가 없는 registration으로 `revoke_token()`을 부름 |
| `OAuthStoreUnavailableError` | `OAuthClient`를 쓰는데 token 또는 authorization state 저장소 Pod가 없음. `required_by`와 `store_types`를 가짐 |

### spakky-policy

Policy document loader/evaluator 내부의 provider-local 입력 검증 예외입니다. 이 예외들은 `AbstractSpakkyFrameworkError`를 상속하는 `PolicyDocumentError` 계층이며, auth provider 경계에서는 `AuthorizationDecision.ERROR`로 매핑됩니다.

```python
from spakky.plugins.policy.error import (
    PolicyDocumentError,
    PolicyDocumentLoadError,
    PolicyDocumentValidationError,
    PolicyEvaluationError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `PolicyDocumentError` | policy document 실패 기반 클래스 |
| `PolicyDocumentLoadError` | policy document를 로드할 수 없음 |
| `PolicyDocumentValidationError` | 입력 문서를 canonical policy model로 만들 수 없음 |
| `PolicyEvaluationError` | policy 평가를 완료할 수 없음 |

### spakky-outbox

Transactional Outbox 관련 에러입니다.

```python
from spakky.outbox.error import (
    AbstractSpakkyOutboxError,
    OutboxProviderUnavailableError,
)
```

| 에러                        | 설명                        |
| --------------------------- | --------------------------- |
| `AbstractSpakkyOutboxError` | Outbox 에러 기반 클래스     |
| `OutboxProviderUnavailableError` | storage나 transport 계약을 구현한 Pod가 없어 Outbox가 시작할 수 없음. 빠진 계약은 `provider_types` |

### spakky-opentelemetry

OpenTelemetry 통합 관련 에러입니다.

```python
from spakky.plugins.opentelemetry.error import (
    AbstractSpakkyOpenTelemetryError,
    UnsupportedExporterTypeError,
)
```

| 에러                              | 설명                                    |
| --------------------------------- | --------------------------------------- |
| `AbstractSpakkyOpenTelemetryError` | OpenTelemetry 에러 기반 클래스          |
| `UnsupportedExporterTypeError`    | 지원하지 않는 exporter 타입 설정 시 발생 |

### spakky-logging

구조화 로깅 관련 에러입니다.

```python
from spakky.plugins.logging.error import (
    AbstractSpakkyLoggingError,
    UnknownLogFormatError,
)
```

| 에러                         | 설명                         |
| ---------------------------- | ---------------------------- |
| `AbstractSpakkyLoggingError` | 로깅 에러 기반 클래스        |
| `UnknownLogFormatError`      | 인식할 수 없는 로그 포맷     |

### spakky-redis

Redis 캐시 백엔드 관련 에러입니다.

```python
from spakky.plugins.redis.error import (
    AbstractSpakkyRedisError,
    RedisCacheLockTimeoutError,
    RedisCacheOperationError,
    RedisCacheSerializationError,
)
```

| 에러                           | 설명                                 |
| ------------------------------ | ------------------------------------ |
| `AbstractSpakkyRedisError`     | Redis 캐시 백엔드 에러 기반 클래스 |
| `RedisCacheOperationError`     | Redis 명령 실행 또는 응답 변환 실패  |
| `RedisCacheSerializationError` | cache 값 직렬화 또는 역직렬화 실패   |
| `RedisCacheLockTimeoutError`   | cache population lock 획득 타임아웃 |

### spakky-rabbitmq

RabbitMQ 통합 관련 에러입니다.

```python
from spakky.plugins.rabbitmq.error import (
    AbstractSpakkyRabbitMQError,
    RabbitMQAuthRequeueError,
    SubscriberExchangeRequiredError,
    SubscriberRetryModeUnsupportedError,
)
```

| 에러 | 설명 | 상속 |
| ---- | ---- | ---- |
| `AbstractSpakkyRabbitMQError` | RabbitMQ 플러그인 에러 기반 클래스 | `AbstractSpakkyFrameworkError` |
| `SubscriberExchangeRequiredError` | `exchange_name` 설정 없이 이름 있는 subscriber를 씀 (기동 시 발생). `subscriber`와 `event_type`을 가짐 | `AbstractSpakkyRabbitMQError` |
| `SubscriberRetryModeUnsupportedError` | subscriber의 retry mode가 consumer의 `retry.mode`와 다름 (기동 시 발생). `subscriber`를 가짐 | `AbstractSpakkyRabbitMQError` |
| `RabbitMQAuthRequeueError` | auth 실패 정책 `nack_requeue`가 메시지를 ack하지 않고 남김 | `AuthRequirementProviderUnavailableError` (`spakky-auth`) |

### spakky-saga

`Fault` 발행 관련 에러입니다.

```python
from spakky.saga.error import (
    AbstractSpakkySagaError,
    FaultDispatcherUnavailableError,
    UnserializableCauseEventError,
    UnsupportedFaultEventTypeError,
)
```

| 에러                              | 설명                                                                                          |
| --------------------------------- | --------------------------------------------------------------------------------------------- |
| `AbstractSpakkySagaError`         | 사가 에러 기반 클래스                                                                         |
| `UnsupportedFaultEventTypeError`  | `Fault.of_type()`이나 `@on_fault`가 도메인 이벤트도 통합 이벤트도 아닌 타입, 또는 Fault 클래스를 받음 |
| `FaultDispatcherUnavailableError` | 도메인 이벤트의 Fault를 전달할 `IEventDispatcher`/`IAsyncEventDispatcher`가 컨테이너에 없음   |
| `UnserializableCauseEventError`   | `@on_event`가 받는 이벤트에 pydantic이 스키마를 만들 수 없는 타입의 필드가 있어 원인으로 기록할 수 없음. 애플리케이션 시작 때 발생 |

### spakky-grpc

gRPC 통합 관련 에러입니다. gRPC 상태 코드 매핑 에러, 스키마 에러, 전송 보안 설정 에러, 클라이언트 호출 에러로 나뉩니다.

```python
from spakky.plugins.grpc.error import (
    AbstractSpakkyGrpcError,
    AbstractGrpcStatusError,
    InvalidArgument,
    NotFound,
    AlreadyExists,
    PermissionDenied,
    Unauthenticated,
    FailedPrecondition,
    Unavailable,
    InternalError,
    UnsupportedFieldTypeError,
    UnsupportedResponseTypeError,
    DescriptorAlreadyRegisteredError,
    ProtoFieldNumberConflictError,
    InvalidProtoFieldNumberError,
    DuplicateProtoFieldNumberError,
    IncompleteTlsCredentialsError,
    MissingClientCertificateAuthorityError,
    NotAnRpcMethodError,
    RpcMethodTypeMismatchError,
    MessagelessRpcMethodError,
    NoControllerFoundError,
)
```

**gRPC 상태 코드 에러:**

| 에러                  | gRPC 상태 코드        | 설명                |
| --------------------- | ---------------------- | ------------------- |
| `AbstractGrpcStatusError` | — | gRPC status error의 공통 기반 클래스 |
| `InvalidArgument`     | `INVALID_ARGUMENT`     | 잘못된 요청 인자       |
| `NotFound`            | `NOT_FOUND`            | 리소스 없음           |
| `AlreadyExists`       | `ALREADY_EXISTS`       | 리소스 이미 존재       |
| `PermissionDenied`    | `PERMISSION_DENIED`    | 권한 없음              |
| `Unauthenticated`     | `UNAUTHENTICATED`      | 인증 필요              |
| `FailedPrecondition`  | `FAILED_PRECONDITION`  | 사전 조건 미충족       |
| `Unavailable`         | `UNAVAILABLE`          | 서비스 이용 불가        |
| `InternalError`       | `INTERNAL`             | 내부 서버 에러          |

**스키마 에러:**

| 에러                                  | 설명                                       |
| ------------------------------------- | ------------------------------------------ |
| `UnsupportedFieldTypeError`           | 지원하지 않는 protobuf 필드 타입          |
| `UnsupportedResponseTypeError`        | protobuf `Message`나 Pydantic `BaseModel`이 아닌 응답 |
| `DescriptorAlreadyRegisteredError`    | 이미 등록된 descriptor 재등록 시도     |
| `ProtoFieldNumberConflictError`       | 명시 `ProtoField` 번호가 자동 부여 필드의 번호와 충돌 |
| `InvalidProtoFieldNumberError`        | 명시 `ProtoField(number=...)`가 protobuf 유효 범위 밖이거나 reserved band에 있음 |
| `DuplicateProtoFieldNumberError`      | 같은 message 안에서 두 필드가 같은 명시 `ProtoField` 번호를 사용 |
| `MessagelessRpcMethodError`           | `@rpc` 메서드가 request 또는 response 모델을 선언하지 않음. protobuf는 모든 method에 input/output 메시지를 요구하므로 컨트롤러 등록 시점(`build_service_descriptor`)에 차단되며, 클라이언트 호출 생성 시점에도 같은 에러가 발생 |
| `NoControllerFoundError`              | descriptor snapshot 대상 module에서 `@GrpcController`를 하나도 찾지 못함 |

**전송 보안 설정 에러:**

| 에러                                     | 설명                                       |
| ---------------------------------------- | ------------------------------------------ |
| `IncompleteTlsCredentialsError`          | TLS 설정에 인증서 체인과 개인키 중 한쪽만 존재 |
| `MissingClientCertificateAuthorityError` | 클라이언트 인증서 검증을 요구했으나 client CA 파일이 없음 |

**클라이언트 호출 에러:**

| 에러                          | 설명                                       |
| ----------------------------- | ------------------------------------------ |
| `NotAnRpcMethodError`         | `@rpc`가 붙지 않은 메서드로 호출을 만들려 함 |
| `RpcMethodTypeMismatchError`  | 메서드가 선언한 스트리밍 패턴과 다른 호출 형태를 요청 |

### spakky-openfga

OpenFGA 관계 검사 provider 관련 에러입니다. provider 내부에서는 이 에러들을
`AuthorizationDecision`으로 매핑하므로 enforcement 경계는 fail-closed decision을
처리합니다.

```python
from spakky.plugins.openfga.error import (
    AbstractOpenFgaError,
    OpenFgaProviderUnavailableError,
    OpenFgaReferenceMappingError,
)
```

| 에러 | 설명 |
| ---- | ---- |
| `AbstractOpenFgaError` | OpenFGA provider 에러의 공통 기반 클래스 |
| `OpenFgaProviderUnavailableError` | OpenFGA check provider 호출 실패 또는 비가용 상태 |
| `OpenFgaReferenceMappingError` | canonical auth ref를 OpenFGA user/object/relation으로 변환할 수 없음 |

### spakky-llm { #spakky-llm-errors }

Logical model catalog routing과 공식 SDK adapter 관련 에러입니다. `complete()`는 이
typed error를 호출자에게 전달하고, `stream()`은 `ModelError`가 든 `ERROR` event와
terminal `DONE` event로 정규화합니다.

두 검증 층을 구분합니다. `LlmConfig`, `LlmProfile`, `LlmModelRoute`의 field, catalog
reference, extra field 검증은 Pydantic `ValidationError`입니다. Raw environment JSON decode
실패는 `pydantic-settings`의 `SettingsError`이며 duplicate JSON key의
`PydanticCustomError`가 cause로 연결됩니다. 이들은 아직 runtime provider adapter를 만든
뒤의 `AbstractLlmError` stream normalization 단계가 아닙니다.

`LlmConfigurationError`는 유효한 typed config 이후의 provider registry ambiguity,
configured API adapter 누락, client endpoint/API key/credential 구성 또는 credential load
실패 같은 runtime/bootstrap 경계입니다. Unknown model ref는 direct `complete()`에서는
`LlmModelSelectionError`, `stream()`에서는 code가 `llm_model_selection_invalid`인 terminal
model error로 표면화됩니다.

`AbstractLlmError`는 core `AbstractAgentModelError`를 상속합니다. 따라서 provider success 뒤
cache store failure처럼 usage가 이미 발생한 오류는 billable `ModelUsage`와 routing receipt를
runner에 전달할 수 있습니다.

```python
from spakky.plugins.llm.error import (
    AbstractLlmError,
    LlmAuthenticationError,
    LlmCacheConfigurationError,
    LlmCapabilityError,
    LlmCircuitOpenError,
    LlmConcurrencyLimitError,
    LlmConfigurationError,
    LlmFailureClass,
    LlmModelRefusalError,
    LlmModelSelectionError,
    LlmPlatformBoundaryError,
    LlmProviderUnavailableError,
    LlmQuotaExhaustedError,
    LlmRateLimitError,
    LlmRequestOptionsError,
    LlmResponseError,
    LlmStreamInterruptedError,
    LlmStreamingDisabledError,
    LlmTimeoutError,
    LlmTransportError,
    LlmUnsupportedFeatureError,
)
```

| 에러 | stream code | retryable | 설명 |
| --- | --- | --- | --- |
| `AbstractLlmError` | — | — | LLM routing과 provider adapter 에러의 공통 기반 클래스 |
| `LlmConfigurationError` | `llm_configuration_invalid` | `false` | provider registry, SDK client endpoint/API key/credential 또는 explicit Google embedding route/input 구성이 유효하지 않음 |
| `LlmCacheConfigurationError` | `llm_cache_invalid` | `false` | enabled cache mode의 backend/scope, lookup/store/result가 유효하지 않음 |
| `LlmModelSelectionError` | `llm_model_selection_invalid` | `false` | 요청한 `model_ref`를 operator catalog에서 해석할 수 없음 |
| `LlmRequestOptionsError` | `llm_model_selection_invalid` | `false` | `LlmRequestOptions`로 덮은 route가 `LlmModelRoute` 검증을 통과하지 못함(빈 model, 예약된 `extra_body` key, scalar/JSON이 아닌 값) |
| `LlmProviderUnavailableError` | `llm_provider_unavailable` | `false` | 선택한 API family의 SDK adapter가 등록되지 않음 |
| `LlmStreamingDisabledError` | `llm_streaming_disabled` | `false` | 선택한 profile이 streaming을 허용하지 않음 |
| `LlmTransportError` | `llm_transport_error` | `true` | SDK가 provider endpoint에 도달하지 못했거나 재시도 가능한 상태 오류를 받음 |
| `LlmTimeoutError` | `llm_timeout` | `true` | provider SDK 요청 timeout |
| `LlmRateLimitError` | `llm_rate_limited` | `true` | provider 또는 local profile rate gate가 attempt를 거부 |
| `LlmQuotaExhaustedError` | `llm_quota_exhausted` | `false` | 계정 또는 플랜 사용량이 소진되어 재시도로 풀리지 않음 |
| `LlmAuthenticationError` | `llm_authentication_failed` | `false` | provider가 credential을 거절함 (call-time credential은 한 번 갱신 후에도 거절) |
| `LlmStreamInterruptedError` | `llm_stream_interrupted` | `true` | terminal event 전에 provider stream이 끝남; `LlmTransportError`의 하위 타입 |
| `LlmConcurrencyLimitError` | `llm_concurrency_limited` | `true` | profile in-flight gate의 permit/queue timeout 실패 |
| `LlmCircuitOpenError` | `llm_circuit_open` | `true` | open/half-open circuit가 provider 전 attempt를 거부 |
| `LlmResponseError` | `llm_response_error` | `false` | provider response, JSON, tool history, schema 또는 Google embedding vector count/dimension/truncation 검증 실패 |
| `LlmModelRefusalError` | `model_refusal` | `false` | provider가 refusal 또는 content filter를 보고함 |
| `LlmCapabilityError` | `llm_capability_insufficient` | `false` | reachable route가 requested modality/tool/structured output을 지원하지 않음 |
| `LlmUnsupportedFeatureError` | `llm_feature_unsupported` | `false` | 선택한 provider가 요청 기능을 충족할 수 없음 |
| `LlmPlatformBoundaryError` | — | — | explicit batch/file/native-tool payload가 유효하지 않음; interactive stream 밖의 direct port error |

`LlmFailureClass`는 fallback/retry/circuit의 provider-neutral allowlist입니다.

| class | 의미 |
| --- | --- |
| `CONFIGURATION`, `SELECTION` | config/route 선택 오류 |
| `PROVIDER_UNAVAILABLE`, `STREAMING_DISABLED` | adapter 또는 stream 비가용 |
| `TRANSPORT`, `TIMEOUT` | 연결과 deadline 실패 |
| `RATE_LIMIT`, `CONCURRENCY`, `CIRCUIT_OPEN` | provider/local resilience gate |
| `QUOTA`, `AUTHENTICATION` | 사용량 소진 또는 credential 거절; 재시도로 풀리지 않음 |
| `RESPONSE`, `REFUSAL` | invalid response 또는 model refusal |
| `CAPABILITY`, `UNSUPPORTED` | route capability/provider feature 부족 |
| `CACHE` | cache configuration/lookup/store/result 실패 |

Fallback과 retry는 이 class가 route/profile에 명시된 경우에만 동작합니다. Streaming은 partial
event가 나온 뒤 retry/fallback하지 않습니다. Provider success 뒤 cache store failure는
`AbstractAgentModelError`의 usage/routing receipt를 보존하고 fallback을 억제하므로 runner가
billable token/cost/evidence를 잃지 않습니다.

### spakky-agui

AG-UI protocol adapter 관련 에러입니다. AG-UI request를 core `RunAgentInput`으로 매핑하거나, HITL approval decision을 signal queue로 적재할 때 발생합니다.

```python
from spakky.plugins.agui.error import (
    AbstractAgUiError,
    AgUiApprovalDecodeError,
    AgUiEndpointConflictError,
    AgUiPendingApprovalError,
    AgUiReservedCustomEventNameError,
    AgUiRunResolutionError,
)
```

| 에러 | 설명 | 상속 |
| ---- | ---- | ---- |
| `AbstractAgUiError` | AG-UI adapter 에러 기반 클래스 | `AbstractSpakkyFrameworkError` |
| `AgUiApprovalDecodeError` | resume input의 approval decision payload가 없거나 유효하지 않음 | `AbstractAgUiError` |
| `AgUiEndpointConflictError` | 여러 AG-UI agent가 같은 transport path를 claim함 | `AbstractAgUiError` |
| `AgUiPendingApprovalError` | approval pause metadata가 불완전하거나, `approval_id=None`인 auth/user-input pause를 현재 deferred approval로 투영할 수 없음 | `AbstractAgUiError` |
| `AgUiReservedCustomEventNameError` | application custom event가 adapter가 예약한 이름 `artifact`를 씀. `name`을 가짐 | `AbstractAgUiError` |
| `AgUiRunResolutionError` | AG-UI run/modelRef/text/media source/MIME/base64/budget를 core input으로 안전하게 해석할 수 없음 | `AbstractAgUiError` |

### spakky-a2a

A2A AgentCard, task event projection, gRPC wrapper, approval resume 관련 에러입니다.

```python
from spakky.plugins.a2a.error import (
    AbstractSpakkyA2AError,
    A2AEndpointConflictError,
    A2AAgentCardDerivationError,
    A2AAgentServerNotRegisteredError,
    A2ARunResolutionError,
    InvalidApprovalDecisionError,
    UnsupportedA2AGrpcEventError,
    UnsupportedA2AGrpcResultError,
    UnsupportedAgentEventError,
    UnsupportedFinalOutputError,
)
```

| 에러 | 설명 | 상속 |
| ---- | ---- | ---- |
| `AbstractSpakkyA2AError` | A2A plugin 에러 기반 클래스 | `AbstractSpakkyFrameworkError` |
| `A2AAgentServerNotRegisteredError` | 요청한 agent name으로 등록된 A2A server가 없음 | `AbstractSpakkyA2AError` |
| `A2AAgentCardDerivationError` | `@Agent` 선언에서 AgentCard를 파생할 수 없음 | `AbstractSpakkyA2AError` |
| `A2AEndpointConflictError` | 여러 A2A agent가 같은 ASGI mount path를 claim함 | `AbstractSpakkyA2AError` |
| `A2ARunResolutionError` | inbound A2A text/modelRef/raw·URL media/MIME/budget를 core run으로 안전하게 해석할 수 없음 | `AbstractSpakkyA2AError` |
| `UnsupportedAgentEventError` | `AgentEvent` kind를 A2A task event로 투영할 수 없음 | `AbstractSpakkyA2AError` |
| `UnsupportedFinalOutputError` | final output을 A2A part로 투영할 수 없음 | `AbstractSpakkyA2AError` |
| `InvalidApprovalDecisionError` | inbound approval-decision data part가 알려진 `ApprovalDecision` 값이 아님 | `AbstractSpakkyA2AError` |
| `UnsupportedA2AGrpcResultError` | unary A2A gRPC method 결과 타입이 지원되지 않음 | `AbstractSpakkyA2AError` |
| `UnsupportedA2AGrpcEventError` | streaming A2A gRPC event를 `StreamResponse`로 감쌀 수 없음 | `AbstractSpakkyA2AError` |

### spakky-mcp

외부 MCP 서버 연결, tool discovery, lazy MCP 호출 관련 에러입니다.

```python
from spakky.plugins.mcp.error import (
    AbstractMcpError,
    McpCatalogMergeError,
    McpResponseError,
    McpServerConfigurationError,
    McpToolDiscoveryError,
    McpToolInvocationError,
    McpTransportError,
)
```

| 에러 | 설명 | 상속 |
| ---- | ---- | ---- |
| `AbstractMcpError` | MCP adapter 에러 기반 클래스 | `AbstractSpakkyFrameworkError` |
| `McpServerConfigurationError` | 외부 MCP server 설정이 유효하지 않음 | `AbstractMcpError` |
| `McpTransportError` | 외부 MCP server 연결 또는 initialize 실패 | `AbstractMcpError` |
| `McpToolDiscoveryError` | 외부 MCP server의 tool discovery 실패 | `AbstractMcpError` |
| `McpToolInvocationError` | 외부 MCP tool 호출 실패 또는 error result 수신 | `AbstractMcpError` |
| `McpResponseError` | MCP tool result를 JSON 값으로 매핑할 수 없음 | `AbstractMcpError` |
| `McpCatalogMergeError` | lazy MCP meta-tool이 기존 agent catalog tool과 충돌 | `AbstractMcpError` |

---

## 커스텀 에러 정의

### 도메인 에러

```python
from spakky.domain.error import AbstractDomainValidationError

class InvalidEmailError(AbstractDomainValidationError):
    """잘못된 이메일 형식"""
    message = "Invalid email format"

class InsufficientBalanceError(AbstractDomainValidationError):
    """잔액 부족"""
    message = "Insufficient balance for this operation"
```

### 애플리케이션 에러

```python
from spakky.core.application.error import AbstractSpakkyApplicationError

class ConfigurationError(AbstractSpakkyApplicationError):
    """설정 오류"""
    message = "Invalid configuration"
```

### HTTP 에러 (FastAPI)

```python
from spakky.plugins.fastapi.error import AbstractSpakkyFastAPIError
from typing import ClassVar
from fastapi import status

class TooManyRequestsError(AbstractSpakkyFastAPIError):
    """요청 제한 초과"""
    message = "Too many requests"
    status_code: ClassVar[int] = status.HTTP_429_TOO_MANY_REQUESTS
```

---

## 에러 처리 패턴

### try-except로 특정 에러 처리

```python
from spakky.core.pod.interfaces.container import NoSuchPodError, NoUniquePodError

try:
    service = context.get(IUserService)
except NoSuchPodError:
    logger.error("UserService not registered")
    raise
except NoUniquePodError:
    logger.error("Multiple UserService candidates")
    raise
```

### 에러 계층으로 그룹 처리

```python
from spakky.domain.error import AbstractDomainValidationError

try:
    user = User.create(command)
except AbstractDomainValidationError as e:
    # 모든 도메인 검증 에러를 한번에 처리
    return {"error": e.message}
```

### FastAPI 에러 핸들러

```python
from fastapi import FastAPI
from spakky.plugins.fastapi.error import AbstractSpakkyFastAPIError

app = FastAPI()

@app.exception_handler(AbstractSpakkyFastAPIError)
async def handle_spakky_error(request, exc: AbstractSpakkyFastAPIError):
    return exc.to_response(show_traceback=app.debug)
```

---

## 모범 사례

### 1. 적절한 기반 클래스 선택

```python
# 도메인 로직 에러 → AbstractDomainValidationError
class InvalidOrderStateError(AbstractDomainValidationError):
    message = "Cannot cancel a shipped order"

# HTTP 응답 에러 → AbstractSpakkyFastAPIError
class OrderNotFoundError(NotFound):
    message = "Order not found"
```

### 2. 상세 메시지 제공

```python
class CircularDependencyGraphDetectedError(AbstractSpakkyPodError, IRepresentable):
    message = "Circular dependency graph detected"
    dependency_chain: list[type]
    dependency_diagnostic: PodDependencyResolutionDiagnostic | None

    def __init__(
        self,
        dependency_chain: list[type],
        dependency_diagnostic: PodDependencyResolutionDiagnostic | None = None,
    ) -> None:
        self.dependency_chain = dependency_chain
        self.dependency_diagnostic = dependency_diagnostic
        ...  # message 뒤에 의존 경로를 여러 줄로 이어 super().__init__()에 넘깁니다
```

### 3. 에러 체이닝

```python
try:
    result = external_service.call()
except ExternalError as e:
    raise ApplicationError("External service failed") from e
```

### 4. 로깅과 함께 사용

```python
import logging

logger = logging.getLogger(__name__)

try:
    pod = context.get(IService)
except NoSuchPodError as e:
    logger.error(f"Service not found: {e}", exc_info=True)
    raise
```

---

## 에러 테스트

```python
import pytest
from spakky.domain.error import AbstractDomainValidationError

class InvalidEmailError(AbstractDomainValidationError):
    message = "Invalid email"

def test_invalid_email_error():
    with pytest.raises(InvalidEmailError) as exc_info:
        raise InvalidEmailError()

    assert exc_info.value.message == "Invalid email"
    assert isinstance(exc_info.value, AbstractDomainValidationError)

def test_error_hierarchy():
    error = InvalidEmailError()

    # 계층 확인
    assert isinstance(error, AbstractDomainValidationError)
    assert isinstance(error, Exception)
```
