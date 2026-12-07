# spakky-analyzer

Spakky 프로젝트의 소스를 import하지 않고 읽어서 Pod 주입 관계와 이벤트 흐름을 찾는 Rust 분석 엔진입니다. 파서는 ruff가 쓰는 `ruff_python_parser`입니다.

`spakky-language-server`와 `spakky-saga`의 `eventflow`에 있는 Python 분석기와 같은 규칙을 옮긴 것이고, 같은 입력에 같은 JSON을 냅니다. 에디터는 아직 Python 분석기를 씁니다.

## 실행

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

## 검증

```bash
cargo test
```

Python 분석기와의 비교는 같은 프로젝트를 두 엔진으로 분석해 JSON을 `diff`한 것입니다. 파일 17개짜리 예제, language server 테스트의 예제 프로젝트, 이 저장소 전체(파일 1,194개, Pod 431개, 이벤트 흐름 노드 32개)에서 차이가 0줄이었습니다.

이 저장소 전체를 분석하는 시간은 Python이 Pod 4.1초와 이벤트 흐름 3.2초, Rust가 각각 0.04초였습니다(Apple Silicon, release 빌드).
