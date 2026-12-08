# 개발 도구 (분석기와 VS Code 확장)

> `spakky-analyzer`와 VS Code 확장으로 Pod 주입 관계와 이벤트 흐름을 코드를 실행하지 않고 확인하는 방법을 설명합니다.

`spakky-analyzer`는 프로젝트의 `*.py`를 import하지 않고 읽어서 두 가지를 찾습니다.

- 생성자 인자마다 컨테이너가 주입할 Pod, 그리고 고를 수 없는 주입과 Pod 순환 의존
- 유스케이스와 `@on_event` 핸들러가 발행하는 이벤트, 그 이벤트를 받는 핸들러, 이벤트 순환

VS Code 확장은 이 분석기를 language server로 띄워 결과를 에디터에 보여줍니다. CI나 스크립트에서는 같은 실행 파일의 명령 두 개로 JSON을 받습니다.

## 설치

분석기는 PyPI의 `spakky-analyzer`입니다. wheel에는 Rust로 빌드한 실행 파일만 들어 있어서 Rust가 없어도 설치됩니다(Linux x86_64·aarch64, macOS x86_64·arm64, Windows x64).

```bash
uv add --dev spakky-analyzer
```

VS Code에서는 확장 **Spakky**를 설치합니다. 확장에도 실행 파일이 들어 있지만, 워크스페이스의 `.venv`에 `spakky-analyzer`가 있으면 그것을 먼저 씁니다. 그래서 프로젝트에 설치해 두면 팀이 같은 버전의 분석기를 씁니다. 실행 파일을 찾는 순서는 다음과 같습니다.

1. 환경 변수 `SPAKKY_LANGUAGE_SERVER`
2. 설정 `spakky.languageServer.command`
3. 워크스페이스 폴더의 `.venv/bin/spakky-analyzer` (Windows는 `.venv\Scripts\spakky-analyzer.exe`)
4. 확장에 들어 있는 실행 파일
5. `PATH`

## 예제

아래는 설명에 쓰는 지어낸 도서 대출 서비스입니다.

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
| `SqlLoanStore` 위의 CodeLens | `pod: injected into 1 place` |
| `await self._bus.send(BookLent())` 위의 CodeLens | `BookLent: received by 1 handler` |
| `schedule` 위의 CodeLens | `BookLent: emitted at 1 place`, `if this fails: 0 handlers undo earlier steps`, `Show event flow` |
| Problems 패널 | 고를 수 없는 주입, 제공하는 Pod가 없는 인자, Pod 순환, 이벤트 순환. 순환의 다른 구성원과 후보 Pod가 관련 정보로 붙습니다. |
| 활동 표시줄 **Spakky** → **Pods** | 서비스, 그 아래 종류(Use Cases, Repositories 등), 그 아래 이름순 Pod. 펼치면 **Dependencies**와 **Injected into** |
| 명령 `Spakky: Find Pod...` | Pod를 이름, 종류, 서비스로 찾아 선언을 엽니다. |
| 상태 표시줄 왼쪽 | Pod 수와 Spakky 오류·경고 수(`3 pods ⚠ 1`). 누르면 Pods 뷰가 열립니다. |
| 명령 `Spakky: Get Started` | 다섯 단계의 시작하기 화면 |
| 명령 `Spakky: Show Event Flow Here` | 커서가 있는 핸들러의 앞 단계, 뒤 단계, 실패하면 실행되는 `@on_fault` 핸들러를 보여주는 **Event Flow** 패널 |

**Go to Implementations**와 **Find All References**는 인자에서 Pod로, 발행 줄에서 받는 핸들러로, 그 반대로 이동합니다. 제공하는 Pod가 둘 이상이라 고를 수 없는 주입에는 후보 하나에 `@Primary()`를 붙이는 Quick Fix가 있습니다.

에디터 표시에 관한 것은 다음과 같습니다.

