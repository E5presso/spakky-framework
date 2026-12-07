![Spakky for VS Code](images/banner.png)

# Spakky for VS Code

[시작하기](#시작하기) · [문서](https://framework.spakky.com/guides/developer-tools/) · [변경 내역](CHANGELOG.md)

[Spakky](https://framework.spakky.com/) 프로젝트에서 어느 Pod가 어느 생성자 인자에 주입되는지, 이벤트를 누가 발행하고 누가 받는지를 에디터에서 보여줍니다. 분석은 Rust로 쓴 `spakky-analyzer`가 소스를 실행하지 않고 읽어서 하고, 파일을 저장할 때마다 다시 합니다.

## 시작하기

1. 이 확장을 설치합니다. 확장에는 `spakky-analyzer` 실행 파일이 들어 있습니다(Linux x64·arm64, macOS x64·arm64, Windows x64).
2. Spakky 프로젝트 폴더를 열고 Python 파일을 엽니다. 확장은 Python 파일을 열 때 켜집니다.
3. 프로젝트와 같은 버전의 분석기를 쓰려면 프로젝트에 설치합니다. 확장은 워크스페이스의 `.venv`에 있는 실행 파일을 먼저 씁니다.

```bash
uv add --dev spakky-analyzer
```

## 주입되는 Pod를 인자 옆에서 봅니다

![생성자 인자 위의 CodeLens와 hover](images/feature-injection.png)

생성자 위의 CodeLens가 인자마다 주입될 Pod를 `storage ← S3BlobStorage`처럼 적습니다. 인자에 마우스를 올리면 그 Pod를 고른 이유와 선언 위치가 나오고, 위치를 누르면 그 줄로 갑니다. **Go to Implementations**와 **Find All References**는 인자에서 Pod로, Pod에서 주입되는 곳으로 이동합니다.

## 주입 오류와 순환을 그 줄에 표시합니다

![Problems 패널의 Pod 순환과 이벤트 순환](images/feature-diagnostics.png)

제공하는 Pod가 둘 이상이라 고를 수 없는 인자, 제공하는 Pod가 없는 인자, Pod 순환 의존, 이벤트 순환을 원인이 되는 줄에 표시합니다. 순환 진단에는 순환의 다른 구성원이, 고를 수 없는 주입에는 후보 Pod가 관련 정보로 붙어 있어 Problems 패널에서 바로 이동합니다. 고를 수 없는 주입에는 후보 하나에 `@Primary()`를 붙이는 Quick Fix가 있습니다.

테스트와 예제의 Pod(`tests/`, `test/`, `examples/` 폴더, `test_*.py`, `*_test.py`, `conftest.py`)는 애플리케이션 코드의 주입 후보로 세지 않습니다. 그 파일들 안에서는 모호한 주입, 없는 Pod, Pod 순환 진단도 내지 않습니다. 테스트는 필요한 Pod만 골라 자기 컨테이너에 넣기 때문입니다.

## Pod를 서비스별로 봅니다

![Spakky 사이드바의 Pods 뷰](images/feature-pods.png)

활동 표시줄의 **Spakky**를 누르면 **Pods** 뷰가 열립니다. 서비스 아래에 Pod가 있고, Pod를 펼치면 **Dependencies**(그 Pod가 받는 것)와 **Injected into**(그 Pod가 주입되는 곳)가 나옵니다. 줄을 누르면 선언으로 갑니다. `Cmd+T`/`Ctrl+T`(**Go to Symbol in Workspace**)에서도 Pod 이름으로 찾습니다.

## 이벤트가 어디로 흐르고, 실패하면 무엇을 되돌리는지 봅니다

![Event Flow 패널](images/feature-event-flow.png)

핸들러 위의 CodeLens **Show event flow**를 누르면 옆에 **Event Flow** 패널이 열립니다. 커서가 있는 핸들러를 가운데 두고 앞 단계와 뒤 단계를 보여주며, 커서를 옮기면 따라옵니다. **If this fails**에는 그 핸들러가 실패했을 때 `<이벤트 이름>.fault`를 받는 `@on_fault` 핸들러가 순서대로 나옵니다. `@on_fault` 핸들러가 없는 이벤트가 나오면 거기서 끝납니다. 런타임이 그 앞 이벤트의 fault를 발행하지 않기 때문입니다. 카드를 누르면 그 메서드로 갑니다.

발행 줄 위에는 `DocumentIndexed: received by 1 handler`, 핸들러 위에는 `DocumentRegistered: emitted at 1 place`와 `if this fails: 1 handler undoes earlier steps`가 붙고, 누르면 그곳으로 갑니다.

위 그림 넷은 이 확장의 테스트용 예제 프로젝트(`src/test/workspace`, 지어낸 문서 업로드 서비스)를 VS Code에서 열어 찍은 화면입니다.

## 요구 사항

- VS Code 1.85 이상
- Spakky를 쓰는 Python 프로젝트. 분석기는 소스만 읽으므로 Python 인터프리터 설정은 필요 없습니다.
- 신뢰하는 워크스페이스. 워크스페이스의 `.venv`에 있는 실행 파일을 띄우기 때문에 Restricted Mode에서는 켜지지 않습니다.

## 명령

| 명령 | 하는 일 |
|------|---------|
| `Spakky: Show Event Flow Here` | 커서가 있는 핸들러나 유스케이스의 이벤트 흐름 패널을 엽니다. 편집기 우클릭 메뉴에도 있습니다. |
| `Spakky: Refresh Pods` | Pods 뷰를 다시 읽습니다. |
| `Spakky: Restart Server` | `spakky-analyzer`를 다시 찾아 띄웁니다. |
| `Spakky: Show Output` | **Spakky** 출력 채널을 엽니다. |

## 설정

| 설정 | 기본값 | 뜻 |
|------|--------|----|
| `spakky.languageServer.command` | `""` | `spakky-analyzer` 실행 파일의 경로. 비워 두면 아래 순서로 찾습니다. |
| `spakky.trace.server` | `off` | `messages`나 `verbose`로 두면 서버와 주고받은 메시지를 **Spakky** 출력 채널에 씁니다. |

### 실행 파일을 찾는 순서

1. 환경 변수 `SPAKKY_LANGUAGE_SERVER`
2. 설정 `spakky.languageServer.command`
3. 워크스페이스 폴더의 `.venv/bin/spakky-analyzer` (Windows는 `.venv\Scripts\spakky-analyzer.exe`)
4. 확장에 들어 있는 `bin/spakky-analyzer`
5. `PATH`

지금 쓰는 실행 파일과 찾은 곳은 상태 표시줄 오른쪽의 `{}`(언어 상태)에서 **Spakky** 항목으로 봅니다.

## 문제 해결

| 증상 | 확인할 것 |
|------|-----------|
| "the spakky-analyzer executable was not found" | 프로젝트에서 `uv add --dev spakky-analyzer`를 실행한 뒤 `Spakky: Restart Server`를 실행합니다. |
| "could not start ..." | `Spakky: Show Output`으로 출력 채널을 봅니다. `spakky.languageServer.command`의 경로가 실행 파일인지 확인합니다. |
| CodeLens와 진단이 예전 내용입니다 | 분석은 저장할 때 합니다. 파싱되지 않는 파일이 있으면 직전 결과를 그대로 두고, Event Flow 패널에 그 사실을 적습니다. |
| Pods 뷰가 비어 있습니다 | 워크스페이스에 `@Pod`나 스테레오타입(`@UseCase` 등)이 붙은 선언이 있는지, 서버가 떠 있는지 봅니다. |

## 개발

```bash
npm ci
npm run compile
npm run test:unit      # 실행 파일을 찾는 순서 (Node 테스트 10개)
npm run bundle         # spakky-analyzer를 빌드해 bin/에 넣습니다 (Rust 필요)
npm test               # VS Code를 내려받아 src/test/workspace를 열고 검사합니다
npm run screenshots    # images/feature-*.png를 다시 찍습니다
npm run package -- --target darwin-arm64
```

- `npm test`는 `SPAKKY_TEST_EDITOR`(에디터 실행 파일), `SPAKKY_TEST_WORKSPACE`, `SPAKKY_LANGUAGE_SERVER`로 대상을 바꿉니다.
- `npm run screenshots`는 `SPAKKY_SCREENSHOT_THEME`(예: `Default Light Modern`)과 `SPAKKY_SCREENSHOT_DIRECTORY`를 받습니다.
- `images/icon.png`와 `images/banner.png`는 같은 폴더의 SVG를 headless Chrome으로 그린 것입니다.
- `.vsix`는 플랫폼마다 따로 만듭니다. `bin/`의 실행 파일이 그 플랫폼용이기 때문입니다. 릴리스 workflow가 다섯 플랫폼의 `.vsix`를 만듭니다.
- `CHANGELOG.md`는 버전을 올리는 PR에서 직접 씁니다. `release-tools.yml`이 그 버전의 절을 GitHub Release 노트로 씁니다.

## 라이선스

MIT
