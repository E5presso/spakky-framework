# spakky-cli

Spakky 프레임워크의 명령줄 도구입니다. 실행 파일 이름은 `spakky`이고 Rust로 썼습니다. 하는 일은 세 갈래입니다.

- 프로젝트를 만들고(`spakky init`), 플러그인을 넣고 빼고(`spakky add`, `spakky remove`), 클래스와 테스트를 만듭니다(`spakky generate`).
- 프로젝트를 실행합니다. 애플리케이션을 띄우고(`spakky run`), 테스트를 돌리고(`spakky test`), 컨테이너 이미지를 만듭니다(`spakky image`). Python과 패키지는 모두 `uv run`으로 실행합니다.
- 프로젝트의 소스를 import하지 않고 읽어서 Pod 주입 관계, 이벤트 흐름, 엔드포인트를 찾습니다(`spakky check`, `spakky routes`, `spakky pods`, `spakky events`, language server `spakky serve`). 파서는 ruff가 쓰는 `ruff_python_parser`이고, LSP 통신은 `lsp-server`입니다.

`extensions/vscode`는 이 실행 파일을 `spakky serve`로 띄웁니다.

| 명령 | 하는 일 |
|------|---------|
| `spakky init [<이름>]` | 새 프로젝트를 만듭니다. |
| `spakky add <플러그인>...` | 프로젝트에 플러그인을 넣습니다. |
| `spakky remove <플러그인>...` | 프로젝트에서 플러그인을 뺍니다. |
| `spakky generate <종류> <이름>` | 클래스 하나와 그 테스트를 만듭니다. 줄여서 `spakky g`. |
| `spakky catalog` | 템플릿, 플러그인, `generate`의 종류, 실행 종류를 나열합니다. `--project <폴더>`를 주면 그 프로젝트에 설치된 플러그인도 넣습니다. |
| `spakky run [-- <인자>]` | `[tool.spakky.run]`이 가리키는 애플리케이션을 띄웁니다. |
| `spakky test [-- <pytest 인자>]` | `uv run pytest`를 실행합니다. |
| `spakky check [<root>]` | Pod 주입과 이벤트 흐름의 진단을 `파일:줄:칸: severity: message`로 냅니다. 오류가 있으면 종료 코드 1입니다. |
| `spakky routes [<root>]` | HTTP 라우트, gRPC rpc, CLI 명령, 이벤트·태스크 핸들러를 나열합니다. |
| `spakky info` | 프로젝트, Python, Spakky 패키지, CLI, uv의 버전을 냅니다. |
| `spakky image` | `Dockerfile`이 없으면 만들고 컨테이너 이미지를 빌드합니다. |
| `spakky pods <root>` | Pod와 주입 관계를 JSON으로 냅니다. |
| `spakky events <root>` | 이벤트 흐름을 JSON으로 냅니다. |
| `spakky serve` | language server를 표준 입출력으로 띄웁니다. |

`spakky --help`, `spakky <명령> --help`, `spakky --version`이 됩니다. 도움말, 오류 문구, 터미널 출력은 영어입니다. CLI에는 언어 설정이 없습니다. 템플릿과 플러그인의 설명처럼 사람이 읽는 글은 `--json`에 `{"en": ..., "ko": ...}`로 두 언어가 다 나오고, 에디터가 자기 표시 언어로 고릅니다.

