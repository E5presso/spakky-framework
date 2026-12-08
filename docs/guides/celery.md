# Celery 태스크

> `spakky-celery`로 Spakky task handler를 Celery task로 등록하고 실행하는 흐름을 설명합니다.

`spakky-celery`는 `@task` 데코레이터가 붙은 메서드를 Celery 태스크로 자동 등록합니다.

---

## 동작 원리

1. `@TaskHandler` 클래스의 `@task` 메서드를 Celery에 자동 등록
2. 메서드 호출 시 `CeleryTaskDispatchAspect`가 `celery.send_task()`로 변환
3. Celery worker에서 실행 후 결과 반환

---

## 설정

`CeleryConfig`는 `@Configuration`이므로 환경변수에서 자동 로딩됩니다.
`spakky-celery`는 이 설정으로 기본 `Celery` 앱 Pod를 생성합니다.

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
import spakky.plugins.celery
import apps

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins(include={spakky.plugins.celery.PLUGIN_NAME})
    .scan(apps)
    .start()
)
```

환경변수 예시:

```bash
export SPAKKY_CELERY__BROKER_URL=amqp://guest:guest@localhost:5672//
export SPAKKY_CELERY__APP_NAME=myapp
```

주요 설정은 다음과 같습니다. 값은 `CeleryConfig`에서 읽으며 serializer는 `json`, `pickle`, `yaml`, `msgpack` 중 하나입니다.

| 환경변수 | 의미 | 기본값 |
| --- | --- | --- |
| `SPAKKY_CELERY__APP_NAME` | Celery application name | `spakky-celery` |
| `SPAKKY_CELERY__BROKER_URL` | Celery broker URL | 필수 |
| `SPAKKY_CELERY__RESULT_BACKEND` | result backend URL, 미설정 시 result 저장 안 함 | 미설정 |
| `SPAKKY_CELERY__TASK_SERIALIZER` | task message serializer | `json` |
| `SPAKKY_CELERY__RESULT_SERIALIZER` | task result serializer | `json` |
| `SPAKKY_CELERY__ACCEPT_CONTENT` | deserialize 허용 content 목록 | `["json"]` |
| `SPAKKY_CELERY__TIMEZONE` | schedule timezone, IANA 이름 | `UTC` |
| `SPAKKY_CELERY__ENABLE_UTC` | 내부 datetime UTC 처리 | `true` |

`SPAKKY_CELERY__TIMEZONE`이 IANA timezone 이름이 아니면 설정을 읽을 때 `InvalidTimezoneError`가 발생합니다.

커스텀 `Celery` 인스턴스를 써야 한다면 플러그인을 로드하기 전에 `Celery`를 반환하는 Pod를 먼저 등록하세요. 이미 `Celery` Pod가 있으면 플러그인은 `CeleryConfig`와 기본 `celery_app` Pod를 등록하지 않습니다.

---

## Worker 실행

Celery worker는 `Celery` 인스턴스를 모듈 속성에서 찾습니다. 애플리케이션을 시작한 모듈에서 컨테이너의 `Celery` Pod를 속성으로 꺼내 둡니다.

```python
# apps/main.py
from celery import Celery

celery: Celery = app.container.get(Celery)
```

worker는 `celery -A <모듈>:<속성> worker`로 띄웁니다.

```bash
uv run celery -A apps.main:celery worker
```

`spakky init --template worker`로 만든 프로젝트는 `pyproject.toml`의 `[tool.spakky.run]`에 `kind = "celery"`, `target = "<패키지>.main:celery"`가 적혀 있어서 `spakky run`이 같은 명령을 실행합니다. 프로젝트에 `.env`가 있으면 그 파일의 환경 변수도 넘깁니다.

```bash
uv run spakky run            # uv run --env-file .env celery -A <패키지>.main:celery worker
uv run spakky run --watch    # *.py, pyproject.toml, uv.lock, .env가 바뀌면 worker를 다시 띄웁니다
uv run spakky run -- --loglevel=info --concurrency=2   # `--` 뒤는 celery worker의 인자입니다
```

worker는 `SPAKKY_CELERY__BROKER_URL`의 브로커에 연결합니다. `spakky run`의 옵션은 [개발 도구 가이드](developer-tools.md#실행하기)에 있습니다.

---

## 태스크 정의

```python
from spakky.task.stereotype.task_handler import TaskHandler, task

