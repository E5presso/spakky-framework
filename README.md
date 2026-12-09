<p align="center">
  <img src="./assets/symbol.svg" width="80rem" alt="Spakky Logo">
</p>
<h1 align="center">Spakky Framework</h1>
<p align="center"><i>DI와 AOP의 힘으로 확장 가능한 Python 애플리케이션을 만듭니다</i></p>

<p align="center">
  <a href="https://pypi.org/project/spakky/">
    <img src="https://img.shields.io/pypi/v/spakky.svg" alt="PyPI Version">
  </a>
  <a href="#">
    <img src="https://img.shields.io/badge/python-3.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-blue" alt="Python Versions">
  </a>
  <a href="https://opensource.org/licenses/MIT">
    <img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License">
  </a>
</p>

<h3 align="center">⚡️ 기반 도구</h3>
<p align="center">
  <a href="https://github.com/astral-sh/uv">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json" alt="uv">
  </a>
  <a href="https://github.com/astral-sh/ruff">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json" alt="Ruff">
  </a>
  <a href="https://github.com/facebook/pyrefly">
    <img src="https://img.shields.io/endpoint?url=https://pyrefly.org/badge.json" alt="Pyrefly">
  </a>
</p>

<h3 align="center">✅ CI 상태</h3>
<p align="center">
  <a href="https://github.com/E5presso/spakky-framework/actions/workflows/ci.yml">
    <img src="https://github.com/E5presso/spakky-framework/actions/workflows/ci.yml/badge.svg" alt="CI Status">
  </a>
  <a href="https://codecov.io/gh/E5presso/spakky-framework">
    <img src="https://codecov.io/gh/E5presso/spakky-framework/branch/develop/graph/badge.svg" alt="Codecov">
  </a>
</p>
</p>

<p align="center">
  <strong>문서</strong>: <a href="https://framework.spakky.com">https://framework.spakky.com</a>
</p>

---

**Spakky**는 확장 가능하고 모듈화된 애플리케이션을 쉽게 만들 수 있도록 설계된 현대적인 Spring-inspired Python 의존성 주입 프레임워크입니다. Inversion of Control(IoC)과 Aspect-Oriented Programming(AOP)을 Python 생태계에 맞게 제공하며 **FastAPI**, **RabbitMQ**, **Typer**, **Agentic workflow**를 일급으로 지원합니다.

## ✨ 주요 기능

- **의존성 주입(DI)**: `@Pod` 데코레이터를 사용하는 강력한 IoC 컨테이너이며 Singleton, Prototype, Context 스코프를 지원합니다.
- **관점 지향 프로그래밍(AOP)**: `@Aspect`, `@Before`, `@After`, `@Around`를 기본 제공하여 로깅과 트랜잭션 같은 횡단 관심사를 처리합니다.
- **모듈형 플러그인 시스템**: 주요 라이브러리를 플러그인으로 쉽게 확장할 수 있는 아키텍처.
- **Agentic workflow**: `@Agent`, `AgentRunner`, `AgentEvent`, `AgentYield`, `IAgentModel`, `@agent_tool`로 Claude Code-like workflow를 UseCase처럼 구성하고, AG-UI/A2A stream adapter와 MCP tool adapter로 노출합니다.
- **타입 안전성**: 현대적인 Python 타입 힌트를 기준으로 설계되었습니다.
- **비동기 우선**: `asyncio`와 비동기 의존성 주입을 네이티브로 지원합니다.

## 📦 생태계

Spakky는 코어 프레임워크와 공식 플러그인을 함께 담은 모노레포입니다.

### 코어 패키지

| 패키지 | 설명 |
|---------|--------------|
| **`spakky`** | 코어 프레임워크(DI Container, AOP, Application Context) |
| **`spakky-domain`** | DDD 빌딩 블록(Entity, AggregateRoot, ValueObject, DomainEvent, CQRS) |
| **`spakky-auth`** | Provider-neutral 인증/인가 semantic model, ABC port, AOP enforcement, capability startup validation |
| **`spakky-data`** | 데이터 접근 추상화(Repository, Transaction, External Proxy) |
| **`spakky-event`** | 이벤트 계약·발행·handler 제공자 검증(IEventPublisher, IEventBus, IEventTransport, @EventHandler) |
| **`spakky-task`** | 태스크 큐 추상화(@TaskHandler, @task, @schedule, Crontab) |
| **`spakky-agent`** | Agentic workflow core 계약(AgentExecutionSpec, AgentRunner, AgentEvent/Yield, State/Signal/Evidence, IAgentModel, delegation) |
| **`spakky-actuator`** | 전송 계층 중립 health, readiness, liveness, info 계약 |
| **`spakky-cache`** | 백엔드 중립 애플리케이션 데이터 캐시 계약과 AOP 어노테이션 |
| **`spakky-tracing`** | 분산 트레이싱 추상화(TraceContext, ITracePropagator, W3C Propagator) |
| **`spakky-outbox`** | 신뢰할 수 있는 이벤트 전달을 위한 Transactional Outbox 패턴 |
| **`spakky-saga`** | 코리오그래피 사가(구독자가 포기한 이벤트의 `Fault` 발행, `@on_fault` 핸들러, 원인 사슬) |

