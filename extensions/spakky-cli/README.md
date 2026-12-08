# spakky-cli

Spakky 프레임워크의 명령줄 도구입니다. 실행 파일 이름은 `spakky`이고 Rust로 썼습니다. 하는 일은 두 갈래입니다.

- 프로젝트를 만들고(`spakky init`), 플러그인을 넣고 빼고(`spakky add`, `spakky remove`), 클래스와 테스트를 만듭니다(`spakky generate`).
- 프로젝트의 소스를 import하지 않고 읽어서 Pod 주입 관계와 이벤트 흐름을 찾습니다(`spakky pods`, `spakky events`, language server `spakky serve`). 파서는 ruff가 쓰는 `ruff_python_parser`이고, LSP 통신은 `lsp-server`입니다.

`extensions/vscode`는 이 실행 파일을 `spakky serve`로 띄웁니다.

| 명령 | 하는 일 |
|------|---------|
| `spakky init [<이름>]` | 새 프로젝트를 만듭니다. |
| `spakky add <플러그인>...` | 프로젝트에 플러그인을 넣습니다. |
| `spakky remove <플러그인>...` | 프로젝트에서 플러그인을 뺍니다. |
| `spakky generate <종류> <이름>` | 클래스 하나와 그 테스트를 만듭니다. 줄여서 `spakky g`. |
| `spakky catalog` | 템플릿, 플러그인, `generate`의 종류를 나열합니다. |
| `spakky pods <root>` | Pod와 주입 관계를 JSON으로 냅니다. |
| `spakky events <root>` | 이벤트 흐름을 JSON으로 냅니다. |
| `spakky serve` | language server를 표준 입출력으로 띄웁니다. |

`spakky --help`, `spakky <명령> --help`, `spakky --version`이 됩니다. 도움말과 오류 문구는 영어입니다.

## 설치

PyPI의 `spakky-cli` wheel에는 실행 파일만 들어 있습니다(ruff와 같은 방식, maturin `bindings = "bin"`). 프로젝트의 개발 의존성으로 넣으면 `.venv/bin/spakky`가 생깁니다.

```bash
uv add --dev spakky-cli
```

이 패키지는 0.2.2까지 PyPI의 `spakky-analyzer`였고, 0.3.0부터 `spakky-cli`로 옮겼습니다. PyPI의 `spakky-analyzer` 0.3.0은 코드 없이 `spakky-cli`에 의존하기만 하는 패키지이고, 이 이름으로는 그 뒤에 새 버전이 나오지 않습니다.

프로젝트가 아직 없으면 설치하지 않고 `uvx`로 실행합니다.

```bash
uvx --from spakky-cli spakky init shop --template web
```

wheel은 Linux x86_64·aarch64, macOS x86_64·arm64, Windows x64용으로 올립니다. 그 밖의 플랫폼은 sdist에서 빌드하므로 Rust가 필요합니다. 이 패키지는 uv workspace 멤버가 아니어서 저장소 루트의 `uv sync`는 Rust 없이 동작합니다. 버전은 프레임워크 패키지의 버전과 따로이고 VS Code 확장과 같습니다. 올릴 때 고칠 파일은 `CONTRIBUTING.md`의 "개발 도구의 릴리스"에 있습니다.

## 프로젝트 만들기: `spakky init`

```bash
spakky init shop --template web --plugin sqlalchemy --plugin logging
```

`./shop/`을 만들고 그 안에 아래 파일을 씁니다. 패키지 이름은 프로젝트 이름을 snake_case로 바꾼 것입니다(`my-shop` → `my_shop`).

| 파일 | 내용 |
|------|------|
| `pyproject.toml` | 의존성, 개발 의존성(`pytest`, `pytest-asyncio`, `ruff`, `pyrefly`, `spakky-cli`), `[tool.spakky]`, pytest·ruff·pyrefly 설정 |
| `README.md`, `.gitignore`, `.python-version` | 실행 방법과 검사 명령, Python 버전 |
| `.env.example` | 넣은 플러그인이 읽는 환경 변수. 값이 없으면 시작하지 못하는 변수만 주석 없이 적습니다. |
| `src/<패키지>/main.py` | 진입점. `web`은 `api`(ASGI 앱), `worker`는 `celery`, `cli`와 `minimal`은 `main()` |
| `src/<패키지>/bootstrap.py` | `create_application(plugins=None)`. 패키지를 스캔해 `SpakkyApplication`을 시작합니다. 테스트도 이 함수를 씁니다. |
| `src/<패키지>/{domain,application,infrastructure,interfaces}/` | 레이어 폴더와 동작하는 예제(`GreetUseCase`, 템플릿마다 컨트롤러나 핸들러 하나) |
| `tests/` | 예제의 테스트 |