@TaskHandler()
class EmailTaskHandler:
    _email_service: EmailService

    def __init__(self, email_service: EmailService) -> None:
        self._email_service = email_service

    @task
    def send_welcome_email(self, to: str, name: str) -> None:
        """환영 이메일 발송"""
        self._email_service.send(
            to=to,
            subject=f"환영합니다, {name}!",
            body=f"안녕하세요, {name}님...",
        )

    @task
    def send_report(self, to: str, report_id: str) -> None:
        """리포트 이메일 발송"""
        self._email_service.send(
            to=to,
            subject="리포트",
            body=f"리포트 ID: {report_id}",
        )
```

---

## 태스크 호출

### 일반 호출 → Celery로 디스패치

`@task` 메서드를 호출하면 Aspect가 가로채서 `send_task()`로 디스패치합니다.
반환값은 `spakky-task`의 추상 타입인 `ITaskResult`입니다.

```python
from spakky.task.interfaces.task_result import ITaskResult

handler = app.container.get(type_=EmailTaskHandler)

# @task가 Aspect에 의해 celery.send_task()로 변환됨
result = handler.send_welcome_email(to="user@example.com", name="John")
assert isinstance(result, ITaskResult)
print(result.task_id)  # 디스패치된 태스크 ID
print(result.get())    # 완료까지 블로킹 후 결과 반환
```

### Celery worker 내부에서 호출

Celery worker 내에서 같은 `@task` 메서드를 호출하면 `send_task()` 없이 **직접 실행**됩니다.

```python
# Celery worker 컨텍스트 내부
# → send_task() 호출 없이 실제 메서드 실행
handler.send_welcome_email(to="user@example.com", name="John")
```

---

## 정기 실행 — Celery Beat

`@schedule` 메서드는 Celery task로 등록되고, 같은 task 이름으로 `celery.conf.beat_schedule`에 추가됩니다.

```python
from datetime import time, timedelta

from spakky.task import Crontab, TaskHandler, schedule


@TaskHandler()
class MaintenanceHandler:
    @schedule(interval=timedelta(minutes=30))
    def health_check(self) -> None:
        ...

    @schedule(at=time(3, 0))
    def daily_cleanup(self) -> None:
        ...

    @schedule(crontab=Crontab(day=1, hour=9))
    def monthly_report(self) -> None:
        ...
```

| 데코레이터 | 동작 | Celery API |
|------------|------|------------|
| `@task` | 호출마다 broker로 dispatch | `send_task()` |
| `@schedule` | Celery Beat에 등록 | `beat_schedule` |

| `@schedule` 인자 | Celery schedule |
|------------------|-----------------|
| `interval` | `celery.schedules.schedule(run_every=interval)` |
| `at` | `celery.schedules.crontab(hour=at.hour, minute=at.minute)` |
| `crontab` | `celery.schedules.crontab(month_of_year, day_of_month, day_of_week, hour, minute)` |

---

## 비동기 디스패치

```python
@TaskHandler()
class AsyncEmailHandler:
    @task
    async def send_async_email(self, to: str) -> None:
        """비동기 태스크"""
        await external_api.send(to=to)

# 비동기 호출 → send_task()로 자동 디스패치
result = await handler.send_async_email(to="user@example.com")
assert isinstance(result, ITaskResult)
```

---

## 비동기 결과 조회

`result.get()`은 블로킹 호출이므로 asyncio 이벤트 루프를 차단합니다.
FastAPI 등 asyncio 기반 환경에서는 `await result.get_async()`를 사용하세요.

```python
from spakky.task.interfaces.task_result import ITaskResult

