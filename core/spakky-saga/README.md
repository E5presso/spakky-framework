# spakky-saga

> [Spakky Framework](https://github.com/E5presso/spakky-framework)를 위한 분산 트랜잭션 사가 오케스트레이션입니다.
> `@Saga`와 `@saga_step`으로 보상 기반 workflow를 DI-managed application component로 선언합니다.

## 설치

```bash
pip install spakky-saga
```

## 주요 기능

- **`@Saga` stereotype**: saga orchestrator class를 표시합니다(`@Pod` 확장).
- **`AbstractSaga[SagaDataT]`**: `flow()` 추상 메서드와 `execute()` entry point를 가진 generic base class입니다.
- **`@saga_step` decorator**: instance method에서 `>>`, `&`, `|` 연산자를 활성화하는 typed descriptor입니다.
- **Flow DSL**: 연산자 또는 builder 함수(`saga_flow`, `step`, `parallel`)로 선언적 구성
- **Error strategy**: `Compensate`(기본값), `Skip`, `ExponentialBackoff`을 포함한 `Retry(max_attempts, backoff, then)`을 제공합니다.
- **Timeout**: step별 `timeout=`과 saga별 `SagaFlow.timeout()` 지원
- **병렬 실행**: `asyncio.gather` 기반 group(`&` operator / `parallel()`)
- **보상**: 실패 시 commit된 step을 역순으로 자동 rollback
- **AuthContextSnapshot 전파**: `AbstractSagaData.auth_context_snapshot` signed envelope를 실행, retry, parallel, compensation 동안 유지하고 protected saga step을 enforcement합니다.
- **`SagaResult[T]`**: `status`, `data`, `failed_step`, `error`, `history`, `elapsed`를 담는 non-throwing result
- **구조화 로깅**: `[saga=... step=... status=... elapsed=...ms]` format

## 빠른 시작

### SagaData 정의

```python
from spakky.saga import AbstractSagaData


class OrderSagaData(AbstractSagaData):
    order_id: int
    customer_id: int
    ticket_id: int | None = None
```

### Saga 정의

```python
from spakky.saga import AbstractSaga, Saga, SagaFlow, saga_step


@Saga()
class CreateOrderSaga(AbstractSaga[OrderSagaData]):
    @saga_step
    async def issue_ticket(self, data: OrderSagaData) -> OrderSagaData:
        ...

    @saga_step
    async def cancel_ticket(self, data: OrderSagaData) -> None:
        ...

    @saga_step
    async def reserve_stock(self, data: OrderSagaData) -> OrderSagaData:
        ...

    def flow(self) -> SagaFlow[OrderSagaData]:
        return SagaFlow(
            items=(
                self.issue_ticket >> self.cancel_ticket,  # Transaction
                self.reserve_stock,                        # SagaStep (no compensation)
            )
        )
```

### 실행

```python
result = await saga.execute(OrderSagaData(order_id=1, customer_id=42))
if result.status is SagaStatus.COMPLETED:
    ...
```

### Protected Saga Step

```python
from spakky.auth import protected, require_scope
from spakky.saga import SagaAuthExecutionContext


@Saga()
class ProtectedOrderSaga(AbstractSaga[OrderSagaData]):
    @saga_step
    @protected
    @require_scope("orders:write")
    async def issue_ticket(self, data: OrderSagaData) -> OrderSagaData:
        ...


result = await saga.execute(
    OrderSagaData(order_id=1, customer_id=42, auth_context_snapshot="signed-envelope"),
    auth_context=SagaAuthExecutionContext(
        snapshot_verifier=snapshot_verifier,
        scope_checker=scope_checker,
    ),
)
```

Protected step은 raw bearer token을 받지 않고 signed `AuthContextSnapshot` envelope를 검증합니다. missing, invalid, expired snapshot은 `CHALLENGE` decision으로 step failure가 되며, provider unavailable은 `ERROR` decision으로 기존 saga failure/compensation policy를 따릅니다. Saga step에는 inbound 요청이 없으므로 `AuthDynamicRef.tenant(...)`로 선언한 tenant는 해석할 수 없고 `DENY / DYNAMIC_REF_UNRESOLVED`로 step이 실패합니다.

### Builder 함수 대안

```python
from spakky.saga import Retry, parallel, saga_flow, step


flow = saga_flow(
    step(issue_ticket_fn, compensate=cancel_ticket_fn),
    parallel(reserve_stock_fn, charge_payment_fn),
    step(confirm_order_fn, on_error=Retry(max_attempts=3)),
)
```

## Flow 연산자

| 연산자 | 의미 | 결과 타입 |
|----------|---------|-------------|
| `>>` | compensate 함수 바인딩 | `Transaction[T]` |
| `&` | 병렬 실행 | `Parallel[T]` |
| `\|` | 에러 전략 부착 | 좌변과 동일한 타입 + `on_error` |

## Error Strategy

| Strategy | Signature | 설명 |
|----------|-----------|-------------|
| `Compensate()` | (기본값) | 역순 compensation 실행 |
| `Skip()` | — | 실패를 무시하고 계속 진행 |
| `Retry(max_attempts, backoff, then)` | `Retry(3, ExponentialBackoff(1.0), Compensate())` | N회 재시도 후 `then` 전략 적용 |
| `ExponentialBackoff(base=1.0)` | — | retry 사이에 `base * 2^(attempt-1)` delay 적용 |

## API 레퍼런스

### Stereotype / Base

| 기호 | 설명 |
|--------|-------------|
| `@Saga()` | saga orchestrator class용 stereotype(`@Pod` 확장) |
| `AbstractSaga[SagaDataT]` | `flow()` 추상 메서드와 `execute()`를 가진 ABC 기반 클래스 |
| `@saga_step` | `>>`, `&`, `|` 연산자를 활성화하는 descriptor decorator |
| `AbstractSagaData` | base data model(`@immutable` + `AbstractDomainModel`, `saga_id: UUID` 자동 생성, `auth_context_snapshot` envelope 전파) |
| `SagaAuthExecutionContext` | protected saga step enforcement에 사용할 snapshot verifier/checker port 묶음 |

### Flow 타입

| 기호 | 설명 |
|--------|-------------|
| `SagaFlow[T]` | 최상위 flow 정의(`items`, `saga_timeout`, `compensation_failure_handler`) |
| `SagaStep[T]` | compensation 없는 단일 action |
| `Transaction[T]` | action + compensate 쌍 |
| `Parallel[T]` | step/transaction 동시 실행 그룹 |
| `FlowItem[T]` | flow 구성 가능 item의 union |
| `ActionFn[T]` / `CompensateFn[T]` | action / compensate callable용 type alias |
| `SagaDataT` | `AbstractSagaData`에 bound된 TypeVar |

### Builder

| 함수 | 설명 |
|----------|-------------|
| `saga_flow(*items)` | 순차 item으로 `SagaFlow` 생성 |
| `step(action, *, compensate=, on_error=, timeout=)` | `SagaStep` 또는 `Transaction` 생성 |
| `parallel(*items)` | `Parallel` group 생성(최소 2개 item 필요) |

### 실행

| 기호 | 설명 |
|--------|-------------|
| `run_saga_flow(flow, data, *, saga_name=)` | flow 실행 후 `SagaResult` 반환 |
| `AbstractSaga.execute(data)` | `type(self).__name__`을 사용하는 `run_saga_flow` 얇은 wrapper |

### Result 타입

| 기호 | 설명 |
|--------|-------------|
| `SagaResult[T]` | `status`, `data`, `failed_step`, `error`, `history`, `elapsed` |
| `StepRecord` | `name`, `status`, `elapsed` — per-step execution record |
| `StepStatus` | `COMMITTED`, `FAILED`, `COMPENSATED` |
| `SagaStatus` | `STARTED`, `RUNNING`, `COMPENSATING`, `COMPLETED`, `FAILED`, `TIMED_OUT` |

### 에러

| 에러 | 설명 |
|-------|-------------|
| `AbstractSpakkySagaError` | 모든 saga error의 ABC 기반 클래스 |
| `SagaFlowDefinitionError` | 유효하지 않은 saga flow 정의(정적 검증) |
| `SagaCompensationFailedError` | rollback 중 compensation 실패 |
| `SagaStepTimeoutError` | step timeout 초과 시 내부에서 발생(`on_error`로 라우팅) |
| `SagaParallelMergeConflictError` | 병렬 step이 data merge 중 같은 필드 변경 |
| `SagaEngineNotConnectedError` | saga engine 연결 전에 `execute()`가 호출됨 |

## 관련 문서

- [ADR-0007](../../docs/adr/0007-spakky-saga-plan.md) — architecture decision record
- `spakky-domain` — `AbstractSagaData`의 부모인 `AbstractDomainModel` 제공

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

## 이벤트 흐름 정적 분석 (시제품)

`spakky-eventflow`는 서비스 코드를 실행하지 않고 읽어서, 어느 핸들러가 어느 이벤트를 받고 어느 이벤트를 내는지 찾습니다.

```bash
pip install "spakky-saga[cli]"
spakky-eventflow analyze src/                       # 텍스트 트리
spakky-eventflow analyze src/ -f mermaid            # Mermaid flowchart
spakky-eventflow analyze src/ -f json -o flow.json  # 다른 도구에 넘길 JSON
spakky-eventflow analyze src/ -f html -o flow.html  # 브라우저에서 여는 그래프
spakky-eventflow analyze src/ --strict              # 읽을 수 없는 발행이나 순환이 있으면 exit 1
```

분석은 Encore의 애플리케이션 모델처럼 단계로 나뉩니다. 각 단계는 `spakky.saga.eventflow`의 모듈 하나입니다.

| 단계 | 모듈 | 하는 일 |
|------|------|---------|
| 1 | `source` | 디렉터리의 `*.py`를 `ast`로 파싱합니다. import하지 않습니다. |
| 2 | `symbols` | 클래스, 함수, import를 모으고 이름을 풉니다. 상대 import, `import a.b as c`, `__init__`의 재수출, 별칭을 따라갑니다. |
| 3 | `inference` | 식의 타입을 타입 표기와 대입에서 읽습니다. 제네릭 인자, `A \| B`, 조건식, `type[X]`, `for` 반복, 프로퍼티, `__init__`의 `self.x = ...`를 다룹니다. |
| 4 | `callgraph` | 시작 메서드에서 호출을 따라갑니다. 인터페이스 타입은 분석 대상 안의 구현 클래스로, `super()`는 부모 클래스로 잇습니다. |
| 5 | `analyzer`, `rules` | Spakky의 규칙(어떤 데코레이터가 핸들러인지, 어떤 호출이 발행인지)을 적용해 모델을 만듭니다. |

- **시작점**: `@EventHandler` 클래스의 `@on_event`, `@on_fault` 메서드와, 핸들러가 내지 않는 이벤트를 내는 `@UseCase`의 `run`.
- **발행으로 세는 호출**: `add_event(...)`, `send(...)`, `publish(...)`의 인자 타입이 이벤트 클래스인 호출. `event_type = A if flag else B`처럼 후보가 여럿이면 모두 기록합니다.
- **읽을 수 없는 발행**: 인자의 타입을 코드에서 읽을 수 없는데 받는 쪽이 `IEventBus`·`IAsyncEventBus`·`IEventPublisher`·`IAsyncEventPublisher`이거나 호출이 `add_event`이면, 추측하지 않고 `파일:줄`로 보고합니다.
- **프레임워크 제네릭 포트**: `IAsyncGenericRepository[Order, UUID].get()`이 `Order`를 돌려준다는 것은 `rules`에 적어 둔 표에서 읽습니다. 프레임워크 소스는 분석 대상 밖에 있기 때문입니다.
- **이벤트 종류**: 이벤트마다 도메인(프로세스 안)인지 통합(이벤트 버스로 나감)인지 기록합니다. 통합 이벤트가 브로커로 바로 가는지 outbox를 거치는지는 설치된 패키지가 정하므로 코드에서는 구분하지 않고, 런타임 스팬의 `spakky.event.outbox` 속성으로 구분합니다.
- **서비스 이름**: 분석 디렉터리 바로 아래의 디렉터리 이름입니다. 저장소 하나가 서비스 하나면 `--service 이름`을 줍니다.

- **되돌리는 순서**: `@on_event` 핸들러마다, 그 핸들러가 실패하면 무엇이 어떤 순서로 되돌려지는지 계산합니다. 핸들러가 받은 이벤트 `E`의 `Fault[E]`가 먼저이고, `E`를 낸 핸들러가 받은 이벤트의 `Fault`가 그다음이며, 흐름을 시작한 이벤트까지 올라갑니다. 텍스트 출력의 `== if a handler fails ==`, JSON의 `rollbacks`, HTML 그래프의 빨간 실선 화살표에 나옵니다. `@on_fault` 핸들러가 없는 이벤트는 `not undone`으로 표시합니다.

- **흐름 나누기**: HTML 그래프는 선으로 이어진 노드끼리 한 흐름으로 묶고, 흐름마다 띠 하나에 그립니다. 띠의 제목은 그 흐름을 시작하는 `@UseCase`의 이름입니다(예: `flow 2 of 4: DeleteDocumentUseCase.run`).

- **순환 탐지**: `@on_event` 핸들러가 낸 이벤트가 다른 핸들러를 거쳐 처음 이벤트로 돌아오면 순환으로 보고합니다. 텍스트 출력의 `== cycles ==`에 순환마다 어느 핸들러가 어느 `파일:줄`에서 다음 이벤트를 내는지 나오고, JSON의 `cycles`에도 들어갑니다. `--strict`는 순환이 있으면 exit 1로 끝납니다.

점검 결과로 "받는 핸들러가 없는 이벤트", "`@on_fault`가 없는 이벤트"도 함께 보고합니다. `@on_fault`는 아직 구현되지 않았고, 분석기는 그 이름의 데코레이터를 읽기만 합니다.
