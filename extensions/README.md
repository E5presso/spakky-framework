# extensions

Spakky 프레임워크 전용 개발 도구 확장을 두는 곳입니다. `core/`와 `plugins/`는 애플리케이션이 실행 중에 쓰는 패키지이고, `extensions/`는 개발자가 코드를 쓰는 동안 에디터가 쓰는 패키지입니다.

| 경로 | 언어 | 하는 일 |
|------|------|---------|
| `spakky-language-server/` | Python | Pod 의존 관계와 이벤트 흐름을 분석해 LSP로 답하는 서버입니다. 에디터에 묶이지 않습니다. |
| `spakky-analyzer/` | Rust | 같은 분석을 하는 Rust 엔진입니다. Python 분석기와 같은 JSON을 내고, 아직 에디터에 연결하지 않았습니다. |
| `vscode/` | TypeScript | 서버를 띄우고 결과를 보여주는 VS Code 확장입니다. VS Code 포크(Cursor 등)도 같은 `.vsix`를 설치합니다. |

## 에디터를 더할 때

분석과 판단은 모두 `spakky-language-server`에 있습니다. 새 에디터를 지원하려면 그 에디터의 LSP 클라이언트 설정만 `extensions/<에디터>/`에 추가합니다.

- 표준 LSP 요청(`textDocument/implementation`, `textDocument/references`, `textDocument/codeLens`, 진단)은 클라이언트 코드 없이 동작합니다.
- CodeLens를 누르면 실행되는 `spakky.showLocations`와 커스텀 요청 `spakky/pods`, `spakky/eventflow/focus`는 에디터마다 화면에 붙이는 코드가 필요합니다. 형식은 `spakky-language-server/README.md`에 있습니다.