handler = app.container.get(type_=EmailTaskHandler)

result = handler.send_welcome_email(to="user@example.com", name="John")
assert isinstance(result, ITaskResult)
print(result.task_id)              # 디스패치된 태스크 ID

# asyncio 환경: 이벤트 루프를 차단하지 않고 결과 조회
value = await result.get_async()   # run_in_executor로 블로킹 get()을 비동기 래핑

# 동기 환경: 블로킹 방식으로 결과 조회 (이벤트 루프 없는 경우)
value = result.get()
```

---

## 분산 트레이싱

`spakky-tracing`은 `spakky-celery`의 필수 의존성입니다. 컨테이너에 `ITracePropagator`가 등록되어 있으면 태스크 디스패치 시 `TraceContext`가 자동으로 전파됩니다.

- **디스패치 측**: `@task` 호출 시 현재 `TraceContext`를 Celery 메시지 헤더에 주입합니다
- **워커 측**: 수신 태스크에서 `TraceContext`를 추출하여 자식 스팬을 생성합니다
- 헤더가 없으면 새로운 루트 트레이스를 시작합니다
- `ITracePropagator`가 컨테이너에 없으면 트레이싱은 비활성 상태로, 별도 에러 없이 동작합니다

별도 설정이나 코드 변경 없이, 플러그인 로드만으로 동작합니다.

---

## 보호된 태스크와 AuthContextSnapshot

`spakky-auth` snapshot propagation을 활성화하면 Celery dispatch 경계는 현재 `AuthContext`를 signed snapshot으로 전파합니다.

```python
from spakky.auth import require_scope
from spakky.task import TaskHandler, task


@TaskHandler()
class ReportTasks:
    @task
    @require_scope("reports:generate")
    def generate(self, report_id: str) -> None:
        ...
```

- `SPAKKY_AUTH_SNAPSHOT_PROPAGATION_ENABLED=true`로 활성화합니다.
- dispatch aspect는 Celery task header `spakky.auth.context_snapshot`에 signed `AuthContextSnapshot` envelope를 저장합니다.
- worker endpoint는 `clear_context()` 후 Celery task context key를 설정하고, 보호된 task 실행 전에 snapshot을 검증해 `AuthContext`를 seed합니다.
- snapshot missing / invalid / expired는 `CHALLENGE` task failure, requirement `DENY`는 task failure, verifier/provider unavailable `ERROR`는 Celery retryable task error로 처리됩니다.
- worker에는 inbound 요청이 없으므로 `AuthDynamicRef.tenant(...)`로 선언한 tenant는 해석할 수 없고, checker를 부르지 않고 `DENY / DYNAMIC_REF_UNRESOLVED`로 실패합니다.
- snapshot propagation이 켜져 있고 현재 `AuthContext`가 있는데 `IAuthContextSnapshotSigner`가 등록되지 않았으면 dispatch 시점에 `AuthSnapshotPropagationSignerUnavailableError`가 발생합니다.
- raw bearer token은 task header로 전파하지 않습니다.

---

## 자동 등록 확인

`CeleryPostProcessor`가 `@TaskHandler`를 감지하면 자동으로 Celery에 등록합니다.
태스크 이름은 `{모듈}.{클래스}.{메서드}` 형식의 정규화된 이름(FQCN)입니다.

```python
celery_app: Celery = app.container.get(type_=Celery)

# 등록된 태스크 확인 (모듈 경로 포함)
# 예: apps.handlers 모듈에 정의된 경우
assert "apps.handlers.EmailTaskHandler.send_welcome_email" in celery_app.tasks
assert "apps.handlers.EmailTaskHandler.send_report" in celery_app.tasks
```