| 옵션 | 뜻 |
|------|----|
| `<이름>` | 프로젝트 이름이자 만들 폴더 이름입니다. |
| `-t`, `--template <이름>` | `web`, `cli`, `worker`, `minimal` |
| `-p`, `--plugin <이름>` | 넣을 플러그인. 여러 번 줄 수 있습니다. 템플릿의 플러그인(`web`의 `fastapi`)은 적지 않아도 들어갑니다. |
| `--package <이름>` | `src/` 아래의 Python 패키지 이름. 기본은 프로젝트 이름의 snake_case입니다. |
| `--python <버전>` | 기본 `3.12` |
| `--dir <폴더>` | 프로젝트 폴더를 만들 곳. 기본은 현재 폴더입니다. |
| `--no-sync` | 파일만 씁니다. `uv`를 실행하지 않고, 의존성을 버전 없이 적습니다. |
| `--force` | 프로젝트 폴더가 비어 있지 않아도 진행합니다. 쓰려는 파일이 이미 있으면 덮어쓰지 않고 오류로 끝납니다. |
| `--json` | 결과를 JSON으로 냅니다. |

- 이름과 템플릿이 없으면 터미널에서는 물어봅니다. 이때 `--plugin`도 없으면 플러그인도 고르게 합니다. 터미널이 아니면(CI, 파이프) 묻지 않고, 빠진 값을 알려 주며 종료 코드 2로 끝납니다.
- `--no-sync`가 없으면 `uv add`로 의존성을 넣어서 `pyproject.toml`에 버전 하한이 적히고 `uv.lock`과 `.venv`가 생깁니다. 그 뒤에 프로젝트의 ruff로 import 순서와 형식을 맞춥니다. `uv`가 없으면 설치 방법과 `--no-sync`를 알려 주며 끝납니다. `uv`가 실패하면 쓴 파일을 모두 지웁니다.
- 만든 프로젝트는 그대로 `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyrefly check`, `uv run pytest`를 통과하고, `spakky pods .`의 `findings`가 비어 있습니다.
- `uv` 실행 파일은 환경 변수 `SPAKKY_UV`로 바꿀 수 있습니다.

`--json`의 출력은 다음과 같습니다. 경로는 프로젝트 폴더 기준입니다.

```json
{
  "project": "shop",
  "package": "shop",
  "template": "web",
  "plugins": ["fastapi", "logging"],
  "core": [],
  "python": "3.12",
  "directory": "/work/shop",
  "run": { "kind": "asgi", "target": "shop.main:api" },
  "synced": true,
  "files": ["README.md", "pyproject.toml", "src/shop/main.py"]
}
```

### `[tool.spakky]`

`spakky init`이 `pyproject.toml`에 쓰는 표입니다.

| 키 | 뜻 | 읽는 명령 |
|----|----|-----------|
| `[tool.spakky] package` | 애플리케이션이 든 `src/` 아래의 Python 패키지 이름(`shop`) | `spakky generate`가 파일을 쓸 곳을 정할 때 읽습니다. 없으면 이 키를 적으라고 알려 주며 끝납니다. |
| `[tool.spakky.run] kind` | 애플리케이션을 띄우는 방식. `asgi`, `celery`, `module` | 지금은 읽는 명령이 없습니다. |
| `[tool.spakky.run] target` | `asgi`와 `celery`는 `<모듈>:<속성>`(`shop.main:api`), `module`은 `python -m`으로 실행할 모듈(`shop.main`) | 지금은 읽는 명령이 없습니다. |

## 플러그인 넣고 빼기: `spakky add`, `spakky remove`

```bash
spakky add sqlalchemy rabbitmq
spakky remove rabbitmq
```

