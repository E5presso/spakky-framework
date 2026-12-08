# spakky-cli

Spakky 프로젝트의 소스를 import하지 않고 읽어서 Pod 주입 관계와 이벤트 흐름을 찾는 Rust 분석 엔진이자 language server입니다. 파서는 ruff가 쓰는 `ruff_python_parser`이고, LSP 통신은 `lsp-server`입니다.

`extensions/vscode`는 이 실행 파일을 `spakky serve`로 띄웁니다.

## 설치

PyPI의 `spakky-cli` wheel에는 실행 파일만 들어 있습니다(ruff와 같은 방식, maturin `bindings = "bin"`). 프로젝트의 개발 의존성으로 넣으면 `.venv/bin/spakky`가 생깁니다.

```bash
uv add --dev spakky-cli
```

이 패키지는 0.2.2까지 PyPI의 `spakky-analyzer`였고, 0.3.0부터 `spakky-cli`로 옮겼습니다. PyPI의 `spakky-analyzer` 0.3.0은 코드 없이 `spakky-cli`에 의존하기만 하는 패키지이고, 이 이름으로는 그 뒤에 새 버전이 나오지 않습니다.

wheel은 Linux x86_64·aarch64, macOS x86_64·arm64, Windows x64용으로 올립니다. 그 밖의 플랫폼은 sdist에서 빌드하므로 Rust가 필요합니다. 이 패키지는 uv workspace 멤버가 아니어서 저장소 루트의 `uv sync`는 Rust 없이 동작합니다. 버전은 프레임워크 패키지의 버전과 따로이고 VS Code 확장과 같습니다. 올릴 때는 `pyproject.toml`, `Cargo.toml`, `Cargo.lock`을 PR에서 함께 고칩니다.

## 실행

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
- `--timings`를 붙이면 단계별 시간을 stderr에 씁니다.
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

## 검증

```bash
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
cargo test --locked
```

| 파일 | 테스트 수 | 확인하는 것 |
|------|-----------|-------------|
| `tests/pods.rs` | 28 | Pod 선택 규칙, 주입 상태, 순환, 진단, 이동 대상, lens, 인레이 힌트, hover, 심볼 검색, `@Primary` 삽입, 테스트 Pod, 서비스 판정 |
| `tests/events.rs` | 7 | 이벤트 흐름의 이동 대상, lens, 진단, 포커스, `@on_fault` 핸들러가 없는 이벤트에서 끝나는 되돌리기 순서 |
| `tests/server.rs` | 23 | LSP 요청과 응답, 초기화 옵션, 한국어 문구. 서버를 같은 프로세스에서 `Connection::memory()`로 띄웁니다. |
| `tests/shop.rs` | 2 | 주문 예제의 Pod 트리와 이벤트 흐름 JSON |

테스트가 분석하는 예제 프로젝트는 `tests/library/`에 있습니다.

이 엔진은 Python으로 먼저 쓴 분석기를 옮긴 것이고, Python 구현은 모두 지웠습니다.
