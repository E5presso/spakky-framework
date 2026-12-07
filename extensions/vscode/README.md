# Spakky for VS Code

Spakky 프로젝트의 Pod 의존 관계와 이벤트 흐름을 에디터에서 보여줍니다. 분석은 Rust로 쓴 `spakky-analyzer`가 하고, 이 확장은 `spakky-analyzer serve`를 띄우고 결과를 화면에 붙입니다. 사용자 프로젝트에 Python 패키지를 설치할 필요가 없습니다.

## 보이는 것

- **CodeLens**: Pod 선언 위의 "주입되는 곳 N개", 생성자 인자 위의 "인자 ← 주입될 Pod", 발행 줄 위의 "받는 핸들러 N개", 핸들러 위의 "실패하면 되돌리는 핸들러 N개". 누르면 그곳으로 갑니다.
- **Go to Implementations / Find All References**: 생성자 인자에서 주입될 Pod로, 발행 줄에서 받는 핸들러로, 그 반대로 이동합니다.
- **Hover**: 생성자 인자에 올리면 주입될 Pod와 그 Pod를 고른 이유, 후보 목록이 나옵니다. Pod 선언에 올리면 스테레오타입, 제공하는 타입, 주입되는 곳이 나옵니다.
- **Go to Symbol in Workspace** (`Cmd+T` / `Ctrl+T`): Pod 이름으로 찾아 그 선언으로 갑니다.
- **Quick Fix**: "N pods provide X" 오류에서 후보 하나를 골라 `@Primary()`를 붙입니다. 필요한 import도 함께 넣습니다.
- **Problems**: 고를 수 없는 주입, 제공하는 Pod가 없는 인자, Pod 순환 의존, 이벤트 순환.
- **Spakky Pods** (탐색기): 서비스별 Pod 목록. Pod를 펼치면 받는 것과 주입되는 곳이 나옵니다.
- **Spakky: Show Event Flow Here** (명령, 편집기 우클릭 메뉴): 커서가 있는 핸들러의 앞뒤 흐름과 실패 시 되돌리는 순서를 옆 패널에 보여줍니다. 커서를 옮기면 따라옵니다.

## 서버를 찾는 순서

1. 설정 `spakky.languageServer.command`
2. 확장에 함께 들어 있는 `bin/spakky-analyzer`
3. `PATH`의 `spakky-analyzer`

## 개발

```bash
npm install
npm run compile
npm run bundle         # spakky-analyzer를 빌드해 bin/에 넣습니다 (Rust 필요)
npm run package        # spakky-0.1.0.vsix
```

에디터 안에서 도는 검사는 설치된 에디터를 씁니다.

```bash
SPAKKY_TEST_EDITOR="/Applications/Visual Studio Code.app/Contents/MacOS/Code" \
SPAKKY_TEST_WORKSPACE=/path/to/a/spakky/project \
SPAKKY_LANGUAGE_SERVER=/path/to/spakky-analyzer \
npm test
```

`bin/`의 실행 파일은 빌드한 컴퓨터의 OS와 CPU용입니다. 다른 플랫폼에는 그 플랫폼에서 `npm run bundle`을 한 `.vsix`가 필요합니다.

VS Code 포크는 같은 `.vsix`를 설치합니다(Cursor: `cursor --install-extension spakky-0.1.0.vsix`).
