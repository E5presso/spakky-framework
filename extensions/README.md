# extensions

Spakky 프레임워크 전용 개발 도구 확장을 두는 곳입니다. `core/`와 `plugins/`는 애플리케이션이 실행 중에 쓰는 패키지이고, `extensions/`는 개발자가 코드를 쓰는 동안 에디터가 쓰는 패키지입니다.

| 경로 | 언어 | 하는 일 |
|------|------|---------|
| `spakky-analyzer/` | Rust | Pod 의존 관계와 이벤트 흐름을 분석해 LSP로 답하는 서버입니다(`spakky-analyzer serve`). 에디터 확장은 이 서버를 씁니다. PyPI에 `spakky-analyzer`로 올립니다(`uv add --dev spakky-analyzer`). |
| `vscode/` | TypeScript | `spakky-analyzer`를 함께 넣어 띄우고 결과를 보여주는 VS Code 확장입니다. 플랫폼마다 `.vsix`를 따로 만들어 GitHub Release, VS Code Marketplace, Open VSX에 올립니다. |

## 에디터를 더할 때

분석과 판단은 모두 `spakky-analyzer`에 있습니다. 새 에디터를 지원하려면 그 에디터의 LSP 클라이언트 설정만 `extensions/<에디터>/`에 추가합니다.

- 표준 LSP 요청(`textDocument/implementation`, `textDocument/references`, `textDocument/codeLens`, 진단)은 클라이언트 코드 없이 동작합니다.
- CodeLens를 누르면 실행되는 `spakky.showLocations`, `spakky.showEventFlow`와 서버 알림 `spakky/analyzed`, 커스텀 요청 `spakky/pods`, `spakky/eventflow/focus`는 에디터마다 화면에 붙이는 코드가 필요합니다. 형식은 `spakky-analyzer/README.md`에 있습니다.

## 버전과 배포

두 패키지의 버전은 workspace 버전과 같습니다. `cz bump`가 `spakky-analyzer/pyproject.toml`, `spakky-analyzer/Cargo.toml`, `vscode/package.json`을 올리고, `scripts/bump_packages.py`가 `Cargo.lock`, `package-lock.json`, `vscode/CHANGELOG.md`를 맞춥니다. 빌드와 게시는 `.github/workflows/release.yml`이 하고, PR 검사는 `.github/workflows/ci.yml`의 `extensions` job들이 합니다. 처음 게시하기 전에 저장소 소유자가 할 일은 `CONTRIBUTING.md`의 "개발 도구 확장의 첫 게시"에 있습니다.
