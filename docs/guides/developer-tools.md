# 개발 도구 (spakky CLI와 VS Code 확장)

> `spakky` CLI로 프로젝트와 코드를 만들고 실행하는 방법, 그리고 CLI와 VS Code 확장으로 Pod 주입 관계와 이벤트 흐름을 코드를 실행하지 않고 확인하는 방법을 설명합니다.

`spakky` CLI가 하는 일은 세 갈래입니다. 프로젝트를 만들고 플러그인과 클래스를 더하는 명령(`init`, `add`, `remove`, `generate`)은 [프로젝트 만들기](#프로젝트-만들기)부터, 애플리케이션과 테스트를 실행하고 이미지를 만드는 명령(`run`, `test`, `image`)은 [실행하기](#실행하기)부터 읽습니다. 분석은 프로젝트의 `*.py`를 import하지 않고 읽어서 두 가지를 찾습니다.

- 생성자 인자마다 컨테이너가 주입할 Pod, 그리고 고를 수 없는 주입과 Pod 순환 의존
- 유스케이스와 `@on_event` 핸들러가 발행하는 이벤트, 그 이벤트를 받는 핸들러, 이벤트 순환

VS Code 확장은 이 분석기를 language server로 띄워 결과를 에디터에 보여줍니다. CI나 스크립트에서는 같은 실행 파일의 `pods`, `events` 명령으로 JSON을 받습니다.

## 설치

분석기는 PyPI의 `spakky-cli`입니다. wheel에는 Rust로 빌드한 실행 파일만 들어 있어서 Rust가 없어도 설치됩니다(Linux x86_64·aarch64, macOS x86_64·arm64, Windows x64).

```bash
uv add --dev spakky-cli
```

VS Code에서는 확장 **Spakky**를 설치합니다. 확장에도 실행 파일이 들어 있지만, 워크스페이스의 `.venv`에 `spakky`가 있으면 그것을 먼저 씁니다. 그래서 프로젝트에 설치해 두면 팀이 같은 버전의 분석기를 씁니다. 실행 파일을 찾는 순서는 다음과 같습니다.

1. 환경 변수 `SPAKKY_LANGUAGE_SERVER`
2. 설정 `spakky.languageServer.command`
3. 워크스페이스 폴더의 `.venv/bin/spakky` (Windows는 `.venv\Scripts\spakky.exe`)
4. 확장에 들어 있는 실행 파일
5. `PATH`

## 프로젝트 만들기

프로젝트가 아직 없으니 `uvx`로 실행합니다. `spakky init`, `add`, `remove`, `generate`, `run`, `test`, `check`, `routes`, `info`, `image`는 `spakky-cli` 0.4.0부터 있습니다.

```bash
uvx --from spakky-cli spakky init library --template web --plugin sqlalchemy
cd library
uv run spakky run --watch
```

`library/`에 `pyproject.toml`, `README.md`, `.gitignore`, `.python-version`, `.env.example`, `src/library/`, `tests/`가 생기고, `uv add`가 의존성을 설치합니다. `spakky-cli`가 개발 의존성에 `spakky-cli>=0.4.0`처럼 `init`을 실행한 버전 이상으로 들어가므로 그 뒤로는 `uv run spakky ...`로 실행합니다. 만든 프로젝트는 `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyrefly check`, `uv run pytest`를 그대로 통과합니다.

| 템플릿 | 들어가는 플러그인 | 진입점 | `uv run spakky run`이 실행하는 명령 |
|--------|-------------------|--------|------|
| `web` | `fastapi` | `src/<패키지>/main.py`의 `api` | `uv run uvicorn <패키지>.main:api` |
| `cli` | `typer` | `main()` | `uv run python -m <패키지>.main` |
| `worker` | `celery` | `src/<패키지>/main.py`의 `celery` | `uv run celery -A <패키지>.main:celery worker` |
| `event` | `mediator`, `fastapi` | `src/<패키지>/main.py`의 `api` | `uv run uvicorn <패키지>.main:api` |
| `minimal` | 없음 | `main()` | `uv run python -m <패키지>.main` |

`event`는 Aggregate `Order`가 적어 둔 도메인 이벤트 `OrderPlaced`를 `@UseCase`가 발행하고 `@EventHandler`가 같은 프로세스에서 받는 예제로 시작합니다. 브로커 없이 뜹니다.

- 이름이나 `--template`을 빼면 터미널에서는 물어봅니다. CI처럼 터미널이 아닌 곳에서는 묻지 않고 빠진 값을 알려 주며 종료 코드 2로 끝납니다.
- `--no-sync`를 주면 `uv`를 실행하지 않고 파일만 씁니다. 이때 의존성은 버전 없이 적힙니다(`spakky-cli`만 하한이 붙습니다).
- `--docker`를 주면 `Dockerfile`과 `.dockerignore`도 씁니다. [컨테이너 이미지](#컨테이너-이미지)의 `spakky image`가 만드는 것과 같은 파일입니다.
- 프로젝트 폴더가 비어 있지 않으면 멈춥니다. `--force`를 주면 진행하지만, 쓰려는 파일이 이미 있으면 덮어쓰지 않고 오류로 끝납니다.
- 플러그인의 설정 클래스는 `.env` 파일을 읽지 않고 환경 변수만 읽습니다. `.env.example`을 `.env`로 복사해 두면 `spakky run`이 `uv run --env-file .env`로 넘깁니다. `.env.example`의 값은 그대로 복사하면 시작하도록 적혀 있습니다.

`pyproject.toml`의 `[tool.spakky] package`는 애플리케이션이 든 `src/` 아래의 패키지 이름이고, `spakky generate`가 파일을 쓸 곳을 여기서 읽습니다. `[tool.spakky.run]`의 `kind`(`asgi`, `celery`, `module`)와 `target`(`library.main:api`)은 애플리케이션을 띄우는 방식을 적어 둔 것이고, `spakky run`과 `spakky image`가 읽습니다.

### 플러그인 넣고 빼기

```bash
uv run spakky catalog
uv run spakky add grpc logging
uv run spakky remove logging
```

`add`는 `uv add`로 플러그인과 그 플러그인이 기대는 코어 패키지를 넣고, 플러그인이 읽는 환경 변수를 `.env.example`에 적습니다. 예를 들어 `sqlalchemy`를 넣으면 `spakky-sqlalchemy`, `spakky-domain`, `spakky-data`와 SQLite 드라이버 `aiosqlite`가 들어가고, `.env.example`에는 프로젝트 폴더의 SQLite 파일에 연결하는 문자열이 적힙니다. 그래서 데이터베이스 서버 없이 바로 시작합니다. PostgreSQL로 바꾸는 방법은 `.env.example`의 그 구간 주석에 있습니다. `remove`는 준 플러그인의 패키지, 그 플러그인에 딸려 들어간 패키지(`aiosqlite`), `.env.example`의 그 구간을 지웁니다. 함께 들어간 코어 패키지와, 그 플러그인을 import하는 소스는 그대로 둡니다. `redis`, `rabbitmq`, `kafka`는 시작할 때 서버에 연결하므로 서버가 떠 있어야 애플리케이션이 시작합니다(`spakky catalog`에 `needs a running redis`처럼 나옵니다). 모르는 이름을 주면 가까운 이름을 알려 줍니다.

플러그인 목록은 `https://framework.spakky.com/catalog/v1/plugins.json`에서 내려받아 하루 동안 씁니다. 이 저장소의 패키지와, PyPI에 올라온 다른 Spakky 플러그인(이름이 `spakky-`로 시작하고 `spakky.plugins` entry point가 있는 것)이 들어 있습니다. 내려받지 못하면 CLI에 든 목록을 씁니다. `--offline`이나 `SPAKKY_OFFLINE=1`을 주면 내려받지 않습니다. 저장소 밖에서 만든 플러그인은 `spakky catalog`에 `Community plugins` 아래에 나오고, `add`가 Spakky 프로젝트가 검증하지 않은 플러그인이라고 알립니다. `uv add`로 이미 설치한 플러그인은 목록에 없어도 `spakky catalog --project .`에 나옵니다.

### 클래스 만들기

```bash
uv run spakky generate aggregate Book
uv run spakky g repository Book
uv run spakky g usecase LendBook
uv run spakky g controller Loan --dry-run
```

| 종류 | 쓰는 곳(`src/<패키지>/` 아래) |
|------|------------------------------|
| `entity`, `aggregate`, `value-object` | `domain/models/` |
| `domain-event`, `integration-event` | `domain/events/` |
| `usecase` | `application/usecases/` |
| `command`, `query` | `application/commands/`, `application/queries/` |
| `event-handler`, `task-handler` | `application/handlers/` |
| `pod` | `application/services/` |
| `repository` | `infrastructure/repositories/` |
| `configuration` | `infrastructure/config/` |
| `controller`, `grpc-controller`, `cli-controller` | `interfaces/http/`, `interfaces/grpc/`, `interfaces/cli/` |
| `aspect` | `aspects/` |
| `plugin` | `./spakky-<이름>/`(플러그인 패키지 뼈대) |

- 클래스 파일과 `tests/` 아래 같은 경로의 테스트 파일을 함께 만듭니다. `--no-test`면 테스트를 만들지 않고, `--path <폴더>`로 쓸 곳을 바꿉니다.
- 만들 파일이 이미 있으면 아무것도 쓰지 않고 오류로 끝납니다.
- 그 종류에 필요한 플러그인이 프로젝트에 없으면 넣는 명령을 알려 주며 끝납니다. `controller`는 `spakky add fastapi`를 알려 줍니다.
- `repository Book`은 프로젝트에 클래스 `Book`이, `event-handler BookLent`는 클래스 `BookLent`가 있어야 합니다.

옵션 전체와 `--json` 출력의 모양은 [`spakky-cli`의 README](https://github.com/E5presso/spakky-framework/tree/main/extensions/spakky-cli)에 있습니다.

## 예제

아래는 분석 설명에 쓰는 지어낸 도서 대출 서비스입니다.

```python
from abc import ABC

from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase
from spakky.domain.models.event import AbstractIntegrationEvent
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event


class BookLent(AbstractIntegrationEvent): ...


class ReminderScheduled(AbstractIntegrationEvent): ...


class ILoanStore(ABC): ...


@Pod()
class SqlLoanStore(ILoanStore): ...


@UseCase()
class LendBookUseCase:
    def __init__(self, loans: ILoanStore, bus: IAsyncEventBus) -> None:
        self._loans = loans
        self._bus = bus

    async def run(self) -> None:
        await self._bus.send(BookLent())


@EventHandler()
class ReminderHandler:
    def __init__(self, bus: IAsyncEventBus) -> None:
        self._bus = bus

    @on_event(BookLent)
    async def schedule(self, event: BookLent) -> None:
        await self._bus.send(ReminderScheduled())
```

## 에디터에서 보이는 것

| 보는 곳 | 보이는 것 |
|---------|-----------|
| `loans: ILoanStore` 뒤의 인레이 힌트 | `← SqlLoanStore`. `Ctrl`/`Cmd`-클릭하면 `SqlLoanStore` 선언으로 갑니다. |
| `loans` 인자 hover | 주입될 Pod, 그 Pod를 고른 이유, 선언 위치 링크 |
| 라우트 데코레이터(`@get("/{name}")`) hover | 메서드, 경로, 핸들러(`GET /greetings/{name}: route handled by GreetingController.greet`) |
| Dashboard에서 시작한 앱이 실행 중일 때의 hover | **Running application** 부분: Pod가 만들어졌는지와 걸린 시간, 실제로 주입된 Pod, 라우트의 실제 경로와 요청 수·5xx 수·평균·최대 응답 시간 |
| `SqlLoanStore` 위의 CodeLens | `pod: injected into 1 place` |
| `await self._bus.send(BookLent())` 위의 CodeLens | `BookLent: received by 1 handler` |
| `schedule` 위의 CodeLens | `BookLent: emitted at 1 place`, `if this fails: 0 handlers undo earlier steps`, `Show event flow` |
| Problems 패널 | 고를 수 없는 주입, 제공하는 Pod가 없는 인자, Pod 순환, 이벤트 순환. 순환의 다른 구성원과 후보 Pod가 관련 정보로 붙습니다. |
| 활동 표시줄 **Spakky** → **Pods** | 서비스, 그 아래 종류(Use Cases, Repositories 등), 그 아래 이름순 Pod. 펼치면 **Dependencies**와 **Injected into** |
| 명령 `Spakky: Find Pod...` | Pod를 이름, 종류, 서비스로 찾아 선언을 엽니다. |
| 상태 표시줄 왼쪽 | Pod 수와 Spakky 오류·경고 수(`3 pods ⚠ 1`). 누르면 Pods 뷰가 열립니다. |
| 명령 `Spakky: Get Started` | 아홉 단계의 시작하기 화면(프로젝트 만들기부터 주입 문제 고치기까지) |
| 명령 `Spakky: Show Event Flow Here` | 커서가 있는 핸들러의 앞 단계, 뒤 단계, 실패하면 실행되는 `@on_fault` 핸들러를 보여주는 **Event Flow** 패널 |

**Go to Implementations**와 **Find All References**는 인자에서 Pod로, 발행 줄에서 받는 핸들러로, 그 반대로 이동합니다. 제공하는 Pod가 둘 이상이라 고를 수 없는 주입에는 후보 하나에 `@Primary()`를 붙이는 Quick Fix가 있습니다.

에디터 표시에 관한 것은 다음과 같습니다.

- 인레이 힌트는 VS Code 설정 `editor.inlayHints.enabled`가, CodeLens는 `editor.codeLens`가 켜져 있어야 보입니다. `editor.codeLens`가 꺼져 있으면 확장이 한 번 알립니다.
- 설정 `spakky.injections.display`는 주입될 Pod를 적는 곳을 정합니다: `inlayHint`(기본, 인자 뒤), `codeLens`(인자 윗줄에 `loans ← SqlLoanStore`), `both`, `off`.
- 서비스는 그 파일에서 위로 올라가며 처음 만나는 `pyproject.toml`이 있는 폴더입니다(예: `apps/lending`). 워크스페이스 루트의 `pyproject.toml`은 세지 않습니다. 그런 폴더가 없으면 워크스페이스 바로 아래 폴더이고, 루트에 있는 파일은 `(shared)`입니다.
- Pods 뷰는 테스트와 예제의 Pod를 숨깁니다. 뷰 제목의 플라스크 버튼으로 켭니다.
- VS Code의 표시 언어가 한국어면 CodeLens, 인레이 힌트, hover, 진단, Spakky 사이드바의 뷰, New Spakky Project 화면, Event Flow 패널, 명령 이름이 한국어로 나옵니다(`pod: 1곳에 주입`, `BookLent: 핸들러 1개가 받음`). 템플릿, 플러그인, `generate` 종류의 설명과 플러그인 분류의 이름도 한국어로 나옵니다. 그 밖의 표시 언어에서는 영어입니다. 이 문서의 표는 영어 문구로 적었습니다.

분석은 에디터가 연결될 때와 파일을 저장할 때 워크스페이스 전체를 다시 합니다. 파싱되지 않는 파일이 있으면 직전 결과를 유지합니다.

### 실패하면 되돌리는 순서

**Event Flow** 패널의 **If this fails**와 CodeLens `if this fails: ...`는 `@on_fault(<이벤트>)` 핸들러를 따라갑니다. 핸들러가 이벤트 `E`를 처리하지 못하면 `E.fault`를 받는 `@on_fault(E)` 핸들러가 먼저 나오고, 그다음에 `E`를 일으킨 이벤트의 `@on_fault` 핸들러가 나옵니다. `@on_fault` 핸들러가 없는 이벤트를 만나면 순서는 거기서 끝나고, 그 이벤트의 발행 줄에 "No @on_fault handler undoes ..." 정보 진단이 붙습니다.

## 실행하기

```bash
uv run spakky run                       # [tool.spakky.run]대로 띄웁니다
uv run spakky run --watch --port 8080   # 소스가 바뀌면 다시 띄웁니다
uv run spakky run -- loans list         # `--` 뒤는 애플리케이션의 인자입니다
uv run spakky test -- -k lend -x        # uv run pytest -k lend -x
```

- `spakky run`은 `[tool.spakky.run]`의 `kind`가 `asgi`면 `uv run uvicorn <target>`, `celery`면 `uv run celery -A <target> worker`, `module`이면 `uv run python -m <target>`을 실행합니다. 프로젝트에 `.env`가 있으면 `--env-file`로 넘기고, 다른 파일은 `--env-file <파일>`로 고릅니다.
- `--host`와 `--port`는 `asgi`에서만 쓰고 uvicorn에 그대로 넘깁니다.
- `--watch`는 `asgi`에서는 uvicorn의 `--reload`입니다. `celery`와 `module`에서는 `spakky`가 `*.py`, `pyproject.toml`, `uv.lock`, `.env*`의 변화를 보고 프로세스를 끝낸 뒤 다시 띄웁니다. `.venv` 같은 숨김 폴더와 `__pycache__`는 보지 않습니다.
- `spakky run`과 `spakky test`의 종료 코드는 띄운 프로그램의 종료 코드입니다. Ctrl+C를 누르면 애플리케이션이 스스로 끝날 때까지 기다립니다.
- `spakky run --print`는 실행할 명령을 한 줄로 내고 끝납니다. `--print --json`은 `program`, `args`, `env_file`, `project`, `directory`, `run`(`kind`, `target`), `module`, `module_args`를 냅니다. `directory`가 프로그램을 시작하는 폴더입니다. 에디터가 실행·디버그 구성을 만들 때 이 출력을 씁니다.
- `[tool.spakky.run]`이 없으면 적어야 할 표를 보여 주며 끝납니다. `--kind asgi --target library.main:api`처럼 옵션으로 줄 수도 있습니다.

### 프로젝트 정보

```bash
uv run spakky info
```

프로젝트의 이름과 버전, 패키지, 실행 대상, Python 버전(`.python-version`과 `requires-python`), `uv.lock`에 고정된 Spakky 패키지의 버전, CLI와 uv의 버전을 냅니다. `uv.lock`이 없으면 `pyproject.toml`에 적힌 버전 조건을 냅니다. 프로젝트 밖에서는 CLI와 uv의 버전만 냅니다. 버그를 알릴 때 `spakky info --json`의 출력을 붙이면 됩니다.

### 컨테이너 이미지

```bash
uv run spakky image                 # Dockerfile이 없으면 만들고 docker build를 실행합니다
uv run spakky image --no-build      # 파일만 만듭니다
uv run spakky image --tag registry.example.com/library:1.0 --push
```

- `Dockerfile`이 없으면 `Dockerfile`과 `.dockerignore`를 만듭니다. `Dockerfile`이 이미 있으면 덮어쓰지 않고 그 파일로 빌드합니다.
- 만드는 `Dockerfile`은 [uv의 Docker 가이드](https://docs.astral.sh/uv/guides/integration/docker/)를 따른 두 단계 빌드입니다. 첫 단계에서 `uv sync --locked`로 `.venv`를 만들고, 둘째 단계는 uv 없이 `python:<버전>-slim-trixie`에서 `nonroot` 사용자로 실행합니다. `CMD`는 `[tool.spakky.run]`에서 정합니다(`asgi`면 `uvicorn <target> --host 0.0.0.0 --port 8000`).
- `uv.lock`이 있어야 빌드합니다. `.env`는 이미지에 넣지 않으므로 환경 변수는 `docker run --env-file .env`처럼 컨테이너를 띄울 때 줍니다.
- 태그의 기본은 `<프로젝트 이름>:<버전>`입니다. `--engine podman`으로 엔진을 바꿉니다. 엔진이 설치돼 있지 않으면 설치 주소와 `--no-build`를 알려 주며 끝납니다.

## 에디터에서 만들고 실행하기

VS Code 확장 0.4.0부터는 위의 명령을 화면에서 실행합니다. 화면은 `spakky`의 `--json` 출력을 보여주므로 터미널에서 실행한 것과 결과가 같습니다. 프로젝트를 만들고 플러그인을 넣고 빼려면 uv가 `PATH`에 있어야 합니다.

| 하려는 일 | 에디터에서 | 실행되는 명령 |
|-----------|-----------|---------------|
| 프로젝트 만들기 | 명령 `Spakky: New Project...` | `spakky init` (미리 보기는 `spakky init --dry-run --json`) |
| 플러그인 넣고 빼기 | 사이드바 **Spakky** → **Plugins**의 `+`와 휴지통, 명령 `Spakky: Add Plugins...` | `spakky add`, `spakky remove` |
| 클래스 만들기 | 탐색기에서 폴더 우클릭 → **Spakky: New...**, 명령 `Spakky: New...` | `spakky generate` (입력 검증은 `--dry-run --json`) |
| 실행, 디버그 | **Dashboard**의 애플리케이션 줄, 명령 `Spakky: Run Application`, `Run Application (Watch)`, `Debug Application` | `spakky run`, 디버그는 `spakky run --print --json`으로 만든 debugpy 구성 |
| 엔드포인트 보기 | **Endpoints** 뷰 | `spakky routes --json` |
| 검사, 테스트, 이미지 | **Dashboard**의 Check, Tests, Container image 줄 | `spakky check --json`, `spakky test`, `spakky image` |

![New Spakky Project 화면](../assets/developer-tools/vscode-new-project.png)

`Spakky: New Project...`는 템플릿과 플러그인을 고르는 화면을 엽니다. 오른쪽 **Preview**의 Files 탭에서 파일을 누르면 `spakky init`이 그 파일에 쓸 내용이 나오고, Packages와 pyproject.toml 탭에 넣을 의존성이 나옵니다. 이름이 틀렸거나 폴더가 이미 있으면 CLI의 오류 문구가 화면 아래 **Create Project** 옆에 나옵니다. 만드는 동안에는 파일 쓰기와 의존성 설치가 어디까지 갔는지 단계별로 나옵니다. 다 만들면 새 창에서 열지, 현재 창에서 열지, 워크스페이스에 추가할지 고르거나, **Next steps**의 버튼으로 바로 실행, 클래스 만들기, 플러그인 넣기로 넘어갑니다.

![Dashboard와 Endpoints 뷰](../assets/developer-tools/vscode-dashboard.png)

**Dashboard**는 `pyproject.toml`에 `[tool.spakky]`가 있는 폴더마다 한 줄을 보여줍니다. 워크스페이스 안에 `git worktree add`로 만든 worktree가 있으면 그 안의 프로젝트는 세지 않습니다. 애플리케이션 줄에서 시작하면 `spakky run`이 VS Code 터미널에 뜨고, 포트가 열리면 `Running`이 되면서 그 아래에 주소 줄(`http://127.0.0.1:8000`)이 생깁니다. 주소 줄을 누르면 브라우저에서 엽니다. 프로세스가 0이 아닌 코드로 끝나면 `Failed (exit code 3)`처럼 적습니다. 디버그는 `launch.json` 없이 되고 Python Debugger 확장(`ms-python.debugpy`)이 필요합니다. 환경 변수 파일과 포트는 설정 `spakky.run.envFile`과 `spakky.run.port`로 바꿉니다.

Dashboard에서 시작하거나 디버그로 띄운 앱에만 `SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED=true`, `SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED=true`가 들어갑니다. 그래서 그 앱은 `/actuator/pods`, `/actuator/mappings`에 답하고, 확장은 앱 상태가 바뀔 때마다 실행 중인 앱의 폴더와 주소를 language server에 알려(`spakky/runningApps`) hover에 실행 중인 앱의 정보를 붙입니다. language server는 `127.0.0.1`, `[::1]`, `localhost` 주소만 읽습니다. Dashboard에서 시작한 앱은 `.env`에 같은 변수가 있어도 Task의 값이 이깁니다(`uv run --env-file`은 이미 있는 환경 변수를 덮지 않습니다). 터미널에서 직접 `spakky run`을 하거나 이미지로 띄운 컨테이너는 이 두 경로를 열지 않습니다. 두 경로가 같은 네트워크의 다른 컴퓨터에 열리지 않도록, Dashboard는 `UVICORN_HOST=127.0.0.1`도 함께 넣습니다. 그래서 `.env`에 `UVICORN_HOST=0.0.0.0`이 있어도 Dashboard가 띄운 앱은 이 컴퓨터에서만 열립니다. 앱을 네트워크에 열어야 하면 터미널에서 `spakky run --host 0.0.0.0`으로 띄웁니다. 그 앱에는 live hover가 붙지 않습니다.

**Endpoints**는 HTTP 라우트, WebSocket, gRPC rpc, CLI 명령, `@on_event`, `@task`, `@schedule` 메서드를 종류별로 묶습니다. 줄은 경로로 시작하고 메서드와 핸들러 이름이 뒤에 붙습니다(`/orders` `GET · list_orders`). 줄을 누르면 핸들러로 가고, 플러그인이 등록한 경로는 **Provided by spakky-fastapi** 같은 묶음에 접혀 있습니다. 애플리케이션이 실행 중이면 HTTP 줄에 **Open in Browser**와 **Copy as curl**이 생깁니다. 파일을 저장하면 다시 읽습니다.

![Plugins 뷰](../assets/developer-tools/vscode-plugins.png)

**Plugins**의 **Available**은 `spakky`가 내려받은 플러그인 목록이고, 줄에 마우스를 올리면 목록을 어디서 읽었는지(내려받은 것, 전에 받아 둔 것, `spakky`에 든 것)가 나옵니다. Spakky 저장소 밖에서 낸 플러그인은 `community`라고 표시하고, 넣을 때 Spakky 프로젝트가 검증하지 않았다고 알립니다. 목록에 없어도 프로젝트의 가상 환경에 설치된 플러그인은 **Installed**에 나옵니다.

**Plugins**에서 플러그인을 빼면 함께 들어왔던 core 패키지 가운데 남긴 것을 알리고, 소스에 남은 `spakky.plugins.<이름>` import는 직접 지워야 한다고 알립니다. `spakky remove`가 소스 파일을 고치지 않기 때문입니다.

![Spakky: New... 목록](../assets/developer-tools/vscode-generate.png)

**Spakky: New...**는 종류를 고른 뒤 이름을 받습니다. 우클릭한 폴더가 그 종류를 둘 수 있는 곳이면 그 폴더에(`--path`), 아니면 그 종류의 기본 위치에 만들고, 만든 파일을 엽니다. 종류에 필요한 플러그인이 없으면 오류 알림의 **Add Plugin** 버튼으로 넣습니다.

## 분석을 명령으로 쓰기

```bash
uv run spakky check
```

`INotifier`를 구현한 Pod가 둘인 프로젝트에서 실행한 결과입니다.

```text
src/library/application/usecases/send_reminder_use_case.py:8:24: error: 2 pods provide INotifier (EmailNotifier, SmsNotifier). Mark one with @Primary, or select one with a Qualifier.
Checked 27 files: 1 error, 0 warnings, 0 information
```

`spakky check [<root>]`는 Pod 주입과 이벤트 흐름의 진단을 `파일:줄:칸: severity: message` 한 줄씩으로 냅니다. 에디터에 뜨는 진단과 같은 분석 결과입니다. `error`가 있으면 종료 코드 1로 끝나므로 CI에 그대로 넣습니다. `--strict`를 붙이면 `warning`이 있어도 1입니다. `--json`은 `root`, `diagnostics`(`path`, `line`, `column`, `severity`, `source`, `message`, `related`), `summary`(`files`, `errors`, `warnings`, `information`)를 냅니다.

```bash
uv run spakky routes
```

```text
KIND  METHOD  PATH                 HANDLER                   LOCATION
http  GET     /greetings/{name}    GreetingController.greet  src/library/interfaces/http/greeting_controller.py:26
http  GET     /actuator/health     (spakky-fastapi)          -
http  GET     /actuator/readiness  (spakky-fastapi)          -
http  GET     /actuator/liveness   (spakky-fastapi)          -
http  GET     /actuator/info       (spakky-fastapi)          -
```

`spakky routes [<root>]`는 `@ApiController`의 HTTP 라우트와 WebSocket, `@GrpcController`의 `@rpc`, `@CliController`의 `@command`, `@EventHandler`의 `@on_event`, `@TaskHandler`의 `@task`와 `@schedule`을 나열합니다. 소스를 실행하지 않으므로, prefix나 경로가 문자열 리터럴이 아니면 그 자리를 `<dynamic>`으로 적습니다. 프로젝트의 의존성에 `spakky-fastapi`가 있으면 플러그인이 등록하는 actuator 경로도 함께 냅니다. `--json`은 `root`와 `routes`(`kind`, `method`, `path`, `resolved`, `detail`, `controller`, `handler`, `file`, `line`, `provided_by`)를 냅니다.

분석 결과 전체가 필요하면 아래 두 명령을 씁니다.

```bash
spakky pods .
```

```bash
spakky events .
```

| 명령 | 출력(JSON)의 키 |
|------|----------------|
| `pods <root>` | `pods`(Pod마다 `stereotype`, `service`, `primary`, `test`(테스트나 예제의 Pod인지), `dependencies`(인자와 주입 상태), `injectedInto`), `findings`(진단) |
| `events <root>` | `schema_version`, `events`, `nodes`(핸들러와 유스케이스가 발행하는 이벤트), `issues`, `cycles`, `rollbacks` |

- `--timings`를 붙이면 단계별 시간을 stderr에 씁니다(`spakky pods . --timings`).
- 두 명령의 진단 문구는 영어입니다.
- 두 명령은 순환이나 진단이 있어도 종료 코드 0으로 끝납니다. CI에서 막으려면 `spakky check`를 씁니다.
- 테스트와 예제의 Pod(`tests/`, `test/`, `examples/` 폴더, `conftest.py`, `src/` 밖의 `test_*.py`, `*_test.py`)는 애플리케이션 코드의 주입 후보로 세지 않습니다. `src/` 아래의 `send_invoice_test.py`처럼 이름에 test가 든 파일은 애플리케이션 코드로 봅니다. 테스트와 예제 파일 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단도 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.
- 애플리케이션마다 컨테이너가 따로 뜨는 워크스페이스에서는 주입 후보를 애플리케이션별로 셉니다. `pyproject.toml`이 있는 폴더가 프로젝트이고, 다른 프로젝트가 의존하지 않는 프로젝트가 애플리케이션입니다. 애플리케이션의 컨테이너에는 그 애플리케이션과, 그 `pyproject.toml`의 `dependencies`·`optional-dependencies`를 따라가 닿는 프로젝트의 Pod만 들어갑니다. 예를 들어 `apps/billing`과 `apps/refund`가 `libs/ports`의 `ILedger`를 하나씩 구현하면, `apps/billing`의 유스케이스에는 `apps/billing`의 구현 하나만 후보입니다. 두 애플리케이션이 함께 쓰는 `libs/ports` 안의 Pod가 `ILedger`를 받으면 힌트에 `← 애플리케이션마다 다른 Pod (2개)`라고 적습니다. 프로젝트에 들지 않는 파일의 Pod는 모든 애플리케이션의 후보입니다. `pyproject.toml`이 파싱되지 않거나 `[project]` 표가 없거나(Poetry 형식) `dependencies`나 `optional-dependencies`가 `dynamic`이면 의존 관계를 알 수 없으므로 그 폴더도 프로젝트에 들지 않는 것으로 봅니다. 애플리케이션 안에서 후보를 하나도 찾지 못하거나 고를 수 없는데 워크스페이스 전체에서는 고를 수 있으면(다른 프로젝트의 `@Primary`), 워크스페이스 전체에서 고릅니다. 워크스페이스 루트의 `pyproject.toml`은 프로젝트로 세지 않습니다. 루트가 서비스를 전부 의존 패키지로 적어 두는 워크스페이스에서 서비스들이 한 컨테이너로 묶이지 않게 하기 위해서입니다. 그래서 루트 `pyproject.toml`이 라이브러리들을 묶어 실행하는 애플리케이션이면, 한 라이브러리 안에 후보가 하나 있을 때 다른 라이브러리의 `@Primary` 대신 그 후보를 적습니다. `tests/`, `test/`, `examples/` 아래의 프로젝트는 애플리케이션으로 세지 않습니다. 그 타입의 Pod가 자기 자신뿐인 애플리케이션은 그 Pod를 쓰지 않는 것으로 봅니다. 예를 들어 `libs/cache`의 `CachingLedger`가 `ILedger`를 구현하면서 생성자에서 `ILedger`를 받는데 `libs/cache`에 의존하는 `apps/report`에는 다른 `ILedger` Pod가 없으면, `apps/report`에서 `CachingLedger`가 자기 자신을 받는다고 적지 않습니다. `CachingLedger`를 담는 애플리케이션 어디에도 다른 `ILedger` Pod가 없으면 워크스페이스 전체의 `ILedger` Pod에서 고릅니다. 워크스페이스에 `ILedger` Pod가 `CachingLedger`뿐이면 자기 순환으로 알립니다. `list[ILedger]`처럼 여럿을 받는 인자에는 이 규칙을 쓰지 않습니다. Pod 순환은 한 컨테이너가 순환의 주입을 모두 할 때만 알립니다. 컨테이너는 애플리케이션 하나이고, `pyproject.toml`이 없는 워크스페이스처럼 애플리케이션을 나눌 수 없으면 워크스페이스 전체입니다. Pod를 담는 애플리케이션 어디에도 그 타입의 Pod가 없어서 워크스페이스 전체에서 고른 주입은 모든 컨테이너가 하는 것으로 봅니다.
- 숨김 디렉터리와 `venv`, `node_modules`, `__pycache__`, `build`, `dist`는 읽지 않습니다.

## 실행 중의 이벤트 스팬

분석기는 코드에서 읽을 수 있는 흐름을 보여줍니다. 실제로 발행되고 처리된 이벤트는 `spakky-opentelemetry`가 스팬으로 남깁니다. 플러그인을 로드하면 이벤트를 발행할 때 `publish <이벤트 이름>`(`PRODUCER`), 처리할 때 `process <이벤트 이름>`(`CONSUMER`) 스팬이 기록되고, 처리 스팬에는 `spakky.event.handler`, `spakky.event.attempt`, `spakky.event.delivery.result`가 붙습니다. 속성 전체는 `plugins/spakky-opentelemetry/README.md`의 "이벤트 스팬"에 있고, 플러그인을 켜는 방법은 [OpenTelemetry 통합](opentelemetry.md)에 있습니다.
