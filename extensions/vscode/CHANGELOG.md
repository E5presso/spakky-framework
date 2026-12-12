# Changelog

Spakky VS Code 확장과 `spakky` CLI(0.2.2까지는 `spakky-analyzer`)의 변경 내역입니다. 두 도구는 같은 버전으로 함께 릴리스하고, 프레임워크 패키지의 버전과는 따로 올립니다.

## 0.5.2

- 워크스페이스 안에 있는 git worktree는 프로젝트로 읽지 않습니다. 저장소 안에 worktree가 여럿 있으면(예: `.claude/worktrees/` 아래에 에이전트가 만든 것) 그 안의 `pyproject.toml`까지 프로젝트로 세어, 서비스 10개짜리 모노레포에 worktree 12개가 있을 때 Dashboard가 "Reading the projects of this workspace…"에서 넘어가지 않았습니다. worktree 안의 `pyproject.toml`이나 `uv.lock`이 바뀌어도 프로젝트를 다시 읽지 않습니다.

## 0.5.1

- Dashboard가 띄우는 앱에 `UVICORN_HOST=127.0.0.1`도 함께 넣습니다. `.env`에 `UVICORN_HOST=0.0.0.0`이 있으면 live hover를 켠 앱의 `/actuator/pods`, `/actuator/mappings`가 같은 네트워크의 다른 컴퓨터에 열렸습니다. 앱을 네트워크에 열어야 하면 터미널에서 `spakky run --host 0.0.0.0`으로 띄웁니다.
- 프로젝트의 `spakky-cli`가 확장보다 오래되었으면 Run 같은 명령이 "프로젝트가 없다" 대신 업데이트 명령(`uv add --dev spakky-cli --upgrade-package spakky-cli`)을 알려 줍니다.
- Linux arm64판이 glibc 2.28 이상을 요구한다는 것을 README에 적었습니다.

## 0.5.0

- 에디터에서 띄운 앱이 실행 중이면 hover에 **Running application**(한국어: **실행 중인 앱**) 부분이 붙습니다. `@Pod` 클래스 위에는 실행 중인 컨테이너가 그 Pod를 만들었는지, 만드는 데 걸린 시간, 실제로 주입된 Pod가 나옵니다. 생성자 인자 위에는 그 자리에 들어간 Pod가, 라우트 데코레이터 위에는 실제로 등록된 경로와 요청 수, 5xx 수, 평균·최대 응답 시간이 나옵니다. `spakky-fastapi` 16.3.0 이상의 `/actuator/pods`, `/actuator/mappings`를 읽습니다.
- Dashboard가 시작하는 Task와 디버그 실행에만 `SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED=true`, `SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED=true`를 넣습니다. 터미널의 `spakky run`과 `spakky image`의 이미지에서는 두 경로가 꺼져 있습니다.
- language server가 `spakky/runningApps` 알림으로 실행 중인 앱의 주소를 받습니다. `127.0.0.1`, `[::1]`, `localhost` 주소만 읽습니다.
- 라우트 데코레이터 위에 경로와 핸들러를 보여 주는 hover가 생겼습니다.

## 0.4.0

