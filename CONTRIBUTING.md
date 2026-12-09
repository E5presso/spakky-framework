# Spakky Framework 기여 가이드

> Spakky Framework와 플러그인에 기여하기 위한 안내입니다.
> 각 패키지는 자체 `pyrefly`, `ruff`, `pytest` 설정을 가지므로 package-level tool은 패키지 디렉토리에서 실행합니다.

기여에 시간을 내주셔서 감사합니다.

## 🛠 개발 환경 설정

이 프로젝트는 의존성 관리와 workspace 처리를 위해 [`uv`](https://github.com/astral-sh/uv)를 사용합니다.

### 사전 준비

- Python 3.12 이상
- `uv` 설치

### 설치

1. **저장소 복제**

   ```bash
   git clone https://github.com/E5presso/spakky-framework.git
   cd spakky-framework
   ```

2. **의존성 동기화**

   개발 도구를 포함하여 core framework와 모든 plugin의 의존성을 설치합니다.

   ```bash
   uv sync --all-packages --all-extras
   ```

   > **💡 `uv sync` 옵션 이해하기**
   >
   > | 명령어                               | 사용 위치               | 설명                                                                                                                                    |
   > | ------------------------------------- | ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
   > | `uv sync --all-packages --all-extras` | **루트 디렉토리**        | 모든 workspace package와 optional dependency를 설치합니다. 여러 패키지를 함께 개발할 때 사용합니다.                            |
   > | `uv sync --all-extras`                | **하위 패키지 디렉토리** | 현재 패키지와 해당 optional dependency만 설치합니다. 단일 플러그인에서 작업할 때 사용합니다(예: `cd plugins/spakky-fastapi`). |

   >
   > `--all-packages` flag는 모든 monorepo package를 포함해야 하는 workspace root에서만 필요합니다. 하위 패키지로 `cd`하면 그 패키지가 context가 되므로 `--all-extras`만으로 충분합니다.

### Neurath 로컬 하네스 설치

Neurath를 사용하는 에이전트 개발 환경은 저장소에 고정된 설치 스크립트로 준비합니다. 스크립트는
공개 Neurath 0.4.1 wheel의 SHA-256과 source commit을 검증하고 공식 `distribution prepare/plan/apply`로 설치합니다.
프레임워크의 Python 3.12+ 환경과 고정 하네스 환경은 별개입니다. 같은 artifact와 관리 파일이 일치하면 읽기 검증 후 재사용합니다.
저장소는 별도의 repo-owned agent workflow나 공급자 API를 만들지 않습니다.

```bash
./scripts/setup_neurath.sh
```

Codex·Claude의 실제 명령과 guide는 각각 `.codex/neurath/`·`.claude/neurath/`에 있으며 같은 사용자 단위
`$XDG_DATA_HOME/neurath/core.sqlite3`(기본 `~/.local/share/neurath/core.sqlite3`)와 고정 후보를 사용합니다.
현재 host guide의 실제 명령으로 `maintenance version`, `distribution verify`, `distribution guide`를 읽습니다.
공유 AGENTS/CLAUDE에는 상대 guide 링크만 두며 사용자 정책·외부 MCP·기존 설정을 보존합니다.

원본 modern/runtime DB는 공식 `migration inspect/prepare/read`로 보존·조회하고 실제 writer 관찰 뒤 `migration fence`로 옛 경로를 전환합니다.
미완료 요구와 역사 소유권은 유지하며 현재 신원·권한이나 성공으로 승격하지 않습니다. 기존 공유 core를 재초기화하거나 덮어쓰지 않습니다.
복구는 공식 `migration recover`로 새 목적지에 만들며 이미 기록된 다른 프로젝트 자료도 보존합니다.

설치기는 존재하지 않는 예제 설정을 복사해 native allow-list·모델·신뢰를 자동 변경하지 않습니다.
파일 적용, 실제 CLI 호출, guide 읽기와 호스트 신뢰·dispatch·모델 전달은 별도 확인입니다.
설치 receipt만으로 native 활성화를 주장하지 않으며 앱 재시작·우회·신원 조작을 하지 않습니다.
구형 MCP·`.neurath/run`·`configure`·`doctor`·lease 호출을 현재 사용법으로 다시 시도하지 않습니다.

Host private runtime/guide·builtin SKILL·설정 백업은 Git에 추적하지 않습니다.
`.neurath/project.json`의 프로젝트 문서·검증 binding은 유지합니다. Python harness의 기존 코딩·레이어 검사는 그대로이며,
공급자 무결성 확인에 필요한 부분만 공식 `distribution verify` 결과를 재사용합니다.
Graphify와 native finish-session은 실제 후속 실행 결과로 따로 확인합니다.

### 하위 프로젝트 독립 열기

각 하위 프로젝트는 root virtual environment를 그대로 사용하면서 VS Code에서 독립적으로 열 수 있습니다.

1. **VS Code 설정**: 각 하위 프로젝트의 `.vscode/settings.json`은 `python.defaultInterpreterPath`가 root의 `.venv`를 가리키도록 설정되어 있습니다.

   ```json
   {
   	"python.defaultInterpreterPath": "${workspaceFolder}/../../.venv/bin/python"
   }
   ```

2. **Pre-commit hook**: 모든 hook은 monorepo root와 독립 실행 모두에서 동작하도록 conditional path handling을 사용합니다.

3. **터미널**: 하위 프로젝트를 독립적으로 열었을 때는 올바른 virtual environment를 자동으로 찾는 `uv run`을 사용합니다.

## 🧪 테스트 실행

테스트에는 `pytest`를 사용합니다.

```bash
cd core/spakky
uv run pytest

cd plugins/spakky-fastapi
uv run pytest

# coverage와 함께 실행(package directory에서)
uv run pytest --cov --cov-report=html
```

테스트는 대상 패키지 디렉토리에서 실행합니다. repository root에서 `uv run pytest`를 직접 호출하지 마세요.

## 🎨 코딩 표준

### Pre-commit hook

코드 품질 검사를 강제하기 위해 **pre-commit**을 사용합니다.

- **commit 시점**: lint, formatting, type check(빠름)
- **push 시점**: 변경된 패키지의 unit test만 실행(느리지만 필요)

```bash
# 모든 hook 설치(pre-commit, commit-msg, pre-push)
uv run pre-commit install -t pre-commit -t commit-msg -t pre-push

# pre-commit hook 수동 실행
uv run pre-commit run --all-files

# pre-push hook 수동 실행(pytest 포함)
uv run pre-commit run --all-files --hook-stage pre-push
```

#### Hook workflow

```mermaid
flowchart TD
    commit[git commit]
    commit --> pythonharness[python-harness-rules]
    commit --> precommit[monorepo-pre-commit]
    commit --> commitizen[commitizen message validation]
    precommit --> changed[Each changed sub-project]
    changed --> whitespace[trailing-whitespace]
    changed --> syntax[check-yaml / check-json]
    changed --> ruff[ruff lint and format]
    changed --> pyrefly[pyrefly type check]

    push[git push]
    push --> prepush[monorepo-pre-push-tests]
    prepush --> subproject[Each changed sub-project]
    subproject --> pytest[pre-commit --hook-stage pre-push / pytest]
```

각 하위 프로젝트의 `.pre-commit-config.yaml`은 monorepo root와 standalone 양쪽에서 동작하도록 **conditional path handling**을 사용합니다.

```yaml
# root에서 동작: cd core/spakky 후 실행
# standalone에서 동작: 현재 디렉토리에서 실행
entry: bash -c 'if [ -d "core/spakky" ]; then cd core/spakky; fi && uv run pyrefly check src tests --min-severity warn --no-progress-bar --output-format min-text'
```

pre-commit 설정에는 다음 항목이 포함됩니다.

- **Python harness hook**: `scripts/validate_python_harness.py`가 Python 코드에서 프로젝트 코딩·레이어 규칙이 금지한 정적 패턴을 검증합니다.
- **Monorepo hook**: 변경 파일에 대해 하위 프로젝트별 검사를 실행합니다.
- **Commitizen**: commit message가 Conventional Commits format을 따르는지 검증합니다.

Python harness validator의 provider-ownership 경계는 다음 명령으로 독립 검증할 수 있습니다.

```bash
cd scripts
uv run pytest tests/test_validate_python_harness.py
```

GitHub Actions의 `Repository Contracts` job은 PR의 package 변경 감지 결과와 무관하게 Python harness 규칙과 AI approval trust gate를 항상 실행합니다. 에이전트 lifecycle·receipt·monitor 계약은 설치된 Neurath가 소유합니다.

### Style guide

lint와 formatting에는 **Ruff**를 사용합니다.

```bash
cd core/spakky

# 코드 formatting
uv run ruff format

# 코드 lint
uv run ruff check --fix
```

Ruff와 pyrefly는 변경된 코드를 소유한 패키지 디렉토리에서 실행합니다. root workspace는 의존성 동기화와 orchestration을 위한 곳이며 직접 package check를 실행하는 위치가 아닙니다.

### 타입 힌트

Spakky는 엄격한 타입 프레임워크입니다. 모든 public API와 dependency injection point에는 type hint가 있어야 합니다.

- `typing` module 기능(예: `TypeVar`, `cast`)을 사용합니다. `Protocol` 기반 goose typing은 프로젝트 규칙상 사용하지 않습니다.
- 검증에는 `pyrefly` 또는 호환 type checker를 사용합니다.

#### `Any` 타입 사용

**`Any` 타입 사용은 가능한 피해야 합니다.** 먼저 대안을 사용하세요.

- generic function에는 `Any` 반환 타입 대신 `TypeVar`를 사용합니다.
- 타입이 정말 알 수 없을 때는 upper bound로 `object`를 사용합니다.
- 구조적 typing 계약에는 `Protocol`을 사용하지 않고 명시적 ABC interface를 정의합니다.
- 알려진 복수 타입에는 `Union` 또는 `|`를 사용합니다.

**허용 예외**는 inline comment로 이유를 문서화해야 합니다.

- invariant generic을 가진 외부 라이브러리 interface(예: SQLAlchemy `Column[Any]`, `TypeEngine[Any]`)
- 구조가 실제로 dynamic인 JSON parsing/serialization
- 임의 signature를 보존해야 하는 decorator 구현

```python
# 나쁜 예: 근거 없는 Any 사용
from typing import Any

def get_constraint(constraint_type: type) -> Any | None:
    ...

# 좋은 예: TypeVar 사용
from typing import TypeVar

_T = TypeVar("_T")

def get_constraint(constraint_type: type[_T]) -> _T | None:
    ...

# 좋은 예: 근거가 있는 Any 사용(외부 라이브러리 invariant generic)
def create_column() -> Column[Any]:  # Any: SQLAlchemy Column is invariant
    ...
```

#### `type: ignore` 주석

**`# type: ignore` 주석 사용은 금지됩니다.** 항상 proper한 type-safe solution을 찾고, 피할 수 없을 때만 문서화된 `Any`를 사용합니다.

### 로깅 패턴

Spakky는 logger에 dependency injection을 사용하지 않고 **standard Python logging**을 사용합니다.

```python
from logging import getLogger

logger = getLogger(__name__)

@Pod()
class MyService:
    def do_something(self) -> None:
        logger.info("Doing something")
```

**핵심 원칙**:

- `getLogger(__name__)`으로 module-level `logger`를 선언합니다.
- constructor 또는 제거된 `ILoggerAware`로 logger를 주입하지 않습니다.
- `ApplicationContext`는 더 이상 `logger` parameter를 받지 않습니다.

### 네이밍 컨벤션

- **Package**: `snake_case`(예: `spakky.plugins.fastapi`)
- **Class**: `PascalCase`(예: `UserController`)
- **Function/Method**: `snake_case`(예: `get_user`)
- **Interface**: `I`로 시작해야 합니다(예: `IEventPublisher`, `IContainer`).
- **Abstract class**: `Abstract`로 시작해야 합니다(예: `AbstractEntity`, `AbstractEvent`, `AbstractDomainEvent`, `AbstractIntegrationEvent`).
- **Error class**: `Error`로 끝나야 합니다(예: `CannotDeterminePodTypeError`).
- **Async class**: `Async`로 시작해야 합니다(예: `AsyncTransactionalAspect`, `AsyncRabbitMQEventTransport`).

#### 상속 타입 suffix

구체 class는 **상속한 class/interface 역할을 suffix로 포함**해야 합니다.

| 상속 타입 | suffix | 예시 |
|---------------|--------|--------|
| `IAsyncAspect` | `~Aspect` | `AsyncTransactionalAspect` |
| `AbstractAsyncBackgroundService` | `~BackgroundService` | `AsyncOutboxRelayBackgroundService` |
| `IPostProcessor` | `~PostProcessor` | `RegisterRoutesPostProcessor` |
| `AbstractAsyncTransaction` | `~Transaction` | `AsyncTransaction` |

**예외 — Domain model**: Domain model은 suffix 규칙에서 제외됩니다. ubiquitous language(도메인 용어)를 그대로 사용합니다.

```python
# ✅ Domain model: suffix 없이 도메인 용어 사용
class User(AbstractAggregateRoot[UUID]): ...
class OrderPlaced(AbstractDomainEvent): ...  # past participle
class Money(AbstractValueObject): ...

# ✅ Infrastructure/Framework: suffix 필요
class AsyncTransactionalAspect(IAsyncAspect): ...
class AsyncOutboxRelayBackgroundService(AbstractAsyncBackgroundService): ...
```

#### Domain Event 네이밍

- **DomainEvent**: **과거분사만** 사용합니다. `DomainEvent` suffix를 붙이지 않습니다.
  - `OrderPlaced` ✅ / `OrderPlacedDomainEvent` ❌
  - `UserCreated` ✅ / `UserCreatedEvent` ❌
- **IntegrationEvent**: `IntegrationEvent` suffix를 붙입니다.
  - `OrderConfirmedIntegrationEvent` ✅

#### Generic type narrowing

구체 type parameter를 가진 Generic interface를 상속할 때는 **Generic 이름을 narrowed type 이름으로 교체**합니다.

```python
# ✅ Generic narrowing → type 이름으로 교체
class UserRepository(IAsyncGenericRepository[User, UUID]): ...
class OrderRepository(IGenericRepository[Order, UUID]): ...

# ❌ Generic 이름 유지
class UserGenericRepository(IAsyncGenericRepository[User, UUID]): ...
```

### Magic number

**magic number는 피하세요.** 설명적인 이름과 docstring이 있는 named constant를 사용합니다.

```python
# 나쁜 예: magic number
return String(length=255)

# 좋은 예: 문서화된 named constant
DEFAULT_STRING_LENGTH: int = 255
"""Default length for fallback String column type."""

return String(length=DEFAULT_STRING_LENGTH)
```

**허용 예외**는 constant가 필요 없습니다.

- 명확한 context의 `0`, `1`, `-1`(예: `range(0, n)`, `index + 1`)
- context가 명확한 percentage 계산의 `100` 같은 일반 값

### Error class 가이드라인

모든 framework error는 `AbstractSpakkyFrameworkError`를 상속합니다.

**단순 error**는 추가 context가 필요 없는 경우입니다.

```python
class CannotUseOptionalReturnTypeInPodError(PodAnnotationFailedError):
    """function Pod가 Optional return type을 가질 때 발생합니다."""

    message = "Cannot use optional return type in pod"
```

**구조화 error**는 programmatic access를 위한 context data가 필요한 경우입니다.

구조화된 data를 저장하려면 `__init__`을 override합니다. **`__str__`을 override하지 마세요.** 상세 message는 error가 아니라 log에 둡니다.

```python
class CircularDependencyGraphDetectedError(AbstractSpakkyPodError):
    """circular dependency가 감지되었을 때 발생합니다."""

    message = "Circular dependency graph detected"

    def __init__(self, dependency_chain: list[type]) -> None:
        super().__init__()
        self.dependency_chain = dependency_chain

# 상세 message를 남기는 logging 위치:
except CircularDependencyGraphDetectedError as e:
    logger.error(
        "Circular dependency detected: %s",
        " -> ".join(t.__name__ for t in e.dependency_chain),
    )
```

**가이드라인**:

- **Error는 설명문이 아니라 structured data**입니다. detail은 log가 처리합니다.
- 설명형 error message를 만들기 위해 **f-string을 사용하지 않습니다.**
- **`__str__`을 override하지 않습니다.** class `message` attribute를 사용합니다.
- custom `__init__`에서는 항상 `super().__init__()`을 호출합니다.
- 기본 error 식별을 위해 `message` class attribute를 유지합니다.

**핵심 규칙**:

- 단순 error: `message` class attribute만 사용
- 구조화 error: data용 `__init__`, `__str__` override 금지

### 문서화

docstring은 **Google Python Style Guide**를 따릅니다.

```python
def fetch_user(user_id: int) -> User | None:
    """Fetch a user by ID.

    Args:
        user_id: The unique identifier.

    Returns:
        The User object if found, None otherwise.
    """
```

## 🔌 플러그인 개발

Spakky는 formal plugin architecture를 사용합니다. 새 플러그인을 기여할 때는 다음 절차를 따릅니다.

1.  **패키지 생성**: `uv init`으로 workspace 안에 새 패키지를 생성합니다.

    ```bash
    # workspace root에서
    cd plugins
    uv init --lib spakky-<name>
    cd spakky-<name>

    # 올바른 package structure 생성
    mkdir -p src/spakky/plugins/<name>
    touch src/spakky/plugins/<name>/__init__.py
    touch src/spakky/plugins/<name>/main.py
    ```

2.  **Workspace 등록**: 새 패키지를 root `pyproject.toml`의 `[tool.uv.workspace]` members에 추가합니다.

    ```toml
    [tool.uv.workspace]
    members = [
      # ... 기존 패키지 ...
      "plugins/spakky-<name>",
    ]
    ```

3.  **Entry point**: 플러그인의 `pyproject.toml`에 entry point를 정의합니다.

    ```toml
    [project.entry-points."spakky.plugins"]
    spakky-<name> = "spakky.plugins.<name>.main:initialize"
    ```

4.  **초기화**: `main.py`에 `initialize` 함수를 구현합니다.

    ```python
    from spakky.core.application.application import SpakkyApplication

    def initialize(app: SpakkyApplication) -> None:
        """Pod와 Post-Processor를 여기에서 등록합니다."""
        pass
    ```

5.  **Version synchronization**: 새 패키지를 root `pyproject.toml`의 `[tool.commitizen]` `version_files` 목록에 추가합니다.

    ```toml
    [tool.commitizen]
    version_files = [
      # ... 기존 패키지 ...
      "plugins/spakky-<name>/pyproject.toml:version",
    ]
    ```

6.  **패키지 등록**: 모든 workspace package는 root `pyproject.toml`의 `[tool.uv.workspace]` members에서 자동 감지됩니다. script에 수동 등록할 필요가 없습니다.

## 📦 Commit message

versioning과 changelog 자동화를 위해 **Conventional Commits**를 사용합니다.

형식: `<type>(<scope>): <subject>`

- **type**: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`
- **scope**: `core`, `domain`, `auth`, `data`, `event`, `task`, `agent`, `actuator`, `cache`, `tracing`, `outbox`, `saga`, `fastapi`, `kafka`, `rabbitmq`, `redis`, `cryptography`, `openfga`, `oidc`, `oauth`, `policy`, `sqlalchemy`, `typer`, `celery`, `logging`, `opentelemetry`, `grpc`, `llm`, `agui`, `a2a`, `mcp`, `extensions`(`extensions/` 아래의 `spakky` CLI와 VS Code 확장)

예시:

- `feat(core): add new scope type`
- `fix(fastapi): resolve routing issue`
- `docs: update contributing guide`

## 🏷️ Versioning

모든 패키지에 **통합 단일 버전**을 적용하고 **Semantic Versioning**을 사용합니다.

### 통합 버전 전략

monorepo의 모든 package는 같은 version number를 공유합니다. 어떤 package가 변경되어도 모든 package를 함께 release합니다.

| 구성 요소        | 형식       | 예시                                        |
| ---------------- | ------------ | ---------------------------------------------- |
| **Tag**          | `v{version}` | `v3.3.0`                                       |
| **모든 패키지** | 같은 version | `spakky==3.3.0`, `spakky-fastapi==3.3.0`, etc. |

### Bump type 규칙

| Commit type                    | bump  | version 변경    |
| ------------------------------ | ----- | ----------------- |
| `fix:`                         | Patch | `3.2.0` → `3.2.1` |
| `feat:`                        | Minor | `3.2.0` → `3.3.0` |
| `feat!:` or `BREAKING CHANGE:` | Major | `3.2.0` → `4.0.0` |

### 새 패키지의 첫 릴리스

PyPI trusted publishing은 PyPI 프로젝트와 workflow 파일 단위로 등록됩니다. 새 패키지는 PyPI에 프로젝트가 없으므로 `release.yml`이 바로 게시할 수 없습니다. 새 workspace 패키지를 추가한 PR이 `main`에 반영된 뒤 아래 순서를 따릅니다. 1번과 3번은 PyPI 계정 소유자가 직접 합니다.

1.  **Pending publisher 등록**: [PyPI publishing 설정](https://pypi.org/manage/account/publishing/)에서 pending publisher를 추가합니다.

    | 항목 | 값 |
    | ---- | ---- |
    | PyPI Project Name | 새 패키지 이름(예: `spakky-oauth`) |
    | Owner | `E5presso` |
    | Repository name | `spakky-framework` |
    | Workflow name | `publish-package.yml` |
    | Environment name | 비워 둠 |

2.  **첫 게시**: `main`에서 `Publish Package` workflow(`publish-package.yml`)를 `package=<새 패키지 이름>`으로 실행합니다. 이때 게시되는 version은 bump 전의 현재 workspace version입니다.

    ```bash
    gh workflow run publish-package.yml --ref main -f package=spakky-<name> -f dry_run=false
    ```

3.  **`release.yml` publisher 추가**: 생성된 PyPI 프로젝트의 Publishing 설정에서 같은 Owner·Repository로 Workflow name이 `release.yml`인 publisher를 추가합니다.

4.  **정식 릴리스**: `Release` workflow(`release.yml`)를 실행합니다. 모든 패키지가 다음 통합 version으로 함께 게시됩니다.

    ```bash
    gh workflow run release.yml --ref main -f dry_run=true   # 다음 version 확인
    gh workflow run release.yml --ref main -f dry_run=false
    ```

3번을 건너뛰면 정식 릴리스에서 새 패키지의 게시 job만 실패합니다. 기존 패키지만 바뀐 릴리스에는 이 절차가 필요 없습니다.

### 개발 도구의 릴리스

`extensions/` 아래의 `spakky-cli`(PyPI)와 VS Code 확장(VS Code Marketplace, Open VSX)은 프레임워크 패키지가 아니라 개발을 돕는 도구입니다. 그래서 통합 버전을 따르지 않고, 두 도구가 공유하는 버전을 따로 가지며, `release.yml`이 아니라 `Release Developer Tools` workflow(`release-tools.yml`)로 릴리스합니다.

- **버전**: `extensions/spakky-cli/Cargo.toml`, `extensions/spakky-cli/pyproject.toml`, `extensions/vscode/package.json`의 `version`이 같아야 합니다. 올릴 때는 이 셋과 `Cargo.lock`, `package-lock.json`의 자기 항목, `extensions/vscode/CHANGELOG.md`를 PR에서 함께 고칩니다. commitizen과 `scripts/bump_packages.py`는 이 파일들을 건드리지 않습니다.
- **태그**: `tools-v<버전>`(예: `tools-v0.1.0`)입니다. 프레임워크의 `v<버전>` 태그와 섞이지 않도록 `[tool.commitizen]`의 `ignored_tag_formats`에 넣어 두었습니다.
- **하는 일**: 다섯 플랫폼(Linux x64·arm64, macOS x64·arm64, Windows x64)의 wheel과 sdist를 만들고, wheel에서 꺼낸 실행 파일을 넣어 플랫폼마다 `.vsix`를 만듭니다. 빌드가 모두 끝난 뒤에 PyPI에 올리고, `tools-v<버전>` GitHub Release에 `.vsix`를 붙이고, Marketplace와 Open VSX에 게시합니다.

```bash
gh workflow run release-tools.yml --ref <브랜치> -f dry_run=true   # 빌드만 합니다. 어느 브랜치에서나 됩니다
gh workflow run release-tools.yml --ref main -f dry_run=false      # main에서만 게시합니다
```

- **옛 이름 `spakky-analyzer`**: `spakky-cli`는 0.2.2까지 PyPI의 `spakky-analyzer`였습니다. PyPI는 프로젝트 이름을 바꿀 수 없으므로, `extensions/spakky-analyzer/`에 코드 없이 `spakky-cli`에 의존하기만 하는 0.3.0을 두고 `release-tools.yml`이 `spakky-cli` 다음에 올립니다. 이 패키지의 버전은 올리지 않습니다. 이미 올라간 버전은 워크플로가 건너뜁니다. PyPI의 `spakky-analyzer` 프로젝트에는 `release-tools.yml` publisher가 이미 등록되어 있어야 합니다(0.2.2까지 이 워크플로로 올렸습니다).

같은 버전의 태그가 이미 있으면 게시 실행은 시작하자마자 실패합니다. 아래는 처음 한 번 저장소 소유자가 직접 해야 하는 일입니다.

1.  **PyPI pending publisher**: [PyPI publishing 설정](https://pypi.org/manage/account/publishing/)에 pending publisher를 추가합니다. `release-tools.yml`의 첫 실행이 PyPI 프로젝트를 만들므로 등록은 한 번이면 됩니다. 등록하지 않으면 `Publish spakky-cli to PyPI` job이 실패하고 그 뒤의 확장 게시도 실행되지 않습니다.

    | 항목 | 값 |
    | ---- | ---- |
    | PyPI Project Name | `spakky-cli` |
    | Owner | `E5presso` |
    | Repository name | `spakky-framework` |
    | Workflow name | `release-tools.yml` |
    | Environment name | 비워 둠 |

2.  **VS Code Marketplace publisher**: [Marketplace 관리 페이지](https://marketplace.visualstudio.com/manage)에서 publisher를 만듭니다. publisher ID는 `extensions/vscode/package.json`의 `publisher` 값과 같아야 합니다. 지금 값은 `spakky`이고, 그 ID를 쓸 수 없으면 `package.json`의 `publisher`를 만든 ID로 바꿉니다.

3.  **Marketplace Trusted Publishing**: Marketplace 관리 페이지에서 publisher를 열고 Trusted Publishing → Create에 아래 값을 넣습니다. `release-tools.yml`은 이 정책으로 `vsce publish --oidc`를 실행하므로 token이나 secret이 필요 없습니다. Azure DevOps의 global PAT은 2026-12-01에 폐기됐습니다([VS Code 게시 문서](https://code.visualstudio.com/api/working-with-extensions/publishing-extension)).

    | 항목 | 값 |
    |------|-----|
    | Repository owner | `E5presso` |
    | Repository | `spakky-framework` |
    | Workflow | `release-tools.yml` |
    | Environment | 비워 둠 |

4.  **Open VSX namespace와 token**: [open-vsx.org](https://open-vsx.org/)에 Eclipse 계정으로 로그인해 Publisher Agreement에 서명하고, Settings → Access Tokens에서 token을 만듭니다. namespace를 한 번 만든 뒤 token을 저장소 secret `OVSX_PAT`로 저장합니다.

    ```bash
    npx ovsx create-namespace spakky -p <token>
    ```

`OVSX_PAT`이 없으면 Open VSX 게시 단계만 건너뜁니다. Marketplace에 Trusted Publishing 정책이 없으면 Marketplace 게시 단계가 실패합니다.

`extensions/`를 고친 PR과, `spakky-cli`의 카탈로그 테스트(`extensions/spakky-cli/tests/catalog.rs`)가 읽는 파일을 고친 PR에서는 CI가 `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings`, `cargo test --locked`와 확장의 `npm run compile`, `npm run test:unit`을 실행합니다. 카탈로그 테스트가 읽는 파일은 루트 `pyproject.toml`과 `plugins/*/src/`, `core/*/src/`(`core/spakky` 제외) 아래의 `*.py`와 `spakky-plugin.toml`입니다. 판정은 `scripts/detect_ci_changes.py --extensions`가 합니다. 에디터를 띄우는 `npm test`는 CI에서 실행하지 않으므로 확장을 고쳤으면 로컬에서 실행합니다.

#### 플러그인 목록

`spakky catalog`, `spakky add`가 쓰는 플러그인 정보는 패키지마다 `spakky-plugin.toml`에 적습니다. `spakky.plugins` entry point가 가리키는 모듈 옆에 두는 파일입니다(`plugins/spakky-redis/src/spakky/plugins/redis/spakky-plugin.toml`). 형식은 `.agents/rules/plugin.md`에 있습니다.

- 이 파일을 고쳤거나, 패키지를 더했거나, 설정 클래스(`SettingsConfigDict(env_prefix=...)`가 있는 `BaseSettings` 클래스)의 필드를 고쳤으면 저장소 루트에서 `uv run python scripts/build_plugin_catalog.py`를 실행하고, 바뀐 `extensions/spakky-cli/plugins.json`을 함께 커밋합니다. 이 파일은 손으로 고치지 않습니다.
- CI의 `Repository Contracts` job이 `uv run python scripts/build_plugin_catalog.py --check`로 다시 만든 것과 커밋된 것이 같은지 봅니다.
- 스크립트는 `[[env]]`에 적은 이름이 설정 클래스의 필드가 아니거나, 기본값이 없는 필드가 `[[env]]`에 없거나, `description`에 `en`이나 `ko`가 없으면 실패합니다. 변수가 필수인지는 적지 않고 설정 클래스에서 읽습니다. 필드의 타입이나 기본값이 바뀐 것, 클래스 밖에서 `os.environ`으로 읽는 변수는 보지 않습니다.
- `scripts/create_package.py`는 새 패키지에 이 파일을 `ko = ""`로 만들어 둡니다. 한국어 설명을 적기 전에는 스크립트가 실패합니다.
- 문서 사이트를 배포하는 workflow(`.github/workflows/docs.yml`)가 `scripts/collect_pypi_plugins.py`로 CLI가 내려받는 목록을 만들어 `catalog/v1/plugins.json`에 올립니다. 이 스크립트는 PyPI에서 이름이 `spakky-`로 시작하는 프로젝트의 최신 wheel을 받아 압축 파일로만 읽고(설치하거나 import하지 않습니다), `spakky.plugins` entry point가 있는 것을 `community`로 넣습니다. 워크스페이스에 있는 패키지는 `official`입니다.

## 🚀 Pull Request 절차

1.  repository를 fork하고 `develop`에서 branch를 생성합니다.
2.  테스트해야 하는 코드를 추가했다면 test를 추가합니다.
3.  test suite가 통과하는지 확인합니다. CI system은 변경된 package를 자동 감지하고 해당 package test만 실행합니다.
4.  코드가 lint를 통과하는지 확인합니다.
5.  Pull Request를 생성합니다.

---

즐거운 개발 되세요.
