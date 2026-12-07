# extensions

Spakky 프레임워크 전용 개발 도구 확장을 두는 곳입니다. `core/`와 `plugins/`는 애플리케이션이 실행 중에 쓰는 패키지이고, `extensions/`는 개발자가 코드를 쓰는 동안 에디터가 쓰는 패키지입니다.

| 경로 | 언어 | 하는 일 |
|------|------|---------|
| `spakky-language-server/` | Python | 같은 일을 하는 Python 서버입니다. Rust 서버가 같은 답을 내는지 견주는 기준이고, 이 패키지의 LSP 테스트를 Rust 서버에도 돌립니다. |
| `spakky-analyzer/` | Rust | Pod 의존 관계와 이벤트 흐름을 분석해 LSP로 답하는 서버입니다(`spakky-analyzer serve`). 에디터 확장은 이 서버를 씁니다. |
| `vscode/` | TypeScript | `spakky-analyzer`를 함께 넣어 띄우고 결과를 보여주는 VS Code 확장입니다. VS Code 포크(Cursor 등)도 같은 `.vsix`를 설치합니다. |

## 에디터를 더할 때

분석과 판단은 모두 `spakky-analyzer`에 있습니다. 새 에디터를 지원하려면 그 에디터의 LSP 클라이언트 설정만 `extensions/<에디터>/`에 추가합니다.

- 표준 LSP 요청(`textDocument/implementation`, `textDocument/references`, `textDocument/codeLens`, 진단)은 클라이언트 코드 없이 동작합니다.
- CodeLens를 누르면 실행되는 `spakky.showLocations`와 커스텀 요청 `spakky/pods`, `spakky/eventflow/focus`는 에디터마다 화면에 붙이는 코드가 필요합니다. 형식은 `spakky-analyzer/README.md`와 `spakky-language-server/README.md`에 있습니다.