- `spakky init [<이름>]`이 새 프로젝트를 만듭니다. 템플릿은 `web`(FastAPI), `cli`(Typer), `worker`(Celery), `minimal`이고, `--plugin`으로 플러그인을 함께 넣습니다. `pyproject.toml`, `README.md`, `.gitignore`, `.python-version`, `.env.example`, 레이어 폴더와 동작하는 예제, 테스트를 쓰고 `uv add`로 의존성을 설치합니다. `--no-sync`면 파일만 씁니다.
- `spakky add <플러그인>...`, `spakky remove <플러그인>...`이 `pyproject.toml`의 의존성과 `.env.example`의 환경 변수를 넣고 뺍니다.
- `spakky generate <종류> <이름>`(줄여서 `spakky g`)이 클래스 하나와 그 테스트를 만듭니다. 종류는 `entity`, `aggregate`, `value-object`, `domain-event`, `integration-event`, `usecase`, `command`, `query`, `repository`, `controller`, `grpc-controller`, `cli-controller`, `event-handler`, `task-handler`, `aspect`, `pod`, `configuration`, `plugin`입니다.
- `spakky catalog`가 템플릿, 플러그인, `generate`의 종류, 실행 종류(`asgi`, `celery`, `module`)를 나열합니다.
- `spakky run`이 `pyproject.toml`의 `[tool.spakky.run]`을 읽어 애플리케이션을 `uv run`으로 띄웁니다(`uvicorn`, `celery worker`, `python -m`). `--watch`는 소스가 바뀌면 다시 띄우고, `--print --json`은 실행할 명령을 실행하지 않고 냅니다. 종료 코드는 애플리케이션의 종료 코드입니다.
- `spakky test`가 `uv run pytest`를 실행합니다. `--watch`는 소스가 바뀌면 다시 실행합니다.
- `spakky check`가 Pod 주입과 이벤트 흐름의 진단을 `파일:줄:칸: severity: message`로 냅니다. 오류가 있으면 종료 코드 1이고, `--strict`면 경고도 1입니다. 에디터의 진단, `spakky pods`의 `findings`와 같은 분석 결과입니다.
- `spakky routes`가 소스를 import하지 않고 HTTP 라우트, WebSocket, gRPC rpc, CLI 명령, `@on_event`, `@task`, `@schedule` 메서드를 나열합니다.
- `spakky info`가 프로젝트의 이름, 패키지, 실행 대상, Python 버전, `uv.lock`의 Spakky 패키지 버전, CLI와 uv의 버전을 냅니다.
- `spakky image`가 `Dockerfile`과 `.dockerignore`가 없으면 만들고 `docker build`(또는 `--engine podman`)를 실행합니다. `spakky init --docker`는 프로젝트를 만들 때 같은 파일을 씁니다.
- `spakky add sqlalchemy`와 `spakky init --plugin sqlalchemy`가 SQLite 드라이버 `aiosqlite`를 함께 넣고, `.env.example`에 프로젝트 폴더의 SQLite 파일에 연결하는 문자열을 적습니다. `.env.example`을 `.env`로 복사하면 데이터베이스 서버 없이 시작합니다. `spakky remove sqlalchemy`는 `aiosqlite`도 뺍니다.
- `spakky catalog`가 시작할 때 서버에 연결하는 플러그인(`redis`, `rabbitmq`, `kafka`)을 `needs a running redis`처럼 표시하고, `--json`에서는 `needs_service`로 냅니다.
- `spakky init`, `add`, `remove`, `generate`, `run --print`, `image`의 `--json` 출력이 프로젝트 이름을 `project`로, 프로젝트 폴더의 절대 경로를 `directory`로 냅니다. `run --print --json`은 `cwd`, `kind`, `target` 대신 `directory`와 `run`(`kind`, `target`)을 냅니다.
- `spakky init`이 만든 프로젝트의 `README.md`는 `uv run spakky run`, `uv run spakky test`, `uv run spakky check`로 안내하고, 개발 의존성을 `spakky-cli>=0.4.0`으로 적습니다.
- `spakky --help`, `spakky <명령> --help`, `spakky --version`이 됩니다.
- `pods`, `events`의 JSON 출력과 `serve`의 동작은 전과 같습니다. `--timings`도 0.3.0처럼 명령 앞(`spakky --timings pods .`)과 뒤(`spakky pods . --timings`) 어디에나 쓸 수 있습니다. 인자가 틀렸을 때 stderr에 쓰는 사용법 문구는 바뀌었습니다.
- `spakky init --dry-run`이 파일을 쓰지 않고 만들 폴더, 파일, 의존성을 냅니다. `spakky catalog --json`은 템플릿과 종류에 `icon`을, 플러그인과 `generate`의 종류에 `category`를, 템플릿에 `title`과 `example`을, 실행 종류에 `summary`를 더 냅니다.
- VS Code 확장에 명령 `Spakky: New Project...`가 생겼습니다. 이름, 템플릿, 플러그인, Python 버전, 위치를 고르는 화면이고, `spakky init --dry-run`이 낸 파일과 의존성을 만들기 전에 보여줍니다. 만든 뒤에는 새 창에서 열기, 현재 창에서 열기, 워크스페이스에 추가 가운데 하나를 고르거나, 바로 애플리케이션 실행, 클래스 만들기, Plugins 뷰 열기로 넘어갑니다.
- VS Code 확장의 Spakky 사이드바에 **Dashboard**, **Endpoints**, **Plugins** 뷰가 생겼습니다. Dashboard는 프로젝트마다 Python과 Spakky 버전, 애플리케이션의 상태(Stopped, Starting, Running, Failed), `spakky check`의 결과를 보여주고, 시작, `--watch`로 시작, 디버그, 중지, 다시 시작, 테스트 실행, 이미지 빌드 버튼을 둡니다. 디버그는 `spakky run --print --json`으로 debugpy 구성을 만들어서 `launch.json`이 없어도 됩니다.
- Endpoints 뷰는 `spakky routes`의 결과를 HTTP, WebSocket, gRPC, CLI, Events, Tasks, Schedules로 묶고, 필터와 핸들러로 가기, 실행 중일 때 브라우저에서 열기와 curl 복사를 둡니다.
- Plugins 뷰는 `spakky catalog`의 플러그인을 분류별로 보여주고 줄에서 `spakky add`와 `spakky remove`를 실행합니다. 명령 `Spakky: Add Plugins...`는 여러 개를 한 번에 넣습니다.
- 탐색기의 폴더 우클릭 메뉴 **Spakky: New...**와 같은 이름의 명령이 `spakky generate`의 18가지 종류로 클래스를 만듭니다. 이름을 적는 동안 만들 파일이나 CLI의 오류 문구를 보여주고, 만든 파일을 엽니다.
- `spakky check --json`이 진단마다 규칙 이름 `code`(`missing-pod`, `ambiguous-injection`, `pod-cycle`, `event-cycle`, `unreadable-emission`, `no-receiver`, `no-fault-handler`)와 문장에 들어간 값 `arguments`를 더 냅니다. `spakky init --dry-run --json`에 `--contents`를 주면 쓸 파일의 내용을 `contents`로 냅니다.
- New Spakky Project 화면의 Preview가 Files, Packages, pyproject.toml 탭으로 나뉘고, 파일을 누르면 들어갈 내용을 보여줍니다. 템플릿 카드에 예제 코드의 구조를 그린 그림이 생겼고, 플러그인 분류마다 색이 붙었습니다. **Create Project**는 화면 아래에 고정된 줄로 옮겼습니다. 만드는 동안에는 단계별 진행 목록이 나옵니다.
- 표시 언어가 한국어면 템플릿, 플러그인, `generate` 종류의 설명과 플러그인 분류의 이름도 한국어로 나옵니다. `spakky catalog --json`이 낸 `{"en", "ko"}` 가운데 표시 언어의 것을 고르고, 분류의 이름과 아이콘도 `catalog.categories`에서 읽습니다.
- Plugins 뷰와 New Spakky Project 화면이 커뮤니티 플러그인(`publisher`가 `community`)을 아이콘과 `community`라는 말로 표시하고, 넣으면 Spakky 프로젝트가 검증하지 않았다고 알립니다. Plugins 뷰의 **Available** 줄 툴팁에는 플러그인 목록을 어디서 읽었는지(내려받은 것, 전에 받아 둔 것, `spakky`에 든 것)와 내려받지 못한 이유가 나옵니다. 목록에 없어도 프로젝트의 가상 환경에 설치된 플러그인은 **Installed**에 나옵니다.
- `spakky init --template event`가 생겼습니다. Aggregate `Order`가 적어 둔 도메인 이벤트 `OrderPlaced`를 `@UseCase`가 발행하고 `@EventHandler`가 받는 FastAPI 앱이고, 플러그인은 `mediator`와 `fastapi`입니다. New Spakky Project 화면의 템플릿 카드도 다섯 장이 됩니다.
- New Spakky Project 화면의 템플릿 카드가 그림이 위, 제목과 실행 방식이 아래인 모양이 되고 다섯 장이 한 줄에 놓입니다. Dashboard는 Python, Spakky, Plugins 줄을 없애고 프로젝트 줄에 `Python 3.12 · Spakky 16.0.0`으로 적습니다. 플러그인 이름은 프로젝트 줄의 툴팁에 나옵니다.
- `spakky events`와 `spakky check`가 `@UseCase`의 `execute` 메서드도 이벤트 흐름이 시작하는 곳으로 봅니다(전에는 `run`만). `for event in order.events:` 안의 `publish(event)`에는 이벤트 타입을 읽을 수 없다는 경고를 내지 않습니다.
- Dashboard의 Check 줄이 진단을 `No pod: IPaymentGateway`처럼 짧게 적고 문장 전체는 툴팁에 둡니다. 표시 언어가 한국어면 한국어로 나옵니다. Endpoints 뷰의 줄은 경로로 시작하고 메서드가 그 뒤에 옵니다.
- 설정 `spakky.run.envFile`과 `spakky.run.port`가 생겼습니다.
- 확장이 Python 파일을 열 때뿐 아니라 워크스페이스에 `pyproject.toml`이 있을 때도 켜집니다.
- 시작하기 화면(`Spakky: Get Started`)이 아홉 단계가 됐습니다. 프로젝트 만들기, 플러그인 넣기, 클래스 만들기, 실행과 디버그가 앞에 들어갑니다.

