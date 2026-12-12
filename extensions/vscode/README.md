![Spakky for VS Code](images/banner.png)

# Spakky for VS Code

[시작하기](#시작하기) · [문서](https://framework.spakky.com/guides/developer-tools/) · [변경 내역](CHANGELOG.md)

[Spakky](https://framework.spakky.com/) 프로젝트를 만들고, 플러그인을 넣고 빼고, 클래스를 만들고, 애플리케이션을 띄우고 디버그하는 일을 에디터에서 합니다. 어느 Pod가 어느 생성자 인자에 주입되는지, 이벤트를 누가 발행하고 누가 받는지도 에디터에서 보여줍니다. 화면은 모두 Rust로 쓴 `spakky` CLI를 불러서 그 `--json` 출력을 보여줍니다. 그래서 터미널에서 `spakky init`, `spakky add`, `spakky generate`, `spakky run`을 실행한 것과 결과가 같습니다. 분석은 소스를 실행하지 않고 읽어서 하고, 파일을 저장할 때마다 다시 합니다.

## 시작하기

1. 이 확장을 설치합니다. 확장에는 `spakky` 실행 파일이 들어 있습니다(Linux x64·arm64, macOS x64·arm64, Windows x64). Linux arm64판의 실행 파일은 glibc 2.28 이상(Ubuntu 20.04, Debian 10 이상)에서 돕니다.
2. 프로젝트가 없으면 명령 `Spakky: New Project...`로 만듭니다. 프로젝트를 만들고 플러그인을 넣고 빼려면 [uv](https://docs.astral.sh/uv/)가 `PATH`에 있어야 합니다.
3. 프로젝트가 있으면 그 폴더를 엽니다. 확장은 Python 파일을 열 때와, 워크스페이스에 `pyproject.toml`이 있을 때 켜집니다.
4. 프로젝트와 같은 버전의 `spakky`를 쓰려면 프로젝트에 설치합니다. 확장은 워크스페이스의 `.venv`에 있는 실행 파일을 먼저 씁니다. `spakky init`이 만든 프로젝트에는 이미 들어 있습니다.

```bash
uv add --dev spakky-cli
```

## 프로젝트를 만듭니다

![New Spakky Project 화면](images/feature-new-project.png)

명령 `Spakky: New Project...`가 **New Spakky Project** 화면을 엽니다. 폴더를 열지 않은 창의 탐색기와 Dashboard 뷰의 제목 줄에도 같은 버튼이 있습니다.

- 화면은 폼 하나이고 세 부분으로 나뉩니다. **1 Basics**에서 프로젝트 이름, Python 패키지 이름, Python 버전, 만들 위치를 적습니다. **2 Template**에서 `web`, `cli`, `worker`, `event`, `minimal` 가운데 하나를 고릅니다. 카드 다섯 장은 한 줄에 놓이고, 화면이 좁으면 줄을 바꿉니다. 카드 위쪽의 그림은 그 템플릿의 예제 코드가 어떤 클래스로 이어지는지 보여줍니다(`web`은 `@ApiController` 아래에 `@UseCase`, `minimal`은 컨테이너 안의 `@UseCase` 하나). `event`는 `@UseCase` 아래의 `@EventHandler` 앞에 꺾은선 대신 번개 표시가 붙습니다. 호출이 아니라 이벤트로 이어진다는 뜻입니다. 그림 아래에는 무엇을 만드는 템플릿인지(`HTTP API with FastAPI`)와 실행 방식(`Served by uvicorn`)이 적혀 있습니다. **3 Plugins and options**에서 플러그인과 `Dockerfile`을 쓸지 고릅니다. 다 채운 부분은 번호가 체크 표시로 바뀝니다.
- 플러그인은 분류마다 색이 있습니다(Web은 파랑, Data는 초록). 분류의 이름과 순서는 `spakky catalog`가 정합니다. 분류 이름 앞의 점, 고른 칩의 테두리, Preview의 의존성 칩이 같은 색입니다. 색만으로 구분하지 않도록 고른 칩에는 체크 표시가 붙고, 고대비 테마에서는 테두리가 굵어집니다. 칩에 마우스를 올리거나 화살표 키로 옮기면 칩 목록 아래에 그 플러그인의 설명, PyPI 패키지 이름, 함께 들어오는 core 패키지, 필요한 서버가 나옵니다. 자물쇠는 템플릿이 넣는 플러그인(`web`의 `fastapi`)이라 뺄 수 없다는 뜻이고, 서버 아이콘은 시작할 때 서버에 연결하는 플러그인(`redis`, `rabbitmq`, `kafka`)이라는 뜻입니다. 그런 플러그인을 고르면 같은 자리에 먼저 띄워 둘 서버 이름이 나옵니다. 커뮤니티 플러그인의 칩에는 물음표가 든 방패 아이콘이 붙고, 고르면 Spakky 프로젝트가 검증하지 않았다는 문구가 같은 자리와 다 만든 뒤의 화면에 나옵니다.
- 오른쪽 **Preview**는 고른 값으로 `spakky init --dry-run --contents --json`을 실행한 결과이고 탭이 셋입니다. **Files**는 쓸 파일의 트리이고, 파일을 누르면 그 파일에 들어갈 내용이 줄 번호와 함께 옆에 나옵니다(처음에는 `main.py`). **Packages**는 실행 의존성과 개발 의존성입니다. **pyproject.toml**은 쓰게 될 `pyproject.toml`입니다. 의존성의 버전 범위는 프로젝트를 만들 때 uv가 적으므로 미리 보기에는 이름만 있습니다. `__init__.py`는 트리에서 빼고 아래에 `+ 7 __init__.py files`처럼 수만 적습니다. 플러그인을 켜거나 끄면 새로 생긴 의존성과 파일이 잠깐 강조됩니다(운영체제의 동작 줄이기 설정을 켜면 강조하지 않습니다). `spakky.languageServer.command`로 `--contents`가 없는 예전 `spakky`를 쓰고 있으면 파일 트리와 의존성만 나옵니다.
- 화면 아래의 줄은 스크롤해도 그대로 있습니다. 왼쪽에 템플릿, 플러그인 수, 파일 수, 만들 폴더가 적히고 오른쪽 끝에 **Create Project**가 있습니다. 이름이 틀렸거나 폴더가 이미 있으면 CLI의 오류 문구가 버튼 왼쪽과 Preview에 나오고 버튼이 꺼집니다.
- **Create Project**를 누르면 `spakky init`이 파일을 쓰고 `uv add`로 의존성을 설치합니다. 그동안 파일 쓰기, 의존성 설치, 개발 의존성 설치, ruff 포맷의 네 단계가 어디까지 갔는지와 걸린 시간이 나오고, 그 아래에 uv의 출력이 이어집니다. 단계는 uv의 출력에서 `Installed 10 packages` 같은 줄을 세어 넘깁니다. 아래 줄의 **Cancel**이 명령을 멈춥니다.
- 다 만들면 왼쪽에 끝난 단계와 걸린 시간이, 오른쪽에 만든 파일이 남습니다. 아래 줄에서 **Open in New Window**, **Open in This Window**, **Add to Workspace** 가운데 하나를 고릅니다. **Next steps**의 **Run Application**, **New...**, **Open Plugins**는 프로젝트를 이 창에서 먼저 연 다음 그 일을 합니다(폴더가 열려 있지 않은 창이면 그 창에서 열고, 열려 있으면 워크스페이스에 더합니다). 실패하면 CLI의 오류 문구, 실패한 단계, uv의 출력과 **Back to the Form**, **Show Output**이 나옵니다. 만들다가 취소하면 그때까지 쓴 파일이 남을 수 있고, 화면이 그 사실을 알려 줍니다.

## 애플리케이션을 띄우고 엔드포인트를 봅니다

![Dashboard와 Endpoints 뷰](images/feature-dashboard.png)

활동 표시줄의 **Spakky**에 **Dashboard**와 **Endpoints** 뷰가 있습니다. 프로젝트는 `pyproject.toml`에 `[tool.spakky]`가 있는 폴더이고, 모노레포면 프로젝트마다 한 줄씩 나옵니다. 워크스페이스 폴더가 git 저장소의 루트이고 그 안에 `git worktree add`로 만든 worktree가 있으면(예: `.claude/worktrees/agent-1`), 그 worktree 안의 프로젝트는 같은 프로젝트의 복사본이므로 세지 않습니다.

- 프로젝트 줄에는 이름 옆에 `spakky info --json`이 낸 Python 버전과 Spakky 버전이 적힙니다(`shop` `Python 3.12 · Spakky 16.0.0`). 마우스를 올리면 프로젝트 버전, 폴더, Python 버전을 정한 파일, 설치된 플러그인 이름이 나옵니다. `uv.lock`의 `spakky-cli` 버전이 에디터가 쓰는 `spakky`와 다르거나 Spakky 패키지들의 버전이 서로 다르면 프로젝트 아래 맨 위에 경고 줄이 붙습니다.
- 애플리케이션 줄(`shop.main:api`)은 상태를 보여줍니다: Stopped, Starting, Running, `Failed (exit code 3)`. 줄의 버튼으로 시작, `--watch`로 시작, 디버그, 중지, 다시 시작을 합니다. 시작은 `spakky run`을 VS Code 터미널에 Task로 띄우고, ASGI 애플리케이션은 포트가 열리면 Running이 되면서 바로 아래에 주소 줄(`http://127.0.0.1:8000`)이 생깁니다. 주소 줄을 누르면 브라우저에서 엽니다. 상태 표시줄 왼쪽에도 실행 중인 애플리케이션이 나옵니다.
- 디버그는 `launch.json` 없이 됩니다. 확장이 `spakky run --print --json`으로 모듈, 인자, 환경 변수 파일, 시작 폴더를 받아 debugpy 구성을 만듭니다. Python Debugger 확장(`ms-python.debugpy`)이 없으면 설치를 안내합니다.
- **Check** 줄은 `spakky check --json`의 결과입니다(`1 warning`). 펼치면 진단이 한 줄씩 나옵니다. 줄에는 규칙과 대상(`No pod: IPaymentGateway`), 파일과 줄 번호가 적히고, 마우스를 올리면 문장 전체가 나옵니다. 누르면 그 줄로 갑니다. **Tests**는 `spakky test`를, **Container image**는 `spakky image`를 터미널에서 실행합니다. 테스트 목록은 Python 확장의 테스트 탐색기가 보여주므로 여기에는 실행 버튼만 둡니다.
- **Endpoints** 뷰는 `spakky routes --json`을 HTTP, WebSocket, gRPC, CLI, Events, Tasks, Schedules로 묶어 보여줍니다. 줄은 경로로 시작하고 그 뒤에 HTTP 메서드와 핸들러 이름이 붙습니다(`/orders` `GET · list_orders`). 경로가 같은 칸에서 시작하므로 `/orders`와 `/orders/{order_id}`가 위아래로 맞고, 메서드는 줄 앞의 아이콘으로도 구분됩니다. 마우스를 올리면 `OrderController.list_orders`와 파일, 줄 번호가 나옵니다. 줄을 누르면 핸들러로 갑니다. 플러그인이 등록한 경로(`spakky-fastapi`의 `/actuator/health`)는 프로젝트의 경로 아래 **Provided by spakky-fastapi** 묶음에 접혀 있습니다. 애플리케이션이 실행 중이면 HTTP 줄에서 **Open in Browser**와 **Copy as curl**을 쓸 수 있습니다. 제목 줄의 필터는 메서드, 경로, 핸들러, 파일 이름으로 거릅니다(`get orders`). 파일을 저장하면 다시 읽습니다.
- Dashboard에서 시작한 앱이 실행 중이면 hover에 **Running application** 부분이 붙습니다. `@Pod` 클래스 위에서는 만들어졌는지와 걸린 시간(`Created in 2.1 ms.`), 생성자 인자마다 실제로 주입된 Pod가, 생성자 인자 위에서는 그 자리에 주입된 Pod가, 라우트 데코레이터 위에서는 실제 등록 경로와 요청 수·5xx 수·평균·최대 응답 시간(`GET: 2 requests, 0 server errors (5xx), average 3.1 ms, max 4.2 ms`)이 나옵니다. 이를 위해 Dashboard가 시작하는 Task와 디버그 실행에만 `SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED=true`, `SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED=true`를 넣어 `spakky-fastapi`의 `/actuator/pods`, `/actuator/mappings`를 켭니다. 터미널의 `spakky run`, `.env.example`, `spakky image`의 이미지에서는 꺼져 있습니다. 두 경로가 같은 네트워크의 다른 컴퓨터에 열리지 않도록, Dashboard는 `UVICORN_HOST=127.0.0.1`도 함께 넣습니다. 그래서 `.env`에 `UVICORN_HOST=0.0.0.0`이 있어도 Dashboard가 띄운 앱은 이 컴퓨터에서만 열립니다. 앱을 네트워크에 열어야 하면 터미널에서 `spakky run --host 0.0.0.0`으로 띄우세요. 그 앱에는 live hover가 붙지 않습니다. 앱이 멈추거나 0.5초 안에 답하지 않으면 이 부분 없이 원래 hover만 나옵니다.
- `[tool.spakky.run]`이 없는 프로젝트는 애플리케이션 줄에 `not set up`이라고 적히고 `pyproject.toml`을 여는 버튼이 나옵니다.

## 플러그인을 넣고 뺍니다

![Plugins 뷰](images/feature-plugins.png)

**Plugins** 뷰의 **Installed**는 프로젝트에 들어 있는 패키지를 한 목록으로 보여줍니다. 고른 플러그인이 위에 있고 core 패키지가 그 아래에 흐리게 나오며, 줄마다 버전이 적힙니다. `pyproject.toml`에는 없고 다른 패키지를 따라 들어온 것은 `16.0.0 · transitive`라고 적습니다. **Available**은 아직 없는 플러그인을 분류(Web, CLI, Data, Messaging, Security, Observability, AI Agents, Core)별로 묶습니다. 줄에 마우스를 올리면 설명, PyPI 링크, 함께 들어오는 core 패키지, 필요한 서버, 환경 변수 목록이 나옵니다.

- 플러그인 목록은 `spakky`가 `https://framework.spakky.com/catalog/v1/plugins.json`에서 내려받고, 받지 못하면 전에 받아 둔 것이나 `spakky`에 들어 있는 것을 씁니다. **Available** 줄에 마우스를 올리면 어느 목록인지 나오고, 내려받지 못했으면 그 이유도 나옵니다. 설정이나 환경 변수는 [`spakky` CLI의 README](https://github.com/E5presso/spakky-framework/blob/main/extensions/spakky-cli/README.md)에 있습니다.
- Spakky 저장소 밖에서 낸 플러그인(커뮤니티 플러그인)은 줄 앞에 물음표가 든 방패 아이콘이 붙고 줄에 `community`라고 적힙니다. Spakky 프로젝트가 검증하지 않은 패키지라는 뜻이고, 넣으면 그 사실을 알림으로 한 번 더 알립니다.
- 목록에는 없지만 프로젝트의 가상 환경에 설치된 플러그인(`spakky.plugins` entry point가 있는 패키지)도 **Installed**에 나옵니다. `spakky catalog --project`가 찾아 줍니다.

- 줄의 `+`는 `spakky add`를, 휴지통은 `spakky remove`를 실행합니다. 빼기 전에 확인을 받습니다.
- 명령 `Spakky: Add Plugins...`는 아직 없는 플러그인을 여러 개 골라 한 번에 넣습니다.
- 넣으면 `.env.example`에 적힌 환경 변수 수를 알립니다. 빼면 함께 들어왔던 core 패키지 가운데 남긴 것(`spakky-data, spakky-domain`)을 알리고, 소스에 남은 `spakky.plugins.<이름>` import는 직접 지워야 한다고 알립니다.

## 클래스를 만듭니다

![Spakky: New... 목록](images/feature-generate.png)

탐색기에서 폴더를 우클릭하면 **Spakky: New...** 하위 메뉴가 나옵니다. 명령 `Spakky: New...`는 같은 목록을 Quick Pick으로 엽니다. 종류는 `spakky generate`의 18가지이고 Domain, Application, Interfaces, Infrastructure, Plugin으로 묶여 있습니다.

- 이름을 적는 동안 `spakky generate --dry-run --json`이 만들 파일을 입력 아래에 적습니다(`Creates Order: src/shop/domain/models/order.py, tests/domain/models/test_order.py`). 이름이 틀렸거나 파일이 이미 있으면 CLI의 오류 문구가 나옵니다.
- 우클릭한 폴더가 그 종류를 둘 수 있는 곳이면 `--path`로 넘겨 그 폴더에 만들고, 아니면 그 종류의 기본 위치에 만듭니다.
- 만든 뒤에는 만든 파일을 엽니다.
- 종류에 필요한 플러그인이 프로젝트에 없으면(`grpc-controller`와 `spakky-grpc`) 오류 알림에 **Add Plugin** 버튼이 나옵니다.

## 주입되는 Pod를 인자 옆에서 봅니다

![생성자 인자 뒤의 인레이 힌트와 hover](images/feature-injection.png)

생성자 인자마다 그 뒤에 주입될 Pod가 인레이 힌트로 적힙니다: `storage: IBlobStorage ← S3BlobStorage`. 힌트의 이름을 `Ctrl`/`Cmd`-클릭하면 그 Pod의 선언으로 갑니다. 인자에 마우스를 올리면 그 Pod를 고른 이유와 선언 위치가 나오고, 위치를 누르면 그 줄로 갑니다. **Go to Implementations**와 **Find All References**는 인자에서 Pod로, Pod에서 주입되는 곳으로 이동합니다. Pod 선언 위에는 CodeLens `pod: injected into 4 places`가 붙습니다.

- 인레이 힌트는 VS Code 설정 `editor.inlayHints.enabled`가, CodeLens는 `editor.codeLens`가 켜져 있어야 보입니다. `editor.codeLens`가 꺼져 있으면 확장이 한 번 알리고, Python 파일에서만 켜는 버튼을 줍니다.
- 설정 `spakky.injections.display`를 `codeLens`로 두면 주입될 Pod를 인자 윗줄의 CodeLens(`storage ← S3BlobStorage`)로 적습니다. `both`는 둘 다, `off`는 둘 다 끕니다.

## 주입 오류와 순환을 그 줄에 표시합니다

![Problems 패널의 Pod 순환과 이벤트 순환](images/feature-diagnostics.png)

제공하는 Pod가 둘 이상이라 고를 수 없는 인자, 제공하는 Pod가 없는 인자, Pod 순환 의존, 이벤트 순환을 원인이 되는 줄에 표시합니다. 순환 진단에는 순환의 다른 구성원이, 고를 수 없는 주입에는 후보 Pod가 관련 정보로 붙어 있어 Problems 패널에서 바로 이동합니다. 고를 수 없는 주입에는 후보 하나에 `@Primary()`를 붙이는 Quick Fix가 있습니다.

테스트와 예제의 Pod(`tests/`, `test/`, `examples/` 폴더, `conftest.py`, `src/` 밖의 `test_*.py`, `*_test.py`)는 애플리케이션 코드의 주입 후보로 세지 않습니다. `src/` 아래의 `send_invoice_test.py`처럼 이름에 test가 든 파일은 애플리케이션 코드로 봅니다. 테스트와 예제 파일 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단도 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.

애플리케이션마다 컨테이너가 따로 뜨는 워크스페이스에서는 주입 후보를 애플리케이션별로 셉니다. `pyproject.toml`이 있는 폴더가 프로젝트이고, 다른 프로젝트가 의존하지 않는 프로젝트가 애플리케이션입니다. 애플리케이션의 컨테이너에는 그 애플리케이션과, 그 `pyproject.toml`의 `dependencies`·`optional-dependencies`를 따라가 닿는 프로젝트의 Pod만 들어갑니다. 예를 들어 `apps/billing`과 `apps/refund`가 `libs/ports`의 `ILedger`를 하나씩 구현하면, `apps/billing`의 유스케이스에는 `apps/billing`의 구현 하나만 후보입니다. 두 애플리케이션이 함께 쓰는 `libs/ports` 안의 Pod가 `ILedger`를 받으면 힌트에 `← 애플리케이션마다 다른 Pod (2개)`라고 적습니다. 프로젝트에 들지 않는 파일의 Pod는 모든 애플리케이션의 후보입니다. `pyproject.toml`이 파싱되지 않거나 `[project]` 표가 없거나(Poetry 형식) `dependencies`나 `optional-dependencies`가 `dynamic`이면 의존 관계를 알 수 없으므로 그 폴더도 프로젝트에 들지 않는 것으로 봅니다. 애플리케이션 안에서 후보를 하나도 찾지 못하거나 고를 수 없는데 워크스페이스 전체에서는 고를 수 있으면(다른 프로젝트의 `@Primary`), 워크스페이스 전체에서 고릅니다. 워크스페이스 루트의 `pyproject.toml`은 프로젝트로 세지 않습니다. 루트가 서비스를 전부 의존 패키지로 적어 두는 워크스페이스에서 서비스들이 한 컨테이너로 묶이지 않게 하기 위해서입니다. 그래서 루트 `pyproject.toml`이 라이브러리들을 묶어 실행하는 애플리케이션이면, 한 라이브러리 안에 후보가 하나 있을 때 다른 라이브러리의 `@Primary` 대신 그 후보를 적습니다. `tests/`, `test/`, `examples/` 아래의 프로젝트는 애플리케이션으로 세지 않습니다. 그 타입의 Pod가 자기 자신뿐인 애플리케이션은 그 Pod를 쓰지 않는 것으로 봅니다. 예를 들어 `libs/cache`의 `CachingLedger`가 `ILedger`를 구현하면서 생성자에서 `ILedger`를 받는데 `libs/cache`에 의존하는 `apps/report`에는 다른 `ILedger` Pod가 없으면, `apps/report`에서 `CachingLedger`가 자기 자신을 받는다고 적지 않습니다. `CachingLedger`를 담는 애플리케이션 어디에도 다른 `ILedger` Pod가 없으면 워크스페이스 전체의 `ILedger` Pod에서 고릅니다. 워크스페이스에 `ILedger` Pod가 `CachingLedger`뿐이면 자기 순환으로 알립니다. `list[ILedger]`처럼 여럿을 받는 인자에는 이 규칙을 쓰지 않습니다. Pod 순환은 한 컨테이너가 순환의 주입을 모두 할 때만 알립니다. 컨테이너는 애플리케이션 하나이고, `pyproject.toml`이 없는 워크스페이스처럼 애플리케이션을 나눌 수 없으면 워크스페이스 전체입니다. Pod를 담는 애플리케이션 어디에도 그 타입의 Pod가 없어서 워크스페이스 전체에서 고른 주입은 모든 컨테이너가 하는 것으로 봅니다.

## Pod를 서비스와 종류별로 봅니다

![Spakky 사이드바의 Pods 뷰](images/feature-pods.png)

활동 표시줄의 **Spakky**를 누르면 **Pods** 뷰가 열립니다.

- 맨 위는 서비스입니다. 서비스는 그 파일에서 위로 올라가며 처음 만나는 `pyproject.toml`이 있는 폴더입니다(예: `apps/billing`). 그런 폴더가 없으면 워크스페이스 바로 아래 폴더입니다. 서비스가 넷 이상이면 접힌 채로 나옵니다.
- 서비스 아래는 Pod의 종류입니다: Controllers, Use Cases, Event Handlers, Task Handlers, Repositories, Agents, Aspects, Configurations, Pods(그 밖의 `@Pod`). 종류 안에서는 이름순입니다.
- Pod를 펼치면 **Dependencies**(그 Pod가 받는 것)와 **Injected into**(그 Pod가 주입되는 곳)가 나옵니다. 줄을 누르면 선언으로 갑니다.
- 주입할 Pod가 없거나 고를 수 없는 인자가 있으면 서비스, 종류, Pod 줄에 `1 problem`처럼 수가 붙습니다.
- 테스트와 예제의 Pod는 숨깁니다. 뷰 제목의 플라스크 버튼(`Spakky: Show Pods of Tests and Examples`)으로 켜고 끕니다.

뷰 제목의 돋보기나 명령 `Spakky: Find Pod...`는 Pod를 이름, 종류, 서비스로 찾아 선언을 엽니다. `Cmd+T`/`Ctrl+T`(**Go to Symbol in Workspace**)에서도 Pod 이름으로 찾습니다. 상태 표시줄 왼쪽의 `11 pods ⚠ 5`는 Pod 수와 Spakky 오류·경고 수이고, 누르면 Pods 뷰가 열립니다.

## 이벤트가 어디로 흐르고, 실패하면 무엇을 되돌리는지 봅니다

![Event Flow 패널](images/feature-event-flow.png)

핸들러 위의 CodeLens **Show event flow**를 누르면 옆에 **Event Flow** 패널이 열립니다. 커서가 있는 핸들러를 가운데 두고 앞 단계와 뒤 단계를 보여주며, 커서를 옮기면 따라옵니다. **If this fails**에는 그 핸들러가 실패했을 때 `<이벤트 이름>.fault`를 받는 `@on_fault` 핸들러가 순서대로 나옵니다. `@on_fault` 핸들러가 없는 이벤트가 나오면 거기서 끝납니다. 런타임이 그 앞 이벤트의 fault를 발행하지 않기 때문입니다. 카드를 누르면 그 메서드로 갑니다.

발행 줄 위에는 `DocumentIndexed: received by 1 handler`, 핸들러 위에는 `DocumentRegistered: emitted at 1 place`와 `if this fails: 1 handler undoes earlier steps`가 붙고, 누르면 그곳으로 갑니다.

## 처음 쓸 때

명령 `Spakky: Get Started`가 VS Code의 시작하기 화면에 아홉 단계를 엽니다: 프로젝트 만들기, 분석기 설치, 플러그인 넣기, 클래스 만들기, 실행과 디버그, 주입되는 Pod 보기, Pod 찾기, 이벤트 따라가기, 주입 문제 고치기. Dashboard 뷰와 Pods 뷰가 비어 있을 때 나오는 안내와 뷰의 `...` 메뉴에도 같은 명령이 있습니다.

## 언어

화면의 언어는 VS Code의 표시 언어를 따릅니다(영어, 한국어). 따로 고르는 설정은 없고, `spakky` CLI에는 언어 옵션이 없습니다. 표시 언어가 한국어면 CodeLens, 인레이 힌트, hover, 진단, 뷰 넷(Dashboard, Endpoints, Pods, Plugins), New Spakky Project 화면, Event Flow 패널, 명령 이름, 설정 설명, 시작하기 화면이 한국어로 나옵니다.

- Dashboard의 Check 줄은 한국어로 나옵니다. `spakky check --json`이 진단마다 규칙 이름(`missing-pod`)과 값(`{"type": "IPaymentGateway"}`)을 내고, 확장이 그것으로 문장을 만듭니다.
- 템플릿의 제목과 예제 설명, 플러그인과 core 패키지의 설명, `generate` 종류의 설명, 플러그인 분류의 이름도 한국어로 나옵니다. `spakky catalog --json`이 이 글을 `{"en": "...", "ko": "..."}`로 내고 확장이 표시 언어의 것을 고릅니다. 한국어가 없는 항목(커뮤니티 플러그인이 영어 설명만 적은 경우)은 영어로 나옵니다.
- CLI의 오류 문구와 터미널 출력은 영어 그대로입니다. `spakky init`이 거절한 이유(지원하지 않는 Python 버전, 이미 있는 폴더), uv의 출력, `spakky run`과 `spakky test`의 터미널 출력이 여기에 듭니다.

주입, 진단, Pods 뷰, Event Flow 그림은 이 확장의 테스트용 예제 프로젝트(`src/test/workspace`, 지어낸 문서 업로드 서비스)를 VS Code에서 열어 찍은 화면입니다. 프로젝트 만들기, Dashboard, Plugins, 클래스 만들기 그림은 테스트가 `spakky init shop --template web --plugin sqlalchemy`로 만든 프로젝트에 `src/test/project`의 파일을 얹어 찍었습니다.

## 요구 사항

- VS Code 1.85 이상
- 분석기는 소스만 읽으므로 Python 인터프리터 설정은 필요 없습니다.
- 프로젝트를 만들고, 플러그인을 넣고 빼고, 애플리케이션과 테스트를 실행하려면 [uv](https://docs.astral.sh/uv/). 디버그에는 Python Debugger 확장(`ms-python.debugpy`), 이미지 빌드에는 Docker나 Podman.
- 신뢰하는 워크스페이스. 워크스페이스의 `.venv`에 있는 실행 파일을 띄우기 때문에 Restricted Mode에서는 켜지지 않습니다.

## 명령

| 명령 | 하는 일 |
|------|---------|
| `Spakky: New Project...` | New Spakky Project 화면을 엽니다. |
| `Spakky: Add Plugins...` | 프로젝트에 없는 플러그인을 여러 개 골라 넣습니다. |
| `Spakky: New...` | 만들 클래스의 종류를 고르고 이름을 받아 `spakky generate`를 실행합니다. 탐색기의 폴더 우클릭 메뉴에는 하위 메뉴로 있습니다. |
| `Spakky: Run Application` / `Run Application (Watch)` | `spakky run`(`--watch`)을 터미널에 띄웁니다. |
| `Spakky: Debug Application` | debugpy로 애플리케이션을 띄웁니다. `launch.json`은 필요 없습니다. |
| `Spakky: Stop Application` / `Restart Application` | 띄운 애플리케이션을 끝내거나 다시 띄웁니다. |
| `Spakky: Check Project` | `spakky check`를 실행해 Dashboard의 Check 줄에 결과를 적습니다. |
| `Spakky: Run Tests` / `Run Tests (Watch)` | `spakky test`(`--watch`)를 터미널에서 실행합니다. |
| `Spakky: Build Image...` | 태그와 엔진(docker, podman)을 받아 `spakky image`를 터미널에서 실행합니다. |
| `Spakky: Filter Endpoints...` / `Clear Endpoint Filter` | Endpoints 뷰를 거르거나 필터를 지웁니다. |
| `Spakky: Refresh Projects` / `Refresh Endpoints` | Dashboard와 Plugins 뷰, Endpoints 뷰를 다시 읽습니다. |
| `Spakky: Show Event Flow Here` | 커서가 있는 핸들러나 유스케이스의 이벤트 흐름 패널을 엽니다. 편집기 우클릭 메뉴에도 있습니다. |
| `Spakky: Find Pod...` | Pod를 이름, 종류, 서비스로 찾아 선언을 엽니다. |
| `Spakky: Show Pods of Tests and Examples` / `Hide ...` | Pods 뷰에 테스트와 예제의 Pod를 보이거나 숨깁니다. |
| `Spakky: Get Started` | 시작하기 화면을 엽니다. |
| `Spakky: Refresh Pods` | Pods 뷰를 다시 읽습니다. |
| `Spakky: Restart Server` | `spakky` 실행 파일을 다시 찾아 띄웁니다. |
| `Spakky: Show Output` | **Spakky** 출력 채널을 엽니다. |

## 설정

| 설정 | 기본값 | 뜻 |
|------|--------|----|
| `spakky.languageServer.command` | `""` | `spakky` 실행 파일의 경로. 비워 두면 아래 순서로 찾습니다. |
| `spakky.injections.display` | `inlayHint` | 생성자 인자가 받는 Pod를 적는 곳. `inlayHint`(인자 뒤), `codeLens`(인자 윗줄), `both`, `off`. |
| `spakky.run.envFile` | `""` | `Run Application`과 `Debug Application`이 읽는 환경 변수 파일. 프로젝트 폴더 기준 경로입니다. 비워 두면 `spakky run`이 고릅니다(프로젝트에 `.env`가 있으면 그 파일). |
| `spakky.run.port` | 비어 있음 | 에디터에서 띄운 ASGI 애플리케이션의 포트. 비워 두면 `spakky run`의 포트(8000)입니다. |
| `spakky.trace.server` | `off` | `messages`나 `verbose`로 두면 서버와 주고받은 메시지를 **Spakky** 출력 채널에 씁니다. |

### 실행 파일을 찾는 순서

1. 환경 변수 `SPAKKY_LANGUAGE_SERVER`
2. 설정 `spakky.languageServer.command`
3. 워크스페이스 폴더의 `.venv/bin/spakky` (Windows는 `.venv\Scripts\spakky.exe`)
4. 확장에 들어 있는 `bin/spakky`
5. `PATH`

지금 쓰는 실행 파일과 찾은 곳은 상태 표시줄 오른쪽의 `{}`(언어 상태)에서 **Spakky** 항목으로 봅니다.

## 문제 해결

| 증상 | 확인할 것 |
|------|-----------|
| "the spakky executable was not found" | 프로젝트에서 `uv add --dev spakky-cli`를 실행한 뒤 `Spakky: Restart Server`를 실행합니다. |
| "could not start ..." | `Spakky: Show Output`으로 출력 채널을 봅니다. `spakky.languageServer.command`의 경로가 실행 파일인지 확인합니다. |
| CodeLens와 진단이 예전 내용입니다 | 분석은 저장할 때 합니다. 파싱되지 않는 파일이 있으면 직전 결과를 그대로 두고, Event Flow 패널에 그 사실을 적습니다. |
| 에디터에 아무것도 안 보입니다 | VS Code 설정 `editor.inlayHints.enabled`와 `editor.codeLens`를 확인합니다. 둘 다 꺼져 있으면 hover와 진단만 보입니다. |
| Dashboard에 "No Spakky project in this workspace" | `pyproject.toml`에 `[tool.spakky]` 표가 있어야 프로젝트로 셉니다. `spakky init`이 그 표를 씁니다. |
| 애플리케이션 줄에 "not set up" | `[tool.spakky.run]`에 `kind`와 `target`을 적습니다. 줄의 버튼이 `pyproject.toml`을 엽니다. |
| 프로젝트 만들기나 플러그인 추가가 uv 오류로 끝납니다 | `Spakky: Show Output`에 uv의 출력이 있습니다. `uv --version`이 터미널에서 되는지 확인합니다. |
| Pods 뷰가 비어 있습니다 | 워크스페이스에 `@Pod`나 스테레오타입(`@UseCase` 등)이 붙은 선언이 있는지, 서버가 떠 있는지 봅니다. |

## 개발

```bash
npm ci
npm run compile
npm run test:unit      # CLI 호출, 입력 검증, 뷰의 묶음과 정렬, 실행 상태, 번역 누락 (Node 테스트 74개)
npm run bundle         # spakky 실행 파일을 빌드해 bin/에 넣습니다 (Rust 필요)
npm test               # VS Code를 내려받아 src/test/workspace와, spakky init으로 만든 프로젝트를 열고 검사합니다
npm run screenshots    # images/feature-*.png를 다시 찍습니다
npm run package -- --target darwin-arm64
```

- `npm test`는 `SPAKKY_TEST_EDITOR`(에디터 실행 파일), `SPAKKY_TEST_WORKSPACE`, `SPAKKY_LANGUAGE_SERVER`로 대상을 바꿉니다.
- `npm test`의 둘째 실행은 `bin/spakky init`으로 임시 폴더에 프로젝트를 만들고 `src/test/project`의 파일을 얹습니다. uv 자리에는 `src/test/fake-uv.js`를 `SPAKKY_UV`로 넣어서 네트워크 없이 `add`, `remove`, `run`을 검사합니다. 이 실행은 셸 스크립트를 쓰므로 macOS와 Linux에서 돕니다.
- 화면이 `spakky`를 부르는 코드는 `src/cli.ts` 하나이고, `--json` 출력의 타입은 `src/cliModel.ts`에 있습니다. webview는 `src/webview.ts`가 만든 CSP(`default-src 'none'`, nonce)와 `media/base.css`를 함께 씁니다.
- `npm run screenshots`는 `SPAKKY_SCENES_ONLY=pods`나 `project`로 한쪽 프로젝트의 화면만 찍습니다. `SPAKKY_SCREENSHOT_DIRECTORY`를 주면 README에 넣지 않는 상태 화면(빈 화면, 오류, 진행 중)도 그 폴더에 찍습니다.
- `npm run screenshots`는 `SPAKKY_SCREENSHOT_THEME`(예: `Default Light Modern`)과 `SPAKKY_SCREENSHOT_DIRECTORY`를 받습니다. `SPAKKY_LANGUAGE=ko`를 주면 표시 언어와 상관없이 한국어 화면을 찍습니다.
- 문구를 더하면 `src/l10n/ko.json`(실행 중 문구)과 `package.nls.ko.json`(명령, 설정, 시작하기의 제목)에 번역을 함께 넣습니다. 시작하기 화면의 본문 `walkthrough/<단계>.md`를 고치면 한국어 본문 `walkthrough/<단계>.nls.ko.md`도 같은 구조로 고칩니다. 빠지면 `npm run test:unit`이 실패합니다. 분석기가 내는 문구는 `extensions/spakky-cli/src/text.rs`에 있습니다.
- `images/icon.png`와 `images/banner.png`는 같은 폴더의 SVG를 headless Chrome으로 그린 것입니다.
- `.vsix`는 플랫폼마다 따로 만듭니다. `bin/`의 실행 파일이 그 플랫폼용이기 때문입니다. 릴리스 workflow가 다섯 플랫폼의 `.vsix`를 만듭니다.
- `CHANGELOG.md`는 버전을 올리는 PR에서 직접 씁니다. `release-tools.yml`이 그 버전의 절을 GitHub Release 노트로 씁니다.

## 라이선스

MIT