- 인레이 힌트는 VS Code 설정 `editor.inlayHints.enabled`가, CodeLens는 `editor.codeLens`가 켜져 있어야 보입니다. `editor.codeLens`가 꺼져 있으면 확장이 한 번 알립니다.
- 설정 `spakky.injections.display`는 주입될 Pod를 적는 곳을 정합니다: `inlayHint`(기본, 인자 뒤), `codeLens`(인자 윗줄에 `loans ← SqlLoanStore`), `both`, `off`.
- 서비스는 그 파일에서 위로 올라가며 처음 만나는 `pyproject.toml`이 있는 폴더입니다(예: `apps/lending`). 워크스페이스 루트의 `pyproject.toml`은 세지 않습니다. 그런 폴더가 없으면 워크스페이스 바로 아래 폴더이고, 루트에 있는 파일은 `(shared)`입니다.
- Pods 뷰는 테스트와 예제의 Pod를 숨깁니다. 뷰 제목의 플라스크 버튼으로 켭니다.
- VS Code의 표시 언어가 한국어면 CodeLens, 인레이 힌트, hover, 진단, Pods 뷰, Event Flow 패널, 명령 이름이 한국어로 나옵니다(`pod: 1곳에 주입`, `BookLent: 핸들러 1개가 받음`). 그 밖의 표시 언어에서는 영어입니다. 이 문서의 표는 영어 문구로 적었습니다.

분석은 에디터가 연결될 때와 파일을 저장할 때 워크스페이스 전체를 다시 합니다. 파싱되지 않는 파일이 있으면 직전 결과를 유지합니다.

### 실패하면 되돌리는 순서

**Event Flow** 패널의 **If this fails**와 CodeLens `if this fails: ...`는 `@on_fault(<이벤트>)` 핸들러를 따라갑니다. 핸들러가 이벤트 `E`를 처리하지 못하면 `E.fault`를 받는 `@on_fault(E)` 핸들러가 먼저 나오고, 그다음에 `E`를 일으킨 이벤트의 `@on_fault` 핸들러가 나옵니다. `@on_fault` 핸들러가 없는 이벤트를 만나면 순서는 거기서 끝나고, 그 이벤트의 발행 줄에 "No @on_fault handler undoes ..." 정보 진단이 붙습니다.

## 명령으로 쓰기

```bash
spakky-analyzer pods .
```

```bash
spakky-analyzer events .
```

| 명령 | 출력(JSON)의 키 |
|------|----------------|
| `pods <root>` | `pods`(Pod마다 `stereotype`, `service`, `primary`, `test`(테스트나 예제의 Pod인지), `dependencies`(인자와 주입 상태), `injectedInto`), `findings`(진단) |
| `events <root>` | `schema_version`, `events`, `nodes`(핸들러와 유스케이스가 발행하는 이벤트), `issues`, `cycles`, `rollbacks` |