- 이름은 `spakky catalog`에 나오는 이름입니다(`sqlalchemy`, `spakky-sqlalchemy` 둘 다 됩니다). 모르는 이름이면 가까운 이름을 알려 주며 종료 코드 2로 끝납니다(`unknown plugin 'fastapy' (did you mean 'fastapi'?)`).
- `add`는 플러그인이 기대는 코어 패키지도 함께 넣습니다. `sqlalchemy`를 넣으면 `spakky-sqlalchemy`, `spakky-domain`, `spakky-data`가 들어갑니다. 코어 패키지 이름(`domain`, `event`)을 직접 줄 수도 있습니다.
- `remove`는 준 이름의 패키지만 뺍니다. 함께 들어간 코어 패키지는 다른 코드가 쓸 수 있어서 남기고, 남긴 이름을 `kept_core`로 알립니다.
- `.env.example`에는 패키지마다 `# >>> spakky-sqlalchemy`와 `# <<< spakky-sqlalchemy` 사이에 환경 변수를 적습니다. `remove`는 그 사이를 지웁니다. 그 밖의 줄은 건드리지 않습니다.
- `--no-sync`가 없으면 `uv add`, `uv remove`를 실행합니다. `--no-sync`면 `pyproject.toml`의 `dependencies`만 고칩니다. 주석과 줄바꿈은 그대로 둡니다.
- `remove`는 소스를 고치지 않습니다. 뺀 플러그인을 import하는 코드는 직접 지웁니다.
- `--project <폴더>`로 다른 폴더의 프로젝트를 고칩니다. 기본은 현재 폴더입니다.

```json
{
  "project": "/work/shop",
  "added": ["spakky-sqlalchemy", "spakky-domain", "spakky-data"],
  "unchanged": [],
  "env": ["SPAKKY_SQLALCHEMY__CONNECTION_STRING", "SPAKKY_SQLALCHEMY__ECHO"],
  "synced": true
}
```

`remove`의 출력은 `added` 자리에 `removed`가 있고 `kept_core`가 더 있습니다.

## 코드 만들기: `spakky generate`

```bash
spakky generate aggregate Order
spakky g repository Order
spakky g controller Order --dry-run
```

이름은 `Order`, `order_line`, `order-line` 어느 모양으로 줘도 됩니다. 클래스는 PascalCase, 파일은 snake_case로 씁니다. 종류의 접미사는 한 번만 붙습니다(`usecase PlaceOrder`와 `usecase PlaceOrderUseCase`는 같은 `PlaceOrderUseCase`).

| 종류 | 쓰는 곳(`src/<패키지>/` 아래) | 만드는 것 | 필요한 패키지 |
|------|------------------------------|-----------|---------------|
| `entity` | `domain/models/` | `AbstractEntity`를 상속한 엔티티 | `spakky-domain` |
| `aggregate` (`aggregate-root`) | `domain/models/` | `AbstractAggregateRoot`와 생성 이벤트 | `spakky-domain` |
| `value-object` (`vo`) | `domain/models/` | `AbstractValueObject` | `spakky-domain` |
| `domain-event` | `domain/events/` | `AbstractDomainEvent` | `spakky-domain` |
| `integration-event` | `domain/events/` | `AbstractIntegrationEvent` | `spakky-domain` |
| `usecase` (`use-case`) | `application/usecases/` | `@UseCase`와 `async execute` | — |
| `command` | `application/commands/` | `AbstractCommand`와 `IAsyncCommandUseCase` 구현 | `spakky-domain` |
| `query` | `application/queries/` | `AbstractQuery`와 `IAsyncQueryUseCase` 구현 | `spakky-domain` |
| `repository` | `infrastructure/repositories/` | 메모리에 담는 `@Repository`(`IAsyncGenericRepository`) | `spakky-domain`, `spakky-data` |
| `controller` (`api-controller`) | `interfaces/http/` | `@ApiController`와 라우트 하나 | `spakky-fastapi` |
| `grpc-controller` | `interfaces/grpc/` | `@GrpcController`와 unary `@rpc` 하나 | `spakky-grpc` |
| `cli-controller` | `interfaces/cli/` | `@CliController`와 `@command` 하나 | `spakky-typer` |
| `event-handler` | `application/handlers/` | `@EventHandler`와 `@on_event` 메서드 하나 | `spakky-event` |
| `task-handler` | `application/handlers/` | `@TaskHandler`와 `@task` 메서드 하나 | `spakky-task` |
| `aspect` | `aspects/` | 함수 어노테이션과 동기·비동기 `@Around` Aspect 한 쌍 | — |
| `pod` | `application/services/` | `@Pod` | — |
| `configuration` (`config`) | `infrastructure/config/` | 환경 변수를 읽는 `@Configuration` 설정 클래스 | `pydantic-settings` |
| `plugin` | `./spakky-<이름>/` | `spakky.plugins` entry point가 있는 플러그인 패키지 뼈대 | — |