## 0.3.0

- 실행 파일 이름을 `spakky-analyzer`에서 `spakky`로 바꿉니다. 명령은 `spakky serve`, `spakky pods <폴더>`, `spakky events <폴더>`이고 동작은 전과 같습니다. `spakky-analyzer`라는 이름의 실행 파일은 더 내지 않습니다.
- PyPI 패키지 이름을 `spakky-analyzer`에서 `spakky-cli`로 바꿉니다. 프로젝트에서는 `uv remove --dev spakky-analyzer` 뒤에 `uv add --dev spakky-cli`를 실행합니다. PyPI는 프로젝트 이름을 바꿀 수 없어서 이름을 옮기는 방식으로 합니다. PyPI의 `spakky-analyzer` 0.3.0은 코드 없이 `spakky-cli`에 의존하기만 하는 패키지이고, 이 이름으로는 그 뒤에 새 버전이 나오지 않습니다. `spakky-analyzer`를 그대로 둔 프로젝트도 0.3.0으로 올리면 `spakky-cli`가 함께 설치되어 `spakky` 실행 파일이 생깁니다.
- 확장은 워크스페이스의 `.venv/bin/spakky`(Windows는 `.venv\Scripts\spakky.exe`)와 확장에 든 `bin/spakky`를 찾습니다. `.venv`에 `spakky-analyzer`만 있으면 확장에 든 실행 파일을 씁니다.
- 설정 `spakky.languageServer.command`에 `spakky-analyzer`의 경로를 적어 두었으면 `spakky`의 경로로 고칩니다.