`--offline`은 어느 명령에나 줄 수 있고, 플러그인 목록을 내려받지 않게 합니다([목록 보기](#목록-보기-spakky-catalog)).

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

wheel은 Linux x86_64·aarch64, macOS x86_64·arm64, Windows x64용으로 올립니다. Linux aarch64 wheel은 glibc 2.28 이상(manylinux_2_28)에서 설치됩니다. 그 밖의 플랫폼은 sdist에서 빌드하므로 Rust가 필요합니다. 이 패키지는 uv workspace 멤버가 아니어서 저장소 루트의 `uv sync`는 Rust 없이 동작합니다. 버전은 프레임워크 패키지의 버전과 따로이고 VS Code 확장과 같습니다. 올릴 때 고칠 파일은 `CONTRIBUTING.md`의 "개발 도구의 릴리스"에 있습니다.

## 프로젝트 만들기: `spakky init`

```bash
spakky init shop --template web --plugin logging
```

`./shop/`을 만들고 그 안에 아래 파일을 씁니다. 이 문서의 출력 예시는 `/work`에서 이 문서의 명령을 위에서부터 차례로 실행한 결과입니다(`init` → `add sqlalchemy grpc` → `remove grpc` → `generate aggregate Order`). 패키지 이름은 프로젝트 이름을 snake_case로 바꾼 것입니다(`my-shop` → `my_shop`).

| 파일 | 내용 |
|------|------|
| `pyproject.toml` | 의존성, 개발 의존성(`pytest`, `pytest-asyncio`, `ruff`, `pyrefly`, `spakky-cli>=<이 CLI의 버전>`), `[tool.spakky]`, pytest·ruff·pyrefly 설정 |
| `README.md`, `.gitignore`, `.python-version` | 실행 방법과 검사 명령, Python 버전 |
| `.env.example` | 넣은 플러그인이 읽는 환경 변수. 값이 없으면 시작하지 못하는 변수와, 그 변수의 예시 값과 짝을 이루는 변수(`sqlalchemy`의 동기 연결 문자열)만 주석 없이 적습니다. 이 파일을 `.env`로 복사하면 애플리케이션이 시작합니다(`redis`, `rabbitmq`, `kafka`는 서버가 떠 있어야 합니다). |
| `src/<패키지>/main.py` | 진입점. `web`과 `event`는 `api`(ASGI 앱), `worker`는 `celery`, `cli`와 `minimal`은 `main()` |
| `src/<패키지>/bootstrap.py` | `create_application(plugins=None)`. 패키지를 스캔해 `SpakkyApplication`을 시작합니다. 테스트도 이 함수를 씁니다. |
| `src/<패키지>/{domain,application,infrastructure,interfaces}/` | 레이어 폴더와 동작하는 예제(`GreetUseCase`, 템플릿마다 컨트롤러나 핸들러 하나). `event`는 `GreetUseCase` 대신 아래에 적은 주문 예제가 들어갑니다 |
| `tests/` | 예제의 테스트 |

`--template event`는 이벤트로 이어지는 HTTP API를 만듭니다. 플러그인은 `mediator`와 `fastapi`이고, 브로커 없이 `spakky run`으로 뜹니다.

| 파일 | 내용 |
|------|------|
| `domain/models/order.py` | Aggregate `Order`. `Order.place(item)`이 주문을 만들고 `add_event`로 `OrderPlaced`를 적어 둡니다 |
| `domain/events/order_placed.py` | 도메인 이벤트 `OrderPlaced(order_id, item)` |
| `application/usecases/place_order_use_case.py` | `@UseCase` `PlaceOrderUseCase`. 주문을 만들고 `order.events`를 `IAsyncEventPublisher.publish`로 하나씩 발행합니다. 저장소는 없습니다 |
| `application/handlers/order_placed_handler.py` | `@EventHandler` `OrderPlacedHandler`. `@on_event(OrderPlaced)` 메서드가 받은 주문의 uid를 `PlacedOrders`에 적습니다 |
| `application/services/placed_orders.py` | 처리한 주문의 uid를 메모리에 모아 두는 `@Pod` |
| `interfaces/http/order_controller.py` | `@ApiController("/orders")`. `POST /orders`는 use case를 부르고, `GET /orders`는 핸들러가 처리한 주문을 냅니다 |

`spakky-mediator`는 도메인 이벤트를 같은 프로세스의 핸들러에 `publish`가 끝나기 전에 전달합니다. 그래서 `POST /orders`가 응답한 뒤의 `GET /orders`에는 그 주문이 들어 있습니다. `--plugin rabbitmq`나 `--plugin kafka`를 함께 줘도 예제 코드는 바뀌지 않습니다. 브로커로 보내려면 `OrderPlaced`를 `AbstractIntegrationEvent`로 바꾸고 use case에서 직접 발행합니다(Aggregate의 `add_event`는 도메인 이벤트만 받습니다). 만든 프로젝트의 `README.md`에 같은 안내가 있습니다.
| `Dockerfile`, `.dockerignore` | `--docker`를 줬을 때만 씁니다. `spakky image`가 만드는 것과 같은 파일입니다. |

| 옵션 | 뜻 |
|------|----|
| `<이름>` | 프로젝트 이름입니다. kebab-case로 바꾼 것이 `[project] name`이자 만들 폴더 이름입니다(`My_Shop`을 주면 `my-shop/`을 만듭니다). |
| `-t`, `--template <이름>` | `web`, `cli`, `worker`, `event`, `minimal` |
| `-p`, `--plugin <이름>` | 넣을 플러그인. 여러 번 줄 수 있습니다. 템플릿의 플러그인(`web`의 `fastapi`)은 적지 않아도 들어갑니다. |
| `--package <이름>` | `src/` 아래의 Python 패키지 이름. 기본은 프로젝트 이름의 snake_case입니다. |
| `--python <버전>` | 기본 `3.12`. `3.<숫자>` 모양이고 3.12 이상이어야 합니다. `3.012`, `3.12.1`, `3.11`은 종료 코드 2로 끝납니다. |
| `--dir <폴더>` | 프로젝트 폴더를 만들 곳. 기본은 현재 폴더입니다. |
| `--no-sync` | 파일만 씁니다. `uv`를 실행하지 않고, 의존성을 버전 없이 적습니다(`spakky-cli`만 하한을 적습니다). |
| `--docker` | `Dockerfile`과 `.dockerignore`도 씁니다. |
| `--force` | 프로젝트 폴더가 비어 있지 않아도 진행합니다. 쓰려는 파일이 이미 있으면 덮어쓰지 않고 오류로 끝납니다. |
| `--dry-run` | 만들 파일과 의존성만 냅니다. 파일을 쓰지 않고 `uv`를 실행하지 않습니다. 이름, 템플릿, 플러그인, Python 버전이 틀렸거나 프로젝트 폴더가 비어 있지 않으면 실제 실행과 같은 오류로 끝납니다. |
| `--contents` | `--dry-run --json`과 함께 씁니다. 출력에 `contents`를 더해 만들 파일마다 내용을 냅니다. |
| `--json` | 결과를 JSON으로 냅니다. |

- 이름과 템플릿이 없으면 터미널에서는 물어봅니다. 이때 `--plugin`도 없으면 플러그인도 고르게 합니다. 터미널이 아니면(CI, 파이프) 묻지 않고, 빠진 값을 알려 주며 종료 코드 2로 끝납니다.
- `--no-sync`가 없으면 `uv add`로 의존성을 넣어서 `pyproject.toml`에 버전 하한이 적히고 `uv.lock`과 `.venv`가 생깁니다. 그 뒤에 프로젝트의 ruff로 import 순서와 형식을 맞춥니다. `uv`가 없으면 설치 방법과 `--no-sync`를 알려 주며 끝납니다. `uv`가 실패하면 이번 실행이 만든 것을 지웁니다: 쓴 파일, 새로 만든 프로젝트 폴더와 `--dir`의 상위 폴더, `uv`가 만든 `.venv`와 `uv.lock`. 실행 전부터 있던 파일과 폴더는 지우지 않습니다. 프로젝트 폴더 자리에 가리키는 곳이 없는 심볼릭 링크가 있으면 쓰지 않고 오류로 끝나며, 링크는 그대로 둡니다.
- 만든 프로젝트는 그대로 `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyrefly check`, `uv run pytest`를 통과하고, `spakky pods .`의 `findings`가 비어 있습니다.
- `uv` 실행 파일은 환경 변수 `SPAKKY_UV`로 바꿀 수 있습니다.
- 만든 프로젝트의 `README.md`는 `uv run spakky run`, `uv run spakky test`, `uv run spakky check`로 실행 방법을 안내합니다. 이 명령들은 0.4.0부터 있으므로 개발 의존성을 `spakky-cli>=0.4.0`처럼 `init`을 실행한 CLI의 버전 이상으로 적습니다.

`--json`의 출력은 다음과 같습니다. `files`의 경로는 프로젝트 폴더 기준입니다.

```json
{
  "project": "shop",
  "package": "shop",
  "template": "web",
  "plugins": [
    "fastapi",
    "logging"
  ],
  "core": [],
  "python": "3.12",
  "directory": "/work/shop",
  "run": {
    "kind": "asgi",
    "target": "shop.main:api"
  },
  "synced": true,
  "files": [
    "README.md",
    ".env.example",
    ".gitignore",
    ".python-version",
    "pyproject.toml",
    "src/shop/__init__.py",
    "src/shop/application/__init__.py",
    "src/shop/application/usecases/__init__.py",
    "src/shop/application/usecases/greet_use_case.py",
    "src/shop/bootstrap.py",
    "src/shop/domain/__init__.py",
    "src/shop/infrastructure/__init__.py",
    "src/shop/interfaces/__init__.py",
    "tests/application/usecases/test_greet_use_case.py",
    "src/shop/interfaces/http/__init__.py",
    "src/shop/interfaces/http/greeting_controller.py",
    "src/shop/main.py",
    "tests/conftest.py",
    "tests/interfaces/http/test_greeting_controller.py"
  ],
  "dry_run": false,
  "dependencies": [
    "spakky",
    "spakky-fastapi",
    "spakky-logging"
  ],
  "dev_dependencies": [
    "pytest",
    "pytest-asyncio",
    "ruff",
    "pyrefly",
    "spakky-cli>=0.4.0"
  ]
}
```

`dependencies`와 `dev_dependencies`는 `pyproject.toml`에 들어가는 배포 패키지 이름입니다. `--dry-run`이면 `dry_run`이 `true`, `synced`가 `false`이고, `files`는 만들 파일입니다. VS Code 확장의 새 프로젝트 화면이 이 출력으로 미리보기를 그립니다.

`--dry-run --contents --json`이면 `contents`가 더해집니다. `files`와 같은 순서로 `{"path": "pyproject.toml", "content": "[project]\n..."}`가 하나씩 들어갑니다. 이때 `pyproject.toml`의 의존성에는 버전이 없습니다. 버전 범위는 실제로 만들 때 `uv`가 적습니다. `--contents`를 주지 않으면 `contents` 키가 없습니다.

`--json` 출력에서 같은 뜻의 값은 모든 명령이 같은 키로 냅니다.

| 키 | 값 | 내는 명령 |
|----|-----|-----------|
| `project` | 프로젝트 이름(`pyproject.toml`의 `[project] name`). 이름이 없으면 `null` | `init`, `add`, `remove`, `generate`, `run --print`, `image` |
| `directory` | 프로젝트 폴더의 절대 경로. 명령을 어느 폴더에서 실행했든 같은 값입니다 | 위와 같음 |
| `files` | 그 명령이 만든 파일. `directory` 기준 상대 경로이고 Windows에서도 `/`로 나눕니다 | `init`, `generate`, `image` |
| `run` | `{"kind": ..., "target": ...}`. `[tool.spakky.run]`과 같은 모양입니다 | `init`, `run --print` |

`info`는 같은 값을 `project` 객체 안에 `name`, `directory`, `run`으로 냅니다. `check`와 `routes`의 `root`는 분석한 폴더를 받은 그대로 낸 것이고(기본은 `.`), 프로젝트 폴더가 아니어도 됩니다.

### `[tool.spakky]`

`spakky init`이 `pyproject.toml`에 쓰는 표입니다.

| 키 | 뜻 | 읽는 명령 |
|----|----|-----------|
| `[tool.spakky] package` | 애플리케이션이 든 `src/` 아래의 Python 패키지 이름(`shop`) | `spakky generate`가 파일을 쓸 곳을 정할 때 읽습니다. 없으면 이 키를 적으라고 알려 주며 끝납니다. |
| `[tool.spakky.run] kind` | 애플리케이션을 띄우는 방식. `asgi`, `celery`, `module` | `spakky run`, `spakky image`, `spakky info` |
| `[tool.spakky.run] target` | `asgi`와 `celery`는 `<모듈>:<속성>`(`shop.main:api`), `module`은 `python -m`으로 실행할 모듈(`shop.main`) | `spakky run`, `spakky image`, `spakky info` |

## 플러그인 넣고 빼기: `spakky add`, `spakky remove`

```bash
spakky add sqlalchemy grpc
spakky remove grpc
```

- 이름은 `spakky catalog`에 나오는 이름입니다(`sqlalchemy`, `spakky-sqlalchemy` 둘 다 됩니다). 모르는 이름이면 가까운 이름을 알려 주며 종료 코드 2로 끝납니다(`unknown plugin 'fastapy' (did you mean 'fastapi'?)`).
- `add`는 플러그인이 기대는 코어 패키지와, 카탈로그가 그 플러그인에 딸려 적어 둔 패키지도 함께 넣습니다. `sqlalchemy`를 넣으면 `spakky-sqlalchemy`, `spakky-domain`, `spakky-data`, `aiosqlite`가 들어갑니다. 코어 패키지 이름(`domain`, `event`)을 직접 줄 수도 있습니다.
- `sqlalchemy`의 `.env.example`은 프로젝트 폴더의 SQLite 파일(`app.db`)에 연결합니다. 데이터베이스 서버 없이 바로 시작하게 하기 위해서입니다. 플러그인은 비동기 엔진을 `SPAKKY_SQLALCHEMY__CONNECTION_STRING`(`sqlite+aiosqlite:///./app.db`)으로, 동기 엔진을 `SPAKKY_SQLALCHEMY__SYNC_CONNECTION_STRING`(`sqlite+pysqlite:///./app.db`)으로 만들고 둘 다 시작할 때 드라이버를 import합니다. 그래서 두 변수를 모두 주석 없이 적고 `aiosqlite`를 함께 넣습니다. PostgreSQL로 바꾸는 방법은 그 구간의 주석에 있습니다.
- `remove`는 준 이름의 패키지와 그 플러그인에 딸려 들어간 패키지(`aiosqlite`)를 뺍니다. 딸려 들어간 패키지를 남아 있는 다른 플러그인도 쓰면 남깁니다. 함께 들어간 코어 패키지는 다른 코드가 쓸 수 있어서 남기고, 남긴 이름을 `kept_core`로 알립니다.
- `redis`, `rabbitmq`, `kafka`는 애플리케이션이 시작할 때 서버에 연결합니다. 서버가 떠 있지 않으면 애플리케이션이 시작하지 못합니다. `spakky catalog`는 이 플러그인들에 `(needs a running redis)`처럼 적고, `--json`에서는 `needs_service`로 냅니다.
- `.env.example`에는 패키지마다 `# >>> spakky-sqlalchemy`와 `# <<< spakky-sqlalchemy` 사이에 환경 변수를 적습니다. `remove`는 시작 표시와 끝 표시를 둘 다 찾았을 때만 그 사이를 지웁니다. 표시가 없거나 끝 표시가 없으면 파일을 쓰지 않고, 출력의 `env`도 비어 있습니다. 그 밖의 줄과 줄바꿈 문자(`\r\n`)는 건드리지 않습니다. `add`는 시작 표시가 이미 있으면 그 구간을 다시 적지 않으므로, 주석을 풀고 값을 넣은 줄이 그대로 남습니다.
- `--no-sync`가 없으면 `uv add`, `uv remove`를 실행합니다. `--no-sync`면 `pyproject.toml`의 `dependencies`만 고칩니다. 주석과 줄바꿈은 그대로 둡니다. `remove --no-sync`는 뺀 줄과 함께 그 줄 끝의 주석, 그 줄 바로 위에 붙은 주석 줄을 지웁니다. 빈 줄로 떨어져 있는 주석과 다른 줄의 주석은 남깁니다.
- `remove`는 소스를 고치지 않습니다. 뺀 플러그인을 import하는 코드는 직접 지웁니다.
- 이 저장소 밖에서 만든 플러그인(`publisher`가 `community`)도 이름으로 넣고 뺍니다. 목록에 있는 것과, 프로젝트의 가상 환경에 이미 설치된 것이 대상입니다. `add`는 넣은 뒤에 `Community plugins, not verified by the Spakky project: spakky-acme-pay`를 적고, `--json`에서는 그 이름을 `community`에 냅니다. 되묻지 않습니다. `init --plugin`은 같은 내용을 stderr에 `warning:`으로 씁니다.
- `--project <폴더>`로 다른 폴더의 프로젝트를 고칩니다. 기본은 현재 폴더입니다.

```json
{
  "project": "shop",
  "directory": "/work/shop",
  "added": [
    "spakky-sqlalchemy",
    "spakky-domain",
    "spakky-data",
    "spakky-grpc",
    "aiosqlite"
  ],
  "unchanged": [],
  "env": [
    "SPAKKY_SQLALCHEMY__CONNECTION_STRING",
    "SPAKKY_SQLALCHEMY__SYNC_CONNECTION_STRING",
    "SPAKKY_SQLALCHEMY__ECHO",
    "SPAKKY_SQLALCHEMY__POOL_SIZE",
    "SPAKKY_DATA__SUPPORT_ASYNC_MODE",
    "SPAKKY_GRPC_BIND_ADDRESSES",
    "SPAKKY_GRPC_HEALTH_SERVICE_ENABLED",
    "SPAKKY_GRPC_REFLECTION_SERVICE_ENABLED"
  ],
  "community": [],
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
| `--path <폴더>` | 종류의 기본 폴더 대신 쓸 곳. 프로젝트 폴더 기준이고 `src/<패키지>/`이거나 그 아래여야 합니다(`src/shop/billing/services`). 그 밖의 폴더(`src/shop_extra`, `tools`)를 주면 종료 코드 2로 끝납니다. 만든 프로젝트의 wheel과 테스트의 import가 `[tool.spakky] package` 하나만 다루기 때문입니다. `plugin`은 이 제한이 없고, 준 폴더 아래에 `spakky-<이름>/`을 만듭니다. |
| `--no-test` | 테스트 파일을 만들지 않습니다. |
| `--no-format` | 쓴 파일에 프로젝트의 ruff를 돌리지 않습니다. |
| `--dry-run` | 만들 파일의 목록만 냅니다. |
| `--json` | 결과를 JSON으로 냅니다. |

- 이름은 최종 클래스 이름과 파일 이름으로 판단합니다. `spakky generate pod None`은 `class None`이 되므로 종료 코드 2로 끝나고, `spakky generate usecase None`은 `NoneUseCase`(`none_use_case.py`)를 만듭니다. `aspect`는 접미사를 뗀 이름으로 어노테이션 클래스도 만들기 때문에 그 이름도 Python 키워드면 안 됩니다.
- 테스트는 `tests/` 아래 같은 경로에 `test_<파일>.py`로 만듭니다. 폴더에 `__init__.py`가 없으면 `src/` 쪽에만 만듭니다.
- 만들 파일이 하나라도 이미 있으면 아무것도 쓰지 않고 오류로 끝납니다. 그 자리에 심볼릭 링크가 있어도 이미 있는 것으로 봅니다. 가리키는 파일이 없는 링크도 마찬가지여서, 링크를 따라 프로젝트 밖에 쓰지 않습니다. `init`, `image`, `add`·`remove`의 `.env.example`도 같습니다.
- 필요한 패키지가 `pyproject.toml`의 `dependencies`에도 `uv.lock`에도 없으면, 넣는 명령을 알려 주며 끝납니다(``Run `spakky add fastapi` first.``).
- `repository Order`는 프로젝트 `src/`에 클래스 `Order`가 있어야 합니다. 없으면 `spakky generate aggregate Order`를 먼저 하라고 알립니다. `event-handler OrderPlaced`도 같은 식으로 클래스 `OrderPlaced`가 있어야 합니다.
- import, 함수 시그니처, 클래스 머리는 한 줄(88자, 프로젝트에 `[tool.ruff] line-length`가 있으면 그 값)에 들어가면 한 줄로, 넘으면 한 줄에 이름 하나씩 씁니다. `init`이 만드는 파일도 같습니다.
- 쓴 뒤에 `uv run --no-sync ruff`로 그 파일들의 import 순서와 형식을 맞춥니다. 프로젝트에 가상 환경(`.venv`, uv workspace 멤버면 workspace 루트의 `.venv`, `UV_PROJECT_ENVIRONMENT`를 줬으면 그 폴더)이 없으면 `uv`를 실행하지 않습니다. `--no-sync`로 만든 프로젝트에 빈 `.venv`가 생기지 않게 하기 위해서입니다. 환경이 없거나 그 안에 ruff가 없으면 결과의 `formatted`가 `false`가 됩니다. 그때도 만든 파일은 `ruff format --check`를 통과합니다. 예외는 클래스 이름이 아주 길어 호출이나 `assert` 한 줄이 88자를 넘는 경우입니다(32자 이름은 통과하고 44자 이름은 넘습니다). 그 줄은 ruff가 접습니다.
- `plugin`은 프로젝트 밖에서도 됩니다. 만든 패키지는 `spakky-<이름>/` 안에서 `uv sync` 뒤에 검사합니다.

```json
{
  "kind": "aggregate",
  "name": "Order",
  "project": "shop",
  "directory": "/work/shop",
  "files": [
    "src/shop/domain/models/__init__.py",
    "src/shop/domain/models/order.py",
    "tests/domain/models/test_order.py"
  ],
  "dry_run": false,
  "formatted": true
}
```

## 목록 보기: `spakky catalog`

템플릿, 플러그인, 코어 패키지, `generate`의 종류, 실행 종류를 냅니다. `--project <폴더>`를 주면 그 프로젝트의 가상 환경에 설치된 플러그인도 함께 냅니다.

`--json`의 최상위 키입니다.

| 키 | 값 |
|----|----|
| `templates` | 템플릿. `name`, `description`, `title`(무엇을 만드는지 적은 짧은 제목), `example`(처음 들어가는 예제 코드를 적은 한 문장), `icon`(에디터가 그리는 codicon 이름, `globe`), `plugins`, `dev`, `run`. `event_driven`은 `example`이 `@`로 적은 클래스 가운데 호출이 아니라 이벤트로 불리는 것의 목록이고(`["EventHandler"]`), 그런 클래스가 있는 템플릿에만 있습니다 |
| `core`, `plugins` | 코어 패키지와 플러그인. 항목은 아래 표와 같습니다. 카테고리 순서, 그 안에서는 `official` 먼저, 이름 순입니다. |
| `generate` | `generate`의 종류. `name`, `aliases`, `description`, `category`(에디터가 종류를 묶는 레이어: `domain`, `application`, `interfaces`, `infrastructure`, `plugin`), `icon`, `directory`, `suffix`, `requires` |
| `run` | 실행 종류. 아래에 적습니다. |
| `categories` | 플러그인 카테고리. 나열하는 순서대로 `name`(`web`, `cli`, `data`, `messaging`, `security`, `observability`, `agent`, `other`, `core`), `title`, `icon` |
| `list` | 이번에 읽은 플러그인 목록. `source`는 `online`(방금 내려받음), `cache`(내려받아 둔 것), `builtin`(실행 파일에 든 것)이고, `url`은 내려받는 주소입니다. 내려받지 못했으면 `problem`에 이유가 있습니다(`unreachable: ...`). `--offline`이면 내려받으려 하지 않으므로 `problem`이 없습니다. |

`description`, `title`, `example`, `summary`는 모두 `{"en": "...", "ko": "..."}`입니다. `en`은 항상 있고, `ko`는 저장소 밖의 플러그인이 적지 않았으면 없습니다.

플러그인과 코어 패키지의 항목입니다.

| 키 | 값 |
|----|----|
| `name`, `package` | 짧은 이름(`sqlalchemy`)과 배포 패키지 이름(`spakky-sqlalchemy`) |
| `publisher` | `official`은 이 저장소가 배포하는 패키지, `community`는 그 밖의 플러그인입니다. 이름이 아니라 저장소의 워크스페이스 패키지 목록으로 정합니다. |
| `source` | 이 항목을 어디서 알았는지. `builtin`(실행 파일에 든 목록), `online`(내려받은 목록), `installed`(프로젝트의 가상 환경). 목록에도 있고 설치도 되어 있으면 목록의 것을 냅니다. |
| `description` | `{"en", "ko"}` |
| `category` | `categories`의 `name` 가운데 하나. `community` 플러그인은 `core`가 될 수 없고, 적지 않았으면 `other`입니다. |
| `core`, `dependencies` | 함께 넣는 코어 패키지와, 함께 넣고 함께 빼는 그 밖의 패키지 |
| `needs_service` | 시작할 때 연결하는 서버. 있을 때만 나옵니다. |
| `version` | PyPI의 최신 버전이나 설치된 버전. 알 때만 나옵니다. |
| `env` | `.env.example`에 적는 변수. `name`, `example`, `required`(값이 없으면 시작하지 못함), `set`(기본값이 있지만 주석 없이 적음) |
| `env_note` | `.env.example`의 그 구간 위에 적는 주석. `{"en": [...], "ko": [...]}`이고 있을 때만 나옵니다. 파일에는 영어 줄을 씁니다. |

```json
{
  "name": "redis",
  "package": "spakky-redis",
  "publisher": "official",
  "source": "online",
  "description": {
    "en": "Redis backend for the application data cache",
    "ko": "애플리케이션 데이터 캐시의 Redis 백엔드"
  },
  "category": "data",
  "core": ["spakky-cache"],
  "dependencies": [],
  "needs_service": "redis",
  "env": [
    { "name": "SPAKKY_REDIS__HOST", "example": "localhost", "required": false, "set": false }
  ]
}
```

`run`은 `[tool.spakky.run] kind`에 쓸 수 있는 값의 목록입니다. 항목마다 `kind`, `description`, `summary`(에디터가 보여주는 실행 방식 한 줄, `{"en": "Served by uvicorn", "ko": "uvicorn으로 실행"}`), `target`(target의 모양, `<module>:<attribute>`), `command`(`uv run` 뒤에 오는 명령, `{target}` 자리에 target이 들어갑니다), `module`과 `arguments`(디버거가 실행할 Python 모듈과 인자), `container`(이미지 안에서 명령 뒤에 붙는 인자), `port`(이미지가 여는 포트, `asgi`만)가 있습니다.

### 플러그인 목록이 오는 곳

플러그인의 정보는 플러그인 패키지 안의 `spakky-plugin.toml`에 있습니다. `spakky.plugins` entry point가 가리키는 모듈 옆에 두는 파일이고, wheel에 함께 들어갑니다(쓰는 법은 저장소의 `.agents/rules/plugin.md`).

CLI는 목록을 세 곳에서 읽어 합칩니다.

1. **내려받는 목록**: `https://framework.spakky.com/catalog/v1/plugins.json`. 이 저장소의 패키지와, PyPI에서 찾은 Spakky 플러그인이 들어 있습니다. PyPI에서는 이름이 `spakky-`로 시작하고 최신 wheel에 `spakky.plugins` entry point가 있는 프로젝트를 찾습니다(`scripts/collect_pypi_plugins.py`). 문서 사이트를 배포할 때와 매주 한 번 다시 만듭니다. 그래서 새 플러그인은 CLI를 새로 내지 않아도 나옵니다.
2. **실행 파일에 든 목록**: `plugins.json`. 이 저장소의 패키지만 있고, 내려받지 못할 때 씁니다. 내려받은 목록에 없는 패키지도 여기서 채웁니다.
3. **프로젝트에 설치된 플러그인**: 가상 환경의 `site-packages`에서 `entry_points.txt`에 `spakky.plugins`가 있는 배포 패키지. `spakky-plugin.toml`이 없으면 `METADATA`의 이름, 버전, 요약만 냅니다. editable로 설치한 패키지는 `.pth`가 가리키는 폴더에서 찾습니다.

내려받는 동작입니다.

- `catalog`, `init`, `add`, `remove`가 내려받습니다. 3초 안에 답이 없으면 그만둡니다. `info`와 `generate`는 내려받아 둔 것만 읽고, `run`, `test`, `image`와 분석 명령은 목록을 내려받지 않습니다.
- 내려받은 목록은 24시간 동안 다시 받지 않습니다. 내려받기에 실패하면 10분 동안 다시 시도하지 않고, 전에 내려받아 둔 것이 있으면 그것을, 없으면 실행 파일에 든 목록을 씁니다. 실패해도 명령은 그대로 진행하고 터미널에 따로 적지 않습니다. 어느 목록을 썼는지는 `catalog --json`의 `list`에 나옵니다.
- 받은 목록의 `schema`가 CLI가 아는 값(1)이 아니면 실행 파일에 든 목록을 씁니다.
- 받은 값은 명령의 인자나 경로로 쓰기 전에 검사합니다. 패키지 이름과 `dependencies`는 배포 패키지 이름(뒤에 `[extra]`까지)만 받고, 버전 조건, URL, `-`로 시작하는 값이 든 항목은 버립니다. 환경 변수 이름, 카테고리, 한 줄짜리 글도 모양을 확인합니다.

| 설정 | 뜻 |
|------|----|
| `--offline`, `SPAKKY_OFFLINE=1` | 내려받지 않습니다. 내려받아 둔 것이 있으면 그것을, 없으면 실행 파일에 든 목록을 씁니다. |
| `SPAKKY_CATALOG_URL` | 내려받는 주소를 바꿉니다. `https://`, `http://`, `file://`을 받습니다. |
| `SPAKKY_CACHE_DIR` | 내려받은 목록을 두는 폴더를 바꿉니다. 기본은 macOS `~/Library/Caches/spakky`, Windows `%LOCALAPPDATA%\spakky\cache`, 그 밖에는 `$XDG_CACHE_HOME/spakky`(없으면 `~/.cache/spakky`)이고, 목록은 그 아래 `catalog/`에 있습니다. |

### 목록을 고칠 때

- `catalog.toml`에는 CLI가 정하는 것만 있습니다: 템플릿, 실행 종류, `generate`의 종류, 플러그인 카테고리. 글은 `{ en = "...", ko = "..." }`로 적습니다.
- 플러그인과 코어 패키지의 정보는 그 패키지의 `spakky-plugin.toml`을 고칩니다. 고친 뒤에 저장소 루트에서 `uv run python scripts/build_plugin_catalog.py`를 실행해 `plugins.json`을 다시 만듭니다. CI는 `--check`로 다시 만든 것과 커밋된 것이 같은지 봅니다.
- 환경 변수가 `required`인지는 적지 않습니다. 설정 클래스(`SettingsConfigDict(env_prefix=...)`가 있는 `BaseSettings` 클래스)에서 기본값이 없는 필드를 읽어 정합니다. `[[env]]`에는 `.env.example`에 적을 변수와 예시 값만 적고, 적지 않은 필드는 `.env.example`에 나오지 않습니다. 설정 클래스에 없는 이름을 적었거나 기본값 없는 필드를 빠뜨리면 스크립트가 실패합니다.
- `tests/catalog.rs`는 `plugins.json`이 워크스페이스의 `plugins/*`, `core/*`와 같은지, 패키지마다 `spakky-plugin.toml`과 설정 클래스에서 읽은 값과 같은지, 모든 글에 `en`과 `ko`가 있는지 봅니다.

## 실행하기: `spakky run`

```bash
spakky run                          # [tool.spakky.run]대로 띄웁니다
spakky run --watch --port 8080      # 소스가 바뀌면 다시 띄웁니다
spakky run -- greetings greet Bob   # `--` 뒤는 애플리케이션의 인자입니다
spakky run --print --json           # 실행하지 않고 명령만 냅니다
```

`[tool.spakky.run]`의 `kind`에 따라 아래 명령을 프로젝트 폴더에서 실행합니다.

| `kind` | 실행하는 명령 |
|--------|---------------|
| `asgi` | `uv run uvicorn <target>` |
| `celery` | `uv run celery -A <target> worker` |
| `module` | `uv run python -m <target>` |

| 옵션 | 뜻 |
|------|----|
| `--project <폴더>` | 프로젝트 폴더. 기본은 현재 폴더입니다. |
| `--watch` | 소스가 바뀌면 다시 띄웁니다. `asgi`는 uvicorn에 `--reload`를 넘기고, `celery`와 `module`은 `spakky`가 파일을 감시해 프로세스를 끝내고 다시 띄웁니다. |
| `--host <주소>`, `--port <포트>` | uvicorn에 그대로 넘깁니다. `asgi`가 아니면 종료 코드 2로 끝납니다. |
| `--env-file <파일>` | `uv run --env-file`로 넘길 환경 변수 파일. 주지 않으면 프로젝트에 `.env`가 있을 때 그 파일을 씁니다. 준 파일이 없으면 종료 코드 2로 끝납니다. |
| `--kind <종류>`, `--target <대상>` | `[tool.spakky.run]`의 값 대신 씁니다. 둘 다 주면 표가 없어도 됩니다. |
| `--print` | 실행할 명령을 한 줄로 내고 끝납니다. |
| `--json` | `--print`와 함께만 씁니다. 명령을 JSON으로 냅니다. |

- `spakky`의 종료 코드는 애플리케이션의 종료 코드입니다. 애플리케이션이 시그널로 끝나면 128에 시그널 번호를 더한 값입니다(`SIGKILL`이면 137).
- Ctrl+C: 터미널은 Ctrl+C를 `spakky`와 애플리케이션에 함께 보냅니다. `spakky`는 끝나지 않고 애플리케이션이 끝나기를 기다립니다. 표준 입력이 터미널이 아니면(에디터가 띄운 프로세스) `spakky`가 받은 `SIGINT`를 `uv`에 다시 보내고 `uv`가 애플리케이션에 전달합니다. `--watch`로 띄워 애플리케이션이 다른 프로세스 그룹에 있고 표준 입력이 터미널이면, `uv`가 `SIGINT`를 전달하지 않으므로 `spakky`가 그 프로세스 그룹 전체에 `SIGINT`를 한 번 보냅니다. `SIGTERM`과 `SIGHUP`은 언제나 다시 보냅니다. `uv run`이 쓰는 규칙과 같습니다. Windows에서는 콘솔이 Ctrl+C를 애플리케이션에 직접 보내므로 `spakky`는 기다리기만 합니다.
- `--watch`(`celery`, `module`)가 다시 띄우는 변화는 `*.py`, `pyproject.toml`, `uv.lock`, `.env`로 시작하는 파일입니다. 숨김 폴더(`.venv`, `.git`, `.pytest_cache`)와 `venv`, `node_modules`, `__pycache__`, `build`, `dist` 아래는 보지 않습니다. 감시하는 곳은 프로젝트 폴더 바로 아래의 파일과 그 아래 폴더 전체입니다. 실행 중에 프로젝트 폴더 바로 아래에 새로 만든 폴더도 그때부터 감시합니다. 애플리케이션이 스스로 끝나면 `spakky`는 남아서 다음 변화에 다시 띄우고, Ctrl+C로 끝냅니다. 다시 띄울 때는 `uv`에 `SIGTERM`을 보내고(`uv`가 애플리케이션에 전달합니다), 5초 안에 끝나지 않으면 `uv`와 그 아래에서 뜬 프로세스를 모두 강제로 끝냅니다. 그래서 `SIGTERM`을 받고도 하던 태스크를 마저 하는 worker가 새 worker 옆에 남지 않습니다. 기다리는 시간은 환경 변수 `SPAKKY_STOP_GRACE_MS`(밀리초, 기본 5000)로 바꿉니다. Windows는 기다리지 않고 `taskkill /T /F`로 `uv`와 그 아래 Python을 함께 끝냅니다.
- `--watch`(`celery`, `module`, `spakky test --watch`)로 띄운 프로그램은 Unix에서 자기 프로세스 그룹으로 뜹니다. 한꺼번에 끝내기 위해서입니다. 터미널의 Ctrl+C는 `spakky`만 받아 그 프로세스 그룹에 전달합니다. 이 프로그램은 터미널의 foreground가 아니어서 터미널 입력을 읽지 못합니다. `breakpoint()`나 `pytest --pdb`처럼 입력을 받는 작업은 `--watch` 없이 실행합니다. `--watch`가 없는 `spakky run`, `spakky test`는 전과 같이 터미널을 그대로 넘겨받습니다.
- `[tool.spakky.run]`이 없고 `--kind`, `--target`도 없으면 `pyproject.toml`에 적을 표를 보여 주며 종료 코드 1로 끝납니다.

`--print --json`의 출력입니다. `program`과 `args`는 터미널에서 실행할 명령이고, `module`과 `module_args`는 디버거(debugpy의 `module`, `args`)에 줄 값입니다.

```json
{
  "program": "uv",
  "args": [
    "run",
    "--env-file",
    "/work/shop/.env",
    "uvicorn",
    "shop.main:api",
    "--port",
    "8080"
  ],
  "env_file": "/work/shop/.env",
  "project": "shop",
  "directory": "/work/shop",
  "run": {
    "kind": "asgi",
    "target": "shop.main:api"
  },
  "module": "uvicorn",
  "module_args": [
    "shop.main:api",
    "--port",
    "8080"
  ]
}
```

## 테스트하기: `spakky test`

```bash
spakky test
spakky test -- -k greet -x
spakky test --watch
```

프로젝트 폴더에서 `uv run pytest <인자>`를 실행하고 pytest의 종료 코드로 끝납니다. `--project <폴더>`로 다른 폴더의 프로젝트를 고릅니다. `--watch`면 `spakky run --watch`와 같은 파일이 바뀔 때 다시 실행합니다. 실행 중에 바뀌면 그 실행을 끝내고 처음부터 다시 합니다. `--json`은 없습니다.

## 검사하기: `spakky check`

```bash
spakky check
spakky check src --strict
```

`INotifier`를 구현한 Pod가 둘이고 `IClock`을 구현한 Pod가 없는 프로젝트에서 실행한 결과입니다.

```text
src/shop/application/usecases/place_order_use_case.py:10:9: error: 2 pods provide INotifier (EmailNotifier, SmsNotifier). Mark one with @Primary, or select one with a Qualifier.
src/shop/application/usecases/place_order_use_case.py:11:9: warning: No pod in this workspace provides IClock.
Checked 22 files: 1 error, 1 warning, 0 information
```

- 진단은 `spakky pods`의 `findings`, language server의 `publishDiagnostics`와 같은 분석 결과입니다. 이벤트 흐름의 진단(이벤트 순환, 읽을 수 없는 발행, 받는 핸들러가 없는 이벤트)도 함께 냅니다.
- severity는 `error`, `warning`, `information`입니다. `error`가 하나라도 있으면 종료 코드 1이고, `--strict`면 `warning`이 있어도 1입니다. `information`은 종료 코드를 바꾸지 않습니다.
- 경로는 준 `<root>`에서 시작합니다(`spakky check src`면 `src/shop/...`). `<root>`의 기본은 현재 폴더입니다. 칸은 바이트 단위이고 1부터 셉니다. 이벤트 흐름의 진단은 줄만 알기 때문에 칸이 1입니다.
- 파싱되지 않는 파일이 있으면 진단을 내지 않고, 그 파일과 오류를 stderr에 쓰고 1로 끝납니다.

`--json`의 출력입니다. `path`는 `<root>` 기준이고, `source`는 `pods`나 `events`입니다. `code`는 진단을 낸 규칙이고 `arguments`는 `message`에 들어간 이름입니다. 편집기는 이 둘로 문장을 직접 만들 수 있습니다.

| `code` | severity | `arguments` |
|--------|----------|-------------|
| `ambiguous-injection` | error | `type`(요청한 타입), `candidates`(후보 Pod 이름 배열) |
| `missing-pod` | warning | `type` |
| `pod-cycle` | error | `chain`(순환하는 Pod 이름 배열. 첫 이름이 끝에 한 번 더 나옵니다) |
| `event-cycle` | error | `chain`(순환하는 이벤트 이름 배열), `emitted`(이 줄이 발행하는 이벤트), `back_to`(다시 이어지는 이벤트) |
| `unreadable-emission` | warning | 없음 |
| `no-receiver` | information | `event` |
| `no-fault-handler` | information | `event` |

```json
{
  "root": ".",
  "diagnostics": [
    {
      "path": "src/shop/application/usecases/place_order_use_case.py",
      "line": 10,
      "column": 9,
      "severity": "error",
      "source": "pods",
      "code": "ambiguous-injection",
      "arguments": {
        "candidates": ["EmailNotifier", "SmsNotifier"],
        "type": "INotifier"
      },
      "message": "2 pods provide INotifier (EmailNotifier, SmsNotifier). Mark one with @Primary, or select one with a Qualifier.",
      "related": [
        {
          "path": "src/shop/infrastructure/email_notifier.py",
          "line": 7,
          "message": "Candidate: EmailNotifier"
        },
        {
          "path": "src/shop/infrastructure/sms_notifier.py",
          "line": 7,
          "message": "Candidate: SmsNotifier"
        }
      ]
    },
    {
      "path": "src/shop/application/usecases/place_order_use_case.py",
      "line": 11,
      "column": 9,
      "severity": "warning",
      "source": "pods",
      "code": "missing-pod",
      "arguments": {
        "type": "IClock"
      },
      "message": "No pod in this workspace provides IClock.",
      "related": []
    }
  ],
  "summary": {
    "files": 22,
    "errors": 1,
    "warnings": 1,
    "information": 0
  }
}
```

## 엔드포인트 보기: `spakky routes`

```bash
spakky routes
```

```text
KIND  METHOD  PATH                 HANDLER                   LOCATION
http  GET     /greetings/{name}    GreetingController.greet  src/shop/interfaces/http/greeting_controller.py:26
http  GET     /actuator/health     (spakky-fastapi)          -
http  GET     /actuator/readiness  (spakky-fastapi)          -
http  GET     /actuator/liveness   (spakky-fastapi)          -
http  GET     /actuator/info       (spakky-fastapi)          -
```

소스를 import하지 않고 데코레이터를 읽습니다. 데코레이터는 이름이 아니라 import한 곳으로 가려냅니다. `from elsewhere import get`의 `@get`은 세지 않고, `from spakky.plugins.fastapi.routes import get as fetch`의 `@fetch`는 셉니다.

| `kind` | 읽는 것 | `method` | `path` |
|--------|---------|----------|--------|
| `http` | `@ApiController(prefix)` 클래스의 `@get`, `@post`, `@put`, `@patch`, `@delete`, `@head`, `@options`, `@route`, `@sse` | HTTP 메서드. `@route`와 `@sse`는 `methods=`의 값마다 한 줄이고, 없으면 `GET`입니다. | prefix와 경로를 이은 것 |
| `websocket` | `@ApiController` 클래스의 `@websocket` | 없음 | prefix와 경로를 이은 것 |
| `grpc` | `@GrpcController(package, service_name=...)` 클래스의 `@rpc` | `UNARY`, `SERVER_STREAMING`, `CLIENT_STREAMING`, `BIDI_STREAMING` | `/<package>.<서비스>/<메서드 이름>`. `service_name`이 없으면 클래스 이름입니다. |
| `cli` | `@CliController(group_name)` 클래스의 `@command(name)` | 없음 | `<그룹> <명령>`. 이름이 없으면 플러그인과 Typer가 정하는 대로 클래스 이름의 kebab-case, 메서드 이름의 `_`를 `-`로 바꾼 것입니다. |
| `event` | `@EventHandler` 클래스의 `@on_event(이벤트)` | 없음 | 이벤트 타입을 적은 그대로 |
| `task` | `@TaskHandler` 클래스의 `@task` | 없음 | 없음 |
| `schedule` | `@TaskHandler` 클래스의 `@schedule(...)` | 없음 | 없음. `detail`에 `interval=timedelta(minutes=5)`처럼 인자를 적은 그대로 넣습니다. |

- prefix나 경로가 문자열 리터럴 하나가 아니면(상수 이름, f-string, 더하기) 값을 짐작하지 않습니다. 그 자리에 `<dynamic>`을 적고 `resolved`를 `false`로 둡니다. `@route(methods=ALLOWED)`처럼 메서드를 읽을 수 없으면 `method`가 `null`입니다.
- 프로젝트가 프레임워크의 스테레오타입을 상속해 만든 데코레이터(`class AdminController(ApiController)`)도 같은 종류로 읽습니다. 컨트롤러가 프로젝트의 다른 클래스에서 물려받은 메서드도 냅니다.
- 테스트 파일의 컨트롤러는 내지 않습니다(`spakky pods`가 테스트 코드를 가리는 규칙과 같습니다).
- `<root>`에 `pyproject.toml`이 있고 그 의존성이나 `uv.lock`에 `spakky-fastapi`가 있으면, 플러그인이 스스로 등록하는 actuator 경로 `GET /actuator/health`, `/readiness`, `/liveness`, `/info`를 `provided_by: "spakky-fastapi"`로 덧붙입니다. `SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED`, `SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED`가 `true`(또는 `1`, `t`, `yes`, `y`, `on`)이면 기본으로 꺼진 `GET /actuator/pods`, `/mappings`도 덧붙입니다. 환경 변수와 `<root>/.env`의 `SPAKKY_FASTAPI_ACTUATOR_ENABLED`, `SPAKKY_FASTAPI_ACTUATOR_BASE_PATH`, `SPAKKY_FASTAPI_ACTUATOR_<HEALTH|READINESS|LIVENESS|INFO>_ENABLED`를 읽어 경로와 켜짐 여부를 맞춥니다. 이 경로는 실행할 때 `spakky-fastapi`와 `spakky-actuator` 플러그인이 로드돼야 생깁니다. `load_plugins(include=...)`로 뺐는지는 소스에서 읽지 않습니다.

`--json`은 `{"root": ".", "routes": [...]}`이고 항목은 다음과 같습니다. 플러그인이 등록하는 경로는 `controller`, `handler`, `file`, `line`이 `null`입니다.

```json
{
  "kind": "http",
  "method": "GET",
  "path": "/greetings/{name}",
  "resolved": true,
  "detail": null,
  "controller": "GreetingController",
  "handler": "greet",
  "file": "src/shop/interfaces/http/greeting_controller.py",
  "line": 26,
  "provided_by": null
}
```

## 프로젝트 정보: `spakky info`

```bash
spakky info
```

```text
spakky 0.4.0
uv 0.13.3 (Homebrew 2026-10-20 aarch64-apple-darwin)

Project shop 0.1.0
  directory  /work/shop
  package    shop
  run        asgi shop.main:api
  python     3.12 (.python-version), >=3.12 (requires-python)

Packages (uv.lock)
  spakky                 16.0.0       framework
  spakky-actuator        16.0.0       core
  spakky-auth            16.0.0       core
  spakky-cli             0.4.0        tool
  spakky-data            16.0.0       core
  spakky-domain          16.0.0       core
  spakky-fastapi         16.0.0       plugin (web)
  spakky-logging         16.0.0       plugin (observability)
  spakky-sqlalchemy      16.0.0       plugin (data)
  spakky-tracing         16.0.0       core
```

- 패키지는 이름이 `spakky`이거나 `spakky-`로 시작하는 것입니다. `uv.lock`이 있으면 거기 고정된 버전을, 없으면 `pyproject.toml`의 `dependencies`와 `[dependency-groups]`에 적힌 조건(`>=16.0.0`)을 냅니다.
- `role`은 플러그인 목록과 대조해 정합니다. `framework`(`spakky`), `core`, `plugin`, `tool`(`spakky-cli`), `other`(목록에 없는 `spakky-*`)입니다. 목록은 실행 파일에 든 것, 내려받아 둔 것(이 명령은 새로 내려받지 않습니다), 프로젝트의 가상 환경에 설치된 플러그인을 합친 것입니다. 목록에 있는 패키지는 이름이 `spakky-`로 시작하지 않아도 나오고, `publisher`(`official`, `community`)가 붙습니다. 목록에 없으면 `publisher`는 `null`입니다.
- `--project <폴더>`에 `pyproject.toml`이 없으면 CLI와 uv의 버전만 냅니다(`"project": null`). `uv`를 실행할 수 없으면 `uv.version`이 `null`입니다.

`--json`의 출력입니다.

```json
{
  "cli": {
    "version": "0.4.0"
  },
  "uv": {
    "program": "uv",
    "version": "0.13.3 (Homebrew 2026-10-20 aarch64-apple-darwin)"
  },
  "project": {
    "name": "shop",
    "version": "0.1.0",
    "directory": "/work/shop",
    "package": "shop",
    "run": {
      "kind": "asgi",
      "target": "shop.main:api"
    },
    "python": {
      "pinned": "3.12",
      "requires": ">=3.12"
    },
    "packages_from": "uv.lock",
    "packages": [
      {
        "name": "spakky",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "framework",
        "short_name": null,
        "category": null
      },
      {
        "name": "spakky-actuator",
        "version": "16.0.0",
        "requirement": null,
        "role": "core",
        "short_name": "actuator",
        "category": null
      },
      {
        "name": "spakky-auth",
        "version": "16.0.0",
        "requirement": null,
        "role": "core",
        "short_name": "auth",
        "category": null
      },
      {
        "name": "spakky-cli",
        "version": "0.4.0",
        "requirement": ">=0.4.0",
        "role": "tool",
        "short_name": null,
        "category": null
      },
      {
        "name": "spakky-data",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "core",
        "short_name": "data",
        "category": null
      },
      {
        "name": "spakky-domain",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "core",
        "short_name": "domain",
        "category": null
      },
      {
        "name": "spakky-fastapi",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "plugin",
        "short_name": "fastapi",
        "category": "web"
      },
      {
        "name": "spakky-logging",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "plugin",
        "short_name": "logging",
        "category": "observability"
      },
      {
        "name": "spakky-sqlalchemy",
        "version": "16.0.0",
        "requirement": ">=16.0.0",
        "role": "plugin",
        "short_name": "sqlalchemy",
        "category": "data"
      },
      {
        "name": "spakky-tracing",
        "version": "16.0.0",
        "requirement": null,
        "role": "core",
        "short_name": "tracing",
        "category": null
      }
    ],
    "plugins": [
      "fastapi",
      "logging",
      "sqlalchemy"
    ]
  }
}
```

`requirement`는 `pyproject.toml`이 그 패키지를 직접 요구할 때만 있고, 다른 패키지를 따라 들어온 것은 `null`입니다.

## 컨테이너 이미지: `spakky image`

```bash
spakky image                         # Dockerfile이 없으면 만들고 빌드합니다
spakky image --no-build              # 파일만 만듭니다
spakky image --tag registry.example.com/shop:1.0 --push
```

- 프로젝트에 `Dockerfile`이 없으면 `Dockerfile`과 `.dockerignore`를 만듭니다. `Dockerfile`이 있으면 두 파일 모두 건드리지 않고 그 파일로 빌드합니다. `.dockerignore`만 있으면 `Dockerfile`만 만듭니다.
- 만드는 `Dockerfile`은 [uv의 Docker 가이드](https://docs.astral.sh/uv/guides/integration/docker/)와 그 예제 저장소 [uv-docker-example](https://github.com/astral-sh/uv-docker-example)의 `multistage.Dockerfile`을 따른 두 단계 빌드입니다. 첫 단계(`ghcr.io/astral-sh/uv:python<버전>-trixie-slim`)는 `uv.lock`과 `pyproject.toml`만 마운트해 `uv sync --locked --no-install-project`로 의존성 레이어를 만들고, 소스를 복사한 뒤 `uv sync --locked`를 한 번 더 합니다. `UV_COMPILE_BYTECODE=1`, `UV_LINK_MODE=copy`, `UV_NO_DEV=1`, `UV_PYTHON_DOWNLOADS=0`을 씁니다. 둘째 단계(`python:<버전>-slim-trixie`)는 `/app`을 복사하고 `nonroot` 사용자로 실행합니다.
- Python 버전은 `.python-version`, 없으면 `requires-python`의 하한, 그것도 없으면 `3.12`입니다.
- `CMD`는 실행 종류를 따릅니다. `asgi`는 `["uvicorn", "<target>", "--host", "0.0.0.0", "--port", "8000"]`이고 `EXPOSE 8000`이 붙습니다. `celery`는 `["celery", "-A", "<target>", "worker"]`, `module`은 `["python", "-m", "<target>"]`입니다.
- `.dockerignore`는 `.venv`, `.env`와 `.env.*`(`.env.local`, `.env.production`), `.git`, 캐시 폴더를 뺍니다. `.env.example`은 남깁니다. `.env` 파일들이 이미지에 들어가지 않으므로 환경 변수는 컨테이너를 띄울 때 줍니다(`docker run --env-file .env`).
- 빌드는 프로젝트 폴더에서 `docker build --tag <태그> .`입니다. 엔진의 출력은 stderr로 갑니다. `uv.lock`이 없으면 파일을 만들기 전에 `uv lock`을 먼저 하라고 알리며 끝납니다.
- 엔진 실행 파일이 없으면 설치 주소와 `--engine`, `--no-build`를 알려 주며 종료 코드 1로 끝납니다. 엔진 실행 파일은 환경 변수 `SPAKKY_DOCKER`로 바꿀 수 있습니다.

| 옵션 | 뜻 |
|------|----|
| `--project <폴더>` | 프로젝트 폴더. 기본은 현재 폴더입니다. |
| `-t`, `--tag <태그>` | 기본은 `<[project] name>:<version>`입니다. version이 없으면 `latest`입니다. 빈 태그(`--tag ''`)는 종료 코드 2로 끝납니다. |
| `--no-build` | 없는 파일만 만들고 빌드하지 않습니다. |
| `--engine docker\|podman` | 기본 `docker` |
| `--push` | 빌드 뒤에 `<엔진> push <태그>`를 실행합니다. `--no-build`와 함께 쓸 수 없습니다. |
| `--json` | 결과를 JSON으로 냅니다. |

```json
{
  "project": "shop",
  "directory": "/work/shop",
  "tag": "shop:0.1.0",
  "engine": "docker",
  "dockerfile": "Dockerfile",
  "files": [
    "Dockerfile",
    ".dockerignore"
  ],
  "built": true,
  "pushed": false
}
```

`files`는 이번 실행이 만든 파일입니다. 프로젝트의 `Dockerfile`로 빌드했으면 비어 있습니다.

## 종료 코드와 오류

| 코드 | 뜻 |
|------|----|
| 0 | 성공 |
| 1 | 실행 실패: 이미 있는 파일, 읽을 수 없는 `pyproject.toml`, `uv`나 컨테이너 엔진의 실패, `spakky check`가 찾은 오류 |
| 2 | 잘못 쓴 명령: 모르는 옵션·플러그인·템플릿·종류, 빠진 값 |

`spakky run`과 `spakky test`는 예외입니다. 띄운 프로그램이 시작됐으면 그 프로그램의 종료 코드로 끝납니다.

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
| `textDocument/hover` | 주입될 Pod와 그 Pod를 고른 규칙, Pod가 주입되는 곳. 라우트 데코레이터와 핸들러의 `def` 줄에서는 메서드, 경로, 핸들러. 위치는 그 줄로 가는 `file://` 링크입니다. 그 파일을 담은 앱이 실행 중이라고 `spakky/runningApps`로 알려졌으면 아래의 "실행 중인 앱" 부분이 붙습니다. |
| `workspace/symbol` | 이름에 검색어가 든 Pod |
| `textDocument/codeAction` | 모호한 주입 진단에 후보마다 "`@Primary` 표시" |
| `textDocument/publishDiagnostics` | 모호한 주입, 제공하는 Pod가 없는 인자, Pod 순환, 이벤트 순환, 읽을 수 없는 발행. 모호한 주입에는 후보 Pod가, 순환에는 다른 구성원이 `relatedInformation`으로 붙습니다. |
| `spakky/pods` | `{root, pods}`. Pod마다 `service`와 `test`(테스트나 예제의 Pod인지)가 있습니다. |
| `spakky/eventflow/focus` `{uri, line}` | 그 줄의 핸들러 앞뒤 흐름과 실패 시 되돌리는 순서 |
| `spakky/runningApps` (에디터가 보내는 알림) | `{"apps": [{"folder": "file:///…/shop", "url": "http://127.0.0.1:8000"}]}`. 지금 실행 중인 앱 전체입니다. 앱이 하나도 없으면 빈 목록을 보냅니다. 받을 때마다 앞의 목록과 읽어 둔 답을 버립니다. |
| `spakky/analyzed` (서버가 보내는 알림) | 분석이 끝날 때마다 `{"current": true}`. 파싱되지 않는 파일 때문에 분석을 건너뛰면 `{"current": false}`이고, 그동안의 답은 직전 분석 결과입니다. |

`initialize`에서 읽는 것은 다음과 같습니다.

| 값 | 뜻 |
|----|----|
| `locale` | `ko`, `ko-KR`이면 lens, 힌트, hover, 진단, Quick Fix 제목을 한국어로 냅니다. 그 밖에는 영어입니다. |
| `initializationOptions.language` | `en`이나 `ko`. 있으면 `locale` 대신 씁니다. |
| `initializationOptions.parameterHints` | `false`면 인레이 힌트를 내지 않습니다. 기본 `true`. |
| `initializationOptions.parameterLenses` | `false`면 생성자 인자 위의 lens(`loans ← SqlLoanStore`)를 내지 않습니다. 기본 `true`. |
| `capabilities.workspace.codeLens.refreshSupport`, `capabilities.workspace.inlayHint.refreshSupport` | `true`면 저장 뒤에 `workspace/codeLens/refresh`, `workspace/inlayHint/refresh`를 보냅니다. |

### 실행 중인 앱의 hover

Spring Tools의 Live Hover처럼, 실행 중인 앱이 실제로 한 일을 hover에 붙입니다. 앱이 `spakky-fastapi`의 `GET {base_path}/pods`, `GET {base_path}/mappings`를 켜고 있어야 합니다(`SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED`, `SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED`, 기본 꺼짐). VS Code 확장은 Dashboard에서 시작한 앱에만 두 값을 켭니다.

- Pod 위: `Created in 2.1 ms.`처럼 만들어졌는지와 걸린 시간, 생성자 인자마다 실제로 주입된 Pod. lazy Pod를 아직 쓰지 않았으면 `Not created yet: it is lazy, or nothing has asked for it.`입니다.
- 생성자 인자 위: 그 자리에 실제로 주입된 Pod.
- 라우트 위: `Served at GET /greetings/{name}.`처럼 실제 등록 경로(prefix 포함)와 메서드마다 `GET: 3 requests, 1 server error (5xx), average 2.5 ms, max 4.0 ms`.

파일은 그 파일을 담은 가장 긴 `folder`의 앱에 맞춥니다. 정적 분석의 이름과 실행 중인 앱의 이름은 모듈과 qualname으로 맞추고, 분석은 루트에서 본 모듈 이름(`src.shop.app`)을 쓰므로 점 경계의 뒷부분이 같으면 같은 모듈로 봅니다. 맞는 것이 없으면 "실행 중인 앱에는 GreetingController 선언으로 만든 Pod가 없습니다. 앱을 시작한 뒤 이 파일을 고쳤다면 앱을 다시 시작하세요."처럼 적습니다.

읽는 규칙은 다음과 같습니다.

- `url`이 `http://127.0.0.1`, `http://[::1]`, `http://localhost`(포트는 있어도 됨)이 아니면 읽지 않습니다. 경로, 쿼리, 사용자 정보가 붙은 주소도 읽지 않습니다. 프록시와 redirect는 따르지 않습니다.
- `base_path`는 `<folder>/.env`의 `SPAKKY_FASTAPI_ACTUATOR_BASE_PATH`이고, 없으면 `/actuator`입니다.
- 500ms 안에 답이 끝나지 않거나, 200이 아니거나, 4 MiB가 넘거나, JSON이 맞지 않으면 그 부분을 빼고 정적 hover만 냅니다.
- 답(실패 포함)은 2초 동안 다시 씁니다. hover를 여러 번 해도 2초에 한 번만 읽습니다.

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
- 흐름이 시작하는 곳(`nodes`의 `kind`가 `entry`)은 `@UseCase` 클래스의 `run`이나 `execute` 메서드 가운데, 핸들러가 내지 않는 이벤트를 내는 것입니다. `for event in order.events:` 안에서 `publish(event)`를 부르는 줄은 Aggregate가 `add_event`로 적어 둔 이벤트를 넘기는 것이므로, 이벤트 타입을 읽을 수 없다는 진단(`unresolved_emission`)을 내지 않습니다. 그 이벤트는 `add_event`를 부른 줄에서 읽습니다.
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
| `src/live.rs` | 실행 중인 앱의 `pods`, `mappings`를 loopback 주소에서만 읽고 2초 동안 담아 둡니다(`ureq`). |
| `src/main.rs` | 명령과 옵션(clap)입니다. 명령마다 아래 모듈을 부르고 결과를 글이나 JSON으로 냅니다. |
| `src/check.rs` | `check`입니다. `pods.rs`와 `events.rs`의 진단을 줄로 적고 종료 코드를 정합니다. |
| `src/routes.rs` | `routes`입니다. `symbols.rs`로 데코레이터가 어느 패키지에서 왔는지 확인하고 엔드포인트를 모읍니다. |
| `src/info.rs` | `info`입니다. |
| `src/run.rs` | `run`과 `test`가 실행할 명령을 정합니다. |
| `src/process.rs` | 다른 프로그램을 시작하는 곳은 여기뿐입니다. 끝까지 기다리는 실행과, 터미널을 넘겨주고 시그널을 전달하며 종료 코드를 돌려주는 실행(`run`, `test`)이 있습니다. Unix와 Windows의 차이는 여기서 `cfg`로 나눕니다. |
| `src/watch.rs` | 어떤 파일의 변화가 다시 띄우기를 일으키는지 정하는 함수와 파일 감시(`notify`)입니다. |
| `src/image.rs`, `src/container.rs` | `image`와, `docker`·`podman` 명령입니다. `SPAKKY_DOCKER`로 실행 파일을 바꿉니다. |
| `catalog.toml`, `src/catalog.rs` | `catalog.toml`은 CLI가 정하는 것만 적습니다: 템플릿, 실행 종류, `generate`의 종류, 플러그인 카테고리. `src/catalog.rs`가 여기에 플러그인 목록을 합칩니다. |
| `plugins.json` | 실행 파일에 넣는 플러그인 목록입니다. `scripts/build_plugin_catalog.py`가 저장소의 패키지에서 만들고, 손으로 고치지 않습니다. |
| `src/listing.rs` | 플러그인 목록을 내려받고, 캐시하고, 받은 값을 검사합니다. |
| `src/installed.rs` | 프로젝트의 가상 환경에서 `spakky.plugins` entry point가 있는 배포 패키지를 찾습니다. |
| `src/settings.rs` | 설치된 플러그인의 설정 클래스에서 환경 변수 이름과 기본값 유무를 읽습니다. |
| `src/localized.rs` | 영어와 한국어로 적은 글(`{"en", "ko"}`)입니다. |
| `templates/`, `src/templates.rs` | `init`, `generate`, `image`가 쓰는 파일의 틀(minijinja)입니다. 실행 파일에 들어갑니다. 경로의 `__package__`는 패키지 이름, `__name__`은 파일 이름, `dot_`는 `.`으로 바뀌고 `.jinja`는 떨어집니다. |
| `src/layout.rs` | 만든 Python 파일의 줄을 맞춥니다. 틀에는 import, 함수 시그니처, 클래스 머리를 한 줄에 이름 하나씩 적어 두고, 한 줄(88자, `generate`는 프로젝트의 `[tool.ruff] line-length`)에 들어가면 한 줄로 합칩니다. |
| `src/plan.rs` | 쓸 파일을 모으고, 이미 있는 파일을 확인한 뒤에 쓰고, 실패하면 쓴 것을 지웁니다. |
| `src/init.rs`, `src/plugins.rs`, `src/generate.rs` | `init`, `add`·`remove`, `generate`입니다. |
| `src/manifest.rs` | `pyproject.toml`을 `toml_edit`로 읽고 고칩니다. `uv.lock`에서 설치된 패키지 이름과 버전을 읽습니다. |
| `src/envfile.rs` | `.env.example`의 패키지별 구간을 넣고 뺍니다. `.env`의 `이름=값`을 읽습니다. |
| `src/uv.rs` | `uv` 명령(`add`, `remove`, `run`, `--version`)을 만듭니다. `SPAKKY_UV`로 실행 파일을 바꿉니다. |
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
| `tests/events.rs` | 8 | 이벤트 흐름의 이동 대상, lens, 진단, 포커스, `@on_fault` 핸들러가 없는 이벤트에서 끝나는 되돌리기 순서, Aggregate의 `events`를 넘기는 `publish`에만 경고를 내지 않는 것 |
| `tests/server.rs` | 23 | LSP 요청과 응답, 초기화 옵션, 한국어 문구. 서버를 같은 프로세스에서 `Connection::memory()`로 띄웁니다. |
| `tests/shop.rs` | 2 | 주문 예제의 Pod 트리와 이벤트 흐름 JSON |
| `tests/projects.rs` | 4 | `pyproject.toml`에서 읽는 프로젝트와 애플리케이션 |
| `tests/cli.rs` | 10 | `--help`, `--version`, 종료 코드, `pods`·`events`의 출력이 라이브러리의 결과와 같은지, 명령 앞뒤의 `--timings` |
| `tests/catalog.rs` | 14 | `plugins.json`이 저장소의 `plugins/*`, `core/*`와 맞는지, 패키지마다 `spakky-plugin.toml`의 값과 같은지, `env`가 설정 클래스의 필드이고 `required`가 기본값 없는 필드와 같은지, 템플릿·실행 종류·`generate`의 종류·카테고리·패키지의 모든 글에 `en`과 `ko`가 있는지, 패키지의 카테고리가 `catalog.toml`에 있는지, 템플릿의 실행 종류가 목록에 있는지, `needs_service`가 붙은 패키지, `generate` 종류의 `category`와 템플릿·종류의 `icon` |
| `tests/listing.rs` | 12 | 내려받은 목록의 검사(버전 조건이나 옵션이 든 의존성, `core`를 자처하는 `community` 항목, 모르는 `schema`), 파일 주소와 로컬 HTTP 서버로 본 내려받기와 캐시, 캐시의 수명, 실패한 뒤 다시 시도하지 않는 시간, 전에 내려받아 둔 목록으로 돌아가는지, `--offline`, `catalog`·`add`·`remove`가 `community` 플러그인을 다루는 방식 |
| `tests/installed.rs` | 7 | `dist-info`만 손으로 만든 가상 환경에서 `spakky.plugins` entry point가 있는 패키지를 찾는지, `spakky-plugin.toml`이 없을 때 `METADATA`의 값만 내는지, `.pth`로 설치한 editable 패키지, `catalog --project`·`info`·`add`·`remove` |
| `tests/scaffold.rs` | 45 | `init`, `add`, `remove`, `generate`를 임시 폴더에서 `--no-sync`로 실행한 결과, `init`의 질문, 짧은 패키지 이름과 46자 패키지 이름에서 import가 접히는 자리, 만든 README의 실행 안내, `--path`가 패키지 밖일 때의 거부, 가상 환경이 없을 때 `uv`를 실행하지 않는지, `sqlalchemy`와 함께 들어가고 빠지는 `aiosqlite`, 출력의 `project`(이름)와 `directory`(절대 경로), `--path`에 `\`를 줘도 `files`가 `/`로 나오는지, `init --dry-run`이 파일을 쓰지 않고 만들 파일과 의존성을 내는지, `--contents`를 줬을 때만 파일 내용을 내는지, 이미 있던 폴더에서 `uv`가 실패했을 때 `uv`가 만든 `.venv`·`uv.lock`만 지우는지, `--python 3.012` 같은 버전의 거부 |
| `tests/run.rs` | 23 | `run --print`가 실행 종류와 옵션마다 내는 명령, `[tool.spakky.run]`이 없을 때의 오류, 가짜 `uv`로 본 `run`·`test`의 인자와 종료 코드, `SIGTERM`·`SIGINT` 전달, `--watch`의 종료, 표준 입력이 터미널일 때 `--watch`로 띄운 프로그램이 `SIGINT`를 한 번 받는지, `SIGTERM`을 무시하는 프로그램과 그 자식이 다시 띄우기 전에 모두 끝나는지 |
| `tests/watch.rs` | 5 | 다시 띄우는 파일과 무시하는 경로(`.venv`, `__pycache__`, `.git`, 에디터 임시 파일), 실행 중에 생기면 감시를 더하는 폴더 |
| `tests/check.rs` | 9 | `check`의 줄 형식, 요약, 종료 코드, `--strict`, `--json`, 진단마다 `code`와 `arguments`가 있는지, 진단이 `pods`의 `findings`와 이벤트 흐름의 진단과 같은지 |
| `tests/routes.rs` | 18 | `tests/routes/`의 Python 파일에서 읽은 HTTP·WebSocket·gRPC·CLI·이벤트·태스크 엔드포인트, 이름만 같은 데코레이터, `<dynamic>`, actuator 경로, 켰을 때만 나오는 `pods`·`mappings` |
| `tests/live_hover.rs` | 19 | 테스트가 띄운 가짜 actuator로 본 실행 중인 앱의 hover: Pod의 생성 시간과 주입, 아직 만들지 않은 Pod, 생성자 인자, 라우트의 요청 지표와 WebSocket, 이름이 맞지 않을 때의 문구, 한국어, 2초 안에 한 번만 읽는지, loopback이 아닌 주소와 닫힌 포트, 앱이 멈춘 뒤, `.env`의 base path |
| `tests/info.rs` | 8 | `uv.lock`이 있을 때와 없을 때의 패키지와 버전, 프로젝트 밖에서의 출력, `uv` 버전 |
| `tests/image.rs` | 17 | `image --no-build`와 `init --docker`가 쓰는 파일, `.dockerignore`가 `.env.*`를 빼고 `.env.example`을 남기는지, 이미 있는 `Dockerfile`, 가짜 엔진으로 본 `build`·`push`의 인자와 실패, 빈 `--tag`의 거부 |
| `tests/manifest.rs` | 7 | `remove --no-sync`가 뺀 줄과 그 줄의 주석만 지우는지(가운데·첫·마지막 원소, 한 줄 배열, 빈 줄로 떨어진 주석, 위아래가 빈 줄인 주석) |
| `tests/envfile.rs` | 6 | `.env.example`에 구간이 없거나 끝 표시가 없을 때 그대로 두는지, `\r\n` 보존, 사용자가 고친 구간 |
| `tests/naming.rs` | 6 | Python 키워드 이름(`None`, `True`, `import`)을 거부하거나, 만든 파일이 모두 파싱되는지 |
| `tests/symlinks.rs` | 7 | 끊어진 심볼릭 링크가 있는 자리에 `init --force`, `generate`, `add`, `image`가 쓰지 않는지, 프로젝트 폴더 자리의 끊어진 링크를 `init`이 지우지 않는지, `init --dry-run`도 그 자리에서 거부하는지 (Unix) |
| `tests/plan.rs` | 14 | 파일 쓰기 계획의 충돌 확인과 되돌리기, 새로 만든 상위 폴더까지 되돌리는지, `.env.example` 구간, 이름 변환, 한 줄에 들어가는 import·시그니처 합치기 |
| `tests/live.rs` | 15 (`#[ignore]`), 1 | 실제 `uv`와 PyPI로 템플릿 다섯, 플러그인 조합, `generate`의 모든 종류를 만들어 ruff, pyrefly, pytest, `spakky pods`를 돌립니다. `--no-sync`와 `--no-format`으로 만든 파일이 짧은 패키지 이름과 46자 패키지 이름에서 `ruff format --check`, `ruff check`를 통과하는지도 봅니다. `web` 프로젝트에서는 `spakky run`으로 띄운 서버가 `GET /greetings/Spakky`와 `/actuator/health`에 200으로 답하는지, `spakky test`와 `spakky check --strict`가 0으로 끝나는지, `spakky routes`와 `spakky info`가 프로젝트와 `uv.lock`에 맞는지, `spakky image`로 만든 이미지의 컨테이너가 답하는지, 그 이미지에 `.env.local`과 `.env.production`이 없는지 봅니다. 시작 검사는 `.env.example`을 `.env`로 복사한 뒤 진입 모듈을 import해 애플리케이션을 시작합니다(`minimal`은 `main()`을 부릅니다). 대상은 템플릿 다섯, 루트 `README.md`·`docs/guides/developer-tools.md`·이 문서의 코드 블록에 적힌 모든 `spakky init`·`add`·`remove`, 카탈로그 패키지 하나씩(`needs_service`가 있는 것만 뺍니다), `generate event-handler`가 알려 준 `spakky add event`를 따른 프로젝트, `sqlalchemy`를 넣었다 뺀 프로젝트입니다. 기본 실행에 드는 테스트 하나는 세 문서의 예제에 `needs_service` 패키지가 없는지 봅니다. |

테스트가 분석하는 예제 프로젝트는 `tests/library/`, `tests/routes/`, `tests/checks/`에 있습니다. 가짜 실행 파일을 쓰는 테스트(`run`, `test`, `image`)는 셸 스크립트라서 Unix에서만 돕니다.

`tests/live.rs`는 네트워크와 `uv`가 필요해서 기본 실행에서 빠집니다. 템플릿, `catalog.toml`, 패키지의 `spakky-plugin.toml`을 고치면 직접 실행합니다. 그 밖의 테스트는 네트워크를 쓰지 않습니다. 테스트가 띄우는 `spakky`에는 `SPAKKY_OFFLINE=1`이 걸려 있고, 목록 내려받기는 파일 주소와 테스트가 띄운 로컬 HTTP 서버로 확인합니다. 이미지 테스트는 Docker가 떠 있지 않으면 `--no-build`의 결과만 확인합니다.

```bash
cargo test --locked --test live -- --ignored
```

새 프로젝트는 `spakky-cli>=<이 버전>`을 요구합니다. 이 버전이 PyPI에 올라가기 전에는 wheel을 직접 만들어 `uv`가 찾게 합니다.

```bash
uv build --wheel --out-dir /tmp/spakky-wheels .
UV_FIND_LINKS=/tmp/spakky-wheels cargo test --locked --test live -- --ignored
```

아직 올리지 않은 프레임워크 패키지로 돌릴 때도 같은 변수를 씁니다. 저장소 루트에서 `uv build --all-packages --wheel --out-dir /tmp/spakky-wheels`로 wheel을 같은 폴더에 만들면 됩니다. 테스트는 `uv`를 그대로 부르므로 `UV_FIND_LINKS`가 `spakky init`의 `uv add`에도 전해집니다. 폴더의 wheel이 PyPI에 있는 것과 버전이 같으면 어느 쪽이 설치됐는지 `uv.lock`의 `source`로 확인합니다.

이 엔진은 Python으로 먼저 쓴 분석기를 옮긴 것이고, Python 구현은 모두 지웠습니다.