| 옵션 | 뜻 |
|------|----|
| `--project <폴더>` | 프로젝트 폴더. 기본은 현재 폴더입니다. |
| `--path <폴더>` | 종류의 기본 폴더 대신 쓸 곳. 프로젝트 폴더 기준입니다. |
| `--no-test` | 테스트 파일을 만들지 않습니다. |
| `--no-format` | 쓴 파일에 프로젝트의 ruff를 돌리지 않습니다. |
| `--dry-run` | 만들 파일의 목록만 냅니다. |
| `--json` | 결과를 JSON으로 냅니다. |

- 테스트는 `tests/` 아래 같은 경로에 `test_<파일>.py`로 만듭니다. 폴더에 `__init__.py`가 없으면 `src/` 쪽에만 만듭니다.
- 만들 파일이 하나라도 이미 있으면 아무것도 쓰지 않고 오류로 끝납니다.
- 필요한 패키지가 `pyproject.toml`의 `dependencies`에도 `uv.lock`에도 없으면, 넣는 명령을 알려 주며 끝납니다(``Run `spakky add fastapi` first.``).
- `repository Order`는 프로젝트 `src/`에 클래스 `Order`가 있어야 합니다. 없으면 `spakky generate aggregate Order`를 먼저 하라고 알립니다. `event-handler OrderPlaced`도 같은 식으로 클래스 `OrderPlaced`가 있어야 합니다.
- import, 함수 시그니처, 클래스 머리는 한 줄(88자, 프로젝트에 `[tool.ruff] line-length`가 있으면 그 값)에 들어가면 한 줄로, 넘으면 한 줄에 이름 하나씩 씁니다. `init`이 만드는 파일도 같습니다.
- 쓴 뒤에 `uv run --no-sync ruff`로 그 파일들의 import 순서와 형식을 맞춥니다. 프로젝트에 ruff가 없으면 건너뛰고 결과의 `formatted`가 `false`가 됩니다. 그때도 만든 파일은 `ruff format --check`를 통과합니다. 예외는 클래스 이름이 아주 길어 호출이나 `assert` 한 줄이 88자를 넘는 경우입니다(32자 이름은 통과하고 44자 이름은 넘습니다). 그 줄은 ruff가 접습니다.
- `plugin`은 프로젝트 밖에서도 됩니다. 만든 패키지는 `spakky-<이름>/` 안에서 `uv sync` 뒤에 검사합니다.

```json
{
  "kind": "aggregate",
  "name": "Order",
  "project": "/work/shop",
  "files": ["src/shop/domain/models/order.py", "tests/domain/models/test_order.py"],
  "dry_run": false,
  "formatted": true
}
```

## 목록 보기: `spakky catalog`

템플릿, 플러그인, 코어 패키지, `generate`의 종류를 냅니다. `--json`이면 `{"templates": [...], "core": [...], "plugins": [...], "generate": [...]}`이고, 플러그인마다 `name`, `package`, `description`, `category`, `core`(함께 넣는 코어 패키지), `env_prefix`, `env`(`name`, `example`, `required`)가 있습니다.

목록의 원본은 `catalog.toml` 하나이고 실행 파일에 들어 있습니다. 플러그인을 더하거나 `@Configuration` 클래스의 필드를 바꾸면 이 파일을 함께 고칩니다. 저장소의 `plugins/*`, `core/*`와 다르면 `tests/catalog.rs`가 실패합니다.

## 종료 코드와 오류