## 0.2.2

- 주입 후보를 애플리케이션별로 셉니다. 서비스 다섯 개가 공용 패키지의 인터페이스를 하나씩 구현한 워크스페이스에서 "... 타입을 제공하는 Pod가 5개입니다" 오류가 나던 문제를 고칩니다. `pyproject.toml`이 있는 폴더를 프로젝트로, 다른 프로젝트가 의존하지 않는 프로젝트를 애플리케이션으로 보고, 애플리케이션과 그 `dependencies`·`optional-dependencies`가 닿는 프로젝트의 Pod만 후보로 셉니다.
- Pod 순환은 한 컨테이너가 순환의 주입을 모두 할 때만 알립니다. 컨테이너는 애플리케이션 하나이고, 애플리케이션을 나눌 수 없으면 워크스페이스 전체입니다.
- 그 타입의 Pod가 자기 자신뿐인 애플리케이션은 그 Pod를 쓰지 않는 것으로 봅니다. 그 애플리케이션에서는 같은 타입을 감싸는 Pod가 자기 자신을 받는다는 순환 오류를 내지 않습니다.
- 여러 애플리케이션이 함께 쓰는 프로젝트의 Pod가 애플리케이션마다 다른 Pod를 받으면 힌트에 `← 애플리케이션마다 다른 Pod (N개)`라고 적습니다.
- `src/` 아래의 `test_*.py`, `*_test.py`를 테스트 파일로 보지 않습니다. `src/.../send_invoice_test.py`에 선언한 유스케이스에 "제공하는 Pod가 없습니다" 경고가 나던 문제를 고칩니다.

