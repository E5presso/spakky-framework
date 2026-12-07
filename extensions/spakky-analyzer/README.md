# spakky-analyzer

Spakky 프로젝트의 소스를 import하지 않고 읽어서 Pod 주입 관계와 이벤트 흐름을 찾는 Rust 분석 엔진이자 language server입니다. 파서는 ruff가 쓰는 `ruff_python_parser`이고, LSP 통신은 `lsp-server`입니다.

이벤트 흐름 분석은 `spakky-saga`의 `eventflow`에 있는 Python 분석기와 같은 규칙이고, 같은 입력에 같은 JSON을 냅니다. `extensions/vscode`는 이 실행 파일을 `spakky-analyzer serve`로 띄웁니다.

## 실행

```bash
cargo run --release -- serve
```

`serve`는 표준 입출력으로 LSP를 말합니다. 에디터가 연결될 때와 파일을 저장할 때 워크스페이스 전체를 다시 분석하고, 파싱되지 않는 파일이 있으면 직전 결과로 답합니다.

| 요청 | 답 |
|------|----|
| `textDocument/implementation`, `textDocument/references` | 생성자 인자에서 주입될 Pod, Pod 선언에서 주입되는 곳, 발행 줄에서 받는 핸들러, 핸들러에서 발행 줄 |
| `textDocument/codeLens` | Pod, 생성자 인자, 발행 줄, 핸들러 위의 한 줄. 명령은 `spakky.showLocations(uri, line, locations)` |
| `textDocument/hover` | 주입될 Pod와 그 Pod를 고른 규칙, Pod가 주입되는 곳 |
| `workspace/symbol` | 이름에 검색어가 든 Pod |
| `textDocument/codeAction` | 모호한 주입 진단에 후보마다 "`@Primary` 표시" |
| `textDocument/publishDiagnostics` | 모호한 주입, 제공하는 Pod가 없는 인자, Pod 순환, 이벤트 순환, 읽을 수 없는 발행 |
| `spakky/pods` | `{root, pods}` |
| `spakky/eventflow/focus` `{uri, line}` | 그 줄의 핸들러 앞뒤 흐름과 실패 시 되돌리는 순서 |

분석 결과만 JSON으로 받으려면 아래 두 명령을 씁니다.

```bash
cargo run --release -- pods <root>
```

```bash
cargo run --release -- events <root>
```

- `pods`: `{"pods": [...], "findings": [...]}`. `pods`는 language server의 `spakky/pods` 응답과 같은 모양입니다.
- `events`: `spakky-eventflow --format json`과 같은 모양입니다(`schema_version` 4).
- `--timings`를 붙이면 단계별 시간을 stderr에 씁니다.

## 구조

| 파일 | 하는 일 |
|------|---------|
| `src/source.rs` | `*.py`를 찾아 병렬로 파싱합니다. 숨김 디렉터리와 `venv`, `node_modules`, `__pycache__`, `build`, `dist`는 건너뜁니다. |
| `src/symbols.rs` | 클래스, 함수, import를 모으고 이름을 해석합니다. `__init__` 재수출을 따라갑니다. |
| `src/pods.rs` | Pod 선언과 생성자 파라미터를 읽고, 컨테이너가 고를 Pod를 정합니다. |
| `src/events.rs` | 표현식의 타입을 추론하고, 핸들러와 유스케이스에서 호출을 따라가 발행되는 이벤트를 모읍니다. |
| `src/places.rs` | 에디터에 알려 주는 것의 모양입니다: 줄, 진단, lens, 삽입할 텍스트. |
| `src/server.rs` | LSP 서버입니다. 요청을 받아 위 분석 결과로 답합니다. |

## 검증

```bash
cargo test
```

| 파일 | 테스트 수 | 확인하는 것 |
|------|-----------|-------------|
| `tests/pods.rs` | 21 | Pod 선택 규칙, 주입 상태, 순환, 진단, 이동 대상, lens, hover, 심볼 검색, `@Primary` 삽입 |
| `tests/events.rs` | 5 | 이벤트 흐름의 이동 대상, lens, 진단, 포커스 |
| `tests/server.rs` | 12 | LSP 요청과 응답. 서버를 같은 프로세스에서 `Connection::memory()`로 띄웁니다. |
| `tests/shop.rs` | 2 | 주문 예제의 Pod 트리와 이벤트 흐름 JSON |

테스트가 분석하는 예제 프로젝트는 `tests/library/`에 있습니다.

이 엔진은 Python으로 먼저 쓴 분석기를 옮긴 것입니다. 옮길 때 같은 프로젝트를 두 엔진으로 분석해 JSON을 `diff`했고, 파일 17개짜리 예제, 위 예제 프로젝트, 이 저장소 전체(파일 1,194개, Pod 431개, 이벤트 흐름 노드 32개)에서 차이가 0줄이었습니다. Pod 분석과 LSP 서버의 Python 구현은 그 뒤에 지웠고, 이벤트 흐름의 Python 구현은 `spakky-eventflow` CLI가 계속 씁니다.

이 저장소 전체를 분석하는 시간은 Python이 Pod 4.1초와 이벤트 흐름 3.2초, Rust가 각각 0.04초였습니다(Apple Silicon, release 빌드).