| 코드 | 뜻 |
|------|----|
| 0 | 성공 |
| 1 | 실행 실패: 이미 있는 파일, 읽을 수 없는 `pyproject.toml`, `uv` 실패 |
| 2 | 잘못 쓴 명령: 모르는 옵션·플러그인·템플릿·종류, 빠진 값 |

오류 문구는 stderr에 `error: ...`로 씁니다. `--json`을 준 명령은 stdout에도 `{"error": {"kind": "usage" | "failure", "message": "..."}}`를 씁니다. 파일을 쓰다가 실패하면 그 명령이 쓴 파일을 지웁니다.

## 분석: `spakky serve`, `spakky pods`, `spakky events`

```bash
spakky serve
```

소스에서 실행할 때는 `cargo run --release -- serve`처럼 `spakky` 자리에 `cargo run --release --`를 씁니다.

`serve`는 표준 입출력으로 LSP를 말합니다. 에디터가 연결될 때와 파일을 저장할 때 워크스페이스 전체를 다시 분석하고, 파싱되지 않는 파일이 있으면 직전 결과로 답합니다.

| 요청 | 답 |
|------|----|
| `textDocument/implementation`, `textDocument/references` | 생성자 인자에서 주입될 Pod, Pod 선언에서 주입되는 곳, 발행 줄에서 받는 핸들러, 핸들러에서 발행 줄 |
| `textDocument/inlayHint` | 생성자 인자 끝에 `← <주입될 Pod>`. Pod 하나가 주입되면 label에 그 선언의 `location`이 붙고, `tooltip`은 hover와 같은 설명입니다. 타입이 워크스페이스 밖에 있는 인자에는 내지 않습니다. Pod가 물려받은 생성자의 힌트는 그 생성자가 적힌 파일에 한 번만 냅니다. 열은 UTF-16 단위입니다. |
| `textDocument/codeLens` | Pod, 생성자 인자, 발행 줄, 핸들러, 이벤트 클래스 위의 한 줄. 갈 곳이 있는 lens의 명령은 `spakky.showLocations(uri, line, locations)`, 핸들러와 유스케이스의 `Show event flow`는 `spakky.showEventFlow(uri, line)`(줄은 0부터)입니다. 갈 곳이 없는 lens는 `command`가 빈 문자열이라 글자만 보입니다. |
| `textDocument/hover` | 주입될 Pod와 그 Pod를 고른 규칙, Pod가 주입되는 곳. 위치는 그 줄로 가는 `file://` 링크입니다. |
| `workspace/symbol` | 이름에 검색어가 든 Pod |
| `textDocument/codeAction` | 모호한 주입 진단에 후보마다 "`@Primary` 표시" |
| `textDocument/publishDiagnostics` | 모호한 주입, 제공하는 Pod가 없는 인자, Pod 순환, 이벤트 순환, 읽을 수 없는 발행. 모호한 주입에는 후보 Pod가, 순환에는 다른 구성원이 `relatedInformation`으로 붙습니다. |
| `spakky/pods` | `{root, pods}`. Pod마다 `service`와 `test`(테스트나 예제의 Pod인지)가 있습니다. |
| `spakky/eventflow/focus` `{uri, line}` | 그 줄의 핸들러 앞뒤 흐름과 실패 시 되돌리는 순서 |
| `spakky/analyzed` (서버가 보내는 알림) | 분석이 끝날 때마다 `{"current": true}`. 파싱되지 않는 파일 때문에 분석을 건너뛰면 `{"current": false}`이고, 그동안의 답은 직전 분석 결과입니다. |

`initialize`에서 읽는 것은 다음과 같습니다.

| 값 | 뜻 |
|----|----|
| `locale` | `ko`, `ko-KR`이면 lens, 힌트, hover, 진단, Quick Fix 제목을 한국어로 냅니다. 그 밖에는 영어입니다. |
| `initializationOptions.language` | `en`이나 `ko`. 있으면 `locale` 대신 씁니다. |
| `initializationOptions.parameterHints` | `false`면 인레이 힌트를 내지 않습니다. 기본 `true`. |
| `initializationOptions.parameterLenses` | `false`면 생성자 인자 위의 lens(`loans ← SqlLoanStore`)를 내지 않습니다. 기본 `true`. |
| `capabilities.workspace.codeLens.refreshSupport`, `capabilities.workspace.inlayHint.refreshSupport` | `true`면 저장 뒤에 `workspace/codeLens/refresh`, `workspace/inlayHint/refresh`를 보냅니다. |