### 플러그인

| 패키지 | 설명 |
|---------|--------------|
| **`spakky-fastapi`** | REST API 구성을 위한 [FastAPI](https://fastapi.tiangolo.com/) 통합 |
| **`spakky-grpc`** | RPC 서비스 구성을 위한 [gRPC](https://grpc.io/) 통합 |
| **`spakky-mediator`** | 선택적인 인프로세스 domain event consumer·dispatcher |
| **`spakky-kafka`** | [Apache Kafka](https://kafka.apache.org/) 기반 이벤트 주도 아키텍처 지원 |
| **`spakky-rabbitmq`** | [RabbitMQ](https://www.rabbitmq.com/) 기반 이벤트 주도 아키텍처 지원 |
| **`spakky-redis`** | 공유 애플리케이션 데이터 캐시를 위한 Redis 백엔드 |
| **`spakky-cryptography`** | 암복호화, 해시/HMAC, 스냅샷 서명, 패스워드 해싱 제공자 |
| **`spakky-policy`** | YAML/TOML/JSON 정책 문서와 RBAC/PBAC/ABAC AuthZ 평가기 |
| **`spakky-oidc`** | OIDC/OAuth bearer credential 검증 및 AuthContext 매핑 제공자 |
| **`spakky-oauth`** | 외부 API 호출용 OAuth 2.0 client (authorization code + PKCE, token 갱신·폐기) |
| **`spakky-openfga`** | OpenFGA 기반 관계 검사 AuthZ 제공자 |
| **`spakky-sqlalchemy`** | [SQLAlchemy](https://www.sqlalchemy.org/) ORM 데이터베이스 통합 |
| **`spakky-typer`** | [Typer](https://typer.tiangolo.com/) 기반 CLI 애플리케이션 지원 |
| **`spakky-llm`** | OpenAI-compatible(vLLM dialect 포함), Anthropic, Google API를 공식 SDK로 연결하는 `IAgentModel` adapter |
| **`spakky-agui`** | AG-UI protocol adapter(SSE, HTTP streaming, WebSocket, stdio, deferred-tool HITL) |
| **`spakky-a2a`** | A2A AgentCard/server transport와 remote teammate delegation adapter |
| **`spakky-mcp`** | 외부 MCP server tools를 Agent run에 lazy search/call 도구로 연결하는 adapter |
| **`spakky-celery`** | AOP를 통한 [Celery](https://docs.celeryq.dev/) 태스크 디스패치와 스케줄 등록 |
| **`spakky-logging`** | `@logged` AOP aspect를 포함한 구조화 로깅 시스템 |
| **`spakky-opentelemetry`** | 분산 트레이싱을 위한 OpenTelemetry SDK 브릿지 |

## 🚀 빠른 시작

### 새 프로젝트 만들기

`spakky` CLI(`spakky-cli` 0.4.0부터)가 동작하는 예제와 테스트가 든 프로젝트를 만듭니다. [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
uvx --from spakky-cli spakky init shop --template web
cd shop
uv run spakky test
uv run spakky run --watch
```

템플릿은 `web`(FastAPI), `cli`(Typer), `worker`(Celery), `event`(도메인 이벤트를 발행하고 받는 FastAPI 앱), `minimal`입니다. 그 뒤로는 프로젝트 안에서 `uv run spakky run --watch`로 띄우고, `uv run spakky test`와 `uv run spakky check`로 검사하고, `uv run spakky add sqlalchemy`로 플러그인을 넣고, `uv run spakky generate aggregate Order`로 클래스와 테스트를 만듭니다. 명령 전체는 [개발 도구 가이드](docs/guides/developer-tools.md)에 있습니다.

### 설치

코어 프레임워크를 설치합니다.

```bash
pip install spakky
```

앱의 형태가 정해졌다면 extra를 고르면 됩니다.

```bash
pip install "spakky[recommended]"              # FastAPI + SQLAlchemy + 운영 기본기
pip install "spakky[events-rabbitmq]"          # RabbitMQ 이벤트 서비스
pip install "spakky[mediator]"                 # 인프로세스 Domain Event 처리
pip install "spakky[database-postgres]"        # SQLAlchemy + PostgreSQL driver
```

9.0.0부터 로컬 Domain Event 처리는 `spakky-mediator` 플러그인이 제공합니다. `spakky[event]`와 브로커용 extra는 mediator를 포함하지 않으므로, 로컬 handler가 있으면 설치하고 플러그인 선택에 추가하세요. 구체 구현 import 변경은 [이벤트 9.0 마이그레이션](docs/guides/events-migration.md)을 참고하세요.

Agentic workflow를 구성할 때는 core contract, model adapter, durable persistence provider를 명시적으로 설치합니다. 운영용 in-memory persistence fallback은 제공하지 않습니다.

```bash
pip install "spakky[agent]"
```

### 기본 사용법

`@Pod`로 서비스를 정의합니다.

```python
from spakky.core.pod.annotations.pod import Pod

@Pod()
class UserRepository:
    def get_user(self, id: int) -> str:
        return "John Doe"

@Pod()
class UserService:
    def __init__(self, repository: UserRepository) -> None:
        self.repository = repository

    def get_user_name(self, id: int) -> str:
        return self.repository.get_user(id)
```

애플리케이션을 부트스트랩합니다.

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

app = (
    SpakkyApplication(ApplicationContext())
    .scan()  # Auto-detects caller's package (works in Docker too!)
    .start()
)

user_service = app.container.get(UserService)
print(user_service.get_user_name(1))
```

> **📘 참고**: `scan()`을 인자 없이 호출하면 호출자의 패키지를 자동 감지해 스캔합니다. 애플리케이션 루트가 `sys.path`에 없을 수 있는 Docker 환경에서도 동작합니다.

## 🛠 개발

### 패키지 게시와 릴리스

실제 PyPI 게시와 전체 릴리스는 `main`에서만 실행합니다. 다른 브랜치는
`dry_run`으로 빌드만 검증할 수 있으며 실제 게시 요청은 workflow가 거부합니다.
새 패키지는 PyPI에 `publish-package.yml` Trusted Publisher를 등록하고
`main`에 병합한 뒤 `Publish Package`로 최초 게시합니다. 이후 생성된 프로젝트에
`release.yml` Trusted Publisher를 등록하고 `Release`로 workspace 버전을 동기화합니다.

이 프로젝트는 의존성 관리와 workspace 처리를 위해 `uv`를 사용합니다.

### 사전 준비

- Python 3.12+
- `uv` 설치

### 설정

```bash
# 저장소 복제
git clone https://github.com/E5presso/spakky-framework.git
cd spakky-framework

# 의존성 동기화(workspace root에서 실행)
uv sync --all-packages --all-extras

# pre-commit hook 설치
uv run pre-commit install -t pre-commit -t commit-msg -t pre-push
```

> **💡 참고:** `--all-packages`는 workspace root에서만 사용하세요. 하위 패키지 내부에서 작업할 때는(예: `cd plugins/spakky-fastapi`) 대신 `uv sync --all-extras`를 사용합니다.

### 하위 프로젝트 독립 열기

각 하위 프로젝트는 VS Code에서 독립적으로 열 수 있습니다. 각 하위 프로젝트의 `.vscode/settings.json`는 루트 가상환경을 가리키므로 Python IntelliSense가 정상 동작합니다.

### PR 코드 리뷰 자동 승인

현재 설치되는 Neurath 0.4.1은 task·workflow·collaboration·memory·maintenance CLI를 제공합니다. 이전 설치의
`/review-pr`, `final-local-review` receipt publisher는 현재 패키지에 없습니다.
따라서 이 명령이 실행되거나 `ai-review` status가 자동 게시된다고 가정하지 않습니다.
publisher가 없는 동안에는 사람의 GitHub review로 PR 승인 요건을 충족합니다.

기존 `.github/workflows/ai-review.yml`은 검증된 publisher가 생성한 `ai-review=success` status를
받는 승인 게이트로 보존합니다. 본인 PR은 GitHub 정책상 직접 approve할 수 없으므로,
이 신호가 신뢰 게이트를 통과하면 GitHub Actions의 `github-actions[bot]`가 formal Approve를 남깁니다.

| 게시 결과 | `ai-review` status | 봇 승인 |
|----------|--------------------|---------|
| 검증된 `AUTO_APPROVE` | `success` | 같은 repo PR head, stale SHA 없음, status creator role `admin`/`maintain`일 때 승인 |
| 검증 실패·blocker·stale evidence | 게시하지 않음 | 승인 없음 |

승인 트리거는 commit status뿐입니다. PR 코멘트의 verdict marker는 사람이 읽는 정보 표면이며, `.github/workflows/ai-review.yml`은 승인 직전에 GitHub API로 head SHA, fork 여부, status creator 권한을 다시 확인합니다. `ai-review`는 develop branch protection의 required status check로 강제하지 않고, 기존 "승인 1개" 요건을 충족하는 자동 승인 신호로만 사용합니다. 이전 publisher의 설계는 [ADR-0014](docs/adr/0014-ai-pr-review-auto-approval-policy.md)에 보존돼 있습니다.

### 테스트 실행

```bash
cd core/spakky
uv run pytest

cd plugins/spakky-fastapi
uv run pytest

# 각 패키지에서 같은 방식으로 실행
```

## 🤝 기여

기여를 환영합니다. 자세한 내용은 [기여 가이드](CONTRIBUTING.md)를 참고하세요.

## 📄 라이선스

이 프로젝트는 MIT License로 배포됩니다.
