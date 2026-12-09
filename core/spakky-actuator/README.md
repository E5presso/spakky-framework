# Spakky Actuator

> [Spakky Framework](https://github.com/E5presso/spakky-framework)를 위한 transport 중립 actuator 계약입니다.
> Health, readiness, liveness, info 상태를 HTTP나 CLI adapter와 분리된 모델로 집계합니다.

## 설치

```bash
pip install spakky-actuator
```

## 주요 기능

- **Health/readiness/liveness 결과**: HTTP, CLI 등 adapter가 공유하는 result 계약
- **Probe 확장 지점**: Spakky DI로 등록되는 동기/비동기 health probe
- **Info contributor**: 동기/비동기 info contributor의 결정적 병합
- **Startup diagnostics contributor**: `SpakkyApplication` startup report를 actuator info로 노출
- **Pod 조회 서비스**: `ActuatorPodsService`가 컨테이너의 Pod마다 만들어졌는지, 만드는 데 걸린 시간, 주입된 Pod를 `ActuatorPodsResult`로 돌려줌 (개발 도구용)
- **예외 처리**: Probe 예외를 구조화된 에러 상세가 포함된 비정상 component result로 변환
- **Transport 중립 core**: FastAPI, Typer, plugin adapter 의존성 없음

## Endpoint Semantics

| Surface | Meaning | Default behavior |
|---------|---------|------------------|
| `health` | operator-facing status check용 aggregate application health | `ActuatorEndpoint.HEALTH`를 `endpoints`에 포함하는 probe 평가 |
| `readiness` | app이 traffic 또는 work를 받을 준비가 되었는지 | readiness probe 평가; 필수 unhealthy probe가 있으면 결과 unhealthy |
| `liveness` | process/framework 생존 여부 | 외부 dependency readiness와 분리; custom liveness probe가 없으면 healthy baseline 반환 |
| `info` | 결정적 application metadata | 등록된 info contributor를 contributor 이름 기준으로 병합 |

기본적으로 health probe는 `liveness`가 아니라 `health`와 `readiness`에 참여합니다.
외부 의존성을 사용할 수 없다는 이유로 실패하면 안 되는 프로세스 내부 check에만 `ActuatorEndpoint.LIVENESS`를 사용하세요.

## 빠른 시작

```python
from spakky.actuator import (
    AbstractHealthProbe,
    ActuatorAggregationService,
    ComponentHealthResult,
)
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.core.pod.annotations.pod import Pod


@Pod()
class DatabaseProbe(AbstractHealthProbe):
    @property
    def name(self) -> str:
        return "database"

    def check(self) -> ComponentHealthResult:
        return ComponentHealthResult.healthy(self.name)


app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins(include={Plugin(name="spakky-actuator")})
    .add(DatabaseProbe)
    .start()
)
service = app.container.get(type_=ActuatorAggregationService)
health = service.evaluate_health()
readiness = service.evaluate_readiness()
```

## Pod 조회 (개발 도구용)

`ActuatorPodsService.evaluate_pods()`는 `ApplicationContext.instantiation_records`를 읽어 등록된 Pod마다
`PodResult`를 만듭니다.

| 필드 | 뜻 |
|------|----|
| `name`, `module`, `qualname` | Pod 이름과 그 Pod를 만드는 클래스·함수의 모듈, qualname |
| `scope` | `PodScopeName` (`singleton`, `prototype`, `context`) |
| `instantiated` | 지금 컨테이너가 이 Pod를 한 번이라도 만들었는지. lazy Pod는 처음 쓰기 전까지 `false` |
| `elapsed_seconds` | 마지막으로 만들 때 생성자와 post-processor에 걸린 초. 의존 Pod를 만드는 시간은 빠짐. 만들지 않았으면 `None` |
| `instantiation_count` | 만든 횟수. prototype Pod는 꺼낼 때마다 늘어남 |
| `dependencies` | 생성자 인자마다 주입된 Pod 이름(`PodDependencyResult`). 주입할 Pod가 없던 optional 인자는 빈 tuple |

기록은 컨테이너를 멈추거나 시작에 실패하면 지워집니다. HTTP로 내보내는 일은 transport adapter가 맡습니다
(`spakky-fastapi`의 `GET {base_path}/pods`, 기본으로 꺼져 있음).

## 설정

`ActuatorConfig`는 `SPAKKY_ACTUATOR_` prefix의 환경변수를 읽습니다.

| 환경변수 | 기본값 | 설명 |
|----------|--------|------|
| `SPAKKY_ACTUATOR_INCLUDE_DETAILS` | `true` | `false`이면 component result의 `details`를 비워서 반환 |

## Extension Points

Component health를 제공하려면 `AbstractHealthProbe` 또는 `AbstractAsyncHealthProbe` Pod를 등록하세요.
`info`에 metadata를 제공하려면 `IInfoContributor` 또는 `IAsyncInfoContributor` Pod를 등록하세요.
Actuator 플러그인은 `ActuatorExtensionPostProcessor`를 추가하여 DI가 관리하는 extension Pod를 발견하고 `ActuatorExtensionRegistry`에 저장합니다.

```python
from spakky.actuator import (
    AbstractHealthProbe,
    IInfoContributor,
    ActuatorEndpoint,
    ComponentHealthResult,
)
from spakky.core.pod.annotations.pod import Pod


@Pod()
class ProcessProbe(AbstractHealthProbe):
    @property
    def name(self) -> str:
        return "process"

    @property
    def endpoints(self) -> tuple[ActuatorEndpoint, ...]:
        return (ActuatorEndpoint.LIVENESS,)

    def check(self) -> ComponentHealthResult:
        return ComponentHealthResult.healthy(self.name)


@Pod()
class BuildInfo(IInfoContributor):
    @property
    def name(self) -> str:
        return "build"

    def contribute_info(self) -> dict[str, object]:
        return {"version": "1.0.0"}
```

Backend plugin은 자신이 소유한 외부 의존 상태를 first-party probe/contributor로 등록합니다. 예를 들어 `spakky-redis`는 Redis 연결 상태와 cache metrics를 actuator health/info에 연결합니다. 애플리케이션은 transport adapter를 바꾸지 않고 같은 계약으로 자체 check를 추가할 수 있습니다.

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