서비스는 그 파일에서 위로 올라가며 처음 만나는 `pyproject.toml`이 있는 폴더의 경로입니다(`apps/billing`). 분석하는 루트의 `pyproject.toml`은 세지 않습니다. 그런 폴더가 없으면 루트 바로 아래 폴더이고, 루트에 있는 파일은 `(shared)`입니다.

실패 시 되돌리는 순서는 런타임을 따릅니다. 핸들러가 이벤트 `E`를 처리하지 못하면 `E.fault`가 발행되고, `@on_fault(E)` 핸들러가 끝난 뒤에 `E`를 일으킨 이벤트의 fault가 발행됩니다. `@on_fault(E)` 핸들러가 없으면 그 앞 이벤트의 fault는 발행되지 않으므로, 순서는 `@on_fault` 핸들러가 없는 첫 이벤트에서 끝납니다. 그 이벤트의 발행 줄에는 "No @on_fault handler undoes E when its receiver fails." 진단이 붙습니다.

분석 결과만 JSON으로 받으려면 아래 두 명령을 씁니다.

```bash
spakky pods <root>
```

```bash
spakky events <root>
```

- `pods`: `{"pods": [...], "findings": [...]}`. `pods`는 language server의 `spakky/pods` 응답과 같은 모양입니다.
- `events`: `{"schema_version": 4, "events": [...], "nodes": [...], "issues": [...], "cycles": [...], "rollbacks": [...]}`.
- `--timings`를 붙이면 단계별 시간을 stderr에 씁니다. 명령 앞(`spakky --timings pods .`)과 뒤(`spakky pods . --timings`) 어디에나 쓸 수 있습니다. 다른 명령은 이 옵션을 받고 무시합니다.
- 두 명령은 순환이나 진단이 있어도 종료 코드 0으로 끝납니다. 인자가 틀리면 사용법을 stderr에 쓰고 2로 끝납니다.
- 테스트와 예제의 Pod(`tests/`, `test/`, `examples/` 폴더, `conftest.py`, `src/` 밖의 `test_*.py`, `*_test.py`)는 애플리케이션 코드의 주입 후보로 세지 않습니다. `src/` 아래의 `send_invoice_test.py`처럼 이름에 test가 든 파일은 애플리케이션 코드로 봅니다. 테스트와 예제 파일 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단도 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.
- 애플리케이션마다 컨테이너가 따로 뜨는 워크스페이스에서는 주입 후보를 애플리케이션별로 셉니다. `pyproject.toml`이 있는 폴더가 프로젝트이고, 다른 프로젝트가 의존하지 않는 프로젝트가 애플리케이션입니다. 애플리케이션의 컨테이너에는 그 애플리케이션과, 그 `pyproject.toml`의 `dependencies`·`optional-dependencies`를 따라가 닿는 프로젝트의 Pod만 들어갑니다. 예를 들어 `apps/billing`과 `apps/refund`가 `libs/ports`의 `ILedger`를 하나씩 구현하면, `apps/billing`의 유스케이스에는 `apps/billing`의 구현 하나만 후보입니다. 두 애플리케이션이 함께 쓰는 `libs/ports` 안의 Pod가 `ILedger`를 받으면 힌트에 `← 애플리케이션마다 다른 Pod (2개)`라고 적습니다. 프로젝트에 들지 않는 파일의 Pod는 모든 애플리케이션의 후보입니다. `pyproject.toml`이 파싱되지 않거나 `[project]` 표가 없거나(Poetry 형식) `dependencies`나 `optional-dependencies`가 `dynamic`이면 의존 관계를 알 수 없으므로 그 폴더도 프로젝트에 들지 않는 것으로 봅니다. 애플리케이션 안에서 후보를 하나도 찾지 못하거나 고를 수 없는데 워크스페이스 전체에서는 고를 수 있으면(다른 프로젝트의 `@Primary`), 워크스페이스 전체에서 고릅니다. 워크스페이스 루트의 `pyproject.toml`은 프로젝트로 세지 않습니다. 루트가 서비스를 전부 의존 패키지로 적어 두는 워크스페이스에서 서비스들이 한 컨테이너로 묶이지 않게 하기 위해서입니다. 그래서 루트 `pyproject.toml`이 라이브러리들을 묶어 실행하는 애플리케이션이면, 한 라이브러리 안에 후보가 하나 있을 때 다른 라이브러리의 `@Primary` 대신 그 후보를 적습니다. `tests/`, `test/`, `examples/` 아래의 프로젝트는 애플리케이션으로 세지 않습니다. 그 타입의 Pod가 자기 자신뿐인 애플리케이션은 그 Pod를 쓰지 않는 것으로 봅니다. 예를 들어 `libs/cache`의 `CachingLedger`가 `ILedger`를 구현하면서 생성자에서 `ILedger`를 받는데 `libs/cache`에 의존하는 `apps/report`에는 다른 `ILedger` Pod가 없으면, `apps/report`에서 `CachingLedger`가 자기 자신을 받는다고 적지 않습니다. `CachingLedger`를 담는 애플리케이션 어디에도 다른 `ILedger` Pod가 없으면 워크스페이스 전체의 `ILedger` Pod에서 고릅니다. 워크스페이스에 `ILedger` Pod가 `CachingLedger`뿐이면 자기 순환으로 알립니다. `list[ILedger]`처럼 여럿을 받는 인자에는 이 규칙을 쓰지 않습니다. Pod 순환은 한 컨테이너가 순환의 주입을 모두 할 때만 알립니다. 컨테이너는 애플리케이션 하나이고, `pyproject.toml`이 없는 워크스페이스처럼 애플리케이션을 나눌 수 없으면 워크스페이스 전체입니다. Pod를 담는 애플리케이션 어디에도 그 타입의 Pod가 없어서 워크스페이스 전체에서 고른 주입은 모든 컨테이너가 하는 것으로 봅니다.