- `--timings`를 붙이면 단계별 시간을 stderr에 씁니다.
- 두 명령의 진단 문구는 영어입니다.
- 두 명령은 순환이나 진단이 있어도 종료 코드 0으로 끝납니다. CI에서 막으려면 JSON의 `findings`나 `cycles`를 검사합니다.
- 테스트와 예제의 Pod(`tests/`, `test/`, `examples/` 폴더, `conftest.py`, `src/` 밖의 `test_*.py`, `*_test.py`)는 애플리케이션 코드의 주입 후보로 세지 않습니다. `src/` 아래의 `send_invoice_test.py`처럼 이름에 test가 든 파일은 애플리케이션 코드로 봅니다. 테스트와 예제 파일 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단도 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.
- 애플리케이션마다 컨테이너가 따로 뜨는 워크스페이스에서는 주입 후보를 애플리케이션별로 셉니다. `pyproject.toml`이 있는 폴더가 프로젝트이고, 다른 프로젝트가 의존하지 않는 프로젝트가 애플리케이션입니다. 애플리케이션의 컨테이너에는 그 애플리케이션과, 그 `pyproject.toml`의 `dependencies`·`optional-dependencies`를 따라가 닿는 프로젝트의 Pod만 들어갑니다. 예를 들어 `apps/billing`과 `apps/refund`가 `libs/ports`의 `ILedger`를 하나씩 구현하면, `apps/billing`의 유스케이스에는 `apps/billing`의 구현 하나만 후보입니다. 두 애플리케이션이 함께 쓰는 `libs/ports` 안의 Pod가 `ILedger`를 받으면 힌트에 `← 애플리케이션마다 다른 Pod (2개)`라고 적습니다. 프로젝트에 들지 않는 파일의 Pod는 모든 애플리케이션의 후보입니다. `pyproject.toml`이 파싱되지 않거나 `[project]` 표가 없거나(Poetry 형식) `dependencies`나 `optional-dependencies`가 `dynamic`이면 의존 관계를 알 수 없으므로 그 폴더도 프로젝트에 들지 않는 것으로 봅니다. 애플리케이션 안에서 후보를 하나도 찾지 못하거나 고를 수 없는데 워크스페이스 전체에서는 고를 수 있으면(다른 프로젝트의 `@Primary`), 워크스페이스 전체에서 고릅니다. 워크스페이스 루트의 `pyproject.toml`은 프로젝트로 세지 않습니다. 루트가 서비스를 전부 의존 패키지로 적어 두는 워크스페이스에서 서비스들이 한 컨테이너로 묶이지 않게 하기 위해서입니다. 그래서 루트 `pyproject.toml`이 라이브러리들을 묶어 실행하는 애플리케이션이면, 한 라이브러리 안에 후보가 하나 있을 때 다른 라이브러리의 `@Primary` 대신 그 후보를 적습니다. `tests/`, `test/`, `examples/` 아래의 프로젝트는 애플리케이션으로 세지 않습니다. 그 타입의 Pod가 자기 자신뿐인 애플리케이션은 그 Pod를 쓰지 않는 것으로 봅니다. 예를 들어 `libs/cache`의 `CachingLedger`가 `ILedger`를 구현하면서 생성자에서 `ILedger`를 받는데 `libs/cache`에 의존하는 `apps/report`에는 다른 `ILedger` Pod가 없으면, `apps/report`에서 `CachingLedger`가 자기 자신을 받는다고 적지 않습니다. `CachingLedger`를 담는 애플리케이션 어디에도 다른 `ILedger` Pod가 없으면 워크스페이스 전체의 `ILedger` Pod에서 고릅니다. 워크스페이스에 `ILedger` Pod가 `CachingLedger`뿐이면 자기 순환으로 알립니다. `list[ILedger]`처럼 여럿을 받는 인자에는 이 규칙을 쓰지 않습니다. Pod 순환은 한 컨테이너가 순환의 주입을 모두 할 때만 알립니다. 컨테이너는 애플리케이션 하나이고, `pyproject.toml`이 없는 워크스페이스처럼 애플리케이션을 나눌 수 없으면 워크스페이스 전체입니다. Pod를 담는 애플리케이션 어디에도 그 타입의 Pod가 없어서 워크스페이스 전체에서 고른 주입은 모든 컨테이너가 하는 것으로 봅니다.
- 숨김 디렉터리와 `venv`, `node_modules`, `__pycache__`, `build`, `dist`는 읽지 않습니다.

## 실행 중의 이벤트 스팬

분석기는 코드에서 읽을 수 있는 흐름을 보여줍니다. 실제로 발행되고 처리된 이벤트는 `spakky-opentelemetry`가 스팬으로 남깁니다. 플러그인을 로드하면 이벤트를 발행할 때 `publish <이벤트 이름>`(`PRODUCER`), 처리할 때 `process <이벤트 이름>`(`CONSUMER`) 스팬이 기록되고, 처리 스팬에는 `spakky.event.handler`, `spakky.event.attempt`, `spakky.event.delivery.result`가 붙습니다. 속성 전체는 `plugins/spakky-opentelemetry/README.md`의 "이벤트 스팬"에 있고, 플러그인을 켜는 방법은 [OpenTelemetry 통합](opentelemetry.md)에 있습니다.