## 0.2.1

- VS Code의 표시 언어가 한국어면 시작하기 화면(`Spakky: Get Started`)의 다섯 단계 본문도 한국어로 나옵니다. 0.2.0에서는 제목과 설명만 한국어였습니다.

## 0.2.0

- 생성자 인자 뒤에 주입될 Pod를 인레이 힌트로 적습니다(`clock: IClock ← SystemClock`). `editor.codeLens`를 꺼 둔 에디터에서도 보입니다. 이름을 `Ctrl`/`Cmd`-클릭하면 그 Pod로 갑니다. 설정 `spakky.injections.display`(`inlayHint`, `codeLens`, `both`, `off`)로 적는 곳을 바꿉니다. 기본값이 `inlayHint`라서 인자 윗줄의 CodeLens는 기본으로 나오지 않습니다.
- `editor.codeLens`가 꺼져 있으면 한 번 알리고, Python 파일에서만 켜는 버튼을 줍니다.
- **Pods** 뷰를 서비스, 종류(Use Cases, Repositories 등), 이름순으로 정리합니다. 서비스는 가장 가까운 `pyproject.toml`이 있는 폴더입니다(`apps/billing`). 전에는 워크스페이스 바로 아래 폴더라서 `apps` 하나에 모든 Pod가 한 줄로 나왔습니다.
- **Pods** 뷰가 테스트와 예제의 Pod를 숨깁니다. 뷰 제목의 플라스크 버튼으로 켭니다. 주입 문제가 있는 서비스, 종류, Pod에는 문제 수가 붙습니다.
- 명령 `Spakky: Find Pod...`가 Pod를 이름, 종류, 서비스로 찾습니다.
- 상태 표시줄에 Pod 수와 Spakky 오류·경고 수를 보여줍니다. 누르면 Pods 뷰가 열립니다.
- 명령 `Spakky: Get Started`가 다섯 단계의 시작하기 화면을 엽니다.
- VS Code의 표시 언어가 한국어면 CodeLens, 인레이 힌트, hover, 진단, Pods 뷰, Event Flow 패널, 명령 이름, 설정 설명이 한국어로 나옵니다.
- `spakky-analyzer pods`의 Pod마다 `test`가 붙고, `service`가 가장 가까운 `pyproject.toml` 폴더의 경로로 바뀝니다. `spakky-analyzer events`의 `service`도 같습니다.

## 0.1.2

- 테스트와 예제 폴더(`tests/`, `test/`, `examples/`, `test_*.py`, `*_test.py`, `conftest.py`)의 Pod를 애플리케이션 코드의 주입 후보에서 뺍니다. 테스트용 가짜 Pod 때문에 "N pods provide ..." 오류가 나던 문제를 고칩니다.
- 테스트와 예제 파일 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단을 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.

## 0.1.1

- VS Code Marketplace에 게시하는 첫 버전입니다. 기능은 0.1.0과 같습니다.

## 0.1.0

- 생성자 위 CodeLens와 hover로 어떤 Pod가 주입되는지, 그 이유를 보여줍니다.
- 주입할 Pod가 없거나 후보가 여럿인 곳, Pod 순환, 이벤트 순환을 진단으로 알립니다.
- **Pods** 뷰에서 프로젝트의 Pod를 stereotype별로 찾아봅니다.
- **Event Flow** 패널이 핸들러의 앞 단계와 뒤 단계, 실패했을 때 실행되는 `@on_fault` 핸들러를 보여줍니다.
- `spakky-analyzer events <폴더>`가 같은 이벤트 흐름을 JSON으로 냅니다.