## 구조

| 파일 | 하는 일 |
|------|---------|
| `src/source.rs` | `*.py`를 찾아 병렬로 파싱하고, 파일마다 서비스를 정합니다. 숨김 디렉터리와 `venv`, `node_modules`, `__pycache__`, `build`, `dist`는 건너뜁니다. |
| `src/symbols.rs` | 클래스, 함수, import를 모으고 이름을 해석합니다. `__init__` 재수출을 따라갑니다. |
| `src/projects.rs` | 폴더마다 `pyproject.toml`의 이름과 의존 패키지를 읽어, 어느 애플리케이션의 컨테이너에 어느 프로젝트의 Pod가 들어가는지 정합니다. |
| `src/pods.rs` | Pod 선언과 생성자 파라미터를 읽고, 애플리케이션마다 컨테이너가 고를 Pod를 정합니다. |
| `src/events.rs` | 표현식의 타입을 추론하고, 핸들러와 유스케이스에서 호출을 따라가 발행되는 이벤트를 모읍니다. |
| `src/places.rs` | 에디터에 알려 주는 것의 모양입니다: 줄, 진단, lens, 인레이 힌트, 삽입할 텍스트. |
| `src/text.rs` | 에디터에 보이는 문구입니다. 영어와 한국어가 한 함수에 나란히 있습니다. |
| `src/server.rs` | LSP 서버입니다. 요청을 받아 위 분석 결과로 답합니다. |
| `src/main.rs` | 명령과 옵션(clap)입니다. 명령마다 아래 모듈을 부르고 결과를 글이나 JSON으로 냅니다. |
| `catalog.toml`, `src/catalog.rs` | 템플릿, 코어 패키지, 플러그인과 환경 변수, `generate`의 종류 목록과 그것을 읽는 코드입니다. |
| `templates/`, `src/templates.rs` | `init`과 `generate`가 쓰는 파일의 틀(minijinja)입니다. 실행 파일에 들어갑니다. 경로의 `__package__`는 패키지 이름, `__name__`은 파일 이름, `dot_`는 `.`으로 바뀌고 `.jinja`는 떨어집니다. |
| `src/layout.rs` | 만든 Python 파일의 줄을 맞춥니다. 틀에는 import, 함수 시그니처, 클래스 머리를 한 줄에 이름 하나씩 적어 두고, 한 줄(88자, `generate`는 프로젝트의 `[tool.ruff] line-length`)에 들어가면 한 줄로 합칩니다. |
| `src/plan.rs` | 쓸 파일을 모으고, 이미 있는 파일을 확인한 뒤에 쓰고, 실패하면 쓴 것을 지웁니다. |
| `src/init.rs`, `src/plugins.rs`, `src/generate.rs` | `init`, `add`·`remove`, `generate`입니다. |
| `src/manifest.rs` | `pyproject.toml`을 `toml_edit`로 읽고 고칩니다. `uv.lock`에서 설치된 패키지 이름을 읽습니다. |
| `src/envfile.rs` | `.env.example`의 패키지별 구간을 넣고 뺍니다. |
| `src/uv.rs` | `uv`를 부르는 곳은 여기뿐입니다. `SPAKKY_UV`로 실행 파일을 바꿉니다. |
| `src/prompt.rs` | `init`의 질문(dialoguer)입니다. 테스트는 `Prompt` trait의 다른 구현을 넣습니다. |
| `src/naming.rs`, `src/failure.rs` | 이름의 PascalCase·snake_case·kebab-case 변환, 오류와 종료 코드입니다. |

## 검증

```bash
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
cargo test --locked
```

| 파일 | 테스트 수 | 확인하는 것 |
|------|-----------|-------------|
| `tests/pods.rs` | 41 | Pod 선택 규칙, 주입 상태, 순환, 진단, 이동 대상, lens, 인레이 힌트, hover, 심볼 검색, `@Primary` 삽입, 테스트 Pod, 서비스 판정 |
| `tests/events.rs` | 7 | 이벤트 흐름의 이동 대상, lens, 진단, 포커스, `@on_fault` 핸들러가 없는 이벤트에서 끝나는 되돌리기 순서 |
| `tests/server.rs` | 23 | LSP 요청과 응답, 초기화 옵션, 한국어 문구. 서버를 같은 프로세스에서 `Connection::memory()`로 띄웁니다. |
| `tests/shop.rs` | 2 | 주문 예제의 Pod 트리와 이벤트 흐름 JSON |
| `tests/projects.rs` | 4 | `pyproject.toml`에서 읽는 프로젝트와 애플리케이션 |
| `tests/cli.rs` | 10 | `--help`, `--version`, 종료 코드, `pods`·`events`의 출력이 라이브러리의 결과와 같은지, 명령 앞뒤의 `--timings` |
| `tests/catalog.rs` | 6 | `catalog.toml`이 저장소의 `plugins/*`, `core/*`, 각 `@Configuration`의 환경 변수와 맞는지 |
| `tests/scaffold.rs` | 27 | `init`, `add`, `remove`, `generate`를 임시 폴더에서 `--no-sync`로 실행한 결과, `init`의 질문, 짧은 패키지 이름과 46자 패키지 이름에서 import가 접히는 자리 |
| `tests/plan.rs` | 13 | 파일 쓰기 계획의 충돌 확인과 되돌리기, `.env.example` 구간, 이름 변환, 한 줄에 들어가는 import·시그니처 합치기 |
| `tests/live.rs` | 6 (`#[ignore]`) | 실제 `uv`와 PyPI로 템플릿 넷, 플러그인 조합, `generate`의 모든 종류를 만들어 ruff, pyrefly, pytest, `spakky pods`를 돌립니다. `--no-sync`와 `--no-format`으로 만든 파일이 짧은 패키지 이름과 46자 패키지 이름에서 `ruff format --check`, `ruff check`를 통과하는지도 봅니다. |

테스트가 분석하는 예제 프로젝트는 `tests/library/`에 있습니다.

`tests/live.rs`는 네트워크와 `uv`가 필요해서 기본 실행에서 빠집니다. 템플릿이나 `catalog.toml`을 고치면 직접 실행합니다.

```bash
cargo test --locked --test live -- --ignored
```

이 엔진은 Python으로 먼저 쓴 분석기를 옮긴 것이고, Python 구현은 모두 지웠습니다.
